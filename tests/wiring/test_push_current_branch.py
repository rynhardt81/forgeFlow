"""T1017: the push gate allows a bare `git push` and `git push [-u] origin
<current>` for a current branch of any name that is not the default (main,
master or what origin's HEAD names), and `gh pr create` on such a branch once
pushed. Pushing main or the default, force, a branch other than the current
one, or a bare push whose config sends it elsewhere still asks."""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[2] / "hooks" / "forge" / "ticket-branch-guard.py"
_spec = importlib.util.spec_from_file_location("ticket_branch_guard_t1017", HOOK)
guard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(guard)


def git(cwd: Path, *a: str) -> str:
    return subprocess.run(["git", "-c", "user.email=a@b", "-c", "user.name=a", *a], cwd=cwd,
                          check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    """On branch T101-login (no feature/ prefix), pushed with -u to a plain origin."""
    git(tmp_path, "init", "-q", "--bare", "origin.git")
    work = tmp_path / "work"
    git(tmp_path, "init", "-q", "-b", "main", str(work))
    git(work, "commit", "-q", "--allow-empty", "-m", "x")
    git(work, "remote", "add", "origin", str(tmp_path / "origin.git"))
    git(work, "push", "-q", "-u", "origin", "main")
    git(work, "remote", "set-head", "origin", "main")  # as a clone has it
    git(work, "switch", "-q", "-c", "T101-login")
    git(work, "push", "-q", "-u", "origin", "T101-login")
    return work


def decide(cmd: str, cwd: Path) -> "str | None":
    return guard.decide(cmd, cwd=str(cwd))


@pytest.mark.parametrize("cmd", ["git push", "git push -u origin T101-login", "git push origin T101-login",
                                 "git push --set-upstream origin T101-login", "gh pr create --fill"])
def test_the_current_branch_pushes_unprompted(repo, cmd):
    assert decide(cmd, repo) == "allow", cmd


@pytest.mark.parametrize("cmd", [
    "git push origin main", "git push -u origin main", "git push origin HEAD", "git push origin other",
    "git push --force", "git push -f", "git push origin T101-login --force", "git push origin +T101-login",
    "git push origin T101-login:main", "git push origin -T101", "git push origin T101-login main",
])
def test_anything_else_still_asks(repo, cmd):
    git(repo, "branch", "other")
    assert decide(cmd, repo) == "ask", cmd


def test_on_main_a_bare_push_asks(repo):
    git(repo, "switch", "-q", "main")
    assert decide("git push", repo) == "ask"
    assert decide("gh pr create --fill", repo) == "ask"


def test_the_default_branch_named_by_origin_head_asks(repo):
    git(repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/T101-login")
    for cmd in ("git push", "git push -u origin T101-login", "gh pr create --fill"):
        assert decide(cmd, repo) == "ask", cmd


@pytest.mark.parametrize("key,value", [
    ("push.default", "matching"), ("push.default", "upstream"), ("push.default", "nothing"),
    ("remote.pushDefault", "evil"), ("branch.T101-login.pushRemote", "evil"),
    ("branch.T101-login.merge", "refs/heads/main"),
])
def test_a_bare_push_that_config_sends_elsewhere_asks(repo, key, value):
    git(repo, "remote", "add", "evil", "/nowhere")
    git(repo, "config", key, value)
    assert decide("git push", repo) == "ask", (key, value)


def test_another_branch_in_another_case_never_stands_in(repo):
    """git config's branch name is case-sensitive: `t101-LOGIN`'s settings are not ours."""
    git(repo, "remote", "add", "evil", "/nowhere")
    git(repo, "config", "branch.T101-login.pushRemote", "evil")
    git(repo, "config", "branch.t101-LOGIN.pushRemote", "origin")
    assert decide("git push", repo) == "ask"


def test_a_bare_push_without_an_upstream_asks_unless_push_default_is_current(repo):
    git(repo, "switch", "-q", "-c", "T102-x")
    assert decide("git push", repo) == "ask"
    git(repo, "config", "push.default", "current")
    assert decide("git push", repo) == "allow"


def test_without_origin_head_only_a_feature_or_fix_branch_pushes(repo):
    """The default could be `develop`: an unknown origin HEAD keeps the old rule."""
    git(repo, "remote", "set-head", "origin", "-d")
    assert decide("git push", repo) == "ask"
    assert decide("gh pr create --fill", repo) == "ask"
    git(repo, "switch", "-q", "-c", "feature/T103-x")
    git(repo, "push", "-q", "-u", "origin", "feature/T103-x")
    assert decide("git push", repo) == "allow"
    assert decide("gh pr create --fill", repo) == "allow"
    git(repo, "switch", "-q", "-c", "develop")
    assert decide("git push -u origin develop", repo) == "ask"


def test_a_detached_head_asks(repo):
    git(repo, "switch", "-q", "--detach")
    assert decide("git push", repo) == "ask"


def test_a_tag_of_the_same_name_asks(repo):
    git(repo, "tag", "T101-login")
    assert decide("git push origin T101-login", repo) == "ask"
    assert decide("git push", repo) == "ask"


def test_gh_pr_create_with_an_unpushed_head_asks(repo):
    git(repo, "commit", "-q", "--allow-empty", "-m", "y")
    assert decide("gh pr create --fill", repo) == "ask"
