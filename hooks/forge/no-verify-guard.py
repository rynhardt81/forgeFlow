#!/usr/bin/env python3
"""PreToolUse(Bash) hook: git hooks cannot be skipped.

Blocks (exit 2, reason on stderr) a git command that bypasses the repo's
hooks: `--no-verify` on any git subcommand, `git commit -n` (short form of
--no-verify; `git push -n` is a dry run and is allowed), or overriding
`core.hooksPath`. Everything else passes. A rule in a skill can be ignored;
this cannot.
"""

from __future__ import annotations

import re
import shlex
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from _hooklib import read_stdin_input  # noqa: E402

# Options of `git commit` that take a separate value, so the value is skipped.
_VALUE_OPTS = {"-m", "-F", "-C", "-c", "-t", "--author", "--date", "--file", "--message"}


def _segments(command: str) -> list[list[str]]:
    try:
        tokens = shlex.split(command, posix=True)
    except ValueError:
        tokens = command.split()
    segs, cur = [], []
    for tok in tokens:
        if tok in {";", "&&", "||", "|", "&"} or re.fullmatch(r"[;&|]+", tok):
            segs.append(cur)
            cur = []
        else:
            cur.append(tok)
    segs.append(cur)
    return segs


def reason(command: str) -> str | None:
    for seg in _segments(command):
        if "git" not in seg:
            continue
        rest = seg[seg.index("git") + 1:]
        if "--no-verify" in rest:
            return "--no-verify skips the repo's git hooks"
        if any("core.hookspath" in t.lower() for t in rest):
            return "overriding core.hooksPath skips the repo's git hooks"
        if "commit" in rest:
            args = rest[rest.index("commit") + 1:]
            skip = False
            for tok in args:
                if skip:
                    skip = False
                    continue
                if tok in _VALUE_OPTS:
                    skip = True
                    continue
                if tok.startswith("-") and not tok.startswith("--"):
                    flags = tok[1:]
                    for i, ch in enumerate(flags):
                        if ch == "n":
                            return "git commit -n skips the repo's git hooks"
                        if ch in "mFCct":  # value attached or next token
                            if i == len(flags) - 1:
                                skip = True
                            break
    return None


def main() -> int:
    envelope = read_stdin_input()
    command = str((envelope.get("tool_input") or {}).get("command", ""))
    why = reason(command)
    if why:
        print(f"Blocked: {why}. Fix what the hook reports, or stop and tell the user.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
