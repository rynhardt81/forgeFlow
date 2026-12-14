#!/usr/bin/env python3
"""PreToolUse(Bash) hook: the push gate for unattended /run-epic runs.

Approves exactly, as the whole command:
  git push [-u | --set-upstream] origin <feature|fix>/<name>
  git checkout -b <feature|fix>/<name>      git switch -c <feature|fix>/<name>
where <name> is letters, digits, `.`, `_`, `-`, `/` (no `..`, no `//`).
Asks (fail closed) for every other command that names both `git` and `push`
after quotes and backslashes are dropped (the default branch, HEAD, refspecs,
force, delete, mirror, `--mirr`, other remotes, chains, `env git push`), for
an expansion next to either word, and for any `git config` or `git remote`
write (they can repoint an allowed push). A lone `git commit`, `git add` or
forge CLI call with no newline, `$`, backtick, `#` or operator is exempt, so
a message or path that says "push" does not stall a run.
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
try:  # a failed import must still ask, not crash past the guard
    from _hooklib import read_stdin_to_eof  # blocking, deadline: never half an envelope
except Exception as _import_error:  # noqa: BLE001
    def read_stdin_to_eof(timeout: float = 3.0, _e=_import_error):  # type: ignore[misc]
        raise RuntimeError(f"hook library unavailable: {_e}")

_BRANCH = r"(?:feature|fix)/(?!.*\.\.)(?!.*//)[A-Za-z0-9._/-]*[A-Za-z0-9_-]"
_ALLOW = re.compile(
    rf"git push (?:-u |--set-upstream )?origin {_BRANCH}"
    rf"|git (?:checkout -b|switch -c) {_BRANCH}"
)
# Routine single commands whose arguments may say "push" (a commit message, a
# path like src/push/notify.ts, a task name) without pushing anything. Not
# git log/diff/show: their --output=<file> writes any text anywhere
# (.git/config, a git hook), so they get no exemption.
_PLAIN = {("git", "commit"), ("git", "add"), ("python3", ".claude/scripts/forge/forge.py")}


def _plain(command: str) -> bool:
    """One routine command and nothing else: no newline or carriage return
    (bash runs each line), no `$` or backtick (any expansion can run or spell
    a command), no unquoted operator."""
    if re.search(r"[\n\r$`#]", command):  # `#`: shlex and bash disagree on comments
        return False
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|<>()")
        lexer.whitespace_split = True
        tokens = list(lexer)
    except ValueError:
        return False
    if any(re.fullmatch(r"[;&|<>()]+", t) for t in tokens):
        return False
    return tuple(tokens[:2]) in _PLAIN


def decide(command: str) -> str | None:
    if _ALLOW.fullmatch(command.strip()):
        return "allow"
    if _plain(command):
        return None
    # Fail closed: no guessing which segment runs git (`env git push`,
    # `xargs git push`, `bash -c '...'`). Quotes and backslashes are dropped
    # first (`git pu""sh`), "push" counts inside a word (`pushInsteadOf`), and
    # an expansion next to either word asks (`${G}t push`, `git $'\x70ush'`).
    # A search for the text (`rg "git push" docs/`) asks too — rare in a build.
    text = re.sub(r"['\"\\]", "", command).lower()
    has_git, has_push = bool(re.search(r"\bgit\b", text)), "push" in text
    if has_git and has_push:
        return "ask"
    if (has_git or has_push) and re.search(r"[$`]", command):
        return "ask"
    # Repointing origin redirects an allowed push. A key list cannot be complete
    # (include.path, --file, --rename-section...), so every `git config` and
    # every `git remote` but its read-only forms asks; so does URL config inline.
    sub = r"\bgit(?:\s+-\S+(?:\s+\S+)?)*?\s+"
    if has_git and (re.search(sub + r"config\b", text)
                    or re.search(sub + r"remote\b(?!\s+(?:-v|get-url|show)\b|\s*$)", text)
                    or re.search(r"\bremote\.\S*url\b|insteadof|\burl\.|\binclude", text)):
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
