"""T1024: `forge pr open` and `forge restack`, the routine PR steps as one
command each (the push gate denies the hand-written forms).

`gh` is a fake on PATH that keeps the PRs in a JSON file and reads each PR's
head from a local bare origin, as GitHub does; git is real.
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

FORGE = Path(__file__).resolve().parents[2] / "scripts" / "forge" / "forge.py"

FAKE_GH = r'''#!/usr/bin/env python3
import json, os, subprocess, sys
path, origin = os.environ["FAKE_GH_STATE"], os.environ["FAKE_GH_ORIGIN"]
st = json.load(open(path))
args = sys.argv[1:]
with open(os.environ["FAKE_GH_LOG"], "a") as log:
    log.write(json.dumps(args) + "\n")
def opt(name):
    for a in args:
        if a.startswith(f"--{name}="):
            return a.split("=", 1)[1]
    return args[args.index(f"--{name}") + 1] if f"--{name}" in args else None
def tip(branch):
    return subprocess.run(["git", "--git-dir", origin, "rev-parse", "-q", "--verify", f"refs/heads/{branch}"],
                          capture_output=True, text=True).stdout.strip()
def full(pr):
    return {"isCrossRepository": False, **pr, "headRefOid": pr.get("headRefOid") or tip(pr["headRefName"]),
            "url": f"https://example.invalid/pr/{pr['number']}"}
def save():
    json.dump(st, open(path, "w"))
if args[:2] == ["pr", "list"]:
    print(json.dumps([full(p) for p in st["prs"] if opt("state") in ("all", p["state"].lower())
                      and opt("head") in (None, p["headRefName"]) and opt("base") in (None, p["baseRefName"])]))
elif args[:2] == ["pr", "create"]:
    n = len(st["prs"]) + 1
    st["prs"].append({"number": n, "state": "OPEN", "headRefName": opt("head"), "baseRefName": opt("base"),
                      "title": opt("title")})
    save()
    print(f"https://example.invalid/pr/{n}")
elif args[:2] == ["pr", "view"]:
    print(json.dumps(full(next(p for p in st["prs"] if args[2] in (str(p["number"]), p["headRefName"])))))
elif args[:2] == ["pr", "edit"]:
    pr = next(p for p in st["prs"] if str(p["number"]) == args[2])
    st.setdefault("edits", []).append({"pr": pr["number"], "from": pr["baseRefName"], "to": opt("base"),
                                       "old_base_on_origin": bool(tip(pr["baseRefName"]))})
    pr["baseRefName"] = opt("base")
    save()
else:
    sys.exit(4)
'''

T1, T2, T3 = "feature/T101-sign-in", "feature/T102-sign-out", "feature/T103-audit"


def git(cwd: Path, *a: str) -> str:
    return subprocess.run(["git", "-c", "user.email=a@b", "-c", "user.name=a", *a], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


def commit(repo: Path, path: str, text: str) -> str:
    (repo / path).write_text(text)
    git(repo, "add", path)
    git(repo, "commit", "-q", "-m", f"change {path}")
    return git(repo, "rev-parse", "HEAD")


class Project:
    def __init__(self, base: Path):
        base = Path(os.path.realpath(base))
        self.base, self.origin, self.work = base, base / "origin.git", base / "work"
        git(base, "init", "-q", "--bare", str(self.origin))
        git(base, "init", "-q", "-b", "main", str(self.work))
        (self.work / "docs" / "tasks").mkdir(parents=True)
        (self.work / "docs" / "tasks" / "registry.json").write_text(json.dumps({"epics": [], "tasks": [
            {"id": t, "epic": "E01", "name": t, "status": "in_progress", "category": ""}
            for t in ("T101", "T102", "T103")]}))
        commit(self.work, "README.md", "x\n")
        git(self.work, "add", "docs")  # tracked, as in a real project: forge's changes to it are uncommitted
        git(self.work, "commit", "-q", "-m", "registry")
        git(self.work, "remote", "add", "origin", str(self.origin))
        git(self.work, "push", "-q", "-u", "origin", "main")
        git(self.work, "remote", "set-head", "origin", "main")
        bin_dir = base / "bin"
        bin_dir.mkdir()
        (bin_dir / "gh").write_text(FAKE_GH)
        (bin_dir / "gh").chmod((bin_dir / "gh").stat().st_mode | stat.S_IEXEC)
        self.state, self.log = base / "gh.json", base / "gh.log"
        self.state.write_text(json.dumps({"prs": []}))
        self.log.write_text("")
        self.body = base / "pr.md"  # pytest's tmp_path is in the temp folder, where create-pr writes it
        self.body.write_text("body\n")
        self.env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
                    "CLAUDE_PROJECT_DIR": str(self.work), "FAKE_GH_STATE": str(self.state),
                    "FAKE_GH_ORIGIN": str(self.origin), "FAKE_GH_LOG": str(self.log),
                    "GIT_AUTHOR_NAME": "a", "GIT_AUTHOR_EMAIL": "a@b", "GIT_COMMITTER_NAME": "a",
                    "GIT_COMMITTER_EMAIL": "a@b"}

    def forge(self, *a: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(FORGE), *a], cwd=self.work, env=self.env, capture_output=True,
                              text=True, timeout=120)

    def gh_state(self) -> dict:
        return json.loads(self.state.read_text())

    def gh_calls(self) -> list[list[str]]:
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def on_origin(self, branch: str) -> str:
        return subprocess.run(["git", "--git-dir", str(self.origin), "rev-parse", "-q", "--verify",
                               f"refs/heads/{branch}"], capture_output=True, text=True).stdout.strip()

    def status(self, task: str) -> str:
        reg = json.loads((self.work / "docs" / "tasks" / "registry.json").read_text())
        return next(t for t in reg["tasks"] if t["id"] == task)["status"]


@pytest.fixture
def project(tmp_path):
    return Project(tmp_path)


def open_pr(p: Project, task: str, base: str) -> subprocess.CompletedProcess:
    return p.forge("pr", "open", task, "--base", base, "--title", f"feat: x ({task})", "--body-file", str(p.body))


# --- forge pr open -------------------------------------------------------------------------

def test_pr_open_pushes_opens_and_records(project):
    main = project.on_origin("main")
    git(project.work, "branch", "feature/T109-other")  # another local branch: never pushed
    git(project.work, "switch", "-q", "-c", T1)
    head = commit(project.work, "a.txt", "a\n")
    proc = open_pr(project, "T101", "main")
    assert proc.returncode == 0, proc.stderr
    assert project.on_origin(T1) == head and project.on_origin("main") == main
    assert git(project.base, "--git-dir", str(project.origin), "for-each-ref", "--format=%(refname)").split() \
        == ["refs/heads/feature/T101-sign-in", "refs/heads/main"]
    [pr] = project.gh_state()["prs"]
    assert (pr["headRefName"], pr["baseRefName"]) == (T1, "main")
    assert "PR #1 opened: https://example.invalid/pr/1" in proc.stdout and head[:7] in proc.stdout
    assert project.status("T101") == "pr_pending" and "T101 pr_pending" in proc.stdout


def test_pr_open_again_pushes_the_fix_and_opens_no_second_pr(project):
    """A review fix (trial 3 #311): push it, keep the one PR."""
    git(project.work, "switch", "-q", "-c", T1)
    commit(project.work, "a.txt", "a\n")
    assert open_pr(project, "T101", "main").returncode == 0
    fix = commit(project.work, "a.txt", "a2\n")
    proc = open_pr(project, "T101", "main")
    assert proc.returncode == 0, proc.stderr
    assert project.on_origin(T1) == fix and "already open" in proc.stdout
    assert len(project.gh_state()["prs"]) == 1


@pytest.mark.parametrize("branch", ["main", "release/1.2", "T101-no-prefix"])
def test_pr_open_refuses_anything_but_a_ticket_branch(project, branch):
    if branch != "main":
        git(project.work, "switch", "-q", "-c", branch)
    commit(project.work, "a.txt", "a\n")
    proc = open_pr(project, "T101", "main")
    assert proc.returncode != 0 and "not a ticket branch" in proc.stderr, proc.stderr
    assert project.on_origin("main") != git(project.work, "rev-parse", "HEAD")  # nothing pushed
    assert not project.on_origin(branch) or branch == "main"
    assert not any(c[:2] == ["pr", "create"] for c in project.gh_calls())


def test_pr_open_refuses_an_origin_that_pushes_elsewhere(project):
    git(project.work, "switch", "-q", "-c", T1)
    commit(project.work, "a.txt", "a\n")
    git(project.base, "init", "-q", "--bare", "evil.git")
    git(project.work, "config", "remote.origin.pushurl", str(project.base / "evil.git"))
    proc = open_pr(project, "T101", "main")
    assert proc.returncode != 0 and "push URL" in proc.stderr
    assert not project.on_origin(T1)
    assert not subprocess.run(["git", "--git-dir", str(project.base / "evil.git"), "for-each-ref"],
                              capture_output=True, text=True).stdout


@pytest.mark.parametrize("body", [".env", "notes.txt"])
def test_pr_open_posts_only_a_temp_md_body(project, body):
    git(project.work, "switch", "-q", "-c", T1)
    commit(project.work, "a.txt", "a\n")
    (project.work / body).write_text("SECRET=1\n")
    proc = project.forge("pr", "open", "T101", "--base", "main", "--title", "feat: x (T101)",
                         "--body-file", str(project.work / body))
    assert proc.returncode != 0 and "body file" in proc.stderr and not project.on_origin(T1)


def test_pr_open_needs_the_task_in_the_title_or_branch(project):
    git(project.work, "switch", "-q", "-c", T1)
    commit(project.work, "a.txt", "a\n")
    proc = project.forge("pr", "open", "T102", "--base", "main", "--title", "feat: x", "--body-file",
                         str(project.body))
    assert proc.returncode != 0 and "T102 is not in the PR title" in proc.stderr and not project.on_origin(T1)


# --- forge restack ---------------------------------------------------------------------------

def stack(p: Project) -> dict[str, str]:
    """main <- T101 <- T102 <- T103, each pushed with an open PR (#1, #2, #3)."""
    tips = {}
    for branch, task, base, f in ((T1, "T101", "main", "a.txt"), (T2, "T102", T1, "b.txt"),
                                  (T3, "T103", T2, "c.txt")):
        git(p.work, "switch", "-q", "-c", branch)
        tips[branch] = commit(p.work, f, f"{f}\n")
        assert open_pr(p, task, base).returncode == 0
    git(p.work, "switch", "-q", "main")
    return tips


def squash_merge(p: Project, number: int, branch: str) -> None:
    """What GitHub does on a squash merge, on its side: one new commit on
    origin's main (the checkout here is left alone); PR state MERGED."""
    m = p.base / "github"
    if not m.exists():
        git(p.base, "clone", "-q", str(p.origin), str(m))
    git(m, "fetch", "-q", "origin")
    git(m, "checkout", "-q", "-B", "main", "origin/main")
    git(m, "merge", "-q", "--squash", f"origin/{branch}")
    git(m, "commit", "-q", "-m", f"squash #{number}")
    git(m, "push", "-q", "origin", "main")
    st = p.gh_state()
    pr = next(x for x in st["prs"] if x["number"] == number)
    pr.update(state="MERGED", headRefOid=p.on_origin(branch))
    p.state.write_text(json.dumps(st))


def test_restack_retargets_before_deleting_and_rebases_the_stack(project):
    tips = stack(project)
    squash_merge(project, 1, T1)
    proc = project.forge("restack", "1")
    assert proc.returncode == 0, proc.stderr
    st = project.gh_state()
    assert [(e["pr"], e["to"], e["old_base_on_origin"]) for e in st["edits"]] == [(2, "main", True)]
    assert [p["state"] for p in st["prs"]] == ["MERGED", "OPEN", "OPEN"]
    assert not project.on_origin(T1)                                   # deleted after the retarget
    new2, new3 = project.on_origin(T2), project.on_origin(T3)
    assert git(project.work, "rev-parse", f"{new2}^") == project.on_origin("main")
    assert git(project.work, "rev-parse", f"{new3}^") == new2
    assert new2 != tips[T2] and new3 != tips[T3]
    assert git(project.work, "rev-parse", T2) == new2                  # the local branch follows
    assert "tree identical" in proc.stdout and "deleted merged branch" in proc.stdout
    assert project.status("T101") == "completed"


def test_restack_force_pushes_only_with_a_lease_on_origins_commit(project):
    """Someone pushes T102 while it is rebased: the lease keeps their commit."""
    stack(project)
    squash_merge(project, 1, T1)
    racer = project.base / "racer"
    git(project.base, "clone", "-q", str(project.origin), str(racer))
    git(racer, "switch", "-q", T2)
    # Between forge reading origin's head and its push: when it moves the local branch. Not in pre-push, where
    # origin refuses any push whose branch moved, lease or not.
    hook = project.work / ".git" / "hooks" / "reference-transaction"
    hook.write_text(f"#!/bin/sh\n[ \"$1\" = committed ] || exit 0\ngrep -q ' refs/heads/{T2}$' || exit 0\n"
                    "unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE\n"
                    f"cd {racer} && echo r > r.txt && git add r.txt && "
                    "git -c user.email=a@b -c user.name=a commit -qm race && git push -q origin HEAD\n")
    hook.chmod(0o755)
    proc = project.forge("restack", "1")
    assert proc.returncode != 0 and "push" in proc.stderr, proc.stdout + proc.stderr
    assert project.on_origin(T2) == git(racer, "rev-parse", "HEAD")    # their push stands
    assert "r.txt" in git(racer, "show", "--stat", "HEAD")


def test_restack_runs_no_project_hooks_in_its_throwaway_worktree(project):
    """post-checkout: npm install would run there under the time limit (T1038)."""
    tips = stack(project)
    squash_merge(project, 1, T1)
    log = project.base / "hooks.log"
    for name in ("post-checkout", "pre-rebase", "post-rewrite", "pre-push"):
        hook = project.work / ".git" / "hooks" / name
        hook.write_text(f"#!/bin/sh\necho {name} >> {log}\n")
        hook.chmod(0o755)
    git(project.work, "config", "hook.install.command", f"echo config-hook >> {log}")  # git 2.54: not in hooksPath
    git(project.work, "config", "hook.install.event", "post-checkout")
    proc = project.forge("restack", "1")
    assert proc.returncode == 0, proc.stderr
    assert project.on_origin(T2) != tips[T2]                           # it replayed and pushed
    assert set(log.read_text().split()) == {"pre-push"}               # hooks fire here, but only the push's


def test_restack_refuses_when_origin_is_not_the_reviewed_head(project):
    stack(project)
    squash_merge(project, 1, T1)
    st = project.gh_state()
    st["prs"][1]["headRefOid"] = "0" * 40  # GitHub's head is not what origin holds
    project.state.write_text(json.dumps(st))
    before = project.on_origin(T2)
    proc = project.forge("restack", "1")
    assert proc.returncode != 0 and "is not PR #2's head" in proc.stderr
    assert project.on_origin(T2) == before


@pytest.mark.parametrize("head", ["main", "release/1.2"])
def test_restack_never_force_pushes_main_or_a_non_ticket_branch(project, head):
    stack(project)
    squash_merge(project, 1, T1)
    git(project.work, "push", "-q", "origin", f"{T1}:refs/heads/{head}") if head != "main" else None
    st = project.gh_state()
    st["prs"].append({"number": 9, "state": "OPEN", "headRefName": head, "baseRefName": T1, "title": "x"})
    st["prs"][1]["baseRefName"] = "other"  # keep #2 out of the way
    project.state.write_text(json.dumps(st))
    before = project.on_origin(head)
    proc = project.forge("restack", "1")
    assert proc.returncode != 0 and "not a ticket branch" in proc.stderr
    assert project.on_origin(head) == before and project.on_origin(T1)  # nothing pushed or deleted


def test_restack_leaves_a_branch_without_an_open_pr(project):
    stack(project)
    st = project.gh_state()
    st["prs"][2]["state"] = "CLOSED"  # T103's PR closed: its branch is not touched
    project.state.write_text(json.dumps(st))
    t3 = project.on_origin(T3)
    squash_merge(project, 1, T1)
    assert project.forge("restack", "1").returncode == 0
    assert project.on_origin(T3) == t3


def test_restack_refuses_a_dirty_worktree(project):
    stack(project)
    squash_merge(project, 1, T1)
    git(project.work, "switch", "-q", T2)
    (project.work / "b.txt").write_text("unsaved\n")
    before = project.on_origin(T2)
    proc = project.forge("restack", "1")
    assert proc.returncode != 0 and "uncommitted changes" in proc.stderr
    assert project.on_origin(T2) == before and (project.work / "b.txt").read_text() == "unsaved\n"


def test_restack_stops_on_a_conflict_and_pushes_nothing(project):
    stack(project)
    git(project.work, "switch", "-q", "main")
    commit(project.work, "b.txt", "main's own b\n")  # T102 adds b.txt too: a conflict
    git(project.work, "push", "-q", "origin", "main")
    squash_merge(project, 1, T1)
    before = project.on_origin(T2)
    proc = project.forge("restack", "1")
    assert proc.returncode != 0 and "aborted, nothing pushed" in proc.stderr
    assert project.on_origin(T2) == before
    assert not git(project.work, "worktree", "list", "--porcelain").count("forge-restack")


def test_restack_refuses_a_pr_that_is_not_merged(project):
    stack(project)
    proc = project.forge("restack", "1")
    assert proc.returncode != 0 and "not merged" in proc.stderr
    assert not any(c[:2] == ["pr", "edit"] for c in project.gh_calls())


def test_pr_open_never_adopts_a_forks_pr_with_the_same_branch_name(project):
    git(project.work, "switch", "-q", "-c", T1)
    commit(project.work, "a.txt", "a\n")
    project.state.write_text(json.dumps({"prs": [{"number": 7, "state": "OPEN", "headRefName": T1,
                                                  "baseRefName": "main", "title": "x", "isCrossRepository": True}]}))
    proc = open_pr(project, "T101", "main")
    assert proc.returncode == 0, proc.stderr
    assert "PR #2 opened" in proc.stdout and len(project.gh_state()["prs"]) == 2


def test_restack_refuses_an_origin_that_pushes_elsewhere(project):
    stack(project)
    squash_merge(project, 1, T1)
    git(project.base, "init", "-q", "--bare", "evil.git")
    git(project.work, "config", "remote.origin.pushurl", str(project.base / "evil.git"))
    proc = project.forge("restack", "1")
    assert proc.returncode != 0 and "push URL" in proc.stderr
    assert not any(c[:2] == ["pr", "edit"] for c in project.gh_calls())


def test_restack_rebases_the_unpushed_branch_being_built_on_the_stack(project):
    """Trial 3 #240: the next ticket's branch, not pushed yet, sat on the merged one."""
    stack(project)
    git(project.work, "switch", "-q", "-c", "feature/T104-next", T3)
    commit(project.work, "d.txt", "d\n")
    git(project.work, "switch", "-q", "main")
    squash_merge(project, 1, T1)
    git(project.work, "switch", "-q", "feature/T104-next")
    proc = project.forge("restack", "1")
    assert proc.returncode == 0, proc.stderr
    assert git(project.work, "rev-parse", "HEAD^") == project.on_origin(T3)  # onto T103's new head
    assert not project.on_origin("feature/T104-next") and "not pushed" in proc.stdout


def test_restack_leaves_a_checked_out_branch_origin_holds_without_a_pr(project):
    stack(project)
    git(project.work, "switch", "-q", "-c", "feature/T104-next", T3)
    commit(project.work, "d.txt", "d\n")
    git(project.work, "push", "-q", "origin", "feature/T104-next")
    before = git(project.work, "rev-parse", "HEAD")
    git(project.work, "switch", "-q", "main")
    squash_merge(project, 1, T1)
    git(project.work, "switch", "-q", "feature/T104-next")
    proc = project.forge("restack", "1")
    assert proc.returncode == 0 and "not rebased" in proc.stdout
    assert git(project.work, "rev-parse", "HEAD") == before == project.on_origin("feature/T104-next")


def test_restack_never_force_pushes_the_branch_origin_head_names(project):
    stack(project)
    squash_merge(project, 1, T1)
    git(project.work, "symbolic-ref", "refs/remotes/origin/HEAD", f"refs/remotes/origin/{T2}")
    before = project.on_origin(T2)
    proc = project.forge("restack", "1")
    assert proc.returncode != 0 and "not a ticket branch" in proc.stderr
    assert project.on_origin(T2) == before


def test_restack_never_touches_a_stacked_pr_from_another_repository(project):
    stack(project)
    squash_merge(project, 1, T1)
    st = project.gh_state()
    st["prs"][1]["isCrossRepository"] = True
    project.state.write_text(json.dumps(st))
    before = project.on_origin(T2)
    proc = project.forge("restack", "1")
    assert proc.returncode != 0 and "not a ticket branch of this repo" in proc.stderr
    assert project.on_origin(T2) == before and not any(c[:2] == ["pr", "edit"] for c in project.gh_calls())


def test_restack_keeps_a_merged_branch_someone_pushed_to_after_the_merge(project):
    stack(project)
    squash_merge(project, 1, T1)
    git(project.work, "switch", "-q", T1)
    late = commit(project.work, "late.txt", "late\n")
    git(project.work, "push", "-q", "origin", T1)
    git(project.work, "switch", "-q", "main")
    proc = project.forge("restack", "1")
    assert proc.returncode == 0, proc.stderr
    assert project.on_origin(T1) == late and "deleted merged branch" not in proc.stdout


def test_restack_refuses_a_dirty_checkout_of_the_branch_being_built(project):
    stack(project)
    git(project.work, "switch", "-q", "-c", "feature/T104-next", T3)
    commit(project.work, "d.txt", "d\n")
    git(project.work, "switch", "-q", "main")
    squash_merge(project, 1, T1)
    git(project.work, "switch", "-q", "feature/T104-next")
    (project.work / "d.txt").write_text("unsaved\n")
    before = git(project.work, "rev-parse", "HEAD")
    proc = project.forge("restack", "1")
    assert proc.returncode != 0 and "uncommitted changes" in proc.stderr
    assert git(project.work, "rev-parse", "HEAD") == before and (project.work / "d.txt").read_text() == "unsaved\n"


def test_a_conflict_in_the_checked_out_branch_is_aborted_not_left_mid_rebase(project):
    stack(project)
    git(project.work, "switch", "-q", "main")
    commit(project.work, "b.txt", "main's own b\n")  # T102 adds b.txt too: a conflict
    git(project.work, "push", "-q", "origin", "main")
    squash_merge(project, 1, T1)
    git(project.work, "switch", "-q", T2)
    before = git(project.work, "rev-parse", "HEAD")
    proc = project.forge("restack", "1")
    assert proc.returncode != 0 and "aborted, nothing pushed" in proc.stderr
    gitdir = Path(git(project.work, "rev-parse", "--absolute-git-dir"))
    assert not (gitdir / "rebase-merge").exists() and not (gitdir / "rebase-apply").exists()
    assert git(project.work, "rev-parse", "HEAD") == before and git(project.work, "branch", "--show-current") == T2


def test_pr_open_opens_a_draft(project):
    git(project.work, "switch", "-q", "-c", T1)
    commit(project.work, "a.txt", "a\n")
    proc = project.forge("pr", "open", "T101", "--base", "main", "--title", "feat: x (T101)", "--body-file",
                         str(project.body), "--draft")
    assert proc.returncode == 0, proc.stderr
    assert "--draft" in next(c for c in project.gh_calls() if c[:2] == ["pr", "create"])


def test_pr_open_adopts_its_pr_while_github_still_shows_the_old_head(project):
    """A review fix (trial 3 #311) right after the push: GitHub can lag."""
    git(project.work, "switch", "-q", "-c", T1)
    old = commit(project.work, "a.txt", "a\n")
    assert open_pr(project, "T101", "main").returncode == 0
    st = project.gh_state()
    st["prs"][0]["headRefOid"] = old  # GitHub has not seen the next push yet
    project.state.write_text(json.dumps(st))
    commit(project.work, "a.txt", "a2\n")
    proc = open_pr(project, "T101", "main")
    assert proc.returncode == 0 and "already open" in proc.stdout, proc.stderr
    assert len(project.gh_state()["prs"]) == 1


def test_restack_keeps_uncommitted_task_state_in_the_checked_out_branch(project):
    """forge pr open and task lock leave the tracked registry changed: normal, not dirty work."""
    stack(project)
    git(project.work, "switch", "-q", T3)
    assert project.status("T103") == "pr_pending" and git(project.work, "status", "--porcelain")  # changed
    squash_merge(project, 1, T1)
    proc = project.forge("restack", "1")
    assert proc.returncode == 0, proc.stderr
    assert git(project.work, "rev-parse", "HEAD") == project.on_origin(T3)  # the checkout moved with it
    assert project.status("T101") == "completed" and project.status("T103") == "pr_pending"


def test_a_restack_rerun_after_a_failure_finishes_the_stack(project):
    stack(project)
    squash_merge(project, 1, T1)
    st = project.gh_state()
    real = st["prs"][1].get("headRefOid")
    st["prs"][1]["headRefOid"] = "0" * 40  # fails after #2 is retargeted to main
    project.state.write_text(json.dumps(st))
    assert project.forge("restack", "1").returncode != 0
    st = project.gh_state()
    assert st["prs"][1]["baseRefName"] == "main" and project.on_origin(T1)
    st["prs"][1].pop("headRefOid") if real is None else st["prs"][1].update(headRefOid=real)
    project.state.write_text(json.dumps(st))
    proc = project.forge("restack", "1")
    assert proc.returncode == 0, proc.stderr
    assert git(project.work, "rev-parse", f"{project.on_origin(T2)}^") == project.on_origin("main")
    assert git(project.work, "rev-parse", f"{project.on_origin(T3)}^") == project.on_origin(T2)
    assert not project.on_origin(T1)



# --- T1037: the push waits for a slow pre-push hook ------------------------------------------

def _pre_push(p: Project, body: str) -> None:
    hook = p.work / ".git" / "hooks" / "pre-push"
    hook.write_text("#!/bin/sh\n" + body)
    hook.chmod(0o755)


def test_push_limit_is_well_above_the_old_five_minutes():
    sys.path.insert(0, str(FORGE.parent))
    import pr_flow
    assert pr_flow._PUSH_TIMEOUT >= 1800


def test_a_hooks_leftover_child_does_not_hold_the_push(project):
    """A preflight that leaves a daemon running with its output open: git is
    done, so forge is done; it does not wait out the limit and call it failed."""
    git(project.work, "switch", "-q", "-c", T1)
    head = commit(project.work, "a.txt", "a\n")
    pid_file = project.base / "daemon.pid"
    _pre_push(project, f"sleep 30 &\necho $! > {pid_file}\nexit 0\n")
    git(project.work, "config", "forge.pushTimeout", "20")
    started = time.monotonic()
    proc = open_pr(project, "T101", "main")
    os.kill(int(pid_file.read_text()), 9)
    assert proc.returncode == 0, proc.stderr
    assert time.monotonic() - started < 15 and project.on_origin(T1) == head


def test_a_push_past_its_limit_stops_the_hook_and_what_it_started(project):
    git(project.work, "switch", "-q", "-c", T1)
    commit(project.work, "a.txt", "a\n")
    pid_file = project.base / "child.pid"
    _pre_push(project, f"sleep 60 &\necho $! > {pid_file}\nwait\n")
    git(project.work, "config", "forge.pushTimeout", "2")
    started = time.monotonic()
    proc = open_pr(project, "T101", "main")
    assert time.monotonic() - started < 30, "forge waited for the hook's child instead of stopping it"
    assert proc.returncode != 0 and "stopped after 2 s" in proc.stderr and "origin does not hold it" in proc.stderr
    assert "forge.pushTimeout" in proc.stderr
    assert not project.on_origin(T1)
    assert not any(c[:2] == ["pr", "create"] for c in project.gh_calls())
    pid = int(pid_file.read_text())
    gone = subprocess.run(["sh", "-c", f"for i in 1 2 3 4 5 6 7 8 9 10; do kill -0 {pid} 2>/dev/null || exit 0; "
                           "sleep 0.2; done; exit 1"]).returncode == 0
    if not gone:
        os.kill(pid, 9)
    assert gone, "the pre-push hook's child outlived the timeout"


@pytest.mark.parametrize("limit", ["5m", "0", "-5", "100000"])
def test_a_bad_push_limit_is_refused_before_pushing(project, limit):
    git(project.work, "switch", "-q", "-c", T1)
    commit(project.work, "a.txt", "a\n")
    git(project.work, "config", "forge.pushTimeout", limit)
    proc = open_pr(project, "T101", "main")
    assert proc.returncode != 0 and "forge.pushTimeout" in proc.stderr and not project.on_origin(T1)


def test_a_failing_pre_push_hook_shows_its_message(project):
    git(project.work, "switch", "-q", "-c", T1)
    commit(project.work, "a.txt", "a\n")
    _pre_push(project, "echo 'preflight: lint failed in x.py' >&2\nexit 1\n")
    proc = open_pr(project, "T101", "main")
    assert proc.returncode != 0 and "preflight: lint failed in x.py" in proc.stderr, proc.stderr
    assert not project.on_origin(T1)


def test_sigterm_to_forge_stops_the_push_and_its_hook(project):
    git(project.work, "switch", "-q", "-c", T1)
    commit(project.work, "a.txt", "a\n")
    pid_file = project.base / "child.pid"
    _pre_push(project, f"sleep 60 &\necho $! > {pid_file}\nwait\n")
    forge = subprocess.Popen([sys.executable, str(FORGE), "pr", "open", "T101", "--base", "main", "--title",
                              "feat: x (T101)", "--body-file", str(project.body)], cwd=project.work, env=project.env,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    for _ in range(100):
        if pid_file.exists() and pid_file.read_text().strip():
            break
        time.sleep(0.1)
    forge.terminate()
    forge.communicate(timeout=30)
    pid = int(pid_file.read_text())
    gone = subprocess.run(["sh", "-c", f"for i in 1 2 3 4 5 6 7 8 9 10; do kill -0 {pid} 2>/dev/null || exit 0; "
                           "sleep 0.2; done; exit 1"]).returncode == 0
    if not gone:
        os.kill(pid, 9)
    assert gone and not project.on_origin(T1)


@pytest.mark.parametrize("merged_has_children", [True, False])
def test_both_restack_pushes_use_the_push_limit(project, merged_has_children):
    """The force push of a stacked PR, and the delete of the merged branch."""
    if merged_has_children:
        stack(project)
    else:
        git(project.work, "switch", "-q", "-c", T1)
        commit(project.work, "a.txt", "a\n")
        assert open_pr(project, "T101", "main").returncode == 0
        git(project.work, "switch", "-q", "main")
    before = {b: project.on_origin(b) for b in (T1, T2)}
    squash_merge(project, 1, T1)
    git(project.work, "config", "forge.pushTimeout", "5m")
    proc = project.forge("restack", "1")
    assert proc.returncode != 0 and "forge.pushTimeout" in proc.stderr
    assert {b: project.on_origin(b) for b in (T1, T2)} == before


def test_a_restack_push_past_its_limit_can_be_run_again(project):
    stack(project)
    squash_merge(project, 1, T1)
    _pre_push(project, "sleep 30\n")
    git(project.work, "config", "forge.pushTimeout", "2")
    proc = project.forge("restack", "1")
    assert proc.returncode != 0 and "stopped after 2 s" in proc.stderr, proc.stdout + proc.stderr
    _pre_push(project, "exit 0\n")
    proc = project.forge("restack", "1")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    main = project.on_origin("main")
    for b in (T2, T3):
        assert git(project.work, "merge-base", "--is-ancestor", main, project.on_origin(b)) == ""
    assert not project.on_origin(T1)


def test_a_push_stopped_after_origin_took_it_counts_as_done(project):
    """origin's own post-receive hook is slow: the ref is already updated when
    forge's limit stops git, so the PR still opens."""
    git(project.work, "switch", "-q", "-c", T1)
    head = commit(project.work, "a.txt", "a\n")
    hook = project.origin / "hooks" / "post-receive"
    hook.write_text("#!/bin/sh\nsleep 30 </dev/null >/dev/null 2>&1\n")
    hook.chmod(0o755)
    git(project.work, "config", "forge.pushTimeout", "2")
    proc = open_pr(project, "T101", "main")
    assert proc.returncode == 0, proc.stderr
    assert "origin holds the push: carrying on" in proc.stdout and project.on_origin(T1) == head
    assert "PR #1 opened" in proc.stdout


def test_a_push_whose_origin_cannot_be_checked_says_so(project):
    git(project.work, "switch", "-q", "-c", T1)
    commit(project.work, "a.txt", "a\n")
    moved = project.base / "origin.moved"
    _pre_push(project, f"mv {project.origin} {moved}\nexit 1\n")  # origin gone: ls-remote fails after
    proc = open_pr(project, "T101", "main")
    moved.rename(project.origin)
    assert proc.returncode != 0 and "origin could not be checked" in proc.stderr, proc.stderr
    assert "run the same forge command again" in proc.stderr and not project.on_origin(T1)


def test_a_hook_printing_bytes_that_are_not_text_is_reported(project):
    git(project.work, "switch", "-q", "-c", T1)
    commit(project.work, "a.txt", "a\n")
    _pre_push(project, "printf 'bad \\377\\376 bytes\\n' >&2\nexit 1\n")
    proc = open_pr(project, "T101", "main")
    assert proc.returncode != 0 and "git push failed" in proc.stderr and "Traceback" not in proc.stderr
    assert not project.on_origin(T1)


def test_sigterm_during_a_restack_push_leaves_it_runnable_again(project):
    stack(project)
    squash_merge(project, 1, T1)
    started = project.base / "hook.started"
    _pre_push(project, f"touch {started}\nsleep 60\n")
    forge = subprocess.Popen([sys.executable, str(FORGE), "restack", "1"], cwd=project.work, env=project.env,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    for _ in range(150):
        if started.exists():
            break
        time.sleep(0.1)
    hook_ran = started.exists()
    forge.terminate()
    forge.communicate(timeout=30)
    assert hook_ran, "the push's pre-push hook never started"  # else SIGTERM landed outside the push
    _pre_push(project, "exit 0\n")
    proc = project.forge("restack", "1")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert not project.on_origin(T1)


def test_a_commit_made_during_a_failed_restack_push_is_kept(project):
    stack(project)
    squash_merge(project, 1, T1)
    wt = project.base / "t2"
    git(project.work, "worktree", "add", "-q", str(wt), T2)
    _pre_push(project, f"unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE\ncd {wt} && echo late > late.txt && "
                       "git add late.txt && git -c user.email=a@b -c user.name=a commit -qm late\nexit 1\n")
    proc = project.forge("restack", "1")
    assert proc.returncode != 0 and "moved to" in proc.stderr and "put it back" in proc.stderr, proc.stderr
    assert git(wt, "log", "-1", "--format=%s") == "late" and (wt / "late.txt").exists()
