#!/usr/bin/env python3
"""
forge.py
Claude Forge CLI — atomic task state operations.

Replaces hand-edits of registry.json + task file frontmatter that
historically were the source of registry/disk drift. Every operation
mutates both sides in one atomic write each and recomputes stats.

Usage (typical agent invocation pattern):

  python3 .claude/scripts/forge/forge.py task add T015 \\
      --epic E01 --name "Add chart component" \\
      --deps T010,T012 --scope-dirs src/components/charts/

  python3 .claude/scripts/forge/forge.py task lock T015 --session 20260504-abc
  python3 .claude/scripts/forge/forge.py task pr T015
  python3 .claude/scripts/forge/forge.py task complete T015

  python3 .claude/scripts/forge/forge.py task ls --ready
  python3 .claude/scripts/forge/forge.py task show T015

The CLI is a thin wrapper around scripts/forge/registry_ops.py — the
logic lives there so it's testable and re-usable from skill flows or
from the consistency checker's auto-fix paths.
"""

from __future__ import annotations

import argparse
import functools
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

# Allow running as a script without packaging
sys.path.insert(0, str(Path(__file__).resolve().parent))

import registry_ops as ops  # noqa: E402


def _cli_errors(transition_exit: int = 1):
    """Map the errors every command reports the same way to an exit code.

    A refused state change exits `transition_exit` (2 for the task lifecycle
    commands, which skills branch on); every other expected error exits 1.
    Anything else still raises.
    """
    def wrap(cmd):
        @functools.wraps(cmd)
        def run(*args, **kwargs) -> int:
            try:
                return cmd(*args, **kwargs)
            except ops.RegistryLockTimeout as e:
                print(f"error: registry is locked by another process; retry ({e})", file=sys.stderr)
                return 1
            except ops.IllegalTransition as e:
                print(f"error: {e}", file=sys.stderr)
                return transition_exit
            except (ops.RegistryOpError, ValueError, FileNotFoundError) as e:
                print(f"error: {e}", file=sys.stderr)
                return 1
        return run
    return wrap


def get_project_root(override: Path | None = None) -> Path:
    """Resolve project root.

    Order: explicit override -> CLAUDE_PROJECT_DIR env -> docs/tasks/registry.json
    walk -> git toplevel -> cwd.
    """
    if override is not None:
        return override
    env_root = os.environ.get("CLAUDE_PROJECT_DIR")
    if env_root and Path(env_root).exists():
        return Path(env_root)
    current = Path(__file__).resolve().parent
    while current != current.parent:
        if (current / "docs" / "tasks" / "registry.json").exists():
            return current
        current = current.parent
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, check=True
        )
        return Path(out.stdout.strip())
    except (subprocess.CalledProcessError, FileNotFoundError):
        return Path.cwd()


def _registry_path(project_root: Path) -> Path:
    return project_root / "docs" / "tasks" / "registry.json"


def _split_csv(value: str | None) -> list[str]:
    if not value:
        return []
    return [p.strip() for p in value.split(",") if p.strip()]


# --- Subcommand handlers ---------------------------------------------------


@_cli_errors()
def cmd_add(args, project_root: Path) -> int:
    task = ops.add_task(
        _registry_path(project_root),
        task_id=args.id,
        epic_id=args.epic,
        name=args.name,
        dependencies=_split_csv(args.deps),
        scope_directories=_split_csv(args.scope_dirs),
        scope_files=_split_csv(args.scope_files),
        file_path=args.file,
        priority=args.priority,
        category=args.category or "",
        preflight=args.preflight,
        allow_missing_epic=args.allow_missing_epic,
    )

    body_file: Path | None = None
    isa_file: Path | None = None

    # Default: create the task body file. --no-file opts out (tests, tooling
    # that only want the registry mutation).
    if not args.no_file:
        try:
            body_file = ops.create_task_body_file(project_root, task)
        except FileExistsError:
            # A file already lives at the expected path — leave it; the user
            # is likely adding a registry entry for an existing file.
            pass
        except Exception as exc:  # noqa: BLE001
            print(
                f"warning: registry entry added but task body file "
                f"creation failed: {exc}",
                file=sys.stderr,
            )

    # --isa scaffolds the per-task ISA at docs/tasks/<id>/ISA.md and records
    # its path on the registry task so spec-state is queryable.
    if args.isa:
        try:
            isa_file = ops.scaffold_task_isa(project_root, task)
        except FileExistsError:
            isa_file = ops.task_isa_path(project_root, task["id"])
        except Exception as exc:  # noqa: BLE001
            print(
                f"warning: registry entry added but ISA scaffold failed: {exc}",
                file=sys.stderr,
            )
        if isa_file is not None:
            try:
                rel = str(isa_file.relative_to(project_root))
                ops.set_task_isa(_registry_path(project_root), task["id"], rel)
                task["isa"] = rel
            except Exception as exc:  # noqa: BLE001
                print(
                    f"warning: ISA scaffolded but registry link not set: {exc}",
                    file=sys.stderr,
                )

    if args.json:
        payload = dict(task)
        if body_file is not None:
            payload["_body_file"] = str(body_file.relative_to(project_root))
        if isa_file is not None:
            payload["_isa_file"] = str(isa_file.relative_to(project_root))
        print(json.dumps(payload, indent=2))
    else:
        pf = "yes" if task.get("preflight_required") else "no"
        msg = (
            f"added {task['id']}: {task['name']} "
            f"(status={task['status']}, preflight={pf})"
        )
        if body_file is not None:
            msg += f"\n  body: {body_file.relative_to(project_root)}"
        if isa_file is not None:
            msg += f"\n  isa:  {isa_file.relative_to(project_root)}"
        print(msg)
    return 0


@_cli_errors()
def cmd_epic_add(args, project_root: Path) -> int:
    """Create an epic: registry entry + on-disk dir/body file.

    Fills the gap that forced hand-editing of registry.json — there was no
    sanctioned path to create an epic, yet `task add` requires its epic to
    exist. Mirrors `task add`'s compose shape (atomic op + on-disk artifact).
    """
    epic = ops.add_epic(
        _registry_path(project_root),
        epic_id=args.id,
        name=args.name,
        description=args.description or "",
        dependencies=_split_csv(args.deps),
        priority=args.priority,
        category=args.category or "",
        status=args.status,
    )

    epic_dir: Path | None = None
    if not args.no_file:
        try:
            epic_dir = ops.create_epic_dir(project_root, epic)
        except Exception as exc:  # noqa: BLE001
            print(
                f"warning: registry entry added but epic dir/body file "
                f"creation failed: {exc}",
                file=sys.stderr,
            )

    if args.json:
        payload = dict(epic)
        if epic_dir is not None:
            payload["_epic_dir"] = str(epic_dir.relative_to(project_root))
        print(json.dumps(payload, indent=2))
    else:
        msg = f"added {epic['id']}: {epic['name']} (status={epic['status']})"
        if epic_dir is not None:
            msg += f"\n  dir: {epic_dir.relative_to(project_root)}"
        print(msg)
    return 0


@_cli_errors()
def cmd_epic_complete(args, project_root: Path) -> int:
    """Transition an epic's registry status to completed (T622).

    Guarded: refuses unless every task under the epic is terminal.
    Registry-only; the epic file header is reported by `forge doctor --status`.
    """
    epic, non_terminal = ops.complete_epic(
        _registry_path(project_root),
        project_root,
        args.id,
    )

    if args.json:
        print(json.dumps(dict(epic), indent=2))
        return 0

    print(f"completed {epic['id']}: {epic['name']} (status={epic['status']})")
    # An epic boundary is the natural hardening checkpoint, so report what is
    # parked and name the promote command. Advisory: it says what is there and
    # what the command is, never that you should run it.
    registry = ops.load_registry(_registry_path(project_root))
    _print_deferred_footer(args, registry)
    for eid in sorted(ops.backlog_epic_ids(registry)):
        print(f"  Promote with: forge epic status {eid} in_progress")
    return 0


@_cli_errors()
def cmd_epic_set_priority(args, project_root: Path) -> int:
    """Set an epic's priority — the primary sort key for `task ls`."""
    epic = ops.set_epic_priority(_registry_path(project_root), args.id, args.priority)
    if args.json:
        print(json.dumps(dict(epic), indent=2))
    else:
        print(f"{epic['id']}: priority -> {epic['priority']}")
    return 0


@_cli_errors()
def cmd_task_set_deps(args, project_root: Path) -> int:
    """Replace a task's dependency list, reconciling ready/pending."""
    deps = [d.strip() for d in (args.deps or "").split(",") if d.strip()]
    task = ops.set_task_deps(_registry_path(project_root), project_root, args.id, deps)
    if args.json:
        print(json.dumps(dict(task), indent=2))
    else:
        shown = ", ".join(task["dependencies"]) if task["dependencies"] else "(none)"
        print(f"{task['id']}: deps -> {shown} (status={task['status']})")
    return 0


@_cli_errors()
def cmd_task_move(args, project_root: Path) -> int:
    """Reassign a task to a different epic (registry + body file + frontmatter).

    Chiefly for moving derived work into or out of a backlog epic -- a task's
    epic is otherwise fixed at `task add` time.
    """
    task = ops.move_task(
        _registry_path(project_root), project_root, args.id, args.epic
    )

    if args.json:
        print(json.dumps(dict(task), indent=2))
    else:
        print(f"{task['id']}: moved to {task['epic']} ({task.get('file', 'no body file')})")
    return 0


