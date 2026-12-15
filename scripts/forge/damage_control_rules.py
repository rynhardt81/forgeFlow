"""T1008: turn damage-control's ask log into rules a person approves in a batch.

The bash hook appends every ask to `.claude/damage-control/asks.jsonl` as the
command's shape (values replaced by placeholders) and the reason. `review`
groups the log by shape; `approve` writes the chosen shapes to
`.claude/hooks/damage-control/approved.local.json`, which the hook reads: an
approved shape turns that ask into an allow. Nothing is written without a
person typing `yes` in their own terminal, and a shape in a dangerous class is
never offered: a pipe into a shell or runner, a delete outside the project,
~/.ssh, a .env file, or code the hook cannot see. The hook checks those
classes again on the real command before honouring an approval. This guards
an honest agent's run: an agent set on it can already write the hook's own
files and settings (Claude Code's sandbox is the boundary).
"""

from __future__ import annotations

import datetime
import json
import re
import sys
from pathlib import Path
from typing import Callable

ASK_LOG = Path(".claude") / "damage-control" / "asks.jsonl"
APPROVED = Path(".claude") / "hooks" / "damage-control" / "approved.local.json"
# A shape whose text shows a dangerous class (the hook also checks the real command).
_NEVER = re.compile(r"\|&?\s*(?:\w+=<v>\s+)*(sh|bash|zsh|dash|ksh|fish|eval|source|\.|exec|xargs|env|sudo|su|"
                    r"python3?|node|perl|ruby|deno|tsx|ts-node|bunx|npx|make|nohup|nice|parallel|time)\b")


def load_log(root: Path) -> list[dict]:
    entries = []
    try:
        lines = (root / ASK_LOG).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    for line in lines:
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if isinstance(e, dict) and isinstance(e.get("shape"), str):
            entries.append(e)
    return entries


# What command_shape writes: names, option names, placeholders and operators.
_SHAPE_WORD = re.compile(r"(?:<\w+>…?|[\w./+:@%,=-]+(?:<\w+>)?|-<\w+>|--<opt>(?:=<v>)?|[|&;()<>]{1,3}|\d*>>?&?\d*-?|&>>?|<<<?|\d*<)")


def printable(text: str) -> str:
    """Text from the log as plain printable characters (no terminal escapes)."""
    return "".join(c if c.isprintable() else "?" for c in str(text))


def why_never(shape: str, dangers: list[str]) -> str:
    """Why this shape can never be approved here, or ""."""
    if dangers:
        return dangers[0]
    words = shape.replace(" <more lines>", "").split()
    if not all(_SHAPE_WORD.fullmatch(w) for w in words):
        return "it is not a shape the hook writes"
    # Read again from the shape itself, not the log's own danger field: each
    # command must be a plain name (`./bun` or `<cmd>` is a file the agent writes).
    first = True
    for w in words:
        if w in ("|", "||", "&&", ";", "&", "|&", "(", ")"):
            first = True
        elif first and not w.endswith("=<v>"):
            if "/" in w or w.startswith("<"):
                return "it runs a file by path or a command the hook could not name"
            first = False
    if shape.endswith("<more lines>"):
        return "it runs code the hook cannot see"
    if _NEVER.search(shape):
        return "it pipes into a shell or a program runner"
    return ""


def group(entries: list[dict]) -> list[dict]:
    """One row per shape and reason, most frequent first: count, last seen,
    and why it can never be approved ("" when it can). The hook lifts an ask
    only when both match, so one shape asking for two reasons is two rows."""
    rows: dict[tuple, dict] = {}
    for e in entries:
        reason = str(e.get("reason", ""))
        r = rows.setdefault((e["shape"], reason), {"shape": e["shape"], "reason": reason, "count": 0,
                                                   "last": "", "dangers": []})
        r["count"] += 1
        r["last"] = max(r["last"], str(e.get("ts", "")))
        if e.get("danger") and e["danger"] not in r["dangers"]:
            r["dangers"].append(str(e["danger"]))
    out = []
    for r in rows.values():
        out.append({"shape": r["shape"], "count": r["count"], "last": r["last"], "reason": r["reason"],
                    "never": why_never(r["shape"], r["dangers"])})
    return sorted(out, key=lambda r: (-r["count"], r["shape"], r["reason"]))


