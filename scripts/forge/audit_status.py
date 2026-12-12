#!/usr/bin/env python3
"""Audit Forge Flow task-status alignment across the three layers.

Run as `forge doctor --status`. The registry (docs/tasks/registry.json) is the
source of truth: reconcile every other layer TO it, never the reverse (a
registry status that contradicts a merged PR is a `forge task` transition, not
a doc edit). READ-ONLY — it detects drift; it never edits anything.

How to fix what it reports:
  - task-file frontmatter: `consistency-banner.py --fix` auto-corrects it.
  - epic files (human prose): edit by hand — rewrite the counter line, fix the
    status token of rows that exist (find the Status column by header), and the
    `**Status:**` header of an all-terminal epic. Do not backfill missing rows;
    epics may list only headline tasks.
  - missing body files: `forge task reconcile-files` (dry run), then `--apply`.
Treat findings as candidates: spot-check each against the registry and file.

Reports:
  1. task-file frontmatter `status:` that disagrees with the registry
  2. epic-file per-task table rows whose status disagrees with the registry
  3. epic-file progress counters vs the registry's completed/total per epic
  4. registry tasks with no body file on disk (registry-health, not a status bug)

Exit code: 0 if no status mismatches (layers agree); 1 if any mismatch found.
Counter staleness and missing-body-files are reported but do NOT fail the exit
code on their own — run with --strict to also fail on those.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path


def find_project_root(start: Path) -> Path:
    """Walk up for docs/tasks/registry.json — the unambiguous project marker."""
    for p in [start, *start.parents]:
        if (p / "docs" / "tasks" / "registry.json").exists():
            return p
    raise SystemExit("error: could not find docs/tasks/registry.json above cwd")


def load_registry(root: Path) -> list[dict]:
    reg = root / "docs" / "tasks" / "registry.json"
    if not reg.exists():
        # Clean exit instead of a raw FileNotFoundError traceback — covers an
        # explicit --project-root that points at a non-Forge tree.
        raise SystemExit(f"error: no task registry at {reg}")
    raw = json.loads(reg.read_text())
    return raw["tasks"] if isinstance(raw, dict) else raw


# Match a task id at a token boundary. Forge IDs take several suffix shapes,
# all of which are DISTINCT registry entries (so the glob index must key on the
# full id, not a truncated prefix):
#   T123              base
#   T123a             letter sub-task
#   T412e-N4          "-N#" review-round suffix
#   T412g-1, T414a-3  "-#" split suffix   ← earlier regex missed these, so
#                     `T412g-1` indexed under `T412g` and its body file was
#                     falsely reported missing.
_TASK_ID = r"T\d+[a-z]?(?:-N?\d+)?"

# The Forge task-state enum. Epic tables put the status in a column whose
# POSITION varies by epic (5-col vs 6-col layouts exist), so we identify the
# status cell by its VALUE, not its position. Order longest-first isn't needed
# since we match whole cells.
_VALID_STATUSES = {
    "pending",
    "ready",
    "in_progress",
    "pr_pending",
    "completed",
    "continuation",
    "closed",
    "superseded",
}


def resolve_body_file(root: Path, task: dict, glob_index: dict[str, list[Path]]) -> Path | None:
    """Find a task's body file. The registry `file` field is authoritative — it
    points at the real path wherever it lives (docs/epics/**/tasks/, the
    docs/tasks/orphan/ dir, etc.). Earlier this script only globbed
    docs/epics/**/tasks/ and so falsely reported orphan-dir tasks (T110-T114…)
    and suffixed IDs (T247e1…) as "missing". Resolution order:
      1. registry `file` field, resolved against project root → if it exists, use it.
      2. fall back to a glob index over the whole docs/ tree (for tasks whose
         `file` field is null — `forge task add` without --isa never sets it).
    Returns None only when neither resolves (a genuinely missing body file).
    """
    fld = task.get("file")
    if fld:
        p = (root / fld) if not Path(fld).is_absolute() else Path(fld)
        if p.exists():
            return p
        # file field set but path missing — fall through to glob, then report.
    hits = glob_index.get(task["id"])
    return hits[0] if hits else None


# A real task BODY file lives in one of these location shapes. Files matching a
# `T###-…md` name elsewhere (docs/debug/, docs/processed/, planning notes) are
# NOT body files and must not shadow the real one — that collision falsely
# flipped T475 (a docs/debug/ triage doc, status: draft) over its real body
# file (status: completed).
_BODY_DIR_HINTS = ("/tasks/", "/orphan/")
# id-then-boundary: the id is followed by `-` (slug separator) or end-of-stem.
# Critically the boundary is OUTSIDE the captured id and the id pattern now
# includes `-#`/`-N#` suffixes, so `T412g-1` captures fully (not as `T412g`).
_BODY_NAME = re.compile(rf"^({_TASK_ID})(?:-|\.md$)")


# Progress-counter idioms, in the order they are tried. Epic files are
# human-authored prose and each project settles on its own phrasing, so a
# single pattern silently checks nothing everywhere it does not match -- and
# reports a tick while doing it. Observed live in a consumer: every epic wrote
# `**Status:** in_progress -- 23/50 tasks completed`, which the lone
# `N total ... M completed` pattern never matched, so section [3] passed
# vacuously for the whole repo while E01's counter had drifted to 23/50
# against a registry saying 32/56.
_COUNTER_PATTERNS = (
    # "**Tasks:** 19 total — 14 completed"
    re.compile(r"(?P<total>\d+)\s+total\b[^\d\n]{0,60}?(?P<completed>\d+)\s+completed", re.I),
    # "**Status:** in_progress — 12/26 tasks completed"
    re.compile(r"(?P<completed>\d+)\s*/\s*(?P<total>\d+)\s+tasks?\s+completed", re.I),
    # "14 of 19 tasks completed"
    re.compile(r"(?P<completed>\d+)\s+of\s+(?P<total>\d+)\s+tasks?\s+completed", re.I),
    # "completed: 14 / 19"
    re.compile(r"completed\s*[:=]\s*(?P<completed>\d+)\s*/\s*(?P<total>\d+)", re.I),
)

# Lines that carry a counter. Restricting to these keeps a number in a progress
# log entry ("14 of 19 tasks completed in the first pass") from being read as
# the epic's current claim.
_COUNTER_LINE = re.compile(r"^\s*(?:\*\*)?(?:status|tasks|progress)\b", re.I)


def parse_counter_claim(text: str) -> dict | None:
    """Return {'completed': int, 'total': int} claimed by the epic file, or None.

    Header-style lines are tried first so the claim comes from the file's
    counter rather than from prose that happens to contain two numbers. The
    whole-text fallback preserves the original behaviour for epic files whose
    counter does not sit on a `**Status:**`/`**Tasks:**`/`**Progress:**` line.
    """
    for line in text.splitlines():
        if not _COUNTER_LINE.match(line):
            continue
        for pattern in _COUNTER_PATTERNS:
            m = pattern.search(line)
            if m:
                return {"completed": int(m.group("completed")),
                        "total": int(m.group("total"))}
    for pattern in _COUNTER_PATTERNS:
        m = pattern.search(text)
        if m:
            return {"completed": int(m.group("completed")),
                    "total": int(m.group("total"))}
    return None


def build_glob_index(root: Path) -> dict[str, list[Path]]:
    """Map task id -> candidate body files under docs/, ranked so a real body
    file beats a same-prefix non-body file. Used only as the fallback when a
    task's registry `file` field is null.

    Two guards learned from eval false positives:
      - Only files in a `/tasks/` or `/orphan/` path count as body files; a
        `docs/debug/T###-*.md` triage note no longer shadows the real body.
      - The id is matched with the full suffix (`T412g-1`, not `T412g`) so
        split sub-tasks index under their own id.
    """
    out: dict[str, list[Path]] = defaultdict(list)
    docs = root / "docs"
    if not docs.exists():
        return out
    for f in docs.rglob("T*.md"):
        posix = f.as_posix()
        if not any(h in posix for h in _BODY_DIR_HINTS):
            continue  # not in a body-file location — skip (debug/processed/etc.)
        m = _BODY_NAME.match(f.name)
        if m:
            out[m.group(1)].append(f)
    return out


def frontmatter_status(path: Path) -> str | None:
    m = re.search(r"^status:\s*(\S+)", path.read_text(), re.M)
    return m.group(1) if m else None


def epic_files(root: Path) -> dict[str, Path]:
    """Map epic id -> its epic file (docs/epics/<epic>/<epic>.md)."""
    out: dict[str, Path] = {}
    epics = root / "docs" / "epics"
    if not epics.exists():
        return out
    for d in epics.iterdir():
        if not d.is_dir():
            continue
        f = d / f"{d.name}.md"
        if f.exists():
            m = re.match(r"(E\d+)", d.name)
            if m:
                out[m.group(1)] = f
    return out


def _cell_status(cell: str) -> str | None:
    """Extract a status enum from a table/list cell, tolerant of annotations.

    Epic authors decorate status cells: `completed (PR #254)`, `closed — phantom
    task`, `~~completed~~`, `completed ✅`. Take the LEADING token (before any
    `(`, em-dash, or whitespace) and check it against the enum. Returns None if
    the leading token isn't a status. (Earlier this required the whole cell to
    equal a status, so it silently skipped every annotated cell — under-reporting.)
    """
    c = cell.strip().strip("~").strip().lower()
    # leading token = up to the first annotation boundary
    token = re.split(r"[\s(—–-]", c, maxsplit=1)[0]
    return token if token in _VALID_STATUSES else None


def epic_row_statuses(text: str) -> dict[str, str]:
    """First-occurrence task-id -> status across BOTH epic idioms:

    1. Pipe tables: `| T### | desc | <status> | … |` — column position varies
       per epic (5/6 cols, E38 has Track before Status), so we scan cells and
       take the one whose LEADING token is a status enum (annotation-tolerant).
    2. Checklist epics (e.g. E25): `- [x] T###: … ✅` / `- [~] T###a: …`. The
       checkbox marker maps to a status: [x]→completed, [ ]→pending/ready,
       [~]→in_progress/superseded — ambiguous, so we DON'T infer status from the
       box alone; we only record a checklist row when the line ALSO contains an
       explicit status word (e.g. "superseded", "completed"). This avoids
       guessing while still catching the real drift (E25 T149a checkbox says
       done but registry says superseded — the line's words reveal it).

    Only the first row per id is taken — later occurrences are usually the dated
    progress-log, which is history, not current state.
    """
    rows: dict[str, str] = {}

    table_id = re.compile(rf"^\|\s*~?~?({_TASK_ID})~?~?\s*\|", re.M)
    checklist_id = re.compile(rf"^\s*[-*]\s*\[[ x~\-]\]\s*~?~?({_TASK_ID})~?~?\b", re.M)

    for raw in text.splitlines():
        line = raw.strip()

        # --- pipe table row ---
        tm = table_id.match(line)
        if tm:
            tid = tm.group(1)
            if tid in rows:
                continue
            cells = line.strip("|").split("|")
            found = [s for c in cells if (s := _cell_status(c))]
            if len(found) == 1:
                rows[tid] = found[0]
            # 0 or >1 status cells → ambiguous, skip (don't guess)
            continue

        # --- checklist row (E25-style) ---
        cm = checklist_id.match(line)
        if cm:
            tid = cm.group(1)
            if tid in rows:
                continue
            # only record if an explicit status word appears in the line text
            words = re.findall(r"[a-z_]+", line.lower())
            statuses_in_line = [w for w in words if w in _VALID_STATUSES]
            # de-dupe; require exactly one distinct status word to stay unambiguous
            distinct = set(statuses_in_line)
            if len(distinct) == 1:
                rows[tid] = distinct.pop()
    return rows


# Category codes that mark a hard-floor finding. `/security-audit` files with
# the severity in --category (see skills/security-audit/SKILL.md), and hard
# floors are never deferred by default (skills/_shared/task-triage.md). A
# hard-floor task sitting in a backlog epic is therefore a triage-rule
# violation, not workload -- we flag it rather than counting it.
_HARD_FLOOR_CATEGORY_TOKENS = ("critical", "high", "security", "sec-")


def epic_priority_smells(root: Path) -> list[str]:
    """Flag epic priorities that look like nobody ever set them.

    Epic priority became the PRIMARY sort key for `task ls` in v4.4.0 -- its
    first time being load-bearing. A project whose priorities are all equal, or
    which track the epic ids, is ordering its queue by an accident. Advisory:
    we cannot know the right order, only that this one was not chosen.
    """
    reg = root / "docs" / "tasks" / "registry.json"
    if not reg.exists():
        return []
    raw = json.loads(reg.read_text())
    if not isinstance(raw, dict):
        return []
    # Backlog epics are excluded: their priority (99) is a deliberate default
    # meaning "eligible, not urgent", and E99-at-99 would otherwise trip the
    # priority-tracks-id heuristic every single time.
    epics = [e for e in raw.get("epics", [])
             if e.get("id") and e.get("status") not in ("completed", "backlog")]
    if len(epics) < 2:
        return []

    out = []
    prios = [e.get("priority", 1) for e in epics]
    if len(set(prios)) == 1:
        out.append(
            f"all {len(epics)} active epics share priority {prios[0]} — epic "
            f"priority is the primary sort key for `task ls`, so ordering "
            f"falls through to task priority and id. Set them with "
            f"`forge epic set-priority <id> <n>`."
        )
    else:
        # priority == the numeric part of the id => almost certainly never chosen
        tracking = [
            e["id"] for e in epics
            if (m := re.search(r"\d+", e["id"])) and e.get("priority") == int(m.group())
        ]
        if len(tracking) >= 2 and len(tracking) == len(epics):
            out.append(
                f"every active epic's priority equals its id number "
                f"({', '.join(tracking)}) — the queue is ordered by epic "
                f"creation order, not by importance. Audit with "
                f"`forge epic set-priority <id> <n>`."
            )
    return out


def backlog_health(root: Path) -> dict:
    """Size, age and rule-violation report for every backlog epic.

    Count-only by design (plans/011 spec 3.3): it reports what is parked and
    how old, and never recommends a promotion. The one judgement it makes is
    flagging a deferred hard-floor task, which the triage rule forbids.
    """
    reg = root / "docs" / "tasks" / "registry.json"
    if not reg.exists():
        return {"epics": [], "violations": []}
    raw = json.loads(reg.read_text())
    if not isinstance(raw, dict):
        return {"epics": [], "violations": []}

    parked_epics = {
        e["id"]: e.get("name", "")
        for e in raw.get("epics", [])
        if e.get("status") == "backlog" and e.get("id")
    }
    if not parked_epics:
        return {"epics": [], "violations": []}

    terminal = {"completed", "superseded", "closed"}
    now = datetime.now(timezone.utc)
    epics, violations = [], []
    for eid, ename in parked_epics.items():
        ages = []
        count = 0
        for t in raw.get("tasks", []):
            if t.get("epic") != eid or t.get("status") in terminal:
                continue
            count += 1
            created = t.get("createdAt")
            if created:
                try:
                    ages.append(
                        (now - datetime.fromisoformat(
                            created.replace("Z", "+00:00"))).days
                    )
                except ValueError:
                    pass
            cat = str(t.get("category", "")).lower()
            if any(tok in cat for tok in _HARD_FLOOR_CATEGORY_TOKENS):
                violations.append({
                    "id": t.get("id"), "epic": eid, "category": t.get("category"),
                })
        if count:
            epics.append({
                "epic": eid,
                "name": ename,
                "deferred": count,
                "oldest_days": max(ages) if ages else None,
                "median_days": sorted(ages)[len(ages) // 2] if ages else None,
            })
    return {"epics": epics, "violations": violations}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--project-root", type=Path, default=None)
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument(
        "--strict",
        action="store_true",
        help="also fail (rc=1) on stale counters / missing body files",
    )
    args = ap.parse_args(argv)

    root = args.project_root or find_project_root(Path.cwd())
    tasks = load_registry(root)
    reg = {t["id"]: t["status"] for t in tasks}
    by_id = {t["id"]: t for t in tasks}
    glob_index = build_glob_index(root)

    # 1. task-file frontmatter mismatches + genuinely-missing body files.
    # Resolution prefers the registry `file` field (authoritative — covers the
    # docs/tasks/orphan/ dir + suffixed IDs), falling back to the docs-wide glob.
    file_mismatches = []
    missing_files = []
    for tid, rstatus in reg.items():
        f = resolve_body_file(root, by_id[tid], glob_index)
        if f is None:
            missing_files.append(tid)
            continue
        fstatus = frontmatter_status(f)
        if fstatus != rstatus:
            file_mismatches.append(
                {"id": tid, "registry": rstatus, "file": fstatus, "path": str(f)}
            )

    # 2 + 3. epic-file rows + counters + prose status header
    epic_counts: dict[str, Counter] = defaultdict(Counter)
    for t in tasks:
        epic_counts[t.get("epic")][t["status"]] += 1
    # Epic-level status: an epic is "completed" when every task it owns is in a
    # terminal state (completed/superseded/closed); otherwise in_progress. Used
    # to check the epic file's prose `**Status:**` header.
    TERMINAL = {"completed", "superseded", "closed"}

    epic_row_mismatches = []
    epic_counter_report = []
    epic_header_mismatches = []
    for eid, ef in epic_files(root).items():
        text = ef.read_text()
        rows = epic_row_statuses(text)
        for tid, tstatus in rows.items():
            if tid in reg and reg[tid] != tstatus:
                epic_row_mismatches.append(
                    {
                        "id": tid,
                        "epic": eid,
                        "table": tstatus,
                        "registry": reg[tid],
                        "path": str(ef),
                    }
                )
        c = epic_counts.get(eid, Counter())
        total = sum(c.values())
        done = c.get("completed", 0)
        # Four counter idioms, not one -- see _COUNTER_PATTERNS above.
        claimed = parse_counter_claim(text)
        stale = claimed is not None and (
            claimed["total"] != total or claimed["completed"] != done
        )
        if total:  # only epics that actually own tasks
            epic_counter_report.append(
                {
                    "epic": eid,
                    "registry_completed": done,
                    "registry_total": total,
                    "claimed": claimed,
                    "stale": stale,
                    "path": str(ef),
                }
            )

            # Prose `**Status:** <x>` header (and a plain `status:` frontmatter
            # line, if present in the epic file). The epic is terminal when all
            # its tasks are terminal. We only flag a clear contradiction:
            # header says in_progress/pending while every task is done, or
            # header says completed while open tasks remain.
            all_terminal = bool(c) and all(s in TERMINAL for s in c.keys())
            for label, pat in (
                ("prose", r"\*\*Status:\*\*\s*`?([a-z_]+)`?"),
                ("frontmatter", r"^status:\s*([a-z_]+)"),
            ):
                hm = re.search(pat, text, re.M)
                if not hm:
                    continue
                claimed_status = hm.group(1)
                expected = "completed" if all_terminal else "in_progress"
                # Only flag the unambiguous contradictions, not every nuance:
                contradiction = (
                    all_terminal and claimed_status in {"in_progress", "pending", "ready"}
                ) or (
                    not all_terminal and claimed_status in {"completed", "closed"}
                )
                if contradiction:
                    epic_header_mismatches.append(
                        {
                            "epic": eid,
                            "where": label,
                            "claimed": claimed_status,
                            "expected": expected,
                            "path": str(ef),
                        }
                    )

    result = {
        "task_file_mismatches": file_mismatches,
        "epic_row_mismatches": epic_row_mismatches,
        "epic_header_mismatches": epic_header_mismatches,
        "epic_counters": epic_counter_report,
        "tasks_without_body_file": missing_files,
        "registry_task_count": len(reg),
        "backlog_health": backlog_health(root),
        "epic_priority_smells": epic_priority_smells(root),
    }

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"Registry: {len(reg)} tasks (source of truth)\n")

        print(f"[1] Task-file frontmatter mismatches: {len(file_mismatches)}")
        for m in file_mismatches:
            print(f"    ⚠ {m['id']}: registry={m['registry']} file={m['file']}")
        if not file_mismatches:
            print("    ✅ all task files match the registry")

        print(f"\n[2] Epic-file table-row mismatches: {len(epic_row_mismatches)}")
        for m in epic_row_mismatches:
            print(
                f"    ⚠ {m['epic']} {m['id']}: table={m['table']} "
                f"registry={m['registry']}"
            )
        if not epic_row_mismatches:
            print("    ✅ all epic-file rows match the registry")

        print(
            f"\n[2b] Epic prose/frontmatter status-header contradictions: "
            f"{len(epic_header_mismatches)}"
        )
        for m in epic_header_mismatches:
            print(
                f"    ⚠ {m['epic']} ({m['where']}): says '{m['claimed']}' but "
                f"all tasks imply '{m['expected']}'"
            )
        if not epic_header_mismatches:
            print("    ✅ all epic status headers consistent with task rollup")

        stale_counters = [e for e in epic_counter_report if e["stale"]]
        print(f"\n[3] Stale epic counters: {len(stale_counters)}")
        for e in epic_counter_report:
            # An epic with no counter line was NOT checked, and must not read
            # as verified. A tick beside "no counter line found" is the shape
            # where a parser that matches nothing looks identical to a clean
            # audit.
            flag = "⚠ STALE" if e["stale"] else ("✅" if e["claimed"] else "–")
            claimed = (
                f" (file claims {e['claimed']['completed']}/{e['claimed']['total']})"
                if e["claimed"]
                else " (NOT CHECKED — no counter line found; verify by hand)"
            )
            print(
                f"    {flag} {e['epic']}: registry "
                f"{e['registry_completed']}/{e['registry_total']}{claimed}"
            )

        print(f"\n[4] Registry tasks with NO body file: {len(missing_files)}")
        if missing_files:
            print(f"    {missing_files}")
            print(
                "    (registry-health, not a status bug — fix via "
                "`forge task reconcile-files [--apply]` if the user wants)"
            )

        bh = result["backlog_health"]
        total_deferred = sum(e["deferred"] for e in bh["epics"])
        print(f"\n[5] Backlog health: {total_deferred} deferred")
        for e in bh["epics"]:
            age = (
                f", oldest {e['oldest_days']}d, median {e['median_days']}d"
                if e["oldest_days"] is not None else ""
            )
            print(f"    {e['epic']}-{e['name']}: {e['deferred']} deferred{age}")
        if not bh["epics"]:
            print("    ✅ nothing parked")
        for v in bh["violations"]:
            print(
                f"    ⚠ TRIAGE-RULE VIOLATION: {v['id']} is deferred in "
                f"{v['epic']} with category={v['category']!r} — hard floors "
                f"(schema/auth/money/security) are never deferred by default. "
                f"See skills/_shared/task-triage.md."
            )

        smells = result["epic_priority_smells"]
        print(f"\n[6] Epic priority audit: {len(smells)} finding(s)")
        if not smells:
            print("    ✅ epic priorities look deliberate")
        for sm in smells:
            print(f"    ⚠ {sm}")

    status_drift = (
        bool(file_mismatches)
        or bool(epic_row_mismatches)
        or bool(epic_header_mismatches)
    )
    extra_drift = args.strict and (
        any(e["stale"] for e in epic_counter_report) or bool(missing_files)
    )
    return 1 if (status_drift or extra_drift) else 0


if __name__ == "__main__":
    sys.exit(main())
