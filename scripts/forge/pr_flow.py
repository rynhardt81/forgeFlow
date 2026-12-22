"""`forge pr open` and `forge restack` (T1024): the routine git and PR steps of
an unattended run, each one command with its safety checks inside.

The push gate (hooks/forge/ticket-branch-guard.py) denies the hand-written
forms (`gh pr create`, a force push or `git rebase --onto` of a ticket branch)
and names these commands. A push made here never reaches that hook, so the
hook's own checks run first, imported from it: a ticket branch the gate would
push, an origin that pushes where it fetches. Every git and gh call is an
argv list, never a shell; every ref is spelled in full.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

import registry_ops as ops

# .claude/scripts/forge/ -> .claude/hooks/forge/ (an install); scripts/forge/ -> hooks/forge/ (this repo)
_GUARD = Path(__file__).resolve().parents[2] / "hooks" / "forge" / "ticket-branch-guard.py"
_TASK_ID = re.compile(r"(?<![A-Za-z0-9])[Tt][0-9]+")  # as forge merge reads it
_SHA = re.compile(r"[0-9a-f]{40}")


def _gate():
    spec = importlib.util.spec_from_file_location("forge_push_gate", _GUARD)
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    return gate


def _run(cwd: Path, *argv: str, check: bool = True) -> str:
    try:
        proc = subprocess.run(list(argv), cwd=cwd, capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(f"{' '.join(argv[:3])} failed: {exc}") from exc
    if check and proc.returncode:
        raise ValueError(f"{' '.join(argv[:3])} failed: {(proc.stderr or proc.stdout).strip()[-500:]}")
    return proc.stdout.strip()


def _git(cwd: Path, *a: str, check: bool = True) -> str:
    return _run(cwd, "git", *a, check=check)


class _PushUnknown(ValueError):
    """A push that failed or stopped, with origin's state unknown."""


_PUSH_TIMEOUT = 1800  # T1037: a project's pre-push hook (its preflight) can take well over 5 minutes


def _push(cwd: Path, *a: str, landed) -> None:
    """`git push` with room for the pre-push hook: `git config forge.pushTimeout`
    seconds (default 30 min, at most a day). Its own process group, so a
    timeout, Ctrl-C or a SIGTERM to forge stops git, the hook and whatever it
    started (T1037); a process that leaves the session is not stopped. Output
    goes to a file and forge waits for git itself, not for pipes a hook's
    leftover child can hold open. A push that failed or was stopped is checked
    against origin with `landed()`: one that landed anyway counts as done."""
    raw = _git(cwd, "config", "--get", "forge.pushTimeout", check=False)
    if raw and not re.fullmatch(r"[1-9][0-9]{0,4}", raw):
        raise ValueError(f"git config forge.pushTimeout is {raw!r}: give whole seconds, at most 86400")
    limit = min(int(raw), 86400) if raw else _PUSH_TIMEOUT
    old_term = signal.getsignal(signal.SIGTERM)
    with tempfile.TemporaryFile("w+", errors="replace") as log:
        try:
            proc = subprocess.Popen(["git", "push", *a], cwd=cwd, stdin=subprocess.DEVNULL, stdout=log,
                                    stderr=subprocess.STDOUT, text=True, start_new_session=True)
        except OSError as exc:
            raise ValueError(f"git push failed: {exc}") from exc
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))  # so the group below is stopped too
        stopped = False
        try:
            proc.wait(timeout=limit)
        except BaseException as exc:
            try:
                os.killpg(proc.pid, signal.SIGKILL)  # git, the pre-push hook and its children
            except ProcessLookupError:
                pass
            proc.wait()
            if not isinstance(exc, subprocess.TimeoutExpired):
                raise
            stopped = True
        finally:
            signal.signal(signal.SIGTERM, old_term)
        log.seek(0)
        out = log.read().strip()
    if stopped or proc.returncode:
        try:
            took = landed()
        except ValueError as exc:
            raise _PushUnknown(f"git push {'stopped' if stopped else 'failed'} and origin could not be checked "
                               f"({exc}); run the same forge command again: it checks origin first") from None
        if took:
            print(f"git push {'stopped' if stopped else 'failed'}, but origin holds the push: carrying on")
            return
    if stopped:
        raise ValueError(f"git push stopped after {limit} s, with its pre-push hook; origin does not hold it. "
                         "Run the same forge command again, or raise the limit with "
                         "`git config forge.pushTimeout <seconds>`" + (f". Last output: {out[-1000:]}" if out else ""))
    if proc.returncode:
        raise ValueError(f"git push failed: {out[-2000:]}")