@_cli_errors()
def cmd_epic_status(args, project_root: Path) -> int:
    """Move an epic between pending / in_progress / backlog.

    `backlog` defers every task under the epic out of the ready queue;
    promoting the epic back returns them all in one command. `completed`
    is not settable here -- `epic complete` owns it and its guard.
    """
    epic = ops.set_epic_status(
        _registry_path(project_root), project_root, args.id, args.status
    )

    if args.json:
        print(json.dumps(dict(epic), indent=2))
        return 0

    print(f"{epic['id']}: status -> {epic['status']}")
    # Promotion makes work ELIGIBLE, not URGENT. Say so, or the ordering is a
    # surprise the first time someone promotes a backlog.
    if args.status == "in_progress" and ops.priority_rank(epic.get("priority")) > 1:
        print(
            f"  priority {epic['priority']} — stays behind lower-numbered epics. "
            f"Reorder with: forge epic set-priority {epic['id']} <n>"
        )
    return 0


def cmd_reconcile_files(args, project_root: Path) -> int:
    """Create stub body files for registry-tracked tasks missing on disk."""
    result = ops.reconcile_task_files(
        _registry_path(project_root), project_root, apply=args.apply,
    )
    if args.json:
        print(json.dumps(result, indent=2))
        return 0 if not result["errors"] else 1

    missing = result["missing"]
    created = result["created"]
    errors = result["errors"]

    if not missing:
        print("no drift: every registry-tracked task has a body file on disk")
        return 0

    if not args.apply:
        print(
            f"{len(missing)} registry-tracked task(s) have no body file on disk. "
            f"Re-run with --apply to create stubs.\n"
        )
        for task_id in missing:
            print(f"  would create stub for: {task_id}")
        return 0

    print(f"created {len(created)} stub body file(s):")
    for path in created:
        print(f"  {path}")
    if errors:
        print(f"\n{len(errors)} error(s):", file=sys.stderr)
        for err in errors:
            print(f"  {err['task']}: {err['error']}", file=sys.stderr)
        return 1
    return 0


@_cli_errors(transition_exit=2)
def cmd_lock(args, project_root: Path) -> int:
    task = ops.lock_task(
        _registry_path(project_root), project_root, args.id,
        session_id=args.session,
    )
    if args.json:
        print(json.dumps(task, indent=2))
    else:
        lock = task.get("lock") or {}
        print(f"locked {task['id']} (session={lock.get('session')})")
    return 0


@_cli_errors(transition_exit=2)
def cmd_unlock(args, project_root: Path) -> int:
    task = ops.unlock_task(
        _registry_path(project_root), project_root, args.id,
        to_status=args.to_status,
    )
    if args.json:
        print(json.dumps(task, indent=2))
    else:
        print(f"unlocked {task['id']} (status={task['status']})")
    return 0


@_cli_errors(transition_exit=2)
def cmd_complete(args, project_root: Path) -> int:
    task, unblocked = ops.complete_task(
        _registry_path(project_root), project_root, args.id,
    )
    if args.json:
        print(json.dumps({"task": task, "unblocked": unblocked}, indent=2))
    else:
        print(f"completed {task['id']}")
        if unblocked:
            print(f"unblocked: {', '.join(unblocked)}")
    return 0


@_cli_errors(transition_exit=2)
def cmd_pr(args, project_root: Path) -> int:
    task, unblocked = ops.pr_task(
        _registry_path(project_root), project_root, args.id,
    )
    if args.json:
        print(json.dumps({"task": task, "unblocked": unblocked}, indent=2))
    else:
        print(f"{task['id']} → pr_pending")
        if unblocked:
            print(f"unblocked: {', '.join(unblocked)}")
    return 0


@_cli_errors(transition_exit=2)
def cmd_status(args, project_root: Path) -> int:
    task = ops.transition_task(
        _registry_path(project_root), project_root, args.id, args.new_status,
    )
    if args.json:
        print(json.dumps(task, indent=2))
    else:
        print(f"{task['id']} → {task['status']}")
    return 0


def _print_deferred_footer(args, registry: dict) -> None:
    """Print one advisory line per backlog epic: how much is parked, how old.

    Count-only by design (plans/011 spec 3.3) -- it reports, it never
    recommends. Suppressed for --json (a footer would break parsing), for
    --all (nothing is hidden), and when nothing is deferred.
    """
    if getattr(args, "json", False) or getattr(args, "all", False):
        return
    backlog = ops.backlog_epic_ids(registry)
    if not backlog:
        return
    now = datetime.now(timezone.utc)
    for epic in registry.get("epics", []):
        eid = epic.get("id")
        if eid not in backlog:
            continue
        parked = [
            t for t in registry.get("tasks", [])
            if t.get("epic") == eid
            and t.get("status") not in ops.EPIC_TERMINAL_TASK_STATES
        ]
        if not parked:
            continue
        name = epic.get("name") or ""
        label = f"{eid}-{ops._slugify(name)}" if name else eid
        ages = []
        for t in parked:
            created = t.get("createdAt")
            if not created:
                continue
            try:
                ages.append(
                    (now - datetime.fromisoformat(created.replace("Z", "+00:00"))).days
                )
            except ValueError:
                continue
        age = f", oldest {max(ages)}d" if ages else ""
        print(f"— {len(parked)} deferred in {label}{age}")


def _print_decision_footer(args, registry: dict, project_root: Path, status) -> None:
    """Say how many decision tickets the listing hid (T971); backlog ones
    are already in the deferred line. Only the next-ready query hides
    them; suppressed for --json and --all."""
    if args.json or args.all or status != "ready":
        return
    backlog = set() if args.epic else ops.backlog_epic_ids(registry)
    n = sum(1 for t in ops.list_tasks(
        _registry_path(project_root), status_filter=status, epic_filter=args.epic,
        locked_only=args.locked, include_backlog=True)
        if ops.is_decision(t) and t.get("epic") not in backlog)
    if n:
        print(f"— {n} decision ticket{'s' if n != 1 else ''} hidden (questions for you; --all shows them)")


def cmd_ls(args, project_root: Path) -> int:
    status = None
    if args.ready: status = "ready"
    elif args.pending: status = "pending"
    elif args.in_progress: status = "in_progress"
    elif args.pr_pending: status = "pr_pending"
    elif args.completed: status = "completed"
    elif args.continuation: status = "continuation"
    elif args.status:
        status = args.status

    try:
        registry = ops.load_registry(_registry_path(project_root))
        tasks = ops.list_tasks(
            _registry_path(project_root),
            status_filter=status,
            epic_filter=args.epic,
            locked_only=args.locked,
            include_backlog=args.all,
        )
    except FileNotFoundError:
        print(f"error: registry not found at {_registry_path(project_root)}", file=sys.stderr)
        return 1

    # Stable, meaningful order: highest-priority epic first, then task
    # priority within it, then id. Before this the listing was registry
    # insertion order, which made "what next?" a coin toss.
    tasks.sort(key=ops.queue_order_key(registry))

    if args.json:
        print(json.dumps(tasks, indent=2))
        return 0

    if not tasks:
        # Footer still prints: an empty queue with parked work is exactly
        # when the deferred count matters most.
        print("(no tasks match)")
        _print_deferred_footer(args, registry)
        _print_decision_footer(args, registry, project_root, status)
        return 0
    width = max(len(t.get("id", "")) for t in tasks)
    for t in tasks:
        tid = t.get("id", "?").ljust(width)
        st = t.get("status", "?")
        nm = t.get("name", "")
        ep = t.get("epic", "")
        lock = "🔒 " if t.get("lock") else "  "
        print(f"{lock}{tid}  {st:<14} [{ep}] {nm}")
    _print_deferred_footer(args, registry)
    _print_decision_footer(args, registry, project_root, status)
    return 0


@_cli_errors()
def cmd_batch(args, project_root: Path) -> int:
    try:
        registry = ops.load_registry(_registry_path(project_root))
    except FileNotFoundError:
        print(f"error: registry not found at {_registry_path(project_root)}", file=sys.stderr)
        return 1
    out = ops.parallel_batch(registry, args.epic, max_agents=args.max_agents)
    if args.json:
        print(json.dumps(out, indent=2))
        return 0
    print(f"primary:  {out['primary'] or '(none)'}")
    print(f"parallel: {', '.join(out['parallel']) or '(none)'}")
    for h in out["held"]:
        print(f"held:     {h['id']}  {h['reason']}")
    return 0


def _base_ref(project_root: Path, base_name: str) -> str:
    """The base branch as its full ref. An option (`--output=x`) or a commit
    (`HEAD~1`) would diff something other than the PR, so it raises ValueError."""
    for ref in (f"refs/heads/{base_name}", f"refs/remotes/origin/{base_name}", f"refs/remotes/{base_name}"):
        if subprocess.run(["git", "show-ref", "--verify", "--quiet", ref], cwd=project_root).returncode == 0:
            return ref
    raise ValueError(f"base {base_name!r} is not a branch")


def _changed_paths(project_root: Path, base: str, head: str, extra_paths: "list[str] | None" = None) -> "list[str]":
    """The paths `head` changes against `base`, joined with `extra_paths` (GitHub's
    list). Raises ValueError when git cannot diff."""
    # --no-renames: a rename shows as delete + add, so a migration moved out of
    # its folder still counts; -z: paths exactly as stored, no quoting.
    diff = subprocess.run(["git", "diff", "--name-only", "--no-renames", "-z", f"{base}...{head}", "--"],
                          cwd=project_root, capture_output=True, text=True)
    if diff.returncode != 0:
        raise ValueError(f"git diff against {base!r} failed: {diff.stderr.strip()}")
    return sorted({p for p in diff.stdout.split("\0") if p} | set(extra_paths or []))


def _tier_of(project_root: Path, base: str, head: str, task_id: "str | None",
             extra_paths: "list[str] | None" = None) -> "tuple[int, str, int]":
    """(tier, reason, changed files) of `head` against `base` (a full ref or a
    commit id), from the changed paths and the ticket (merge_tier.py). Raises
    ValueError when git cannot diff."""
    from merge_tier import merge_tier

    paths = _changed_paths(project_root, base, head, extra_paths)
    category = name = ""
    if task_id:
        category, name = _ticket_words(project_root, (base, head), task_id)
    tier, reason = merge_tier(paths, category=category, name=name, stage=_stage_at(project_root, base))
    return tier, reason, len(paths)