def _key(rule: dict) -> tuple:
    return rule["shape"], rule.get("reason")


def load_approved(root: Path) -> list[dict]:
    try:
        data = json.loads((root / APPROVED).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    rules = data.get("approved") if isinstance(data, dict) else None
    return [r for r in rules or [] if isinstance(r, dict) and isinstance(r.get("shape"), str)]


def review(root: Path) -> str:
    rows = group(load_log(root))
    done = {_key(r) for r in load_approved(root)}
    if not rows:
        return f"No asks logged in {ASK_LOG}."
    lines = ["Each shape stands for every command like it: <n> any number, <path> any path (outside the",
             "project too), <str> any quoted text, <arg> any word, <var> any variable, <v> any option value.", "",
             f"{'#':>3}  {'asks':>5}  shape  —  reason", ""]
    for n, r in enumerate(rows, 1):
        status = "approved" if _key(r) in done else (f"never: {r['never']}" if r["never"] else "can approve")
        lines.append(printable(f"{n:>3}  {r['count']:>5}  {r['shape']}  —  {r['reason']}  [{status}]"))
    lines += ["", "Approve with: python3 .claude/scripts/forge/forge.py damage-control approve <#> [<#> …] "
                  "from your own terminal; --all takes only rows with no placeholder but <n>."]
    return "\n".join(lines)


def approve(root: Path, picks: list[int], take_all: bool, interactive: bool,
            confirm: Callable[[str], str] = input) -> int:
    """Write the chosen shapes after a typed `yes`. Refuses without a terminal:
    an agent must not approve its own asks."""
    if not interactive:
        print("forge damage-control approve: run it in your own terminal (it asks you to type yes); "
              "an agent cannot approve rules for itself.", file=sys.stderr)
        return 1
    rows = group(load_log(root))
    done = {_key(r) for r in load_approved(root)}
    if take_all:
        # Only exact shapes: a placeholder other than a number stands for any
        # value (`gh api -X <arg>` is GET and DELETE), so name those rows.
        chosen = [r for r in rows if not r["never"] and _key(r) not in done
                  and not re.search(r"<(?!n>)\w+>", r["shape"])]
    else:
        bad = [n for n in picks if not 1 <= n <= len(rows)]
        if bad:
            print(f"forge damage-control approve: no row {bad[0]} (review lists {len(rows)})", file=sys.stderr)
            return 1
        if not picks:
            print("forge damage-control approve: give row numbers from review, or --all", file=sys.stderr)
            return 1
        chosen = [rows[n - 1] for n in dict.fromkeys(picks)]
        refused = [r for r in chosen if r["never"]]
        if refused:
            print(printable(f"forge damage-control approve: {refused[0]['shape']} can never be approved: "
                            f"{refused[0]['never']}"), file=sys.stderr)
            return 1
        chosen = [r for r in chosen if _key(r) not in done]
    if not chosen:
        print("Nothing new to approve.")
        return 0
    print("These shapes will run without asking from now on:")
    for r in chosen:
        print(printable(f"  {r['shape']}   ({r['count']} asks: {r['reason']})"))
    if confirm("Type yes to approve them: ").strip() != "yes":
        print("Not approved; nothing written.")
        return 1
    today = datetime.date.today().isoformat()
    rules = load_approved(root) + [{"shape": r["shape"], "approved": today, "reason": r["reason"]}
                                   for r in chosen]
    path = root / APPROVED
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"_note": "Approved by a person with `forge damage-control approve`. "
                                         "Each shape turns a damage-control ask with that same reason "
                                         "into an allow; delete a "
                                         "line to withdraw it.", "approved": rules}, indent=2) + "\n",
                    encoding="utf-8")
    print(f"Wrote {len(chosen)} rule(s) to {APPROVED}.")
    return 0