def _gh_json(cwd: Path, *a: str):
    try:
        return json.loads(_run(cwd, "gh", *a))
    except json.JSONDecodeError as exc:
        raise ValueError(f"gh {' '.join(a[:2])} did not return JSON") from exc


def _origin_sha(cwd: Path, branch: str) -> str:
    """The commit origin holds for refs/heads/<branch>, asked of origin itself
    (never a local tracking ref the caller can move); "" when it has none."""
    for line in _git(cwd, "ls-remote", "origin", f"refs/heads/{branch}").splitlines():
        sha, _, ref = line.partition("\t")
        if ref == f"refs/heads/{branch}":
            return sha.lower()
    return ""


def _repo_root(project_root: Path) -> Path:
    top = _git(project_root, "rev-parse", "--show-toplevel", check=False)
    if not top or Path(top).resolve() != project_root.resolve():
        raise ValueError("run it from the project's own repo root")
    return project_root


def _ticket_branch(gate, name: str, root: Path) -> None:
    """A branch the push gate itself would push: feature/, fix/ or chore/, a
    local branch (not a tag or symref), not main, master or origin's HEAD."""
    if not re.fullmatch(gate._BRANCH, name) or not gate._pushable(name, str(root)):
        raise ValueError(f"{name!r} is not a ticket branch the push gate pushes (feature/, fix/ or chore/; "
                         "a local branch; not main, master or origin's default)")


def _tasks_named(text: str) -> list[str]:
    return sorted({t.upper() for t in _TASK_ID.findall(text)})


def pr_open(project_root: Path, task: str | None, base: str, title: str, body_file: str,
            draft: bool = False) -> int:
    """Push the ticket branch to origin if origin lacks its head, check origin
    holds it, open its PR (or find the one already open), record
    `forge task pr`, and print what the build would otherwise look up."""
    gate = _gate()
    root = _repo_root(project_root)
    branch = gate._current_branch(str(root)) or ""  # only ever the branch checked out here
    _ticket_branch(gate, branch, root)
    if not gate._origin_is_plain(str(root)):
        raise ValueError("origin has a second push URL, a URL rewrite or a push setting the push gate does not allow")
    if not re.fullmatch(gate._NAME, base) or base == branch or not _origin_sha(root, base):
        raise ValueError(f"base {base!r} is not another branch on origin")
    if not gate._temp_md(body_file):
        raise ValueError("the body file must be an existing .md file in the temp folder (create-pr writes it there)")
    registry = root / "docs" / "tasks" / "registry.json"
    if task:
        task = task.upper()
        if task not in _tasks_named(f"{branch} {title}"):
            raise ValueError(f"{task} is not in the PR title or branch name (forge merge reads it there)")
        ops.find_task(ops.load_registry(registry), task)  # exists, or raises
    head = _git(root, "rev-parse", "--verify", f"refs/heads/{branch}^{{commit}}").lower()
    if _origin_sha(root, branch) != head:
        # Never a force push: origin moving on means someone else pushed.
        _push(root, "-u", "origin", f"refs/heads/{branch}:refs/heads/{branch}",
              landed=lambda: _origin_sha(root, branch) == head)
    if _origin_sha(root, branch) != head:
        raise ValueError(f"origin does not hold {branch} at {head[:7]} after the push")
    # Only this repo's own open PR for the branch: a fork's with the same branch
    # name is not ours. (Not matched on its head: GitHub can lag the push.)
    found = [p for p in _gh_json(root, "pr", "list", f"--head={branch}", "--state=open",
                                 "--json=number,url,baseRefName,isCrossRepository")
             if not p.get("isCrossRepository")]
    if found:
        pr, made = found[0], False
    else:
        url = _run(root, "gh", "pr", "create", f"--base={base}", f"--head={branch}", f"--title={title}",
                   f"--body-file={body_file}", *(["--draft"] if draft else [])).splitlines()
        number = re.search(r"/([0-9]+)$", url[-1] if url else "")
        if not number:  # never look it up by branch name: a fork may have one too
            raise ValueError(f"gh pr create printed no PR URL: {url}")
        pr, made = _gh_json(root, "pr", "view", number.group(1), "--json=number,url,baseRefName"), True
    status = ""
    if task:
        if ops.find_task(ops.load_registry(registry), task).get("status") == "in_progress":
            ops.pr_task(registry, root, task)
        status = f"; {task} {ops.find_task(ops.load_registry(registry), task).get('status')}"
    note = "opened" if made else f"already open (base {pr.get('baseRefName')}; not changed)"
    print(f"PR #{pr.get('number')} {note}: {pr.get('url')}")
    print(f"origin {branch} = {head[:7]} (pushed head){status}")
    return 0


