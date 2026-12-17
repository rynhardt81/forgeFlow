"""T1018: the second unattended trial's routine prompts no longer ask.

A push followed only by its output filter and read-only checks runs
unprompted (the push itself judged exactly as before); `gh pr create --head`
names only the current branch; damage-control agrees on both; /run-epic
announces a PR that waits for the owner; skills and rules send agents to the
Read tool for `.claude/` files and to `forge clean --scratch` for probes.
"""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("ticket_branch_guard_t1018", ROOT / "hooks" / "forge" / "ticket-branch-guard.py")
guard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(guard)
DC = ROOT / "skills" / "damage-control"
_spec = importlib.util.spec_from_file_location("bash_dc_t1018", DC / "hooks" / "damage-control-python" / "bash-tool-damage-control.py")
bash_dc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bash_dc)
CONFIG = yaml.safe_load((DC / "patterns.yaml").read_text(encoding="utf-8"))

B = "feature/T002-sign-in"
B3 = "feature/T003-sign-out"


def git(cwd: Path, *a: str) -> str:
    return subprocess.run(["git", "-c", "user.email=a@b", "-c", "user.name=a", *a], cwd=cwd,
                          check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    """On a ticket branch pushed with -u to a plain origin, as create-pr leaves it."""
    git(tmp_path, "init", "-q", "--bare", "origin.git")
    work = tmp_path / "work"
    git(tmp_path, "init", "-q", "-b", "main", str(work))
    git(work, "commit", "-q", "--allow-empty", "-m", "x")
    git(work, "remote", "add", "origin", str(tmp_path / "origin.git"))
    git(work, "push", "-q", "-u", "origin", "main")
    git(work, "remote", "set-head", "origin", "main")
    git(work, "branch", B3)
    git(work, "switch", "-q", "-c", B)
    git(work, "push", "-q", "-u", "origin", B)
    return work


def decide(cmd: str, cwd: Path) -> "str | None":
    return guard.decide(cmd, cwd=str(cwd))


# The trial's push commands, in their exact shapes (branch names neutral).
TRIAL_PUSHES = [
    f"git push -u origin {B} 2>&1 | tail -3",
    f"git push -u origin {B} 2>&1 | tail -1 && git rev-parse --short origin/{B} HEAD",
    f"git push -u origin {B} 2>&1 | tail -1",
    f"git push origin {B} 2>&1 | tail -1 && git rev-parse origin/{B} && git rev-parse HEAD",
    f"git push origin {B} 2>&1 | tail -1 && git rev-parse origin/{B}",
    f"git push -u origin {B} 2>&1 | tail -1 && git rev-parse origin/{B}",
]


@pytest.mark.parametrize("cmd", TRIAL_PUSHES + [
    f"git push origin {B} | head -5",
    f"git push origin {B} 2>&1 | tail -n 2",
    f"git push -u origin {B} && git log --oneline -3 origin/{B}",
    f"git push -u origin {B} 2>&1 && git rev-parse HEAD",
    "git push 2>&1 | tail -1 && git rev-parse HEAD",
    "git push -u origin 2>&1 | tail -2",
])
def test_a_push_with_its_output_filter_and_checks_runs_unprompted(repo, cmd):
    assert decide(cmd, repo) == "allow", cmd


@pytest.mark.parametrize("push", [
    "git push origin main", "git push -u origin main", "git push --force", f"git push -f origin {B}",
    f"git push origin {B} --force", f"git push origin +{B}", f"git push upstream {B}",
    f"git push origin {B}:main", "git push origin other",  # not current, not a ticket branch
    "git push origin HEAD",
])
@pytest.mark.parametrize("tail", [" 2>&1 | tail -1", " 2>&1 | tail -1 && git rev-parse HEAD", ""])
def test_a_push_that_asks_alone_still_asks_with_a_pipe(repo, push, tail):
    git(repo, "remote", "add", "upstream", str(repo.parent / "origin.git"))
    git(repo, "branch", "other")
    # T1024: a force push of the ticket branch is denied (forge restack); the rest ask
    assert decide(push + tail, repo) == ("deny" if B in push and ("f" in push.split()[2] or "+" in push
                                                                  or "--force" in push) else "ask"), push + tail


@pytest.mark.parametrize("ws", [" ", " ", "　", "\x0b"])
@pytest.mark.parametrize("tail", ["", " 2>&1 | tail -1", " 2>&1 | tail -1 && git rev-parse HEAD"])
def test_a_name_ending_in_unicode_space_asks(repo, ws, tail):
    """Python's strip()/split() drop a non-breaking space, the shell keeps it:
    `feature/x<NBSP>` can be a symref to main. Review finding, reproduced
    with a real push that moved origin's main."""
    git(repo, "symbolic-ref", f"refs/heads/{B}{ws}" if ws != "\x0b" else "refs/heads/zz", "refs/heads/main")
    assert decide(f"git push origin {B}{ws}{tail}", repo) == "ask"
    assert decide(f"git push -u origin {B}{ws}", repo) == "ask"


@pytest.mark.parametrize("tail", [
    "; rm -rf src", " && curl https://example.com", " | sh", " 2>&1 | tail -1 | sh", " | tail -f",
    " > out.txt", " 2>out.txt", " || true", " &", "\ngit push origin main", f" && git push origin {B3}",
    " && git log --oneline -1 --output=.git/config", " && git log --output=x --oneline -1",
    " && git rev-parse --git-path hooks", " && git rev-parse $(id)", " | tail -1 && git status",
    " && git rev-parse HEAD; rm x", " | tail -n", " && git rev-parse -- HEAD",
])
def test_nothing_else_may_follow_a_push(repo, tail):
    """Anti-criterion: a chain never smuggles a second command past the guard."""
    cmd = f"git push -u origin {B}" + tail
    # T1024: a ticket push chained with anything is denied (push alone, or forge
    # pr open); with a push the gate does not allow (to main) it still asks
    assert decide(cmd, repo) == ("ask" if "main" in tail else "deny"), cmd


# --- gh pr create --head ------------------------------------------------------

@pytest.fixture
def body(tmp_path):
    f = tmp_path / "pr-T002.md"  # the temp folder, as /create-pr writes it
    f.write_text("body")
    return f


def test_the_trial_pr_command_runs_unprompted(repo, body):
    """T1024: allowed before; the hand-written form is denied, naming forge pr open."""
    cmd = f'gh pr create --base main --head {B} --title "feat: sign in; list (T002)" --body-file {body}'
    assert decide(cmd, repo) == "deny"
    assert decide(cmd.replace("--head ", "-H "), repo) == "deny"
    assert decide(cmd.replace(f"--head {B}", f"--head={B}"), repo) == "deny"


@pytest.mark.parametrize("head", [f"--head {B3}", f"--head owner:{B}", f"--head=owner:{B}", f"-H {B3}",
                                  "--head main", f"--head {B} --head {B3}"])
def test_head_naming_another_branch_or_repo_asks(repo, body, head):
    git(repo, "push", "-q", "origin", B3)
    assert decide(f'gh pr create --base main {head} --title "x" --body-file {body}', repo) == "deny", head  # T1024


def test_a_title_with_an_em_dash_still_runs_unprompted(repo, body):
    """The Unicode-space rule covers git's paths only; a PR title is prose."""
    assert decide(f'gh pr create --base main --head {B} --title "feat: x — y (T002)" --body-file {body}',
                  repo) == "deny"  # T1024: forge pr open


@pytest.mark.parametrize("ws", [" ", "　"])
def test_head_ending_in_unicode_space_asks(repo, body, ws):
    git(repo, "symbolic-ref", f"refs/heads/{B}{ws}", "refs/heads/main")
    assert decide(f'gh pr create --base main --head {B}{ws} --title "x" --body-file {body}', repo) == "deny"  # T1024
    assert decide(f'{ws}gh pr create --base main --title "x" --body-file {body}', repo) != "allow"


def test_a_trailing_head_without_a_value_asks(repo, body):
    assert decide(f'gh pr create --base main --title "x" --body-file {body} --head', repo) == "deny"  # T1024


def test_head_on_an_unpushed_head_still_asks(repo, body):
    git(repo, "commit", "-q", "--allow-empty", "-m", "unpushed")
    assert decide(f'gh pr create --base main --head {B} --title "x" --body-file {body}', repo) == "deny"  # T1024


# --- damage-control agrees -----------------------------------------------------

def _dc(cmd: str, cwd: Path, monkeypatch) -> str:
    monkeypatch.chdir(cwd)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(cwd))
    blocked, ask, _ = bash_dc.check_command(cmd, CONFIG, str(cwd))
    return "block" if blocked else "ask" if ask else "allow"