def _ticket_words(project_root: Path, commits: "tuple[str, ...]", task_id: str) -> "tuple[str, str]":
    """(categories, names) of the ticket in the working tree and in each commit
    that holds a registry, joined. Its words can only raise the tier, so a rename
    of a ticket the base holds cannot lower it (T1070). Raises ValueError when a committed
    registry cannot be read; a project that does not commit one has only its own."""
    tasks = [ops.find_task(ops.load_registry(_registry_path(project_root)), task_id)]
    for commit in commits:
        def git(*a: str) -> bytes:  # bytes: a file name need not be text in this locale
            proc = subprocess.run(["git", *a], cwd=project_root, capture_output=True)
            if proc.returncode:
                raise ValueError(proc.stderr.decode(errors="replace").strip())
            return proc.stdout

        try:
            # The folders are listed to see a link or submodule in the way; git also
            # lists what is inside them, which is not ours to read.
            path = ("docs", "docs/tasks", "docs/tasks/registry.json")
            for entry in filter(None, git("ls-tree", "-z", commit, "--", *(f"./{p}" for p in path)).split(b"\0")):
                info, name = entry.split(b"\t", 1)
                if name not in [p.encode() for p in path]:
                    continue
                mode, kind, oid = info.decode().split(" ")
                if mode in ("120000", "160000"):
                    raise ValueError("it is behind a symlink or submodule")
                if kind == "blob":
                    tasks += [t for t in json.loads(git("cat-file", "blob", oid))["tasks"] if t.get("id") == task_id]
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            raise ValueError(f"the task registry committed at {commit} could not be read ({exc})") from exc
    return tuple(" ".join(str(t.get(k) or "") for t in tasks) for k in ("category", "name"))


def _stage_at(project_root: Path, commit: str) -> str:
    """The project stage as `commit` (the base) holds it: only a regular file
    there counts, never the working tree or a symlink, so the agent's own
    edits and branches cannot change it (merge_tier.STAGE_FILE)."""
    from merge_tier import STAGE_FILE, stage_of

    entry = subprocess.run(["git", "ls-tree", "-z", commit, "--", STAGE_FILE],
                           cwd=project_root, capture_output=True, text=True)
    mode, _, rest = entry.stdout.partition(" ")
    if entry.returncode or mode not in ("100644", "100755"):
        return "live"
    blob = subprocess.run(["git", "cat-file", "blob", rest.split(" ", 1)[-1].split("\t", 1)[0]],
                          cwd=project_root, capture_output=True, text=True)
    return stage_of(blob.stdout if blob.returncode == 0 else None)


@_cli_errors()
def cmd_merge_tier(args, project_root: Path) -> int:
    from merge_tier import MERGE, REVIEW, review_set

    def fail(why: str) -> int:  # fail closed: say tier 3 on stdout too, never a lower tier
        print(f"error: {why} — treat the PR as tier 3", file=sys.stderr)
        out = {"tier": 3, "reason": why, "merge": MERGE[3], "review": REVIEW[3], "files": 0}
        print(json.dumps(out, indent=2) if args.json else f"Merge tier 3 — {why}\n{MERGE[3]}\nReview set: {REVIEW[3]}")
        return 1

    try:
        tier, reason, files = _tier_of(project_root, _base_ref(project_root, args.base), "HEAD", args.task)
    except ValueError as exc:
        return fail(str(exc))
    review = review_set(tier, reason)
    out = {"tier": tier, "reason": reason, "merge": MERGE[tier], "review": review, "files": files}
    if args.json:
        print(json.dumps(out, indent=2))
    else:
        print(f"Merge tier {tier} — {reason}\n{MERGE[tier]}\nReview set: {review}")
    return 0


# T1064: the branch of a run's closing PR, which names no ticket.
_RUN_CLOSE = re.compile(r"chore/run-close(?:-[A-Za-z0-9._-]+)?")
# T1005: the review evidence /create-pr writes in the PR body's Pre-flight
# notes (create-pr/GATES.md → Merge tier), in its exact form at a line start
# (a `- ` bullet allowed), so `Second review:` is not read as `Review:` and an
# indented code line does not count.
_REVIEWED = re.compile(r"^(?:[-*] )?Review: clean at ([0-9a-f]{7,40})\b", re.MULTILINE)
_SECOND_REVIEWED = re.compile(r"^(?:[-*] )?Second review: clean at ([0-9a-f]{7,40})\b", re.MULTILINE)
# A ticket ID in a branch name or title (T42, t42, T1005), not inside a word.
_TASK_ID = re.compile(r"(?<![A-Za-z0-9])[Tt][0-9]+")  # greedy: T1011 is never T101
# The review set's own call (create-pr/GATES.md → Merge tier): a body that says
# one-way or tier 3 only ever raises the tier; a lower claim is never read.
_RAISED = re.compile(r"\*\*Door:\*\*\s*one-way|\*\*Merge tier:\*\*\s*3", re.IGNORECASE)
# T1030: how the project merges, from `git config forge.mergeMethod` (unset is
# squash). Any other value refuses, so a typo never silently squashes.
MERGE_METHODS = ("squash", "merge", "rebase")


def _merge_method(project_root: Path) -> str:
    proc = subprocess.run(["git", "config", "--get", "forge.mergeMethod"], cwd=project_root,
                          capture_output=True, text=True)
    if proc.returncode == 1:  # unset
        return "squash"
    method = proc.stdout.strip()
    if proc.returncode or method not in MERGE_METHODS:
        raise ValueError(f"git config forge.mergeMethod is {method!r}: use one of {', '.join(MERGE_METHODS)}")
    return method