def _open_prs_on(root: Path, branch: str) -> list[dict]:
    return _gh_json(root, "pr", "list", f"--base={branch}", "--state=open", "--limit=100",
                    "--json=number,headRefName,headRefOid,isCrossRepository")


def _worktree_of(root: Path, branch: str) -> Path | None:
    path = None
    for line in _git(root, "worktree", "list", "--porcelain").splitlines():
        if line.startswith("worktree "):
            path = Path(line[9:])
        elif line == f"branch refs/heads/{branch}":
            return path
    return None


def _rebase_onto(cwd: Path, onto: str, upstream: str, what: str, *git_opts: str) -> None:
    proc = subprocess.run(["git", *git_opts, "rebase", "--quiet", "--onto", onto, upstream], cwd=cwd,
                          capture_output=True, text=True, timeout=300)
    if proc.returncode:  # always a throwaway worktree, removed with its half-done rebase
        raise ValueError(f"rebasing {what} onto {onto[:7]} stopped (a conflict?); aborted, nothing pushed: "
                         "stop and tell the owner")


_FORGE_STATE = ("docs/tasks/", "docs/epics/")  # the forge CLI's own task state, often uncommitted


def _local_changes(where: Path) -> list[str]:
    """Tracked files changed in `where`, but the forge CLI's own task state."""
    proc = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no", "--no-renames", "-z"], cwd=where,
                          capture_output=True, text=True, timeout=60)  # unstripped: " M path" keeps its column
    if proc.returncode:
        raise ValueError(f"git status failed in {where}: {proc.stderr.strip()}")
    return [e[3:] for e in proc.stdout.split("\0") if e and not e[3:].startswith(_FORGE_STATE)]


def _replay(root: Path, start: str, upstream: str, onto: str, what: str) -> str:
    """`start`'s commits after `upstream`, replayed onto `onto` in a throwaway
    worktree, so no checkout is touched until it worked. The new tip. The
    project's hooks do not run there (an install on post-checkout would
    outlive the time limit); the push that follows still runs pre-push."""
    scratch = Path(tempfile.mkdtemp(prefix="forge-restack-"))
    no_hooks = ["-c", f"core.hooksPath={scratch / 'no-hooks'}"]  # never made: a missing folder runs no hook files
    for key in _git(root, "config", "--name-only", "--get-regexp", r"^hook\..*\.command$", check=False).splitlines():
        no_hooks += ["-c", f"{key[:-len('command')]}enabled=false"]  # hooks set in config (git 2.54) ignore hooksPath
    try:
        _git(root, *no_hooks, "worktree", "add", "-q", "--detach", str(scratch / "wt"), start)
        _rebase_onto(scratch / "wt", onto, upstream, what, *no_hooks)
        return _git(scratch / "wt", "rev-parse", "HEAD").lower()
    finally:
        _git(root, "worktree", "remove", "--force", str(scratch / "wt"), check=False)
        shutil.rmtree(scratch, ignore_errors=True)
        _git(root, "worktree", "prune", check=False)


