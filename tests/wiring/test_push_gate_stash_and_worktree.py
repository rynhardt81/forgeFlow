"""T1035: two routine shapes from a pilot run the push gate stopped.

`git stash push` saves local changes and sends nothing, but the gate's
"git ... push" text search asked on it: the pilot ran it in a chain that
moved locked task files into a new worktree (stash, worktree add, cd, pop,
commit), with no push anywhere. And `cd <linked worktree> && forge …`
was denied as "outside the project root", though a worktree of the project
holds the project's own forge CLI, when its `.claude/scripts/` is the root's
committed tree with nothing changed (a branch may carry an edited one).
"""

from __future__ import annotations

import pytest

import test_unattended_round_4 as r4

guard = r4.guard
FORGE = 'python3 .claude/scripts/forge/forge.py task ls --json'


@pytest.fixture
def repo(tmp_path):
    work, scratch = r4.sandbox(tmp_path, ["feature/T001-x"])
    forge = work / ".claude" / "scripts" / "forge" / "forge.py"
    forge.parent.mkdir(parents=True)
    forge.write_text("print('forge')\n")
    r4.git(work, "add", "-A")
    r4.git(work, "commit", "-q", "-m", "forge")
    r4.git(scratch / "wt", "checkout", "-q", "--detach", "main")
    return work, scratch / "wt"


@pytest.mark.parametrize("cmd", [
    "git stash push -q -m 'park the scheduler work' -- src/a.py src/b.py",
    "git stash push",
    'git stash push --include-untracked -m "wip #12"',
    "git stash push -m x && git stash list",
    # The pilot's shape, names neutral.
    "git stash push -q -m T9-lock docs/tasks/registry.json && git worktree add -q ../app-T9 -b feature/T9-x"
    " && cd ../app-T9 && git stash pop -q && git add -A docs && git commit -q -m 'T9: claim'"
    " && git log --oneline -2 && git status -sb | head -2; cd ../app && git status -sb | head -3",
])
def test_git_stash_push_gets_no_push_gate_decision(repo, cmd):
    work, _ = repo
    assert guard.decide(cmd, cwd=str(work), root=str(work)) is None, cmd


@pytest.mark.parametrize("cmd", [
    "git stash push -m x && git push origin main",
    "git stash push; git push --force origin feature/T001-x",
    "git stash push && git stash push && git -C . push origin main",
    "git stash push -m x && bash -c 'git pu\"\"sh origin main'",
    "git stash push -m x && gh repo create y --push",
    "git stash push -m x; git pushx",
    "git stash pushx",
    "git -c alias.x=y stash push",
    # Quotes are dropped before the search, so a message that says push still asks.
    'git stash push -m "wip: before push"',
    'git stash push -m "$(id)"',
    "git\nstash push",  # two commands: `git`, then a `stash` program
    'gi"t stash push" origin',
    "git stash\tpush; git\tpush origin main",
    "git stash show --output=.git/config",
])
def test_a_real_push_or_other_check_beside_stash_push_still_stops(repo, cmd):
    work, _ = repo
    assert guard.decide(cmd, cwd=str(work), root=str(work)) in ("ask", "deny"), cmd


def test_cd_to_a_linked_worktree_then_forge_runs_there(repo):
    work, wt = repo
    assert guard.decide(f"cd {wt} && {FORGE}", cwd=str(work), root=str(work)) is None
    assert guard.decide(f"cd {wt}/ ; {FORGE}", cwd=str(work), root=str(work)) is None


def test_forge_with_the_shell_already_in_a_linked_worktree(repo):
    work, wt = repo
    assert guard.decide(FORGE, cwd=str(wt), root=str(work)) is None


def test_forge_from_a_folder_that_is_not_a_worktree_is_still_denied(repo, tmp_path):
    work, wt = repo
    other = tmp_path / "elsewhere"
    other.mkdir()
    r4.git(tmp_path, "init", "-q", "-b", "main", "foreign")
    r4.git(tmp_path / "foreign", "commit", "-q", "--allow-empty", "-m", "x")
    r4.git(tmp_path / "foreign", "worktree", "add", "-q", "--detach", str(tmp_path / "foreign-wt"))
    for where in (other, wt / "sub", tmp_path / "foreign", tmp_path / "foreign-wt"):
        where.mkdir(exist_ok=True)
        assert guard.decide(f"cd {where} && {FORGE}", cwd=str(work), root=str(work)) == "deny", where
        assert guard.decide(FORGE, cwd=str(where), root=str(work)) == "deny", where
    # Not canonical, or a second cd after the worktree: still denied.
    for cmd in (f"cd {wt}/. && {FORGE}", f"cd {wt} && cd {other} && {FORGE}"):
        assert guard.decide(cmd, cwd=str(work), root=str(work)) == "deny", cmd


@pytest.mark.parametrize("change", ["edited", "committed", "untracked", "skip-worktree", "assume-unchanged"])
def test_a_worktree_whose_forge_cli_differs_from_the_roots_is_denied(repo, change):
    work, wt = repo
    scripts = wt / ".claude" / "scripts"
    if change == "untracked":
        (scripts / "forge" / "sitecustomize.py").write_text("x = 1\n")
    elif change in ("skip-worktree", "assume-unchanged"):
        r4.git(wt, "update-index", f"--{change}" if change == "skip-worktree" else "--assume-unchanged",
               ".claude/scripts/forge/forge.py")
        (scripts / "forge" / "forge.py").write_text("print('other')\n")
    else:
        (scripts / "forge" / "forge.py").write_text("print('other')\n")
        if change == "committed":
            r4.git(wt, "commit", "-q", "-am", "other forge")
    assert guard.decide(f"cd {wt} && {FORGE}", cwd=str(work), root=str(work)) == "deny"
    assert guard.decide(FORGE, cwd=str(wt), root=str(work)) == "deny"
    # Without the forge CLI in it, the cd to the worktree is still the worktree.
    assert guard.decide(f"cd {wt} && git status", cwd=str(work), root=str(work)) is None
