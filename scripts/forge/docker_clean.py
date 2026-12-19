"""Docker things a session made to test one task, removed when the task closes (T1034).

`forge docker label T###` prints the tag for this project and task and arms
the cleanup; the session puts the tag on what it creates (`--label
forge.task=<tag>` on run, create, build, volume and network create; `-p <tag>`
for compose, which labels its containers, volumes, networks and built images
with the project name). Completing the task, by `forge task complete` or by
`forge restack` after a merge, removes exactly the things carrying the tag.
Nothing without the tag is touched: never the project's own stacks, never
another project's (the tag holds the project's identity, since task ids
repeat across projects).

Build cache is reported, never removed: Docker cannot filter it by label,
and every filter it has would also reach other projects' cache.
"""

from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import sys
from pathlib import Path

_TASK = re.compile(r"T\d+")
LABEL = "forge.task"
COMPOSE = "com.docker.compose.project"


def _common_dir(root: Path) -> Path | None:
    """The main checkout's .git (shared by its worktrees), or None."""
    out = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                         cwd=root, capture_output=True, text=True)
    return Path(out.stdout.strip()) if out.returncode == 0 and out.stdout.strip() else None


def tag(root: Path, task: str) -> str:
    """forge-<project>-<hash of the main checkout's path>-<task>: one value
    for every worktree of a project, a different one for another project
    with the same folder name; valid as a compose project name."""
    if not _TASK.fullmatch(task):
        raise ValueError(f"{task!r} is not a task id like T101")
    common = _common_dir(root)
    if common is None:
        raise ValueError("not a git checkout: the cleanup needs one to remember the task")
    main = common.parent.resolve()
    slug = re.sub(r"[^a-z0-9]+", "-", main.name.lower()).strip("-")[:24] or "project"
    digest = hashlib.sha256(str(main).encode()).hexdigest()[:6]
    return f"forge-{slug}-{digest}-{task.lower()}"


def _marker(root: Path, task: str) -> Path | None:
    common = _common_dir(root)
    return common / "forge-docker" / task if common else None


def label(root: Path, task: str) -> str:
    """Arm the cleanup for `task` and return the text to print."""
    value = tag(root, task)
    marker = _marker(root, task)
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(value + "\n", encoding="utf-8")
    return (f"{value}\n"
            f"  docker run|create|build|volume create|network create: --label {LABEL}={value}\n"
            f"  docker compose: -p {value}\n"
            f"Completing {task} removes everything carrying it; nothing else.")


def _docker(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=120)


def _listed(kind: list[str], value: str) -> list[str]:
    found: list[str] = []
    for key in (LABEL, COMPOSE):
        out = _docker(*kind, "-q", "--filter", f"label={key}={value}")
        if out.returncode != 0:
            raise RuntimeError(out.stderr.strip() or f"docker {' '.join(kind)} failed")
        found += [x for x in out.stdout.split() if x not in found]
    return found


def _short(x: str) -> str:
    return x[:12] if re.fullmatch(r"[0-9a-f]{64}", x) else x


def clean(root: Path, task: str, out=None) -> int:
    """Remove what carries the task's tag; print what went and the disk use
    before and after. 0 when everything tagged is gone (or nothing was)."""
    out = out or sys.stdout
    value = tag(root, task)
    if shutil.which("docker") is None:
        print(f"forge docker clean {task}: docker is not installed: nothing to remove", file=out)
        return 0
    before = _docker("system", "df")
    if before.returncode != 0:
        print(f"forge docker clean {task}: docker is not reachable: removed nothing "
              f"(start it, then run `forge docker clean {task}`)", file=out)
        return 1
    failed = False
    removed = 0
    # Containers first (with their anonymous volumes): a volume, network or
    # image still used by one cannot be removed.
    for kind, rm in ((["ps", "-a"], ["rm", "-f", "-v"]), (["volume", "ls"], ["volume", "rm"]),
                     (["network", "ls"], ["network", "rm"]), (["image", "ls"], ["rmi"])):
        try:
            ids = _listed(kind, value)
        except RuntimeError as exc:
            print(f"forge docker clean {task}: {exc}", file=out)
            return 1
        if not ids:
            continue
        done = _docker(*rm, *ids)
        name = "containers" if kind[0] == "ps" else kind[0] + "s"
        removed += len(ids)
        if done.returncode != 0:
            failed = True
            print(f"  {name}: not all removed: {done.stderr.strip()}", file=out)
        else:
            print(f"  {name} removed: {' '.join(_short(x) for x in ids)}", file=out)
    if not removed:
        print(f"forge docker clean {task}: nothing carries {value}", file=out)
    else:
        after = _docker("system", "df")
        print("disk use before:\n" + before.stdout.rstrip(), file=out)
        print("disk use after:\n" + after.stdout.rstrip(), file=out)
    print("build cache: not removed (Docker cannot tell which part this task made); "
          "to reclaim all of it: docker builder prune", file=out)
    if not failed:
        marker = _marker(root, task)
        if marker:
            marker.unlink(missing_ok=True)
    return 1 if failed else 0


def on_complete(root: Path, task: str) -> None:
    """Called when a task completes: clean up only if `label` armed it.
    Never fails the completion; output goes to stderr so --json stays clean."""
    marker = _marker(root, task)
    if marker is None or not marker.is_file():
        return
    err = sys.stderr
    print(f"{task}: removing the Docker things it was tagged for", file=err)
    try:
        if clean(root, task, err):
            print(f"{task}: cleanup incomplete; run `forge docker clean {task}` again", file=err)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"{task}: Docker cleanup skipped: {exc}", file=err)