def _move(root: Path, name: str, old: str, new: str) -> None:
    """Point the local branch at `new`. Where it is checked out, `git reset
    --keep` moves the files too: it keeps uncommitted task state and refuses
    (nothing moved) when that state differs between the two heads."""
    where = _worktree_of(root, name)
    if where:
        proc = subprocess.run(["git", "reset", "--quiet", "--keep", new], cwd=where, capture_output=True,
                              text=True, timeout=120)
        if proc.returncode:
            raise ValueError(f"could not move {name} in {where} ({proc.stderr.strip()[-200:]}): nothing pushed; "
                             "commit the task state there first")
    elif _git(root, "rev-parse", "--verify", "-q", f"refs/heads/{name}", check=False):
        _git(root, "update-ref", f"refs/heads/{name}", new, old)


def _rebase(root: Path, name: str, old: str, upstream: str, onto: str) -> str:
    """`name`'s commits after `upstream`, replayed onto `onto`; its local
    branch and any checkout of it moved there. Returns the new tip."""
    local = _git(root, "rev-parse", "--verify", "-q", f"refs/heads/{name}^{{commit}}", check=False).lower()
    if local and local != old:
        raise ValueError(f"local {name} is at {local[:7]}, not the PR's head {old[:7]}: push or reset it first")
    where = _worktree_of(root, name)
    if where and _local_changes(where):
        raise ValueError(f"{where} has {name} checked out with uncommitted changes: commit or stash them first")
    new = _replay(root, old, upstream, onto, name)
    if new != old:
        _move(root, name, old, new)
    return new


def _contains(root: Path, sha: str, ancestor: str) -> bool:
    return bool(_SHA.fullmatch(sha)) and subprocess.run(
        ["git", "merge-base", "--is-ancestor", ancestor, sha], cwd=root, capture_output=True).returncode == 0


def _restack_current(gate, root: Path, moved: dict[str, str], skip: set[str]) -> None:
    """The branch being built in the project root, stacked on one that moved
    and not on origin yet (no PR to retarget): rebased here, never pushed."""
    current = gate._current_branch(str(root)) or ""
    if not re.fullmatch(gate._BRANCH, current) or current in skip:
        return
    here = _git(root, "rev-parse", "HEAD").lower()
    below = [old for old in moved if old != here and _contains(root, here, old)]
    if not below:
        return
    if _origin_sha(root, current):
        print(f"{current} (checked out) is stacked on a merged branch but origin holds it with no open PR: "
              "not rebased; tell the owner")
        return
    if _local_changes(root):
        raise ValueError(f"{current} is checked out with uncommitted changes: commit or stash them first")
    old = below[-1]  # moved is filled parent before child, so the last one below is the nearest
    _move(root, current, here, _replay(root, here, old, moved[old], current))
    print(f"{current} (checked out, not on origin): rebased onto {moved[old][:7]}; not pushed")


# A run's closing PR (forge merge --closing): docs, agent instructions and the task registry.
RUN_CLOSE = re.compile(r"chore/run-close(?:-[A-Za-z0-9._-]+)?")


