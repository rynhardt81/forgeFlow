#!/usr/bin/env python3
"""PreToolUse(Bash) hook: git hooks cannot be skipped.

Blocks (exit 2, reason on stderr) a git command that bypasses the repo's
hooks: `--no-verify` on any git subcommand, `git commit -n` (short form of
--no-verify; `git push -n` is a dry run and is allowed), or overriding
`core.hooksPath`. Everything else passes. A rule in a skill can be ignored;
this cannot.

Scope: it stops the casual shortcut, not a determined bypass (a script can
always run git). So it errs on the side of blocking: any abbreviation of
--no-verify anywhere in a command that mentions git (this covers `bash -c` and
`eval`), any core.hooksPath or GIT_CONFIG_* override anywhere, and a crash
blocks. CI is the gate of record either way.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:  # a failed import must still block, not crash past the guard (exit 1 never blocks)
    from _hooklib import read_stdin_to_eof  # blocking read: never decide on half an envelope
except Exception as _import_error:  # noqa: BLE001
    def read_stdin_to_eof(timeout: float = 3.0, _e=_import_error):  # type: ignore[misc]
        raise RuntimeError(f"hook library unavailable: {_e}")

# Options of `git commit` that take a separate value, so the value is skipped.
_VALUE_OPTS = {"-m", "-F", "-C", "-c", "-t", "--author", "--date", "--file", "--message"}


def _segments(command: str) -> list[list[str]]:
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|")
        lexer.whitespace_split = True
        tokens = list(lexer)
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


_NO_VERIFY = re.compile(r"--no-v(e(r(i(fy?)?)?)?)?(?![\w-])")
_HOOK_CONFIG = re.compile(r"core\.hookspath|GIT_CONFIG_(COUNT|KEY_|VALUE_|PARAMETERS|GLOBAL|SYSTEM)", re.I)


def reason(command: str) -> str | None:
    if re.search(r"\bgit\b", command):
        if _NO_VERIFY.search(command):
            return "--no-verify skips the repo's git hooks"
        if _HOOK_CONFIG.search(command):
            return "overriding git hook configuration skips the repo's git hooks"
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


def _verdict() -> str | None:
    raw = read_stdin_to_eof()
    if raw is None or not raw.strip():
        return None  # no envelope: not a tool call
    envelope = json.loads(raw)
    if not isinstance(envelope, dict):
        raise ValueError("envelope is not an object")
    command = (envelope.get("tool_input") or {}).get("command")
    if not isinstance(command, str):
        if envelope.get("tool_name", "Bash") == "Bash":
            raise ValueError("Bash call without a command")
        return None
    return reason(command)


def main() -> int:
    try:
        why = _verdict()
    except Exception as exc:  # fail closed: a guard that cannot read the call must not wave it through
        why = f"the no-verify guard could not read the command ({exc})"
    if why:
        print(f"Blocked: {why}. Fix what the hook reports, or stop and tell the user.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    code = main()
    sys.stderr.flush()
    os._exit(code)  # skip interpreter shutdown: the reader thread may still hold stdin
