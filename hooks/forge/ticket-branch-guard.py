#!/usr/bin/env python3
"""PreToolUse(Bash) hook: the push gate for unattended /run-epic runs.

Approves exactly, as the whole command:
  git push [-u | --set-upstream] origin <feature|fix>/<name>
  git checkout -b <feature|fix>/<name>      git switch -c <feature|fix>/<name>
where <name> is letters, digits, `.`, `_`, `-`, `/` (no `..`, no `//`).
Asks for every other command that names both `git` and `push` (fail closed:
the default branch, HEAD, refspecs, force, delete, mirror, abbreviated
options like `--mirr`, other remotes, chains, wrappers like `env git push`).
Says nothing about anything else, so the permission rules decide. Settings
ask/deny rules still apply over this hook's allow. Not covered: a git alias
for push already in the user's gitconfig (`git pu`).

Why a hook: permission rules are prefix globs and git accepts abbreviated
long options, so no glob can say "this branch and nothing after it". An
unreadable, cut-off or malformed envelope asks (fail closed), never allows.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from _hooklib import read_stdin_to_eof  # noqa: E402  (blocking, deadline: never half an envelope)

_BRANCH = r"(?:feature|fix)/(?!.*\.\.)(?!.*//)[A-Za-z0-9._/-]*[A-Za-z0-9_-]"
_ALLOW = re.compile(
    rf"git push (?:-u |--set-upstream )?origin {_BRANCH}"
    rf"|git (?:checkout -b|switch -c) {_BRANCH}"
)
def _plain_commit(command: str) -> bool:
    """A lone `git commit` (its message may say "push"): no substitution and
    no unquoted operator, so nothing else can run."""
    if "$(" in command or "`" in command:
        return False
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|<>()")
        lexer.whitespace_split = True
        tokens = list(lexer)
    except ValueError:
        return False
    if any(re.fullmatch(r"[;&|<>()]+", t) for t in tokens):
        return False
    return tokens[:2] == ["git", "commit"]


def decide(command: str) -> str | None:
    if _ALLOW.fullmatch(command.strip()):
        return "allow"
    if _plain_commit(command):
        return None
    # Fail closed: no guessing which segment runs git (`env git push`,
    # `xargs git push`, `bash -c '...'`). Any command naming both words asks,
    # including a search for the text (`rg "git push" docs/`) — rare in a build.
    if re.search(r"\bgit\b", command) and re.search(r"\bpush\b", command):
        return "ask"
    return None


def _decision() -> tuple[str, str] | None:
    raw = read_stdin_to_eof()
    if raw is None or not raw.strip():
        return None  # no envelope: not a tool call (a manual run)
    envelope = json.loads(raw)
    command = (envelope.get("tool_input") or {}).get("command")
    if not isinstance(command, str):
        raise ValueError("Bash call without a command")
    verdict = decide(command)
    if verdict == "allow":
        return verdict, "a ticket-branch step an unattended run may take"
    if verdict == "ask":
        return verdict, "a push that is not `git push [-u] origin feature/<name>` or `fix/<name>`"
    return None


def main() -> None:
    try:
        decision = _decision()
    except Exception as exc:  # noqa: BLE001 — fail closed: the only push gate must not wave a call through
        decision = ("ask", f"the push gate could not read the command ({exc})")
    if decision:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": decision[0],
            "permissionDecisionReason": decision[1],
        }}))


if __name__ == "__main__":
    main()
    sys.stdout.flush()
    os._exit(0)  # skip interpreter shutdown: the reader thread may still hold stdin