@_cli_errors()
def cmd_merge(args, project_root: Path) -> int:
    """Merge a tier 1 or 2 PR, or refuse with the reason. Trusts nothing it
    is told: the tier comes from the diff between the base and head commits
    GitHub reports, the checks and the review evidence must be about that
    head, and the merge is pinned to it."""
    pr_id = str(args.pr)
    head = ""
    method = "squash"

    def refuse(why: str) -> int:
        print(f"forge merge: not merging PR {pr_id}: {why}", file=sys.stderr)
        # T1018: a PR only a person may merge is announced on its own line, so
        # /run-epic can repeat it word for word until it merges. T1027: the
        # owner's one command, filled in here with GitHub's full head, waits for
        # CI and merges only that head. Not `! …` in a terminal: there `!`
        # negates the checks' exit status, so it would merge on red.
        if why.endswith("a person merges") and head:
            print(f"PR #{pr_id} waits for you to merge: {why}. Merge command (in Claude Code type ! before it; "
                  f"in a terminal run it as is): gh pr checks {pr_id} --watch && "
                  f"gh pr merge {pr_id} --{method} --match-head-commit {head}")
        return 1

    def gh(*a: str) -> str:
        try:
            proc = subprocess.run(["gh", *a], cwd=project_root, capture_output=True, text=True, timeout=300)
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError(f"gh {' '.join(a[:2])} failed: {exc}") from exc
        if proc.returncode:
            raise ValueError(f"gh {' '.join(a[:2])} failed: {proc.stderr.strip() or proc.returncode}")
        return proc.stdout

    def git(*a: str) -> subprocess.CompletedProcess:
        return subprocess.run(["git", *a], cwd=project_root, capture_output=True, text=True)

    if not re.fullmatch(r"[1-9][0-9]*", pr_id):  # a number, never an option or a URL
        return refuse("the PR must be given by its number")
    # The registry and the git objects come from this repo only: no other root.
    top = git("rev-parse", "--show-toplevel")
    if args.project_root is not None or top.returncode or \
            Path(top.stdout.strip()).resolve() != Path(project_root).resolve():
        return refuse("run it from the project's own repo, without --project-root")
    try:
        method = _merge_method(project_root)
    except ValueError as exc:
        return refuse(str(exc))
    try:
        pr = json.loads(gh("pr", "view", pr_id, "--json",
                           "number,state,isDraft,baseRefName,baseRefOid,headRefName,headRefOid,title,body,"
                           "files,changedFiles,statusCheckRollup,isCrossRepository"))
    except ValueError as exc:  # also a reply that is not JSON
        return refuse(str(exc))
    if not isinstance(pr, dict) or pr.get("state") != "OPEN" or pr.get("isDraft"):
        return refuse("it is not an open, ready PR")
    if pr.get("isCrossRepository"):  # T1024: a fork's branch is not restacked or deleted from here
        return refuse("it comes from another repository: a person merges")
    if pr.get("baseRefName") != args.base:
        return refuse(f"it targets {pr.get('baseRefName')!r}, not {args.base!r}")
    # A ticket's words can only raise the tier, so a caller naming a harmless
    # ticket must not lower it: --task must be one the PR names, and every
    # ticket the branch or title names counts (the riskiest wins).
    named = f"{pr.get('headRefName') or ''} {pr.get('title') or ''}"
    tasks = sorted({t.upper() for t in _TASK_ID.findall(named)})
    if args.closing:
        # T1064: a run's closing PR (task records, the instructions file) names no
        # ticket. Only that branch, and the tier still comes from its diff: every
        # other check below is the same, and a ticket it does name still counts.
        if not _RUN_CLOSE.fullmatch(str(pr.get("headRefName") or "")):
            return refuse("--closing merges only a run's closing PR, from a chore/run-close branch")
    elif args.task.upper() not in tasks:
        return refuse(f"{args.task} is not in the PR's title or branch name (create-pr puts it in the title)")
    # Both ends are the commits GitHub reports, never a local ref the caller
    # can move (`git branch -f main HEAD` would empty the diff).
    head = str(pr.get("headRefOid") or "").lower()
    base = str(pr.get("baseRefOid") or "").lower()
    if not (re.fullmatch(r"[0-9a-f]{40}", head) and re.fullmatch(r"[0-9a-f]{40}", base)):
        return refuse("GitHub did not report full commit ids for the PR's base and head")
    if git("cat-file", "-e", f"{base}^{{commit}}").returncode:
        git("fetch", "--quiet", "origin", f"refs/heads/{args.base}")
    # GitHub's own file list joins the local diff; a list GitHub cut short asks.
    files = [str(f.get("path")) for f in (pr.get("files") or []) if isinstance(f, dict) and f.get("path")]
    if not isinstance(pr.get("changedFiles"), int) or not files or len(files) < pr["changedFiles"]:
        return refuse("GitHub's list of the PR's files is empty or incomplete; that counts as tier 3: a person merges")
    if args.closing:
        # T1064: no ticket's words can raise its tier, so it may carry only the run's
        # records: docs, agent instructions and the task registry; never source or tests
        from merge_tier import closing_path
        try:
            stray = [p for p in _changed_paths(project_root, base, head, files) if not closing_path(p)]
        except ValueError as exc:
            return refuse(f"{exc}; that counts as tier 3: a person merges")
        if stray:
            return refuse(f"a closing PR holds only docs, agent instructions and the task registry, not "
                          f"{stray[0]}: a person merges")
    try:  # a base or head missing from this clone fails the diff, so it refuses here
        tier, reason, _ = max(_tier_of(project_root, base, head, t, files) for t in tasks or [None])
    except ValueError as exc:
        return refuse(f"{exc}; that counts as tier 3: a person merges")
    except ops.RegistryOpError as exc:
        return refuse(f"{exc}; that counts as tier 3: a person merges")
    if tier == 3:
        return refuse(f"tier 3 ({reason}): a person merges")
    body = str(pr.get("body") or "")
    if "**Override:**" in body:
        return refuse("a --proceed-anyway override is recorded: a person merges")
    # Evidence and calls count only as written text: not inside an HTML comment
    # or a code block (the template's own example sits in one); unclosed ones
    # run to the end.
    body = re.sub(r"(```|~~~).*?(\1|\Z)", "", re.sub(r"<!--.*?(-->|\Z)", "", body, flags=re.S), flags=re.S)
    # Every stage: in a greenfield project the reviewer writes the relaxed
    # areas as two-way (GATES.md → Review set), so a one-way line here is some
    # other door (a release, a removed API) and still waits for a person.
    if _RAISED.search(body):
        return refuse("the PR body records a one-way door or tier 3: a person merges")
    if not any(head.startswith(sha.lower()) for sha in _REVIEWED.findall(body)):
        return refuse(f"the PR body records no 'Review: clean at <sha>' for its head {head[:7]}"
                      " (a commit after the review needs a new review)")
    if tier == 2 and not any(head.startswith(sha.lower()) for sha in _SECOND_REVIEWED.findall(body)):
        return refuse(f"tier 2 needs 'Second review: clean at {head[:7]}' in the PR body")
    # The checks GitHub rolled up for this same head (one read, so a push in
    # between cannot swap them): each passed or was skipped, one at least passed.
    checks = pr.get("statusCheckRollup")
    if not isinstance(checks, list) or not all(isinstance(c, dict) for c in checks):
        return refuse("GitHub returned no readable checks for its head")
    outcome = [str(c.get("conclusion") or c.get("state") or "").upper() for c in checks]
    waiting = [str(c.get("name") or c.get("context")) for c, o in zip(checks, outcome)
               if o not in ("SUCCESS", "NEUTRAL", "SKIPPED")]
    if waiting:
        return refuse(f"checks not green on its head: {', '.join(waiting)}")
    if "SUCCESS" not in outcome:
        return refuse("no check has passed on its head")
    # T1024: no --delete-branch. Deleting the branch first makes GitHub close
    # every PR stacked on it; forge restack retargets those, then deletes it.
    subject = ("--subject", str(pr.get("title") or "")) if method == "squash" else ()
    failed = None
    try:
        gh("pr", "merge", pr_id, f"--{method}", "--match-head-commit", head, *subject)
    except ValueError as exc:
        failed = exc
    # Only GitHub's own state says merged: a failure after GitHub merged it is
    # still a merge, and T1031: on a branch with a merge queue gh only queues
    # the PR and exits 0, so nothing is completed, retargeted or deleted yet.
    try:
        after = json.loads(gh("pr", "view", pr_id, "--json", "state")).get("state")
    except (ValueError, AttributeError):
        after = None
    if after != "MERGED":
        if failed:
            print(f"forge merge: PR {pr_id} was not merged: {failed}", file=sys.stderr)
        elif after:
            print(f"PR #{pr_id} waits for you: gh pr merge took it but GitHub reports it {after}, "
                  f"not merged (a merge queue holds it); once it merges, run forge restack {pr_id}")
        else:
            print(f"PR #{pr_id} waits for you: gh pr merge took it but its state could not be read, so it may "
                  f"or may not have merged; check it, and once it has, run forge restack {pr_id}")
        return 1
    if failed:
        print(f"(gh reported an error after GitHub merged it: {failed})")
    print(f"Merged PR {pr_id} at {head[:7]} (tier {tier}: {reason}); method {method}.")
    from pr_flow import restack

    return restack(project_root, pr_id, {**pr, "state": "MERGED"}, complete=not args.closing)


@_cli_errors(transition_exit=2)
def cmd_pr_open(args, project_root: Path) -> int:
    from pr_flow import pr_open

    return pr_open(project_root, args.task, args.base, args.title, args.body_file, args.draft)


@_cli_errors(transition_exit=2)
def cmd_restack(args, project_root: Path) -> int:
    from pr_flow import restack

    return restack(project_root, args.pr)


@_cli_errors()
def cmd_rename(args, project_root: Path) -> int:
    task = ops.rename_task(
        _registry_path(project_root), project_root, args.id, args.name,
    )
    if args.json:
        print(json.dumps(task, indent=2))
    else:
        print(f'renamed {task["id"]} -> "{task["name"]}"')
    return 0


@_cli_errors()
def cmd_set_scope(args, project_root: Path) -> int:
    task = ops.set_scope(
        _registry_path(project_root),
        project_root,
        args.id,
        directories=args.scope_dirs,
        files=args.scope_files,
    )
    if args.json:
        print(json.dumps(task, indent=2))
    else:
        scope = task.get("scope") or {}
        flag = "yes" if task.get("preflight_required") else "no"
        print(
            f'set {task["id"]} scope -> dirs={scope.get("directories") or []} '
            f'files={scope.get("files") or []} (preflight_required={flag})'
        )
    return 0


@_cli_errors()
def cmd_set_preflight(args, project_root: Path) -> int:
    task = ops.set_preflight(
        _registry_path(project_root), project_root, args.id, args.mode,
    )
    if args.json:
        print(json.dumps(task, indent=2))
    else:
        flag = "yes" if task.get("preflight_required") else "no"
        print(f'set {task["id"]} preflight_required -> {flag} (mode={args.mode})')
    return 0


@_cli_errors()
def cmd_set_file(args, project_root: Path) -> int:
    task = ops.set_task_file(
        _registry_path(project_root), project_root, args.id, args.file,
        require_exists=args.require_exists,
    )
    if args.json:
        print(json.dumps(task, indent=2))
    else:
        print(f'set {task["id"]} file -> {task["file"]}')
    return 0


@_cli_errors()
def cmd_reconcile(args, project_root: Path) -> int:
    seeded = ops.reconcile_orphan_files(
        _registry_path(project_root), project_root,
    )
    if args.json:
        print(json.dumps({"seeded": seeded}, indent=2))
    else:
        if not seeded:
            print("reconcile: no orphan task files found")
        else:
            print(f"reconcile: seeded {len(seeded)} task(s) from disk")
            for tid in seeded:
                print(f"  + {tid}")
    return 0


def cmd_show(args, project_root: Path) -> int:
    try:
        registry = ops.load_registry(_registry_path(project_root))
        task = ops.find_task(registry, args.id)
    except FileNotFoundError:
        print(f"error: registry not found at {_registry_path(project_root)}", file=sys.stderr)
        return 1
    except ops.TaskNotFound as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(json.dumps(task, indent=2))
    return 0


# --- Specialist subcommand -------------------------------------------------

_VALID_SPECIALIST_NAME = re.compile(r"^[a-z][a-z0-9-]*$")


def _find_template(template_name: str, project_root: Path) -> Path:
    """Locate a template file. Tries forge-relative (framework dev),
    then project_root/templates/, then project_root/.claude/templates/.
    """
    here = Path(__file__).resolve()
    candidates = [
        here.parent.parent.parent / "templates" / template_name,
        project_root / "templates" / template_name,
        project_root / ".claude" / "templates" / template_name,
    ]
    for c in candidates:
        if c.exists():
            return c
    raise FileNotFoundError(
        f"template '{template_name}' not found; tried: "
        + ", ".join(str(c) for c in candidates)
    )


def _render_template(template: str, mapping: dict[str, str]) -> str:
    out = template
    for key, value in mapping.items():
        out = out.replace("{{" + key + "}}", value)
    return out


