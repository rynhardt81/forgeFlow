"""T1017: the push gate allows a bare `git push` and `git push [-u] origin
<current>` for the current branch when it is not the default (main, master
or what origin's HEAD names), and `gh pr create` on it once pushed. A name
outside feature/ and fix/ pushes only while origin does not hold it yet (a
shared branch such as release/1.2 is a PR target). Pushing main or the
default, force, another branch, or a bare push whose config sends it
elsewhere still asks."""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[2] / "hooks" / "forge" / "ticket-branch-guard.py"
_spec = importlib.util.spec_from_file_location("ticket_branch_guard_t1017", HOOK)
guard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(guard)
B = "feature/T101-login"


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
    git(work, "remote", "set-head", "origin", "main")  # as a clone has it
    git(work, "switch", "-q", "-c", B)
    git(work, "push", "-q", "-u", "origin", B)
    return work


def decide(cmd: str, cwd: Path) -> "str | None":
    return guard.decide(cmd, cwd=str(cwd))


@pytest.mark.parametrize("cmd", ["git push", f"git push -u origin {B}", f"git push origin {B}",
                                 f"git push --set-upstream origin {B}"])
def test_the_current_ticket_branch_pushes_unprompted(repo, cmd):
    assert decide(cmd, repo) == "allow", cmd


@pytest.mark.parametrize("cmd", [
    "git push origin main", "git push -u origin main", "git push origin HEAD", "git push origin other",
    "git push --force", "git push -f", f"git push origin {B} --force", f"git push origin +{B}",
    f"git push origin {B}:main", "git push origin -T101", f"git push origin {B} main",
])
def test_anything_else_still_asks(repo, cmd):
    git(repo, "branch", "other")
    # T1024: a force push of the ticket branch is denied (forge restack); the rest ask
    assert decide(cmd, repo) == ("deny" if cmd in (f"git push origin {B} --force", f"git push origin +{B}")
                                 else "ask"), cmd


def test_gh_pr_create_is_forge_pr_open_now(repo):
    """T1024: allowed here before; the hand-written form is denied."""
    assert decide("gh pr create --fill", repo) == "deny"


def test_push_to_origin_without_a_branch_name(repo):
    """The ticket's literal form: `git push -u origin` sends the current branch."""
    assert decide("git push -u origin", repo) == "allow"
    assert decide("git push origin", repo) == "allow"
    git(repo, "config", "push.default", "matching")
    assert decide("git push -u origin", repo) == "ask"
    git(repo, "config", "push.default", "simple")
    git(repo, "switch", "-q", "main")
    assert decide("git push -u origin", repo) == "ask"


def test_another_name_pushes_only_until_origin_holds_it(repo):
    git(repo, "switch", "-q", "-c", "T104-x")
    assert decide("git push -u origin", repo) == "allow"              # the first push
    assert decide("git push -u origin T104-x", repo) == "allow"
    git(repo, "push", "-q", "-u", "origin", "T104-x")
    assert decide("git push", repo) == "ask"                          # origin holds it now
    assert decide("git push origin T104-x", repo) == "ask"
    assert decide("gh pr create --fill", repo) == "deny"              # T1024: forge pr open


@pytest.mark.parametrize("shared", ["release/1.2", "production", "develop"])
def test_a_shared_branch_origin_already_holds_asks(repo, tmp_path, shared):
    """Review of T1017: release/1.2 is a PR target; pushing it skips review and the stage."""
    git(repo, "push", "-q", "origin", f"main:refs/heads/{shared}")  # someone else's branch
    git(repo, "fetch", "-q", "origin")
    git(repo, "switch", "-q", "-c", shared, "--track", f"origin/{shared}")
    git(repo, "commit", "-q", "--allow-empty", "-m", "direct")
    for cmd in ("git push", f"git push origin {shared}", f"git push -u origin {shared}"):
        assert decide(cmd, repo) == "ask", (shared, cmd)


def test_on_main_a_bare_push_asks(repo):
    git(repo, "switch", "-q", "main")
    assert decide("git push", repo) == "ask"
    assert decide("gh pr create --fill", repo) == "deny"  # T1024: was ask


def test_the_default_branch_named_by_origin_head_asks(repo):
    git(repo, "symbolic-ref", "refs/remotes/origin/HEAD", f"refs/remotes/origin/{B}")
    for cmd in ("git push", f"git push -u origin {B}", f"git push --force origin {B}"):
        assert decide(cmd, repo) == "ask", cmd  # T1024: a force push of origin's default still asks
    assert decide("gh pr create --fill", repo) == "deny"  # T1024: was ask


@pytest.mark.parametrize("key,value", [
    ("push.default", "matching"), ("push.default", "upstream"), ("push.default", "nothing"),
    ("remote.pushDefault", "evil"), (f"branch.{B}.pushRemote", "evil"),
    (f"branch.{B}.merge", "refs/heads/main"),
])
def test_a_bare_push_that_config_sends_elsewhere_asks(repo, key, value):
    git(repo, "remote", "add", "evil", "/nowhere")
    git(repo, "config", key, value)
    assert decide("git push", repo) == "ask", (key, value)


def test_another_branch_in_another_case_never_stands_in(repo):
    """git config's branch name is case-sensitive: another case's settings are not ours."""
    git(repo, "remote", "add", "evil", "/nowhere")
    git(repo, "config", f"branch.{B}.pushRemote", "evil")
    git(repo, "config", f"branch.{B.upper()}.pushRemote", "origin")
    assert decide("git push", repo) == "ask"


def test_a_bare_push_without_an_upstream_asks_unless_push_default_is_current(repo):
    git(repo, "switch", "-q", "-c", "fix/T102-x")
    assert decide("git push", repo) == "ask"
    git(repo, "config", "push.default", "current")
    assert decide("git push", repo) == "allow"


def test_without_origin_head_only_a_feature_or_fix_branch_pushes(repo):
    """The default could be `develop`: an unknown origin HEAD keeps the old rule."""
    git(repo, "remote", "set-head", "origin", "-d")
    assert decide("git push", repo) == "allow"
    git(repo, "switch", "-q", "-c", "T105-y")
    assert decide("git push -u origin T105-y", repo) == "ask"


def test_a_detached_head_asks(repo):
    git(repo, "switch", "-q", "--detach")
    assert decide("git push", repo) == "ask"


def test_a_tag_of_the_same_name_asks(repo):
    git(repo, "tag", B)
    assert decide(f"git push origin {B}", repo) == "ask"
    assert decide("git push", repo) == "ask"


def test_gh_pr_create_with_an_unpushed_head_asks(repo):
    git(repo, "commit", "-q", "--allow-empty", "-m", "y")
    assert decide("gh pr create --fill", repo) == "deny"  # T1024: was ask