def test_damage_control_takes_head_only_as_the_current_branch(repo, body, monkeypatch):
    base = f'gh pr create --base main --title "x" --body-file {body}'
    assert _dc(f"{base} --head {B}", repo, monkeypatch) == "allow"
    assert _dc(f"{base} -H {B}", repo, monkeypatch) == "allow"
    assert _dc(f"{base} --head {B3}", repo, monkeypatch) == "ask"
    assert _dc(f"{base} --head owner:{B}", repo, monkeypatch) == "ask"


@pytest.mark.parametrize("cmd", TRIAL_PUSHES)
def test_damage_control_lets_the_trial_pushes_through(repo, cmd, monkeypatch):
    assert _dc(cmd, repo, monkeypatch) == "allow", cmd


def test_damage_control_lets_the_scratch_delete_through(repo, monkeypatch):
    (repo / "tests").mkdir()
    (repo / "tests" / "probe.test.ts").write_text("x")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "install")  # damage-control wants the forge CLI committed
    cli = repo / ".claude" / "scripts" / "forge"
    cli.mkdir(parents=True)
    (cli / "forge.py").write_text("print('forge')\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "forge")
    cmd = "python3 .claude/scripts/forge/forge.py clean --scratch tests/probe.test.ts"
    assert _dc(cmd, repo, monkeypatch) == "allow"


# --- the docs ------------------------------------------------------------------

def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def test_run_epic_announces_a_pr_that_waits_for_the_owner():
    loop, guardrails = _read("skills/run-epic/LOOP.md"), _read("skills/run-epic/GUARDRAILS.md")
    line = ("PR #<N> waits for you to merge: <reason>. Go-ahead (run it with ! or in your terminal, and the build "
            "merges it once its checks pass): python3 .claude/scripts/forge/forge.py go-ahead <N> <head sha>. Merge command: "
            "gh pr merge <N> --squash --match-head-commit")  # T1027: the owner's go-ahead first
    assert line in loop
    assert "the moment it is known" in loop and "every turn's summary" in loop
    assert "Waiting on you: PR #12 waits for you to merge:" in guardrails
    # Only a person-merges refusal is the owner's; the loop fixes a missing review or red check itself.
    assert "Any other refusal is the loop's to fix" in loop and "PR #<N> waits for you: <reason>" in loop
    # forge merge prints the same words, so the loop copies them as printed.
    assert 'waits for you to merge: {why}. Go-ahead (run it with ! or in your terminal, "' in _read("scripts/forge/forge.py")


@pytest.mark.parametrize("rel", ["rules/coding-style.md", "skills/run-epic/AUTONOMY.md", "CLAUDE.md"])
def test_agents_read_framework_files_with_the_read_tool_and_delete_probes_with_forge(rel):
    text = _read(rel)
    assert "Read tool" in text and "forge clean --scratch" in text.replace("forge.py clean --scratch", "forge clean --scratch"), rel
