"""Docker things a session made to test one task, removed when the task closes (T1034).

`forge docker label T###` prints the task's name prefix and arms the cleanup;
the session names what it creates with it (`--name <tag>-db`, `docker volume
create <tag>-data`, `-t <tag>-api`, or `docker compose -p <tag>`, which names
its containers, volumes, networks and built images `<tag>-…`/`<tag>_…`).
Completing the task, by `forge task complete` or by `forge restack` after a
merge, removes exactly the things whose name starts with the prefix.

Names, not labels: an image's labels pass to every container started from it,
so a project container could inherit a task label; a compose volume with a
pinned name (`name: myproj_pgdata`) keeps the task label after the project's
own stack takes it over. Neither can carry the task's name prefix by accident.
The prefix holds a hash of the repository's git folder, since task ids and
folder names repeat across projects.

Build cache is reported, never removed: Docker cannot tell which part a task
made, and every filter it has would also reach other projects' cache.
"""

from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import sys
from pathlib import Path

_TASK = re.compile(r"T\d+")
_TAG = re.compile(r"forge-[a-z0-9-]+-[0-9a-f]{6}-t\d+")


def _common_dir(root: Path) -> Path | None:
    """The repository's git folder (shared by its worktrees), or None."""
    try:
        out = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                             cwd=root, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    return Path(out.stdout.strip()).resolve() if out.returncode == 0 and out.stdout.strip() else None


def tag(root: Path, task: str) -> str:
    """forge-<project>-<hash of the git folder>-<task>: one value for every
    worktree of a repository, another for every other repository (bare
    repos side by side and submodules included); a valid compose name."""
    if not _TASK.fullmatch(task):
        raise ValueError(f"{task!r} is not a task id like T101")
    common = _common_dir(root)
    if common is None:
        raise ValueError("not a git checkout (or git is missing): the cleanup needs one to remember the task")
    name = common.parent.name if common.name == ".git" else common.name.removesuffix(".git")
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:24] or "project"
    digest = hashlib.sha256(str(common).encode()).hexdigest()[:6]
    return f"forge-{slug}-{digest}-{task.lower()}"


def _marker(root: Path, task: str) -> Path | None:
    common = _common_dir(root)
    return common / "forge-docker" / task if common else None


def label(root: Path, task: str) -> str:
    """Arm the cleanup for `task` and return the text to print."""
    value = tag(root, task)
    marker = _marker(root, task)
    stored = marker.read_text(encoding="utf-8").strip() if marker.is_file() else ""
    if _TAG.fullmatch(stored) and stored.endswith("-" + task.lower()):
        value = stored  # still armed (the checkout may have moved): keep what was named with it
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(value + "\n", encoding="utf-8")
    return (f"{value}\n"
            f"  name everything you create for {task} starting with {value}-:\n"
            f"  docker run|create --name {value}-db, docker volume|network create {value}-data,\n"
            f"  docker build -t {value}-api, docker compose -p {value}\n"
            f"Completing {task} removes what is named so; nothing else (a pinned compose name is not).")


def _ours(name: str, value: str) -> bool:
    return name == value or (name.startswith(value) and name[len(value)] in "-_.")


def _docker(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=120)


# (what, listing that prints "<id> <name>" or "<name>", removal)
_KINDS = (
    ("containers", ["ps", "-a", "--format", "{{.ID}} {{.Names}}"], ["rm", "-f", "-v"]),
    ("volumes", ["volume", "ls", "--format", "{{.Name}}"], ["volume", "rm"]),
    ("networks", ["network", "ls", "--format", "{{.ID}} {{.Name}}"], ["network", "rm"]),
    # By name, not id: an id with two names is refused without -f.
    ("images", ["image", "ls", "--format", "{{.Repository}}:{{.Tag}}"], ["rmi"]),
)


def _listed(listing: list[str], value: str) -> list[str]:
    out = _docker(*listing)
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip() or f"docker {' '.join(listing[:2])} failed")
    found: list[str] = []
    for line in out.stdout.splitlines():
        parts = line.split()
        if not parts:
            continue
        handle, name = parts[0], parts[-1]
        if listing[0] == "image":
            handle, name = line.strip(), line.strip().rsplit(":", 1)[0]
        if _ours(name, value) and handle not in found:
            found.append(handle)
    return found


def clean(root: Path, task: str, out=None) -> int:
    """Remove what is named with the task's prefix; print what went and the
    disk use before and after. 0 only when nothing so named remains."""
    out = out or sys.stdout
    marker = _marker(root, task)
    stored = marker.read_text(encoding="utf-8").strip() if marker and marker.is_file() else ""
    # The prefix printed by `label`, even if the checkout moved since.
    value = stored if _TAG.fullmatch(stored) and stored.endswith("-" + task.lower()) else tag(root, task)
    again = f"run `forge docker clean {task}` again"
    if shutil.which("docker") is None:
        if stored:
            print(f"forge docker clean {task}: docker is not on PATH: removed nothing ({again} where it is)", file=out)
            return 1
        print(f"forge docker clean {task}: docker is not installed: nothing to remove", file=out)
        return 0
    try:
        before = _docker("system", "df")
        if before.returncode != 0:
            print(f"forge docker clean {task}: docker is not reachable: removed nothing (start it, then {again})",
                  file=out)
            return 1
        failed, removed = False, 0
        # Containers first (with their anonymous volumes): a volume, network
        # or image still used by one cannot be removed.
        for what, listing, rm in _KINDS:
            handles = _listed(listing, value)
            if not handles:
                continue
            done = _docker(*rm, *handles)
            if done.returncode != 0:
                failed = True
                print(f"  {what}: not all removed: {done.stderr.strip()}", file=out)
                continue
            removed += len(handles)
            print(f"  {what} removed: {' '.join(h[:12] if what in ('containers', 'networks') else h for h in handles)}",
                  file=out)
        if removed:
            print("disk use before:\n" + before.stdout.rstrip(), file=out)
            print("disk use after:\n" + _docker("system", "df").stdout.rstrip(), file=out)
        elif not failed:
            print(f"forge docker clean {task}: nothing is named {value}-…", file=out)
    except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
        print(f"forge docker clean {task}: stopped, removal may be partial ({exc}); {again}", file=out)
        return 1
    print("build cache: not removed (Docker cannot tell which part this task made); "
          "to reclaim all of it: docker builder prune", file=out)
    if failed:
        print(f"forge docker clean {task}: cleanup incomplete; {again}", file=out)
        return 1
    if marker:
        marker.unlink(missing_ok=True)
    return 0


def on_complete(root: Path, task: str) -> None:
    """Called when a task completes: clean up only if `label` armed it. Never
    fails the completion (it is already written); the report goes to stderr
    so --json stays clean."""
    err = sys.stderr
    try:
        marker = _marker(root, task)
        if marker is None or not marker.is_file():
            return
        print(f"{task}: removing the Docker things named for it", file=err)
        clean(root, task, err)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"{task}: Docker cleanup did not run ({exc}); run `forge docker clean {task}`", file=err)
