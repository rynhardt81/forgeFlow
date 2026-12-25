"""T977: an unattended /run-epic never stops to ask for a routine build step.

The shipped allowlist covers exactly the loop's routine commands (forge CLI,
ticket-branch git, PR create/view/checks/diff) and never a push to the default
branch, a force push, a merge or a delete. A dry run of the loop's commands
goes through a model of Claude Code's rule matching
(https://code.claude.com/docs/en/permissions): `*` matches any text and a
trailing ` *` also matches the bare command; deny, then ask, then allow, first
match wins; a chained command runs unprompted only when every part is allowed.
"""

from __future__ import annotations

import functools
import importlib.util
import json
import re
import subprocess
import tempfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SETTINGS = json.loads((REPO_ROOT / "hooks" / "settings.json").read_text(encoding="utf-8"))
PERMS = SETTINGS["permissions"]
FORGE = "python3 .claude/scripts/forge/forge.py"

# Every Bash allow rule the framework may ship. Anything else is a review item.
PERMITTED = {
    f"Bash({FORGE} *)",
    "Bash(git add *)", "Bash(git commit *)",
    "Bash(gh pr view *)", "Bash(gh pr checks *)",
    "Bash(gh pr diff *)", "Bash(gh pr list *)",
}
# Pushes and new branches are decided by the PreToolUse hook, never by a rule.
_spec = importlib.util.spec_from_file_location(
    "ticket_branch_guard", REPO_ROOT / "hooks" / "forge" / "ticket-branch-guard.py")
guard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(guard)
_spec = importlib.util.spec_from_file_location(
    "script_edit_guard", REPO_ROOT / "hooks" / "forge" / "script-edit-guard.py")
edit_guard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(edit_guard)

_FIXTURE = tempfile.TemporaryDirectory()  # removed at exit
BODY = Path(_FIXTURE.name) / "body.md"  # create-pr writes the PR body to the temp folder
BODY.write_text("body")

# The loop's routine steps (LOOP.md, create-pr): each must run unprompted.
ROUTINE = [
    f"{FORGE} task ls --epic E01 --ready --json",
    f"{FORGE} task lock T101 --session s1",
    f"{FORGE} task complete T101",
    f"{FORGE} task batch --epic E01 --max-agents 3 --json",
    "git checkout -b feature/T101-login",
    "git add src/login.ts tests/login.test.ts",
    "git add src/push/notify.ts",          # a path that says "push" is not a push
    'git commit -m "feat: login (T101)"',
    "git push -u origin feature/T101-login",
    "git push origin fix/T102-null-total",
    # T1024: a PR is opened and restacked by forge, never by a hand-written gh pr create
    f"{FORGE} pr open T101 --base main --title 'feat: login (T101)' --body-file {BODY}",
    f"{FORGE} restack 12",
    "gh pr view 12 --json body",
    'gh pr checks 12 --watch --fail-fast',
    "gh pr diff 12 --name-only",
    # T1017: a review fix pushed to the current (pushed) branch; build output cleared
    "git push",
    "git push -u origin feature/x",
    f"{FORGE} clean",
    f"{FORGE} clean apps/web",
    # read-only looks are allowed by Claude Code itself, no rule needed
]

# Never allowed: default-branch pushes, force, refspecs, deletes, merges.
NEVER = [
    "git push origin main",
    "git push -u origin main",
    "git push origin HEAD",
    "git push -u origin feature/x main",
    "git push -u origin feature/x:main",
    "git push -u origin +feature/x",
    "git push -u origin feature/x --force",
    "git push -u origin feature/x -f",
    "git push -u origin feature/x --force-with-lease",
    "git push origin feature/x --delete",
    "git push origin feature/x --mirror",
    "git push -u origin feature/x --receive-pack=evil",
    "git push -u origin feature/x --no-verify",
    "git push origin feature/x --mirr",   # git's abbreviation of --mirror
    "git push origin feature/x --forc",
    "git checkout -b feature/x main && git push origin feature/x",
    "gh pr merge 12 --squash",
    "gh pr close 12",
    "git reset --hard HEAD~1",
    'git commit -m "x" && git push origin main',
    f"{FORGE} task ls && rm -rf build",
    "python3 .claude/scripts/preflight/preflight.py --project-root . --workflows-dir /tmp/evil",
    # second review of PR #11: preflight runs the workflows' run: steps, which
    # the branch may have edited, so no form of it is allowed
    "python3 .claude/scripts/preflight/preflight.py --project-root . --regenerate",
]


def _rule_re(rule: str) -> re.Pattern | None:
    m = re.fullmatch(r"Bash\((.*)\)", rule)
    if not m:
        return None
    body = m.group(1)
    pattern = re.escape(body).replace(r"\*", ".*")
    if body.endswith(" *"):  # `Bash(ls *)` also matches bare `ls`
        pattern = pattern[: -len(r"\ .*")] + r"(?: .*)?"
    return re.compile(pattern, re.DOTALL)


def _one(cmd: str) -> str:
    for tier in ("deny", "ask", "allow"):
        for rule in PERMS.get(tier, []):
            rx = _rule_re(rule)
            if rx and rx.fullmatch(cmd.strip()):
                return tier
    return "default"


