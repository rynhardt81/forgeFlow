"""T1035: two routine shapes from a pilot run the push gate stopped.

`git stash push` saves local changes and sends nothing, but the gate's
"git ... push" text search asked on it. And `cd <linked worktree> && forge …`
was denied as "outside the project root", though a worktree of the project
holds the project's own forge CLI.
"""

from __future__ import annotations

import pytest

import test_unattended_round_4 as r4

guard = r4.guard
FORGE = 'python3 .claude/scripts/forge/forge.py task ls --json'


@pytest.fixture
def repo(tmp_path):
    work, scratch = r4.sandbox(tmp_path, ["feature/T001-x"])
    return work, scratch / "wt"


@pytest.mark.parametrize("cmd", [
    "git stash push -q -m 'park T404 work' -- src/a.py src/b.py",
    "git stash push",
    'git stash push --include-untracked -m "wip: before push"',
])
def test_git_stash_push_gets_no_push_gate_decision(repo, cmd):
    work, _ = repo
    assert guard.decide(cmd, cwd=str(work), root=str(work)) is None, cmd


@pytest.mark.parametrize("cmd", [
    "git stash push -m x && git push origin main",
    "git stash push; git push --force origin feature/T001-x",
    "git stash push -m x && bash -c 'git pu\"\"sh origin main'",
    "git stash push -m x && gh repo create y --push",
    "git stash pushx",
    "git stash push -m x && git stash list",  # a chain is not one plain command
    "git stash show --output=.git/config",
    "git -c alias.x=y stash push",
])
def test_a_chain_or_other_stash_forms_are_still_judged(repo, cmd):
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