def restack(project_root: Path, pr_id: str, merged: dict | None = None) -> int:
    """After PR `pr_id` merged: complete its tickets; retarget every open PR
    based on its branch to its base (before that branch is deleted, so GitHub
    does not close them); rebase each onto the new base and force-push it with
    a lease on the exact commit origin holds, then the PRs stacked on those, in
    order; delete the merged branch. Stops at the first problem; a rerun
    carries on (a PR already retargeted that still holds the merged commits)."""
    gate = _gate()
    root = _repo_root(project_root)
    if not re.fullmatch(r"[1-9][0-9]*", str(pr_id)):
        raise ValueError("the PR must be given by its number")
    if not gate._origin_is_plain(str(root)):
        raise ValueError("origin has a second push URL, a URL rewrite or a push setting the push gate does not allow")
    merged = merged or _gh_json(root, "pr", "view", str(pr_id),
                                "--json=state,baseRefName,headRefName,headRefOid,title,isCrossRepository")
    if merged.get("state") != "MERGED":
        raise ValueError(f"PR {pr_id} is not merged")
    head, base = str(merged.get("headRefName") or ""), str(merged.get("baseRefName") or "")
    tip = str(merged.get("headRefOid") or "").lower()
    if not _SHA.fullmatch(tip) or merged.get("isCrossRepository") or not re.fullmatch(gate._NAME, head):
        raise ValueError(f"PR {pr_id} is not a branch of this repo with a full head commit id")
    registry = root / "docs" / "tasks" / "registry.json"
    # T1064: a run's closing PR completes no ticket: each ticket is done by its own PR
    named = [] if RUN_CLOSE.fullmatch(head) else _tasks_named(f"{head} {merged.get('title') or ''}")
    for task in named:  # merged: done, whatever follows
        try:
            status = ops.find_task(ops.load_registry(registry), task).get("status")
        except (ops.RegistryOpError, FileNotFoundError):
            continue
        if status in ("in_progress", "pr_pending"):
            _, unblocked = ops.complete_task(registry, root, task)
            print(f"completed {task}" + (f"; unblocked: {', '.join(unblocked)}" if unblocked else ""))
    default = _git(root, "symbolic-ref", "--short", "-q", "refs/remotes/origin/HEAD", check=False)
    _git(root, "fetch", "-q", "origin")
    onto = _origin_sha(root, base)
    if not onto:
        raise ValueError(f"origin has no {base}")
    # (branch the PRs are based on, its old tip, its new tip, base to retarget them to or None)
    queue, moved, done = [(head, tip, onto, base)], {tip: onto}, set()
    while queue:
        parent, parent_old, parent_new, retarget = queue.pop(0)
        children = [(c, True) for c in _open_prs_on(root, parent)]
        if retarget:  # a rerun: PRs already retargeted to the base that still hold the merged commits
            children += [(c, False) for c in _open_prs_on(root, retarget)
                         if _contains(root, str(c.get("headRefOid") or "").lower(), parent_old)]
        for child, on_parent in children:
            name, old, number = str(child.get("headRefName") or ""), str(child.get("headRefOid") or "").lower(), \
                child.get("number")
            # _BRANCH (feature/, fix/, chore/) is never main or master
            if child.get("isCrossRepository") or not re.fullmatch(gate._BRANCH, name) \
                    or f"origin/{name}" == default or not _SHA.fullmatch(old):
                raise ValueError(f"PR #{number} ({name}) is not a ticket branch of this repo: restack it by hand "
                                 "with the owner")
            if retarget and on_parent:  # first, while the merged branch still exists
                _run(root, "gh", "pr", "edit", str(number), f"--base={retarget}")
            if _origin_sha(root, name) != old:
                raise ValueError(f"origin's {name} is not PR #{number}'s head {old[:7]}: not force-pushing")
            new = _rebase(root, name, old, parent_old, parent_new)
            if new != old:
                try:
                    _push(root, f"--force-with-lease=refs/heads/{name}:{old}", "origin",
                          f"{new}:refs/heads/{name}", landed=lambda: _origin_sha(root, name) == new)
                except BaseException as exc:  # a refusal, a timeout, Ctrl-C or SIGTERM
                    # Back to the PR's head, so running it again works (T1037); not when origin took it or
                    # its state is unknown.
                    try:
                        if not isinstance(exc, _PushUnknown) and _origin_sha(root, name) != new:
                            here = _git(root, "rev-parse", "--verify", "-q", f"refs/heads/{name}^{{commit}}",
                                        check=False).lower()
                            if here and here != new:  # committed to during the push: never reset that away
                                raise ValueError(f"it moved to {here[:7]} during the push")
                            _move(root, name, new, old)
                    except ValueError as why:
                        raise ValueError(f"{exc}; and {name} could not be moved back to the PR's head {old[:7]} "
                                         f"({why}): put it back there before running this again") from None
                    raise
                if _origin_sha(root, name) != new:
                    raise ValueError(f"origin does not hold {name} at {new[:7]} after the push")
            diff = _git(root, "diff", "--shortstat", old, new) or "tree identical"
            print(f"PR #{number} {name}: {old[:7]} -> {new[:7]}" + (f", based on {retarget}" if retarget else "")
                  + f"; vs its reviewed head: {diff}")
            queue.append((name, old, new, None))
            moved[old], done = new, done | {name}
    _restack_current(gate, root, moved, done | {head, base})
    if re.fullmatch(gate._BRANCH, head) and _origin_sha(root, head) == tip and not _open_prs_on(root, head):
        _push(root, f"--force-with-lease=refs/heads/{head}:{tip}", "origin", f":refs/heads/{head}",
              landed=lambda: not _origin_sha(root, head))
        print(f"deleted merged branch {head} on origin")
    return 0