def cmd_agent_heartbeat(args, project_root: Path) -> int:
    """Report the freshest commit + checkpoint on a branch.

    Reads commit log via `git log` and emits human-readable (default) or JSON
    output. Designed for parents to poll background-agent worktree branches
    without reading the agent's JSONL transcript.

    Output JSON shape:
      {
        "branch": str,
        "head_sha": str,
        "head_subject": str,
        "head_age_seconds": int,
        "stale": bool,
        "stale_threshold_seconds": int,
        "latest_checkpoint": {
          "sha": str,
          "subject": str,
          "age_seconds": int,
        } | None
      }
    """
    branch = args.branch
    threshold = args.stale_threshold

    # Validate branch exists (refs/heads, refs/remotes, or detached SHA)
    check = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", branch],
        cwd=project_root, capture_output=True, text=True, check=False,
    )
    if check.returncode != 0:
        msg = f"error: unknown branch or ref: {branch}"
        if args.json:
            print(json.dumps({"error": msg, "branch": branch}))
        else:
            print(msg, file=sys.stderr)
        return 2

    # Head commit
    head = subprocess.run(
        ["git", "log", "-1", "--format=%H%x1f%ct%x1f%s", branch],
        cwd=project_root, capture_output=True, text=True, check=False,
    )
    if head.returncode != 0 or not head.stdout.strip():
        msg = f"error: failed to read commit log for {branch}"
        if args.json:
            print(json.dumps({"error": msg, "branch": branch}))
        else:
            print(msg, file=sys.stderr)
        return 2

    head_sha, head_ct, head_subject = head.stdout.strip().split("\x1f", 2)
    head_ct_i = int(head_ct)
    now = int(datetime.now(timezone.utc).timestamp())
    head_age = now - head_ct_i
    stale = head_age > threshold

    # Latest checkpoint commit (wip: or checkpoint:)
    checkpoint = subprocess.run(
        [
            "git", "log", "-1",
            "--grep=^(wip|checkpoint)(\\(.+\\))?:",
            "--extended-regexp",
            "--format=%H%x1f%ct%x1f%s",
            branch,
        ],
        cwd=project_root, capture_output=True, text=True, check=False,
    )

    latest_checkpoint: dict[str, object] | None = None
    if checkpoint.returncode == 0 and checkpoint.stdout.strip():
        c_sha, c_ct, c_subject = checkpoint.stdout.strip().split("\x1f", 2)
        latest_checkpoint = {
            "sha": c_sha,
            "subject": c_subject,
            "age_seconds": now - int(c_ct),
        }

    result = {
        "branch": branch,
        "head_sha": head_sha,
        "head_subject": head_subject,
        "head_age_seconds": head_age,
        "stale": stale,
        "stale_threshold_seconds": threshold,
        "latest_checkpoint": latest_checkpoint,
    }

    if args.json:
        print(json.dumps(result))
    else:
        flag = " [STALE]" if stale else ""
        print(f"branch: {branch}{flag}")
        print(f"head: {head_sha[:10]}  ({head_age}s ago)  {head_subject}")
        if latest_checkpoint:
            cp_sha = str(latest_checkpoint["sha"])[:10]
            cp_age = latest_checkpoint["age_seconds"]
            cp_subject = latest_checkpoint["subject"]
            print(f"checkpoint: {cp_sha}  ({cp_age}s ago)  {cp_subject}")
        else:
            print("checkpoint: (none — no wip:/checkpoint: commit found)")
    return 0


def cmd_preflight_enable_hook(args, project_root: Path) -> int:
    # Import lazily so forge.py works in projects that haven't installed preflight scripts.
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from preflight.hook_installer import install

    result = install(project_root, force=args.force)

    if args.json:
        payload = {
            "status": result.status,
            "hook": str(result.hook_path),
            "message": result.message,
        }
        if result.venv is not None:
            payload["venv"] = {
                "status": result.venv.status,
                "python": str(result.venv.python) if result.venv.python else None,
                "message": result.venv.message,
            }
        print(json.dumps(payload, indent=2))
    else:
        hook_marker = {
            "installed": "✓",
            "overwrote-forge": "↻",
            "skipped-foreign-hook": "⚠️",
        }.get(result.status, "?")
        print(f"{hook_marker} {result.message}")
        if result.venv is not None:
            venv_marker = {
                "created": "✓",
                "rebuilt": "↻",
                "present": "·",
                "deps-installed": "✓",
                "no-python": "❌",
                "venv-failed": "❌",
                "pip-failed": "⚠️",
                "import-failed": "❌",
            }.get(result.venv.status, "?")
            print(f"{venv_marker} {result.venv.message}")

    if result.status == "skipped-foreign-hook":
        return 2
    if result.venv is not None and result.venv.status in (
        "no-python",
        "venv-failed",
        "import-failed",
    ):
        return 2
    return 0


def cmd_preflight_disable_hook(args, project_root: Path) -> int:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from preflight.hook_installer import uninstall

    result = uninstall(project_root)
    if args.json:
        print(json.dumps({"status": result.status, "hook": str(result.hook_path), "message": result.message}, indent=2))
    else:
        marker = {"removed": "✓", "absent": "·", "skipped-foreign-hook": "⚠️"}.get(result.status, "?")
        print(f"{marker} {result.message}")
    return 0 if result.status != "skipped-foreign-hook" else 2


@_cli_errors()
def cmd_specialist_add(args, project_root: Path) -> int:
    name = args.name
    if not _VALID_SPECIALIST_NAME.match(name):
        print(
            f"error: name '{name}' invalid; must match [a-z][a-z0-9-]*",
            file=sys.stderr,
        )
        return 1

    export_rel = Path(args.export_path)
    export_path = (project_root / export_rel) if not export_rel.is_absolute() else export_rel

    agent_path = project_root / ".claude" / "agents" / "specialists" / f"{name}.md"

    if agent_path.exists():
        print(f"error: specialist '{name}' already exists at {agent_path}", file=sys.stderr)
        return 1
    if export_path.exists():
        print(f"error: export path already exists at {export_path}", file=sys.stderr)
        return 1

    agent_template = _find_template("specialist-agent.md", project_root).read_text()
    expert_template = _find_template("EXPERT.md", project_root).read_text()

    project_name = project_root.name
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    export_rel_str = str(export_rel)

    mapping_agent = {
        "NAME": name,
        "DOMAIN": args.domain,
        "EXPORT_PATH": export_rel_str,
    }
    mapping_expert = {
        "NAME": name,
        "DOMAIN": args.domain,
        "PROJECT": project_name,
        "TIMESTAMP": timestamp,
    }

    agent_content = _render_template(agent_template, mapping_agent)
    expert_content = _render_template(expert_template, mapping_expert)

    agent_path.parent.mkdir(parents=True, exist_ok=True)
    export_path.parent.mkdir(parents=True, exist_ok=True)
    agent_path.write_text(agent_content)
    export_path.write_text(expert_content)

    if args.json:
        print(json.dumps({
            "name": name,
            "agent": str(agent_path.relative_to(project_root)),
            "export": str(export_path.relative_to(project_root)),
        }, indent=2))
    else:
        print(f"created specialist '{name}'")
        print(f"  agent:  {agent_path.relative_to(project_root)}")
        print(f"  export: {export_path.relative_to(project_root)}")
        print(f"hint: reference @{name} in your CLAUDE.md so Claude knows to invoke it")
    return 0


def cmd_specialist_list(args, project_root: Path) -> int:
    specialists_dir = project_root / ".claude" / "agents" / "specialists"
    if not specialists_dir.exists():
        if args.json:
            print(json.dumps([]))
        else:
            print("(no specialists)")
        return 0
    items = sorted(p.stem for p in specialists_dir.glob("*.md"))
    if args.json:
        print(json.dumps(items, indent=2))
    else:
        if not items:
            print("(no specialists)")
        else:
            for n in items:
                print(n)
    return 0


# T1017: build output an unattended build clears without asking (`rm` asks).
CLEAN_DIRS = (".next", "test-results", "coverage", "playwright-report")


def cmd_docker_label(args, project_root: Path) -> int:
    import docker_clean
    try:
        print(docker_clean.label(Path(project_root), args.id))
    except (ValueError, OSError) as exc:
        print(f"forge docker label: {exc}", file=sys.stderr)
        return 1
    return 0


def cmd_docker_clean(args, project_root: Path) -> int:
    import docker_clean
    try:
        return docker_clean.clean(Path(project_root), args.id)
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        print(f"forge docker clean: {exc} (removal may be partial; run it again)", file=sys.stderr)
        return 1


def cmd_clean(args, project_root: Path) -> int:
    """Delete the CLEAN_DIRS folders directly inside each given folder (a path
    relative to the project root, no `..`, inside the root once resolved;
    default: the root). The folders are named by the command, never by the
    caller, so damage-control's read-only `.next/` rule is not in the way. A
    CLEAN_DIRS entry that is a symlink, a file or leads out of the root is
    refused. Any refusal deletes nothing."""
    def refuse(why: str) -> int:
        print(f"forge clean: deleted nothing: {why}", file=sys.stderr)
        return 1

    if args.project_root is not None:
        return refuse("run it from the project, without --project-root")
    root = Path(project_root).resolve()
    if args.scratch:
        return _clean_scratch(args.dirs, root, refuse)
    doomed = []
    for raw in args.dirs or ["."]:
        rel = Path(raw)
        if rel.is_absolute() or ".." in rel.parts:
            return refuse(f"{raw!r}: give a folder as a path relative to the project root, without `..`")
        if rel.name in CLEAN_DIRS:
            return refuse(f"{raw!r}: give the folder that holds it (`forge clean {rel.parent}`)")
        real = (root / rel).resolve()
        if not real.is_relative_to(root):
            return refuse(f"{raw!r} leads out of the project")
        # damage-control's protected folders in a project (.claude/, .git/,
        # docs/tasks/, security/ …): never reached into, whatever they hold.
        # Judged on the resolved path without case (a link, `DOCS/` on macOS).
        parts = [p.casefold() for p in real.relative_to(root).parts]
        if any(p.startswith(".") or p == "node_modules" for p in parts) or parts[:1] in (["docs"], ["security"]):
            return refuse(f"{raw!r} is or is inside a dot-folder, node_modules, docs/ or security/")
        for name in CLEAN_DIRS:
            full = root / rel / name
            if full.is_symlink():
                return refuse(f"{full.relative_to(root)} is a symlink")
            if not full.exists():
                continue
            if not full.is_dir() or not full.resolve().is_relative_to(root):
                return refuse(f"{full.relative_to(root)} is not a folder inside the project")
            # A folder with these names can be source (`src/coverage/` in an
            # insurance app): build output is never tracked.
            tracked = subprocess.run(["git", "ls-files", "-z", "--", str(full.relative_to(root))],
                                     cwd=root, capture_output=True, text=True)
            if tracked.returncode == 0 and tracked.stdout:
                return refuse(f"git tracks files in {full.relative_to(root)}: it is not build output")
            doomed.append(full)
    import shutil

    for full in doomed:
        try:
            shutil.rmtree(full)  # removes links inside, never follows them
        except OSError as exc:
            print(f"forge clean: stopped at {full.relative_to(root)}: {exc}", file=sys.stderr)
            return 1
        print(f"removed {full.relative_to(root)}")
    if not doomed:
        print("nothing to remove")
    return 0


