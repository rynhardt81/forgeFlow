#!/usr/bin/env python3
"""PreToolUse(Bash) hook: the push gate for unattended /run-epic runs.

Approves exactly, as the whole command:
  git push [-u | --set-upstream] origin <feature|fix>/<name>
  git checkout -b <feature|fix>/<name>      git switch -c <feature|fix>/<name>
where <name> is letters, digits, `.`, `_`, `-`, `/` (no `..`, no `//`).
Asks for every other command that runs `git ... push`: the default branch,
HEAD, refspecs, force, delete, mirror, abbreviated options (`--mirr`), other
remotes, chains. Says nothing about anything else, so the permission rules
decide. Settings ask/deny rules still apply over this hook's allow.

Why a hook: permission rules are prefix globs and git accepts abbreviated
long options, so no glob can say "this branch and nothing after it". A crash
or unreadable input gives no decision (the rules apply), never an allow.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import sys
from pathlib import Path

# A plain read() hangs forever on an open, idle stdin pipe; the shared helper does not.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from _hooklib import read_stdin_input  # noqa: E402

_BRANCH = r"(?:feature|fix)/(?!.*\.\.)(?!.*//)[A-Za-z0-9._/-]*[A-Za-z0-9_-]"
_ALLOW = re.compile(
    rf"git push (?:-u |--set-upstream )?origin {_BRANCH}"
    rf"|git (?:checkout -b|switch -c) {_BRANCH}"
)
_ASSIGN = re.compile(r"^[A-Za-z_]\w*=")


def _runs_git_push(command: str) -> bool:
    """True when some segment of the command runs `git ... push`."""
    try:
        lexer = shlex.shlex(command.replace("\n", " ; "), posix=True, punctuation_chars=";&|()")
        lexer.whitespace_split = True
        tokens = list(lexer)
    except ValueError:
        return bool(re.search(r"\bgit\b", command) and re.search(r"\bpush\b", command))
    seg: list[str] = []
    for tok in tokens + [";"]:
        if re.fullmatch(r"[;&|()]+", tok):
            words = [w for w in seg if not _ASSIGN.match(w)] if seg else []
            if words and os.path.basename(words[0]) == "git" and "push" in words:
                return True
            seg = []
        else:
            seg.append(tok)
    return False


def decide(command: str) -> str | None:
    if _ALLOW.fullmatch(command.strip()):
        return "allow"
    if _runs_git_push(command):
        return "ask"
    return None


def main() -> None:
    command = (read_stdin_input().get("tool_input") or {}).get("command")
    if not isinstance(command, str):
        return  # unreadable input: no decision, the rules apply
    verdict = decide(command)
    if verdict:
        why = ("a ticket-branch step an unattended run may take" if verdict == "allow"
               else "a push that is not `git push [-u] origin feature/<name>` or `fix/<name>`")
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": verdict,
            "permissionDecisionReason": why,
        }}))


if __name__ == "__main__":
    main()
