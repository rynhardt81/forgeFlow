#!/usr/bin/env python3
"""PreToolUse(Bash) hook: file edits go through the Edit or Write tool (T1017).

A shell write to a file makes auto mode ask the owner, and an unattended
build has nobody to answer. This hook refuses those writes with a message
that says what to use instead, so the agent switches tools rather than
stalling. Refused, as a command of its own or a part of a chain:

  cat > f   cat >> f   (also `cat <<EOF > f`)      tee f   tee -a f
  sed -i …  (any spelling: -i.bak, -Ei, --in-place)  perl -pi / -i …
  python3 -c CODE, or python3 [-] <<EOF CODE EOF, when CODE opens a file for
  writing (`open(p, 'w')`, `.write_text`, `.write_bytes`, `.open('w')`)

unless every file written is under /tmp or the temp folder (the session
scratchpad lives there) or is /dev/null, /dev/stdout or /dev/stderr. A
target the hook cannot read (a variable it cannot expand, an expression)
counts as a file.

It fails open: a command it cannot parse, and every other command, gets no
decision, so a read-only command is never refused (`cat f`, `sed -n`, a
python heredoc that only reads, `rg 'sed -i'`, a commit message that says
`cat > f`). It is not a security boundary: `printf > f`, `cp` and a script
file still write; damage-control and the permission rules judge those.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

MESSAGE = ("edit files with the Edit or Write tool, not a shell write ({what}): a shell write "
           "makes the owner approve it. Writes to the session scratchpad or /tmp are fine.")

_HEREDOC = re.compile(r"(?<!<)<<(-?)[ \t]*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\2")
_PLACEHOLDER = re.compile(r"__HEREDOC_(\d+)__")
_REDIRECT_OUT = {">", ">>", ">|", "&>", "&>>"}
_REDIRECT_IN = {"<", "<<<"}
_WRAPPERS = {"env", "command", "nohup", "time", "sudo", "exec", "builtin"}
_XARGS_VALUED = {"-I", "-n", "-P", "-L", "-d", "-E", "-s", "-a"}
_DEVICES = {"/dev/null", "/dev/stdout", "/dev/stderr", "/dev/tty"}


def _temps() -> tuple[str, ...]:
    return tuple({os.path.realpath(d) for d in ("/tmp", tempfile.gettempdir())})


def _is_temp(path: "str | None", cwd: str) -> bool:
    if not path:
        return False
    if path in _DEVICES or path.startswith("/dev/fd/"):  # a terminal or stream, not a file the agent edits
        return True
    expanded = os.path.expanduser(os.path.expandvars(path))
    if re.search(r"[$`*?\[{]", expanded):
        return False
    full = os.path.realpath(os.path.join(cwd, expanded))
    return any(full == t or full.startswith(t + os.sep) for t in _temps())


def _split_heredocs(command: str) -> tuple[str, list[str]]:
    """The command with each heredoc marker replaced by a placeholder word and
    its body removed, and the bodies in order."""
    lines, out, bodies = command.split("\n"), [], []
    i = 0
    while i < len(lines):
        line, pending = lines[i], []

        def mark(m: re.Match) -> str:
            pending.append((m.group(1) == "-", m.group(3)))
            bodies.append("")
            return f" __HEREDOC_{len(bodies) - 1}__ "

        out.append(_HEREDOC.sub(mark, line))
        i += 1
        first = len(bodies) - len(pending)
        for n, (strip_tabs, delimiter) in enumerate(pending):
            body = []
            while i < len(lines) and (lines[i].lstrip("\t") if strip_tabs else lines[i]) != delimiter:
                body.append(lines[i])
                i += 1
            i += 1  # the delimiter line
            bodies[first + n] = "\n".join(body)
    return "\n".join(out), bodies


def _segments(text: str) -> list[list[str]]:
    """Simple commands: words split at ; & | ( ) and newlines outside quotes;
    redirect operators stay in their command."""
    # A stderr or fd-to-fd redirect writes no file the agent edits.
    text = re.sub(r"(?<![\w>])[0-9]*>&[0-9-]+|(?<![\w>&])2>>?[ \t]*[^\s;&|()]+", " ", text)
    lexer = shlex.shlex(text, posix=True, punctuation_chars=";&|()<>\n")
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    segments, current = [], []
    for tok in lexer:
        if tok in _REDIRECT_OUT or tok in _REDIRECT_IN or tok == "<<":
            current.append(tok)
        elif re.fullmatch(r"[;&|()\n<>]+", tok):
            segments.append(current)
            current = []
        else:
            current.append(tok)
    segments.append(current)
    return [s for s in segments if s]


def _literal(expr: "str | None") -> "str | None":
    m = re.fullmatch(r"\s*[rRbBuU]?(['\"])(.*)\1\s*", expr or "", re.DOTALL)
    return m.group(2) if m else None


def _call_args(code: str, start: int) -> list[str]:
    """Top-level comma-separated arguments of the call whose `(` ends at start."""
    depth, args, cur, quote = 1, [], "", ""
    for ch in code[start:]:
        if quote:
            quote = "" if ch == quote else quote
        elif ch in "'\"":
            quote = ch
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
            if depth == 0:
                break
        elif ch == "," and depth == 1:
            args.append(cur)
            cur = ""
            continue
        cur += ch
    return [a for a in args + [cur] if a.strip()]


def _python_writes(code: str) -> list["str | None"]:
    """The files the code opens for writing: a literal path, or None."""
    found: list["str | None"] = []
    for m in re.finditer(r"\bopen\s*\(", code):
        args = _call_args(code, m.end())
        pos = [a for a in args if not re.match(r"\s*\w+\s*=", a)]
        kw = dict((k.strip(), v) for k, v in (a.split("=", 1) for a in args if re.match(r"\s*\w+\s*=", a)))
        # Path(...).open('w') takes the mode first; every other open (the
        # builtin, io., gzip., tarfile., a zip member) takes the file first.
        receiver = re.search(r"Path\(\s*([^()]*?)\s*\)\s*\.$", code[:m.start()])
        mode = kw.get("mode") or (pos[0] if receiver and pos else pos[1] if len(pos) > 1 else None)
        text = _literal(mode)
        if text is None or not set(text) & set("wax+"):
            continue  # no mode, or one it cannot read: no decision (never refuse a read)
        found.append(_literal(receiver.group(1)) if receiver else _literal(kw.get("file") or (pos[0] if pos else None)))
    for m in re.finditer(r"\.write_(?:text|bytes)\s*\(", code):
        receiver = re.search(r"Path\(\s*([^()]*?)\s*\)$", code[:m.start()])
        found.append(_literal(receiver.group(1)) if receiver else None)
    return found


def _judge(words: list[str], bodies: list[str], cwd: str) -> "str | None":
    """What the simple command writes that it should not, or None."""
    outs, args, stdin = [], [], []
    i = 0
    while i < len(words):
        w = words[i]
        if w in _REDIRECT_OUT:
            outs.append(words[i + 1] if i + 1 < len(words) else "")
            i += 2
        elif w in _REDIRECT_IN or w == "<<":
            i += 2
        elif _PLACEHOLDER.fullmatch(w):
            stdin.append(bodies[int(_PLACEHOLDER.fullmatch(w).group(1))])
            i += 1
        else:
            args.append(w)
            i += 1
    while args and (re.fullmatch(r"[A-Za-z_]\w*=.*", args[0], re.DOTALL) or args[0] in _WRAPPERS):
        args = args[1:]
    if args[:1] == ["timeout"]:
        args = args[1:]
        while args and args[0].startswith("-"):
            args = args[1:]
        args = args[1:]  # the duration
    if args[:1] == ["xargs"]:
        args = args[1:]
        while args and args[0].startswith("-"):
            args = args[2:] if args[0] in _XARGS_VALUED else args[1:]
    if not args:
        return None
    name, rest = os.path.basename(args[0]), args[1:]
    if name == "cat":
        return "cat > file" if any(not _is_temp(o, cwd) for o in outs) else None
    if name == "tee":
        files = [a for a in rest if not a.startswith("-")]
        return "tee to a file" if any(not _is_temp(f, cwd) for f in files) else None
    if name == "sed":
        if not any(a == "--in-place" or a.startswith("--in-place=") or re.match(r"-[nrEsuz]*i", a) for a in rest):
            return None
        return "sed -i" if not all(_is_temp(f, cwd) for f in _operands(rest, {"-e", "--expression", "-f", "--file"})
                                   or [None]) else None
    if name == "perl":
        if not any(re.match(r"-(?![MmIxdDCev])[0-9a-zA-Z]*?i", a) for a in rest):  # not -version, -Mlib
            return None
        return "perl -i" if not all(_is_temp(f, cwd) for f in _operands(rest, {"-e", "-E"}) or [None]) else None
    if re.fullmatch(r"python[0-9.]*", name):
        code = []
        if "-c" in rest and rest.index("-c") + 1 < len(rest):
            code.append(rest[rest.index("-c") + 1])
        elif all(a.startswith("-") for a in rest):  # no script file: the code is stdin
            code += stdin
        writes = [w for c in code for w in _python_writes(c)]
        return f"{name} writing a file" if any(not _is_temp(w, cwd) for w in writes) else None
    return None


def _operands(rest: list[str], script_opts: set[str]) -> list[str]:
    """The file operands of sed or perl: words that are not options or their
    script arguments; without -e/-f, the first one is the script."""
    files, scripted, i = [], False, 0
    while i < len(rest):
        a = rest[i]
        if a in script_opts:
            scripted, i = True, i + 2
            continue
        if a.startswith("-") and len(a) > 1:
            scripted = scripted or any(a.startswith(o) and len(o) == 2 for o in script_opts)
        elif a:
            files.append(a)
        i += 1
    return files if scripted else files[1:]


def decide(command: str, cwd: str) -> "str | None":
    """The deny reason for this command, or None (no decision)."""
    try:
        text, bodies = _split_heredocs(command)
        for words in _segments(text):
            what = _judge(words, bodies, cwd)
            if what:
                return MESSAGE.format(what=what)
    except (ValueError, IndexError):
        return None
    return None


def main() -> None:
    try:
        from _hooklib import read_stdin_to_eof

        raw = read_stdin_to_eof()
        envelope = json.loads(raw) if raw and raw.strip() else {}
        command = (envelope.get("tool_input") or {}).get("command")
        reason = decide(command, envelope.get("cwd") or os.getcwd()) if isinstance(command, str) else None
    except Exception:  # noqa: BLE001 — fail open: a guard for habits, not a boundary
        reason = None
    if reason:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }}))


if __name__ == "__main__":
    main()
    sys.stdout.flush()
    os._exit(0)  # skip interpreter shutdown: the reader thread may still hold stdin