# rules/coding-style.md's code extensions: what a throwaway probe is written in.
SCRATCH_SUFFIXES = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".py", ".go", ".rb", ".java", ".kt", ".cs",
                    ".php", ".rs", ".swift", ".dart"}


def _clean_scratch(paths: list[str], root: Path, refuse) -> int:
    """T1018: delete throwaway files the agent wrote (`tests/envprobe.test.ts`)
    without `rm`. Each must be a source or test file (SCRATCH_SUFFIXES: never
    a key, dump or data file), or the root's AGENTS.md (T1027), inside the
    root, not a symlink,
    outside every dot-folder (.git, .claude, .env*), node_modules,
    docs/tasks and security (damage-control's no-delete folders), and one
    git lists as untracked and not ignored, so nothing tracked or gitignored
    (`.env.local`) is ever removed. All are checked before any is deleted."""
    if not paths:
        return refuse("name the files: `forge clean --scratch <path>...`")
    doomed = []
    for raw in paths:
        rel = Path(raw)
        if rel.is_absolute() or ".." in rel.parts:
            return refuse(f"{raw!r}: give a file as a path relative to the project root, without `..`")
        full = root / rel
        if full.is_symlink():
            return refuse(f"{raw!r} is a symlink")
        real = full.resolve()
        if not real.is_relative_to(root) or real == root:
            return refuse(f"{raw!r} leads out of the project")
        # Judged on the resolved path without case (a linked folder, `.Claude/` on macOS).
        parts = [p.casefold() for p in real.relative_to(root).parts]
        if any(p.startswith(".") or p == "node_modules" for p in parts) \
                or parts[:2] == ["docs", "tasks"] or parts[:1] == ["security"]:
            return refuse(f"{raw!r} is or is inside a dot-folder, node_modules, docs/tasks/ or security/")
        if not real.is_file():
            return refuse(f"{raw!r} is not a regular file")
        # A probe is code. An untracked key, dump, state or data file nobody
        # gitignored yet (server.key, dump.sql, *.tfstate) is not scratch.
        # T1027: and the AGENTS.md a tool writes into the project root unasked
        # (Next 16 on dev start), still only while git lists it as untracked.
        if real.suffix.casefold() not in SCRATCH_SUFFIXES and parts != ["agents.md"]:
            return refuse(f"{raw!r}: only a source or test file ({', '.join(sorted(SCRATCH_SUFFIXES))}) is scratch; "
                          "write other probes in the session scratchpad")
        rel_real = real.relative_to(root).as_posix()
        # The one positive test: git names it as untracked and not ignored. A git
        # failure (not a repo) refuses: it proves nothing.
        listed = subprocess.run(["git", "ls-files", "--others", "--exclude-standard", "-z", "--", rel_real],
                                cwd=root, capture_output=True, text=True)
        if listed.returncode or listed.stdout.split("\0")[:-1] != [rel_real]:
            return refuse(f"{raw!r} is tracked or gitignored: only an untracked file the run wrote is scratch")
        if real not in doomed:  # `a.ts ./a.ts` names one file
            doomed.append(real)
    for real in doomed:
        try:
            real.unlink()
        except OSError as exc:
            print(f"forge clean: stopped at {real.relative_to(root)}: {exc}", file=sys.stderr)
            return 1
        print(f"removed {real.relative_to(root)}")
    return 0


def cmd_version(args, project_root: Path) -> int:
    """Print the framework version from the repo-root VERSION file.

    Older consumer installs (pre-4.2) won't have a VERSION file yet — that's
    not an error, just print an explanatory placeholder.
    """
    version_file = Path(__file__).resolve().parent.parent.parent / "VERSION"
    if version_file.exists():
        print(version_file.read_text().strip())
    else:
        print("unknown (VERSION file not found — pre-4.2 install?)")
    return 0


@_cli_errors()
def cmd_memory_reindex(args, project_root: Path) -> int:
    """Regenerate docs/project-memory/index.md from the entry files."""
    import memory_index

    counts = memory_index.reindex(project_root)
    dated = counts.pop("dated")
    total = sum(counts.values())
    detail = ", ".join(f"{k}s={v}" for k, v in counts.items())
    print(f"index.md rebuilt: {total} entries ({detail})")
    if dated:
        print(f"added a **Date:** line to {dated} undated entr{'y' if dated == 1 else 'ies'} "
              "(first git appearance, else today) — every entry must carry a date")
    return 0


def cmd_damage_control_review(args, project_root: Path) -> int:
    """T1008: damage-control's logged asks, grouped by shape."""
    import damage_control_rules

    print(damage_control_rules.review(project_root))
    return 0


def cmd_damage_control_approve(args, project_root: Path) -> int:
    """T1008: approve logged shapes, from a person's own terminal."""
    import damage_control_rules

    return damage_control_rules.approve(project_root, args.rows, args.all,
                                        sys.stdin.isatty() and sys.stdout.isatty())


def cmd_damage_control_categories(args, project_root: Path) -> int:
    """T1055: show or set the owner's damage-control categories."""
    import damage_control_rules

    if not args.set and not args.recommended:
        print(damage_control_rules.show_categories(project_root))
        return 0
    return damage_control_rules.set_categories(project_root, args.set or [], args.recommended,
                                               sys.stdin.isatty() and sys.stdout.isatty())


def cmd_doctor(args, project_root: Path) -> int:
    """Read-only install health check — see scripts/forge/doctor.py."""
    import doctor
    if getattr(args, "status", False):
        import audit_status
        return audit_status.main(["--project-root", str(project_root)] + (["--json"] if args.json else []))

    if args.banner:
        return doctor.run_banner(project_root)
    if args.all is not None:
        return doctor.run_all(project_root, args.all, as_json=args.json)
    return doctor.run(project_root, as_json=args.json)


