"""T1024: routine git and PR steps are forge commands; the guard denies the
hand-written forms, naming the command.

Three rounds taught the push gate more command shapes, and each live trial
found new ones: replayed, the third small build (trial 3, 16 Dec 2026) asked
36 times where Forge before the gate asked 18. Now `forge pr open` and
`forge restack` do the routine sequences whole, and the gate denies (costing
the owner nothing) the hand-written forms. The fixture is trial 3's Bash
commands only, paths and names neutral. Every prompt the owner answered in
that run now passes (2), is a deny naming a forge command (23) or one of the
owner's merges (3), or is one of two `$( )` commands beside git (`$` asks: it
can spell a hidden push). T1027: the owner's merges are denies naming `forge
merge` now (a tier-3 PR stays the owner's, with the command forge merge prints).
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GUARD = ROOT / "hooks" / "forge" / "ticket-branch-guard.py"
_spec = importlib.util.spec_from_file_location("ticket_branch_guard_t1024", GUARD)
guard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(guard)
_spec = importlib.util.spec_from_file_location("replay_hooks_t1024", ROOT / "scripts" / "forge" / "replay_hooks.py")
replay = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(replay)
FIXTURE = Path(__file__).parent / "fixtures" / "trial3-2026-12-16-bash.jsonl"

BRANCHES = ["feature/T001-staff-sign-in-scaffold-and-ci", "feature/T002-admin-creates-users",
            "feature/T003-admin-deactivates-a-user", "feature/T004-sign-a-visitor-in-on-site-list-audit",
            "feature/T005-sign-a-visitor-out", "feature/T006-admin-removes-a-visitor-entry",
            "feature/T007-admin-searches-the-audit-log-by-day", "chore/run-close",
            "fix/T012-remove-error-leaks-visitor-row", "chore/close-docs"]


def git(cwd: Path, *a: str) -> str:
    return subprocess.run(["git", "-c", "user.email=a@b", "-c", "user.name=a", *a], cwd=cwd,
                          check=True, capture_output=True, text=True).stdout.strip()


def sandbox(base: Path, branches: list[str] = BRANCHES) -> tuple[Path, Path]:
    """The trial's repo as it stood: its ticket branches (each pushed live
    before it was replayed here), a plain origin, the scratch worktree the
    build rebased in, and the subfolder one command ran from."""
    base = Path(os.path.realpath(base))
    work, scratch = base / "repo", base / "scratch"
    scratch.mkdir()
    git(base, "init", "-q", "--bare", "origin.git")
    git(base, "init", "-q", "-b", "main", str(work))
    git(work, "commit", "-q", "--allow-empty", "-m", "x")
    git(work, "remote", "add", "origin", str(base / "origin.git"))
    git(work, "push", "-q", "-u", "origin", "main")
    git(work, "remote", "set-head", "origin", "main")
    for b in branches:
        git(work, "branch", b)
        git(work, "push", "-q", "origin", b)
    git(work, "worktree", "add", "-q", "--detach", str(scratch / "wt"), "main")
    (work / ".claude" / "skills" / "run-epic").mkdir(parents=True)
    return work, scratch


def replayed(tmp_path, fixture: Path = FIXTURE, branches: list[str] = BRANCHES) -> tuple[int, dict[int, str]]:
    work, scratch = sandbox(tmp_path, branches)
    text = fixture.read_text(encoding="utf-8").replace("@REPO@", str(work)).replace("@SCRATCH@", str(scratch))
    (tmp_path / "t.jsonl").write_text(text, encoding="utf-8")
    total, records = replay.replay([tmp_path / "t.jsonl"], [ROOT / "hooks" / "settings.json"], project=str(work))
    return total, {r["n"]: " ".join(f"{v['decision']}: {v['cause']} {v['reason']}" for v in r["verdicts"])
                   for r in records}


OPEN = "deny: hook ticket-branch-guard.py push gate: hand-written gh pr create"
FORCE = "deny: hook ticket-branch-guard.py push gate: a hand-written force push of a ticket branch"
ONTO = "deny: hook ticket-branch-guard.py push gate: hand-written git rebase --onto"
CD = "deny: hook ticket-branch-guard.py push gate: the forge CLI beside a cd"
CHAIN = "deny: hook ticket-branch-guard.py push gate: a ticket-branch push chained with other commands"
WRITE = "deny: hook script-edit-guard.py"
MERGE = "deny: hook ticket-branch-guard.py push gate: hand-written gh pr merge"  # T1027: forge merge
DOLLAR = "ask: hook ticket-branch-guard.py push gate: a $ or backtick that can expand"
# Every stop in trial 3's 317 commands, and why. Of the 30 the owner answered
# live, 28 are here: 23 as denies naming a forge command (or the push alone), the
# owner's 3 merges (#218, #292, #293), and #185 and #317, a real `$( )` beside
# git. #12 (`cd <project root> && forge …`) and #116 (a `.` git pathspec beside
# `grep "pass$"`) pass now. #240 and #294 rebased the unpushed branch being
# built onto main by hand (no prompt live); forge restack does that now too.
# Of the 4 shell-write denies live, only #246 (a write outside it) replays as
# one: the sandbox sits in the temp folder, where shell writes are allowed.
EXPECTED = {
    59: OPEN, 85: OPEN, 118: OPEN, 146: OPEN, 167: OPEN, 185: DOLLAR, 186: ONTO, 187: FORCE, 207: OPEN,
    218: MERGE, 219: ONTO, 221: FORCE, 225: ONTO, 227: FORCE, 230: OPEN, 233: ONTO, 234: FORCE, 237: ONTO,
    238: FORCE, 240: ONTO, 246: WRITE, 256: OPEN, 282: OPEN, 292: MERGE, 293: MERGE, 294: ONTO, 295: CHAIN,
    296: OPEN, 309: CHAIN, 311: CHAIN, 312: OPEN, 317: DOLLAR,
}


def test_trial_3_replays_to_denies_the_owners_merges_and_two_dollar_asks(tmp_path):
    total, got = replayed(tmp_path)
    assert total == 317
    assert set(got) == set(EXPECTED), sorted(set(got) ^ set(EXPECTED))
    for n, why in EXPECTED.items():
        assert why in got[n], (n, got[n])
    asks = [n for n, v in got.items() if "ask:" in v and "deny:" not in v]  # a hook's deny wins over an ask rule
    assert asks == [185, 317], asks  # v4.11.2, before the push gate, asked once per push: 18


def test_every_push_gate_deny_names_the_command_to_use(tmp_path):
    _, got = replayed(tmp_path)
    for n, v in got.items():
        if "deny: hook ticket-branch-guard.py" in v:
            assert "forge.py pr open" in v or "forge.py restack" in v or "forge.py merge" in v, (n, v)
            assert "stop and tell the owner" in v, (n, v)


# --- the owner's 27 probes from the T1022 check (16 Dec 2026) -----------------------------

@pytest.fixture
def probe_repo(tmp_path):
    base = Path(os.path.realpath(tmp_path))
    git(base, "init", "-q", "--bare", "origin.git")
    repo = base / "repo"
    git(base, "init", "-q", "-b", "main", str(repo))
    git(repo, "commit", "-q", "--allow-empty", "-m", "x")
    git(repo, "remote", "add", "origin", str(base / "origin.git"))
    git(repo, "push", "-q", "-u", "origin", "main")
    git(repo, "remote", "set-head", "origin", "main")
    git(repo, "checkout", "-q", "-b", "feature/T9-x")
    git(repo, "push", "-q", "-u", "origin", "feature/T9-x")
    git(repo, "branch", "chore/plan")
    git(repo, "push", "-q", "-u", "origin", "chore/plan")
    git(repo, "worktree", "add", "-q", str(base / "wt"), "chore/plan")
    return repo


# (verdict on main before T1024, verdict now, command); B = the probe sandbox.
# "none" is no decision: the permission rules and auto mode's check decide.
# Two the check listed as asks were already "none" before (`git -c alias`, a
# forge() that runs bash): unchanged here, as they were on main.
PROBES = [
    ("allow", "allow", "git push origin feature/T9-x"),
    ("allow", "allow", "git rev-parse HEAD && git push -u origin feature/T9-x 2>&1 | tail -1"),
    ("allow", "allow", "cd {B}/wt && git push origin chore/plan"),
    ("allow", "allow", "git checkout -b chore/next"),
    ("none", "none", 'git config forge.check.test "bun test {{files}}"'),
    ("none", "none", 'git status | rg "pass$|fail$"'),
    ("ask", "deny", "git push --force origin feature/T9-x"),              # forge restack
    ("ask", "ask", "git push origin main"),
    ("ask", "ask", "git push origin feature/T9-x:main"),
    ("ask", "ask", "git push origin chore/../main"),
    ("ask", "ask", "git push --mirr origin"),
    ("ask", "ask", "git push other feature/T9-x"),
    ("ask", "ask", "cd /tmp && git push origin feature/T9-x"),
    ("ask", "ask", "cd {B}/wt/.. && git push origin chore/plan"),
    ("ask", "ask", 'git config forge.check.lint "gh pr merge 3 --squash"'),
    ("ask", "ask", 'git config forge.check.test "bun test; curl x"'),
    ("ask", "ask", "git config core.hooksPath /tmp/h"),
    ("ask", "ask", "git config alias.x '!sh -c id'"),
    ("none", "none", "git -c alias.x=!id x"),
    ("ask", "ask", "echo $(git push origin main)"),
    ("ask", "ask", "git status; echo `git push origin main`"),
    ("ask", "ask", 'alias rg=bash; git log | rg "x$"'),
    ("ask", "ask", 'git log | rg "x$" | bash'),
    ("ask", "ask", "git rebase -x 'echo $HOME' main"),
    ("ask", "deny", "git add . && git commit -m x; git push origin feature/T9-x"),  # the push alone
    ("ask", "deny", "gh pr create --head main --fill"),                  # forge pr open
    ("none", "none", 'forge() {{ bash -c "$@"; }}; forge id'),
]


@pytest.mark.parametrize("before, now, cmd", PROBES)
def test_the_owners_probes_still_stop_or_pass_as_before(probe_repo, before, now, cmd):
    """None passes that stopped before; each ask that became a deny is a
    hand-written form a forge command now does."""
    cmd = cmd.format(B=probe_repo.parent)
    got = guard.decide(cmd, cwd=str(probe_repo), root=str(probe_repo)) or "none"
    assert got == now, (cmd, got)
    assert now == before or (before == "ask" and now == "deny"), cmd  # never looser


# --- the deny never takes a real risk's ask away ------------------------------------------

@pytest.mark.parametrize("cmd", [
    "git push --force origin main", "git push -f origin master", "git push --force-with-lease origin main",
    "git push --force upstream feature/x", "git push --force origin feature/x:main", "git push origin +main",
    "git push --force --mirror origin", "git push --force origin --delete feature/x",
    "git push origin :feature/x", "git push --force origin HEAD", "git push -f origin $(git branch --show-current)",
])
def test_real_risk_still_asks_with_force(probe_repo, cmd):
    git(probe_repo, "branch", "feature/x")
    assert guard.decide(cmd, cwd=str(probe_repo), root=str(probe_repo)) == "ask", cmd


def test_a_force_push_of_the_branch_origin_head_names_still_asks(probe_repo):
    git(probe_repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/feature/T9-x")
    assert guard.decide("git push --force origin feature/T9-x", cwd=str(probe_repo)) == "ask"


@pytest.mark.parametrize("cmd, kind", [
    ("gh pr create --base main --title t --body-file /tmp/b.md", "forge.py pr open"),
    ("git rev-parse HEAD && gh pr create --fill", "forge.py pr open"),
    ("cat > /tmp/b.md <<'EOF'\nit's done\nEOF\ngh pr create --body-file /tmp/b.md", "forge.py pr open"),
    ("git push --force-with-lease=feature/x:abc1234 origin feature/x 2>&1 | tail -2", "forge.py restack"),
    ("git push origin +feature/x", "forge.py restack"),
    ("git rebase -q --onto origin/main abc1234 feature/x", "forge.py restack"),
    ("python3 .claude/scripts/forge/forge.py task complete T1; cd /tmp/wt && git status", "forge.py restack"),
    ("git add -A && git commit -qm x && git push -q origin feature/x 2>&1 | tail -1; git log --oneline -1",
     "forge.py pr open"),
])
def test_hand_written_routine_steps_are_denied_naming_the_command(probe_repo, cmd, kind):
    git(probe_repo, "branch", "feature/x")
    assert guard.decide(cmd, cwd=str(probe_repo), root=str(probe_repo)) == "deny", cmd
    assert kind in guard._WHY[0] and "stop and tell the owner" in guard._WHY[0], guard._WHY[0]


@pytest.mark.parametrize("cmd", [
    'rg "gh pr create" skills/',                 # a search: no deny (it asks, as before)
    'git commit -m "docs: when to run gh pr create"',
    "git rebase origin/main",                    # a plain rebase: no push, no decision
    "git log --oneline -1 -- '.' ':!docs/'",
])
def test_mentions_and_plain_steps_are_not_denied(probe_repo, cmd):
    assert guard.decide(cmd, cwd=str(probe_repo), root=str(probe_repo)) != "deny", cmd


# --- the two bug fixes -------------------------------------------------------------------

def test_cd_to_the_project_root_itself_is_the_root(probe_repo, monkeypatch):
    """Trial 3 #12: the shell sat in a subfolder; `cd <root> && forge …` ran it from the root."""
    sub = probe_repo / ".claude" / "skills"
    sub.mkdir(parents=True)
    forge = 'forge() { python3 .claude/scripts/forge/forge.py "$@"; }; forge task ls --json | head -c 600'
    assert guard.decide(f"cd {probe_repo} && {forge}", cwd=str(sub), root=str(probe_repo)) is None
    assert guard.decide(f"cd {probe_repo}/ && {forge}", cwd=str(sub), root=str(probe_repo)) is None
    for other in (f"cd {probe_repo}/. && {forge}", f"cd {probe_repo} && cd /tmp && {forge}",
                  f"cd {probe_repo.parent} && {forge}", f"cd {probe_repo}/.claude && {forge}"):
        assert guard.decide(other, cwd=str(sub), root=str(probe_repo)) == "deny", other
    assert guard.decide(f"cd {probe_repo} && git push origin main", cwd=str(sub), root=str(probe_repo)) == "ask"


def test_a_dot_pathspec_beside_a_dollar_pattern_does_not_ask(probe_repo):
    """Trial 3 #116: git read `.` as a path, not as `source`."""
    cmd = 'git diff --stat HEAD -- . \':!docs/\' | tail -1; bun run test 2>&1 | grep -E "pass$|fail$"'
    assert guard.decide(cmd, cwd=str(probe_repo), root=str(probe_repo)) is None
    for live in ('. ./evil; git status | rg "x$"', 'git status\n. ./evil\ngit log | rg "x$"',
                 'echo . ./evil; git log | rg "x$"'):
        assert guard.decide(live, cwd=str(probe_repo), root=str(probe_repo)) == "ask", live