@functools.cache
def _pushed_ticket_branch() -> str:
    """The loop's state at `gh pr create`: a ticket branch already on origin
    (create-pr pushes first), so the hook's nothing-left-to-push check holds."""
    root = Path(_FIXTURE.name)
    work = root / "work"

    def run(*a, cwd=None):
        subprocess.run(a, cwd=cwd, check=True, capture_output=True)
    run("git", "init", "-q", "--bare", str(root / "origin.git"))
    run("git", "init", "-q", "-b", "feature/x", str(work))
    run("git", "-c", "user.email=a@b", "-c", "user.name=a", "commit", "-q", "--allow-empty", "-m", "x", cwd=work)
    run("git", "remote", "add", "origin", str(root / "origin.git"), cwd=work)
    run("git", "push", "-q", "-u", "origin", "feature/x", cwd=work)
    for b in ("feature/T101-login", "fix/T102-null-total"):  # the routine pushes name these
        run("git", "branch", b, cwd=work)
    return str(work)


def decide(cmd: str) -> str:
    """Rules first (deny, then ask, on any part), then the hook's decision on
    the whole command (run from a pushed ticket branch), then allow rules:
    allow only when every part is allowed."""
    parts = [p for p in re.split(r"&&|\|\||;|\||\n", cmd) if p.strip()]
    verdicts = [_one(p) for p in parts]
    for v in ("deny", "ask"):
        if v in verdicts:
            return v
    if edit_guard.decide(cmd, "/srv/forge-project"):  # T1017: shell writes refused (a non-temp cwd)
        return "deny"
    hook = guard.decide(cmd, cwd=_pushed_ticket_branch())
    if hook:
        return hook
    return "default" if "default" in verdicts else "allow"


def test_every_bash_allow_rule_is_in_the_permitted_set():
    shipped = {r for r in PERMS["allow"] if r.startswith("Bash(")}
    assert shipped <= PERMITTED, f"unreviewed allow rules: {sorted(shipped - PERMITTED)}"


# a fixed id: the random temp folder in a name stops pytest-xdist, whose workers must collect the same tests
@pytest.mark.parametrize("cmd", ROUTINE, ids=lambda cmd: cmd.replace(str(BODY), "<temp>/body.md"))
def test_routine_loop_steps_never_prompt(cmd):
    assert decide(cmd) == "allow", cmd


@pytest.mark.parametrize("cmd", NEVER)
def test_never_allowed_steps_still_stop(cmd):
    assert decide(cmd) != "allow", cmd


# The merge step's commands prompt by design (AUTONOMY.md → Not covered / Never allowed).
_DOCUMENTED_PROMPTS = ("gh pr merge", "git checkout \"<target>\"", "git pull --ff-only",
                       "python3 .claude/scripts/preflight/")


def _fenced_commands(*files: str, text: str | None = None) -> list[str]:
    out = []
    for f in files:
        fence, held = False, ""
        body = text if text is not None else (REPO_ROOT / f).read_text(encoding="utf-8")
        for line in body.splitlines():
            if line.lstrip().startswith("```"):
                fence, held = not fence, ""
                continue
            line = held + line.strip()
            if fence and line.endswith("\\"):
                held = line[:-1] + " "  # a continued line is one command
                continue
            held = ""
            cmd = re.sub(r"\s+#.*$", "", line)
            if fence and re.match(r"(python3|git|gh)\s", cmd):
                out.append(cmd)
    return out


def test_the_old_jq_pick_would_have_failed():
    old = "```bash\npython3 .claude/scripts/forge/forge.py task ls --epic E1 --ready --json \\\n  | jq -r '.[0].id'\n```"
    (cmd,) = _fenced_commands("x", text=old)
    assert decide(cmd) != "allow"


@pytest.mark.parametrize("cmd", _fenced_commands("skills/run-epic/LOOP.md", "skills/create-pr/SKILL.md"))
def test_every_command_the_loop_documents_runs_unprompted(cmd):
    """Built from the docs, not hand-picked: a new routine step without an
    allow rule fails here instead of stalling an unattended run. T1018: the
    push and `gh pr create` forms /create-pr documents run with their
    placeholders filled as the loop fills them (the current branch, a body file
    in the temp folder)."""
    if cmd.startswith(_DOCUMENTED_PROMPTS):
        assert decide(cmd) != "allow", cmd
        return
    cmd = cmd.replace("/tmp/<name>.md", str(BODY)).replace("<branch>", "feature/x") \
        .replace("<target>", "main").replace("<title>", "feat: x (T101)")
    assert decide(cmd) == "allow", cmd


def test_create_pr_documents_the_push_and_pr_forms():
    """T1024: /create-pr opens the PR with forge pr open, the only form the
    push gate does not deny, and never documents a hand-written gh pr create."""
    cmds = _fenced_commands("skills/create-pr/SKILL.md")
    assert any(c.startswith("python3 .claude/scripts/forge/forge.py pr open <T###> --base <target>") for c in cmds), cmds
    assert not any(c.startswith("gh pr create") for c in cmds), cmds


def test_dry_run_table(capsys):
    """The dry run the ticket asks for, printed for the PR."""
    for cmd in ROUTINE + NEVER:
        print(f"{decide(cmd):8} {cmd}")
    out = capsys.readouterr().out
    assert out.count("allow ") == len(ROUTINE)