# --- Argparse wiring -------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="forge",
        description="Claude Forge CLI — atomic task state operations.",
    )
    p.add_argument(
        "--project-root", type=Path, default=None,
        help="Override project root detection (mostly for testing)."
    )

    sub = p.add_subparsers(dest="group", required=True)

    # task
    task = sub.add_parser("task", help="Task operations").add_subparsers(
        dest="action", required=True
    )

    a = task.add_parser("add", help="Add a new task to the registry")
    a.add_argument("id", help="Task ID, e.g. T015")
    a.add_argument("--epic", required=True, help="Epic ID, e.g. E01")
    a.add_argument("--name", required=True, help="Task name (one line)")
    a.add_argument("--deps", help="Comma-separated dependency task IDs")
    a.add_argument("--scope-dirs", help="Comma-separated directories the task touches")
    a.add_argument("--scope-files", help="Comma-separated specific files the task touches")
    a.add_argument("--file", help="Relative path to the task markdown file")
    a.add_argument("--priority", type=int, default=1, help="Priority (lower = higher)")
    a.add_argument("--category", default="", help="Category: a code (A-T), or decision:<type> for a question the loop must not build")
    a.add_argument(
        "--preflight",
        choices=["auto", "required", "skip"],
        default="auto",
        help=(
            "Whether the pre-push hook should run /preflight-ci for this task. "
            "auto (default) = required iff scope-dirs/files touch non-doc paths."
        ),
    )
    a.add_argument(
        "--no-file",
        action="store_true",
        help=(
            "Skip creating the task body file at docs/epics/<epic>-*/tasks/<id>-<slug>.md. "
            "Default behavior is to create it. Use this flag when adding a registry entry "
            "for an existing file or for test fixtures."
        ),
    )
    a.add_argument(
        "--isa",
        action="store_true",
        help=(
            "Also scaffold a per-task ISA at docs/tasks/<id>/ISA.md from "
            "templates/isa.md. Legacy and opt-in: acceptance criteria and checks belong in the task body."
        ),
    )
    a.add_argument(
        "--allow-missing-epic",
        action="store_true",
        help=(
            "Permit adding a task whose epic is not yet in the registry. Off by "
            "default — a missing epic orphans the task and produces a blocking, "
            "non-auto-fixable consistency finding. Create the epic first with "
            "`forge epic add`. Use this only for staged imports or test fixtures."
        ),
    )
    a.add_argument("--json", action="store_true")
    a.set_defaults(func=cmd_add)

    rf = task.add_parser(
        "reconcile-files",
        help=(
            "Create stub body files for registry-tracked tasks that have no .md "
            "file on disk. Dry-run by default; pass --apply to actually create."
        ),
    )
    rf.add_argument(
        "--apply",
        action="store_true",
        help="Create the stub files. Without this flag, prints what WOULD be created.",
    )
    rf.add_argument("--json", action="store_true")
    rf.set_defaults(func=cmd_reconcile_files)

    L = task.add_parser("lock", help="Lock task and set status=in_progress")
    L.add_argument("id")
    L.add_argument("--session", required=True, help="Session ID for the lock")
    L.add_argument("--json", action="store_true")
    L.set_defaults(func=cmd_lock)

    U = task.add_parser("unlock", help="Clear lock; default new status=continuation")
    U.add_argument("id")
    U.add_argument(
        "--to-status", default="continuation",
        choices=["continuation", "ready", "in_progress"],
        help="Status after unlock (default: continuation)",
    )
    U.add_argument("--json", action="store_true")
    U.set_defaults(func=cmd_unlock)

    C = task.add_parser("complete", help="Mark task completed and unblock dependents")
    C.add_argument("id")
    C.add_argument("--json", action="store_true")
    C.set_defaults(func=cmd_complete)

    P = task.add_parser("pr", help="Transition in_progress -> pr_pending and unblock dependents")
    P.add_argument("id")
    P.add_argument("--json", action="store_true")
    P.set_defaults(func=cmd_pr)

    S = task.add_parser("status", help="Generic status transition (with legality check)")
    S.add_argument("id")
    S.add_argument("new_status", help="Target status")
    S.add_argument("--json", action="store_true")
    S.set_defaults(func=cmd_status)

    ls = task.add_parser("ls", help="List tasks (read-only)")
    ls.add_argument(
        "--all",
        action="store_true",
        help="Include tasks in backlog epics, and decision tickets in --ready (both hidden by default).",
    )
    ls.add_argument("--ready", action="store_true")
    ls.add_argument("--pending", action="store_true")
    ls.add_argument("--in-progress", dest="in_progress", action="store_true")
    ls.add_argument("--pr-pending", dest="pr_pending", action="store_true")
    ls.add_argument("--completed", action="store_true")
    ls.add_argument("--continuation", action="store_true")
    ls.add_argument("--status", help="Filter by status; comma-separated for several (ready,pending)")
    ls.add_argument("--epic", help="Filter by epic ID")
    ls.add_argument("--locked", action="store_true", help="Only locked tasks")
    ls.add_argument("--json", action="store_true")
    ls.set_defaults(func=cmd_ls)

    bt = task.add_parser(
        "batch",
        help=(
            "What /run-epic --parallel may dispatch together (read-only): the "
            "primary task plus scope-disjoint tasks whose dependencies are all "
            "completed (merged), at most one migration task per batch."
        ),
    )
    bt.add_argument("--epic", required=True, help="Epic ID, e.g. E01")
    bt.add_argument("--max-agents", dest="max_agents", type=int, default=3)
    bt.add_argument("--json", action="store_true")
    bt.set_defaults(func=cmd_batch)

    mv = task.add_parser(
        "move",
        help=(
            "Reassign a task to a different epic. Moves the body file and "
            "rewrites its `epic:` frontmatter so discovery and the consistency "
            "checker stay in sync. Refuses a locked task."
        ),
    )
    mv.add_argument("id", help="Task ID, e.g. T042")
    mv.add_argument("--epic", required=True, help="Target epic ID, e.g. E99")
    mv.add_argument("--json", action="store_true")
    mv.set_defaults(func=cmd_task_move)

    sd = task.add_parser(
        "set-deps",
        help=(
            "Replace a task's dependency list. Refuses cycles, unknown ids, a "
            "locked task and a terminal task. Reconciles status both ways: an "
            "unmet dep returns a ready task to pending; removing the last "
            "unmet dep promotes a pending task to ready."
        ),
    )
    sd.add_argument("id", help="Task ID, e.g. T042")
    sd.add_argument(
        "--deps", default="",
        help="Comma-separated task IDs. Empty string clears all dependencies.",
    )
    sd.add_argument("--json", action="store_true")
    sd.set_defaults(func=cmd_task_set_deps)

    sh = task.add_parser("show", help="Show full registry entry for a task")
    sh.add_argument("id")
    sh.set_defaults(func=cmd_show)

    rn = task.add_parser(
        "rename",
        help="Rename a task (atomic update of registry name + frontmatter name)",
    )
    rn.add_argument("id", help="Task ID, e.g. T015")
    rn.add_argument("name", help="New task name (one line)")
    rn.add_argument("--json", action="store_true")
    rn.set_defaults(func=cmd_rename)

    spf = task.add_parser(
        "set-preflight",
        help=(
            "Retune a task's preflight_required flag after creation "
            "(auto re-derives from scope; required/skip force it)"
        ),
    )
    spf.add_argument("id", help="Task ID, e.g. T015")
    spf.add_argument(
        "mode",
        choices=("auto", "required", "skip"),
        help="auto: re-derive from scope | required: force on | skip: force off",
    )
    spf.add_argument("--json", action="store_true")
    spf.set_defaults(func=cmd_set_preflight)

    ssc = task.add_parser(
        "set-scope",
        help=(
            "Retune a task's scope after creation (re-derives preflight_required; "
            "omitted half is left untouched, empty string clears it)"
        ),
    )
    ssc.add_argument("id", help="Task ID, e.g. T015")
    ssc.add_argument("--scope-dirs", help="Comma-separated directories the task touches")
    ssc.add_argument("--scope-files", help="Comma-separated specific files the task touches")
    ssc.add_argument("--json", action="store_true")
    ssc.set_defaults(func=cmd_set_scope)

    sf = task.add_parser(
        "set-file",
        help="Record (or update) the registry's file: field for a task",
    )
    sf.add_argument("id", help="Task ID, e.g. T015")
    sf.add_argument("--file", required=True, help="Relative path to the task markdown file")
    sf.add_argument(
        "--require-exists", action="store_true",
        help="Fail if the target file does not exist on disk",
    )
    sf.add_argument("--json", action="store_true")
    sf.set_defaults(func=cmd_set_file)

    rc = task.add_parser(
        "reconcile-from-files",
        help=(
            "Seed registry entries from orphan task files on disk "
            "(v2 -> v3 migration recovery). Idempotent."
        ),
    )
    rc.add_argument("--json", action="store_true")
    rc.set_defaults(func=cmd_reconcile)

    # epic
    epic = sub.add_parser("epic", help="Epic operations").add_subparsers(
        dest="action", required=True
    )

    ea = epic.add_parser(
        "add",
        help=(
            "Create an epic: registry entry + docs/epics/<id>-<slug>/ dir and "
            "body file. The sanctioned path for epic creation — `task add` "
            "requires the epic to exist first."
        ),
    )
    ea.add_argument("id", help="Epic ID, e.g. E14")
    ea.add_argument("--name", required=True, help="Epic name (one line)")
    ea.add_argument("--description", default="", help="One-paragraph epic summary")
    ea.add_argument("--deps", help="Comma-separated dependency epic IDs")
    ea.add_argument(
        "--priority", type=int, default=None,
        help="Priority (lower = higher). Default: 1, or 99 for --status backlog "
             "so a promoted backlog does not jump ahead of the roadmap.",
    )
    ea.add_argument("--category", default="", help="Category code (A-T)")
    ea.add_argument(
        "--status",
        choices=["pending", "in_progress", "backlog", "completed"],
        default="pending",
        help="Initial epic status (default: pending). `backlog` parks the "
             "epic's tasks out of the ready queue until you promote it.",
    )
    ea.add_argument(
        "--no-file",
        action="store_true",
        help="Skip creating the on-disk epic dir/body file; registry entry only.",
    )
    ea.add_argument("--json", action="store_true")
    ea.set_defaults(func=cmd_epic_add)

    ec = epic.add_parser(
        "complete",
        help=(
            "Transition an epic's registry status to completed. Refuses unless "
            "every task under it is terminal (completed/superseded/closed). "
            "Registry-only — the epic file header is reconciled by "
            "forge doctor --status."
        ),
    )
    ec.add_argument("id", help="Epic ID, e.g. E33")
    ec.add_argument("--json", action="store_true")
    ec.set_defaults(func=cmd_epic_complete)

    es = epic.add_parser(
        "status",
        help=(
            "Move an epic between pending / in_progress / backlog. `backlog` "
            "defers all its tasks out of the ready queue; promoting it back "
            "returns them in one command. Use `epic complete` to complete one."
        ),
    )
    es.add_argument("id", help="Epic ID, e.g. E99")
    es.add_argument("status", choices=["pending", "in_progress", "backlog"])
    es.add_argument("--json", action="store_true")
    es.set_defaults(func=cmd_epic_status)

    esp = epic.add_parser(
        "set-priority",
        help=(
            "Set an epic's priority (lower = higher). Epic priority is the "
            "primary sort key for `task ls`, so this is how you reorder the "
            "queue without hand-editing the registry."
        ),
    )
    esp.add_argument("id", help="Epic ID, e.g. E99")
    esp.add_argument("priority", type=int, help="Priority, >= 1 (lower = higher)")
    esp.add_argument("--json", action="store_true")
    esp.set_defaults(func=cmd_epic_set_priority)

    # agent
    agent = sub.add_parser(
        "agent", help="Background-agent operations (heartbeat, etc.)"
    ).add_subparsers(dest="action", required=True)

    hb = agent.add_parser(
        "heartbeat",
        help=(
            "Report the freshest commit + checkpoint on a branch. Used by "
            "parent sessions to poll background-agent worktree progress "
            "without tailing the agent's transcript."
        ),
    )
    hb.add_argument(
        "branch",
        help="Branch name (or any ref) the background agent is committing to",
    )
    hb.add_argument(
        "--stale-threshold", type=int, default=300,
        help="Seconds after which the head commit is flagged STALE (default 300)",
    )
    hb.add_argument("--json", action="store_true")
    hb.set_defaults(func=cmd_agent_heartbeat)

    # preflight
    pf = sub.add_parser(
        "preflight", help="Pre-push hook installer for /preflight-ci"
    ).add_subparsers(dest="action", required=True)

    pf_enable = pf.add_parser(
        "enable-git-hook",
        help="Install the pre-push hook that runs /preflight-ci when locked tasks require it",
    )
    pf_enable.add_argument(
        "--force",
        action="store_true",
        help="Overwrite an existing non-Forge pre-push hook (default refuses)",
    )
    pf_enable.add_argument("--json", action="store_true")
    pf_enable.set_defaults(func=cmd_preflight_enable_hook)

    pf_disable = pf.add_parser(
        "disable-git-hook",
        help="Remove the Forge pre-push hook (idempotent; only removes if Forge-owned)",
    )
    pf_disable.add_argument("--json", action="store_true")
    pf_disable.set_defaults(func=cmd_preflight_disable_hook)

    # specialist
    spec = sub.add_parser(
        "specialist", help="Project specialist agent operations"
    ).add_subparsers(dest="action", required=True)

    spec_add = spec.add_parser(
        "add", help="Scaffold a new specialist agent + paired EXPERT.md skeleton"
    )
    spec_add.add_argument("name", help="Specialist name (e.g. gateway-expert)")
    spec_add.add_argument(
        "--domain", required=True,
        help="Short description of the domain (e.g. 'API gateway — routing, auth, rate limiting')"
    )
    spec_add.add_argument(
        "--export-path", default="EXPERT.md",
        help="Path for EXPERT.md (relative to project root). Default: EXPERT.md"
    )
    spec_add.add_argument("--json", action="store_true")
    spec_add.set_defaults(func=cmd_specialist_add)

    spec_list = spec.add_parser("list", help="List specialists in this project")
    spec_list.add_argument("--json", action="store_true")
    spec_list.set_defaults(func=cmd_specialist_list)

    # version — print the framework version from the repo-root VERSION file
    ver = sub.add_parser(
        "version",
        help="Print the installed framework version",
    )
    ver.set_defaults(func=cmd_version)

    # clean — delete build output without `rm` (T1017)
    cln = sub.add_parser(
        "clean",
        help=(f"Delete the build-output folders ({', '.join(CLEAN_DIRS)}) directly inside the project "
              "root, or inside each folder given; refuses an absolute path, `..`, a symlink or a way out of the root"),
    )
    cln.add_argument("dirs", nargs="*", help="Folders holding build output, relative to the project root, "
                     "e.g. apps/web (default: the root); with --scratch, the files to delete")
    cln.add_argument("--scratch", action="store_true",
                     help="T1018: delete the given throwaway files instead (a probe test the agent wrote): "
                          "only untracked, not gitignored source or test files (or the root AGENTS.md a tool wrote) inside the root, outside dot-folders, "
                          "node_modules and docs/tasks; any refusal deletes nothing")
    cln.set_defaults(func=cmd_clean)

    # docker — tag and remove what a session made to test one task (T1034)
    dk = sub.add_parser("docker", help="Name the Docker things made to test a task; completing it removes them")
    dks = dk.add_subparsers(dest="docker_action", required=True)
    dkl = dks.add_parser("label", help="Print the task's name prefix (--name, -t, volume names, compose -p) and arm its cleanup")
    dkl.add_argument("id", help="Task ID, e.g. T101")
    dkl.set_defaults(func=cmd_docker_label)
    dkc = dks.add_parser("clean", help="Remove the containers, volumes, networks and images named with the "
                         "task's prefix now (task completion does this itself); nothing else")
    dkc.add_argument("id", help="Task ID, e.g. T101")
    dkc.set_defaults(func=cmd_docker_clean)

    # merge-tier — who may merge this branch (create-pr/GATES.md → Merge tier)
    mt = sub.add_parser(
        "merge-tier",
        help=("Merge tier of the current branch from its changed paths and its ticket: "
              "1 merge on green, 2 second review pass first, 3 wait for a person (read-only)"),
    )
    mt.add_argument("--base", required=True, help="Target branch, e.g. main")
    mt.add_argument("--task", help="Task ID whose category and name also count, e.g. T042")
    mt.add_argument("--json", action="store_true")
    mt.set_defaults(func=cmd_merge_tier)

    # merge — merge a tier 1 or 2 PR in an unattended run (create-pr/GATES.md)
    mg = sub.add_parser(
        "merge",
        help=("Merge a PR the merge tier allows: recomputes the tier from the PR head's diff, needs every "
              "check on the head green and the head reviewed ('Review: clean at <sha>', tier 2 also "
              "'Second review: clean at <sha>' in the PR body); tier 3 is refused"),
    )
    mg.add_argument("pr", help="PR number")
    which = mg.add_mutually_exclusive_group(required=True)
    which.add_argument("--task", help="Task ID whose category and name also count, e.g. T042")
    which.add_argument("--closing", action="store_true",
                       help="T1064: a run's closing PR, from a chore/run-close branch, which names no ticket; "
                            "every other check is the same")
    mg.add_argument("--base", required=True, help="Target branch the PR merges into, e.g. main")
    mg.set_defaults(func=cmd_merge)

    # pr open / restack — the routine PR steps, one command each (T1024)
    pr = sub.add_parser("pr", help="Pull-request steps of a run (the push gate denies the hand-written forms)")
    pr_sub = pr.add_subparsers(dest="action", required=True)
    po = pr_sub.add_parser(
        "open",
        help=("Push the current ticket branch to origin if needed, check origin holds its head, open its PR "
              "(or find the open one) and record `forge task pr`; prints the PR URL and head"),
    )
    po.add_argument("task", nargs="?", help="Task ID in the title or branch, e.g. T042 (moved to pr_pending)")
    po.add_argument("--base", required=True, help="Target branch, e.g. main or the ticket branch below it")
    po.add_argument("--title", required=True)
    po.add_argument("--body-file", required=True, help="An .md file in the temp folder")
    po.add_argument("--draft", action="store_true", help="Open it as a draft")
    po.set_defaults(func=cmd_pr_open)
    rs = sub.add_parser(
        "restack",
        help=("After a PR merged: retarget the PRs based on its branch, rebase them and the PRs stacked on "
              "them, force-push each with a lease on the commit origin holds, delete the merged branch, "
              "complete its ticket (forge merge runs it itself)"),
    )
    rs.add_argument("pr", help="The merged PR's number")
    rs.set_defaults(func=cmd_restack)

    # memory — deterministic project-memory maintenance
    mem = sub.add_parser("memory", help="Project-memory maintenance (reindex)")
    mem_sub = mem.add_subparsers(dest="action", required=True)
    mem_re = mem_sub.add_parser(
        "reindex",
        help="Regenerate docs/project-memory/index.md from bugs/decisions/patterns",
        description=(
            "The index is a catalog derived from the entry files, so this is "
            "idempotent and safe to run any time. Fixes the v2 fossil index "
            "whose counts read zero while entries exist."
        ),
    )
    mem_re.set_defaults(func=cmd_memory_reindex)

    # damage-control — review logged asks and approve routine shapes (T1008)
    dcg = sub.add_parser("damage-control", help="Review damage-control's logged asks; approve routine shapes")
    dc_sub = dcg.add_subparsers(dest="action", required=True)
    dc_sub.add_parser("review", help="Group the ask log by command shape, most frequent first"
                      ).set_defaults(func=cmd_damage_control_review)
    dca = dc_sub.add_parser(
        "approve", help="Approve shapes from `review` (a person, in their own terminal)",
        description=("Writes the chosen shapes to .claude/hooks/damage-control/approved.local.json "
                     "after you type yes; each then runs without asking. A pipe into a shell or "
                     "runner, a delete outside the project, ~/.ssh, a .env file and hidden code "
                     "can never be approved."))
    dca.add_argument("rows", nargs="*", type=int, help="row numbers from review")
    dca.add_argument("--all", action="store_true", help="every row that can be approved")
    dca.set_defaults(func=cmd_damage_control_approve)
    dcc = dc_sub.add_parser(
        "categories", help="Show or set which categories of ask run unprompted (T1055; allow needs your own terminal)",
        description=("Each damage-control ask belongs to a category: read, write, tests, tools, git, network. "
                     "allow lets that category's asks run; ask keeps them. Destructive commands always ask or "
                     "block. Letting a category run needs a terminal and a typed yes (T1077); setting one to "
                     "ask does not. Writes .claude/hooks/damage-control/categories.json, which a refresh keeps."))
    dcc.add_argument("--set", nargs="+", metavar="CATEGORY=allow|ask", help="e.g. read=allow network=ask")
    dcc.add_argument("--recommended", action="store_true",
                     help="read, write, tests, tools, git: allow; network: ask (then --set adjusts)")
    dcc.set_defaults(func=cmd_damage_control_categories)

    # doctor — read-only install health check
    doc = sub.add_parser(
        "doctor",
        help="Read-only install health check (version, orphans, registry, hook wiring)",
        description=(
            "Report the health of this Forge Flow install: installed version, "
            "retired paths (cut-paths.txt) still on disk, task-registry "
            "consistency, and hook wiring. Read-only and offline — reports, "
            "never mutates. Exit 0 healthy, 1 findings, 2 no install found."
        ),
    )
    doc.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    doc.add_argument("--all", type=Path, default=None, metavar="DIR",
                      help="fleet sweep: discover installs under DIR and print one summary "
                           "row per install (depth-bounded, immediate + one level of children)")
    doc.add_argument("--banner", action="store_true",
                      help="SessionStart banner: cheap version+orphans check, silent when "
                           "healthy, one line when not, always exits 0")
    doc.add_argument("--status", action="store_true",
                      help="task-status audit: task files, epic counters/rows/headers and "
                           "missing body files vs the registry (read-only; was /audit-task-status)")
    doc.set_defaults(func=cmd_doctor)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    project_root = get_project_root(args.project_root)
    return args.func(args, project_root)


if __name__ == "__main__":
    sys.exit(main())
