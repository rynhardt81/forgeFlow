"""T1055: write a command's literal shell variables in, for the Bash hooks.

A build writes multi-line commands that set a folder once and use it after:

    S=/private/tmp/scratchpad
    git -C $S/review-t4 checkout -q --detach feature/T4-x

The push gate asks on any `$` beside git (it may spell a hidden push) and
damage-control cannot resolve `$S`, so every such command stopped. When a
name is set exactly once, to plain text, by an assignment that always runs,
every later `$S` is that text: `literal_vars` returns the command with it
written in, and each hook judges what bash and zsh would run. Anything it
cannot pin down returns the command unchanged, so every rule still sees the
`$` and asks as before. Used by hooks/forge/ticket-branch-guard.py and
damage-control's bash hook (installed beside this file's folder).
"""

from __future__ import annotations

import os
import re

# Plain text only: no space or tab (word splitting), glob, `~` or `:` (tilde
# expansion in assignments), `=`, quote, backslash, `$` or operator.
_VALUE = r"[A-Za-z0-9_./@%+,-]*"
_ASSIGNMENT = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)=(\$\{?[A-Za-z_][A-Za-z0-9_]*\}?)?(" + _VALUE + r")")
# A short lowercase or one-letter name. zsh ties some lowercase names to
# special parameters (`path` is PATH): never these.
_NAME = re.compile(r"[A-Za-z]|[a-z][a-z0-9_]{1,15}")
_SHELL_NAMES = {
    "path", "cdpath", "fpath", "manpath", "mailpath", "module_path", "psvar", "watch", "histchars", "prompt",
    "status", "pipestatus", "argv", "options", "aliases", "functions", "commands", "parameters", "reply",
    "match", "mbegin", "mend", "signals", "termcap", "terminfo", "galiases", "saliases", "builtins",
    "dirstack", "history", "historywords", "jobdirs", "jobstates", "jobtexts", "modules", "nameddirs",
    "userdirs", "usergroups", "patchars", "reswords", "widgets", "keymaps", "sysparams", "funcstack",
    "funcfiletrace", "functrace", "funcsourcetrace", "zsh_eval_context", "dis_aliases", "dis_galiases",
    "dis_saliases", "dis_builtins", "dis_functions", "dis_patchars", "dis_reswords", "precmd_functions",
    "preexec_functions", "chpwd_functions", "periodic_functions", "zshaddhistory_functions",
    "zshexit_functions", "line", "word", "fignore", "functions_source", "dis_functions_source",
    "zle_bracketed_paste", "zsh_scheduled_events",
}
# Words that open or close a compound command at command position: an
# assignment inside one may not run, or may run more than once.
_OPENERS = {"if", "while", "until", "for", "select", "case", "function", "{", "(", "[[", "coproc", "repeat"}
_CLOSERS = {"fi", "done", "esac", "}", "]]"}
# keywords and precommand modifiers after which a command starts
_CONTINUES = {"then", "else", "elif", "do", "!", "time", "builtin", "command", "exec", "noglob", "nocorrect", "-"}
# A change to how words expand (IFS splits a value, GLOB_SUBST globs it).
_OPTION_CHANGE = re.compile(r"\bIFS\b|\$\{?[\^=~]|\b(setopt|unsetopt|emulate|shopt)\b|\bset[ \t]+[-+]o\b")
# T1055 review: a builtin that can set a variable anywhere in the command (its
# name can be built by quoting, `$'…'` escapes or an expansion): no substitution
# at all, rather than trying to spot the name.
_SETTER_ANYWHERE = re.compile(r"\b(?:printf|print)\b[^;&|\n]*\s-[A-Za-z]*v|\b(?:read|mapfile|readarray|getopts|declare|"
                              r"typeset|export|local|readonly|let|unset|vared|zparseopts|integer|float|getln|sysread|strftime|zstat|"
                              r"pushln|zformat|zregexparse|zle|sched|source|eval)\b|\$\{\(|(?:^|[\s;&|(])\.\s")
# At command position, builtins that can set a name without writing it as a
# word (`eval "$x"`, `source f`); every other setter names it (`read S`,
# `export S`, `let S=1`, `typeset -n r=S`), which the bare-word check finds.
_SETTERS = {"eval", "source", "."}


def readings(command: str) -> list[str]:
    """T1072: the commands to judge, the strictest verdict winning. Where the walk
    may misread the command (an assignment in a comment, `# ;e=x`; see _walk),
    the command as written is judged too."""
    result, hidden = _walk(command)
    return [result, command] if hidden and result != command else [result]


def literal_vars(command: str) -> str:
    """One reading, for a caller that judges only one (an installed damage-control
    hook from before T1072): where the walk may misread it, the command as written."""
    result, hidden = _walk(command)
    return command if hidden else result


def _walk(command: str) -> tuple[str, bool]:
    """The command with each literal variable written in, or as given, and
    whether the walk may have misread it (see readings and `hidden` below).

    Resolved: `NAME=value` as a whole simple command at the top level (the
    command starts at the beginning, after `;` or a newline, or after another
    such assignment and `&&` (T1092: it always succeeds, so what follows runs);
    not after any other `&&`, `||`, a pipe or `&`; not inside a subshell, brace group, `if`, loop or
    `case`), NAME a short lowercase or one-letter name that is not set in
    the environment (an exported name changes what programs see) and not a
    shell's own, assigned nowhere else and no other word anywhere (`read S`,
    `for S in`, `unset S`, `((S++))`), the value plain text or one resolved
    `$NAME`/`${NAME}` followed by plain text. A use is `$NAME` or `${NAME}`
    after its assignment, outside single quotes and quoted-delimiter heredoc
    bodies, not escaped, and not extended (zsh's `$S:h`, `$S[1]`, `$S(…)`;
    `${S:-x}` is not a use). Names are matched on the words with quotes and
    backslashes removed. Nothing is substituted when the command holds IFS,
    setopt/unsetopt/emulate/shopt/`set -o`, eval/source/`.` at command
    position, a `&` after an assignment and `&&` (in bash the background gets the
    whole chain: `S=x && a & b` leaves S unset in b), a zsh `${^…}`/`${=…}`/`${~…}`, an unquoted-delimiter heredoc,
    or a quote or heredoc the walk cannot close; typeset, export, read and the
    other setters name the variable, which the bare-name check finds."""
    # T1055 re-review: a heredoc (its body hides the operator before it) or a sourced
    # file / eval anywhere: no substitution, the command is judged as written
    if "$" not in command or "<<" in command or _OPTION_CHANGE.search(command) or "$'" in command or '$"' in command \
            or _SETTER_ANYWHERE.search(re.sub(r"['\"\\\\]", "", command)):
        return command, False
    values: dict[str, str] = {}
    out: list[str] = []
    n = len(command)
    i = 0
    quote = ""
    depth = 0            # compound commands open at command position
    at_command = True    # the next word starts a simple command
    top_start = True     # ...and that command always runs (start, `;` or newline before it, at depth 0)
    assigned = chained = False  # the last command was a literal assignment; `&&` followed one, here or earlier
    heredocs: list[tuple[str, bool]] = []  # (delimiter, strip tabs) waiting for the next newline
    # T1072: something the walk may misread, so the command as written is judged too:
    # an unquoted comment or backtick (found below), any blank but space, tab and
    # newline (the walk's regexes split on CR, FF, NBSP …; the shell does not), or a
    # `$name` running on into non-ASCII (zsh: the name aé), or any backslash-newline (a joined line can make a name)
    hidden = any(c.isspace() and c not in " \t\n" for c in command) or bool(
        re.search(r"\$[A-Za-z_][A-Za-z0-9_]*[^\x00-\x7f]", command)) or "\\\n" in command
    while i < n:
        ch = command[i]
        if quote == "'":
            out.append(ch)
            quote = "" if ch == "'" else quote
            i += 1
            continue
        if ch == "\\":
            out.append(command[i:i + 2])
            i += 2
            at_command = False
            continue
        if quote == '"':
            if ch == '"':
                quote = ""
            elif ch == "`" or command.startswith("$(", i):
                return command, False  # a command inside double quotes: its own quoting is not walked
            elif ch == "$":
                i = _use(command, i, values, out)
                if i < 0:
                    return command, False
                continue
            out.append(ch)
            i += 1
            continue
        if ch == "'":
            quote = "'"
            out.append(ch)
            i += 1
            at_command = False
            continue
        if ch == '"':
            quote = '"'
            out.append(ch)
            i += 1
            at_command = False
            continue
        if ch == "$":
            i = _use(command, i, values, out)
            if i < 0:
                return command, False
            at_command = False
            continue
        if ch == "\n":
            out.append(ch)
            i += 1
            for delim, tabs in heredocs:  # quoted-delimiter bodies are literal text: copy them
                end = _body_end(command, i, delim, tabs)
                if end < 0:
                    return command, False
                out.append(command[i:end])
                i = end
            heredocs.clear()
            at_command, top_start = True, depth == 0 and not _continued(out)
            assigned = False
            continue
        if ch in " \t":
            out.append(ch)
            i += 1
            continue
        if command.startswith("<<", i) and not command.startswith("<<<", i):
            m = re.match(r"<<(-?)[ \t]*(?:'([A-Za-z0-9_.-]+)'|\"([A-Za-z0-9_.-]+)\"|\\([A-Za-z0-9_.-]+))", command[i:])
            if not m:
                return command, False  # an unquoted delimiter: the body expands, so it would need substituting too
            heredocs.append((m.group(2) or m.group(3) or m.group(4), m.group(1) == "-"))
            out.append(m.group(0))
            i += m.end()
            at_command = False
            continue
        if ch == "&" and (out[-1:] in ([">"], ["<"]) or command[i + 1:i + 2] == ">"):  # not an escaped one
            out.append(ch)  # a redirect (`2>&1`, `&>file`), not a separator
            i += 1
            continue
        if ch in ";&|()":
            op = command[i:i + 2] if command[i:i + 2] in ("&&", "||", ";;", "|&") else ch
            out.append(op)
            i += len(op)
            if op == "(":
                depth += 1
            elif op == ")":
                depth -= 1
                if depth < 0:
                    return command, False
            if op == "&" and chained:  # wherever it is: no tracking of where the chain ends
                return command, False
            at_command = True
            top_start = depth == 0 and (op == ";" or (op == "&&" and assigned))
            chained = chained or (op == "&&" and assigned)
            assigned = False
            continue
        if at_command and top_start:
            assign = _ASSIGNMENT.match(command, i)
            if assign and re.match(r"[ \t]*(?:$|[;\n]|&&)", command[assign.end():]):
                name, ref, text = assign.groups()
                if not _NAME.fullmatch(name) or name in os.environ or name in _SHELL_NAMES or name in values:
                    return command, False
                if ref:
                    inner = ref.strip("${}")
                    if inner not in values or ref.count("{") != ref.count("}"):
                        return command, False
                    text = values[inner] + text
                values[name] = text
                out.append(assign.group(0))
                i = assign.end()
                at_command, assigned = False, True
                continue
        # T1072: an unquoted `#` at a word start opens a comment (unless zsh's
        # interactive_comments is off), and a backtick a command whose own
        # comments the walk does not see: an assignment after either may never run.
        if ch == "#" and (i == 0 or command[i - 1] in " \t\n;&|()<>") or ch == "`":
            hidden = True
        # a word
        m = re.match(r"[^\s;&|()<>'\"\\$]+", command[i:])
        if not m:  # a redirect operator or a word starting with a quote or `$` mid-word
            top_start = top_start and ch not in "<>"  # `>S=x` names a file
            out.append(ch)
            i += 1
            continue
        word = m.group(0)
        hidden = hidden or "`" in word
        if at_command:
            if word in _SETTERS:
                return command, False
            if word in _OPENERS:
                depth += 1
            elif word in _CLOSERS:
                depth -= 1
                if depth < 0:
                    return command, False
            if word in _OPENERS or word in _CLOSERS or word in _CONTINUES:
                out.append(word)
                i += m.end()
                at_command = True
                top_start = False
                continue
            if _ASSIGNMENT.match(word):  # a prefix assignment (`X=1 cmd`) or a nested one
                name = word.split("=", 1)[0]
                if name in values:
                    return command, False
                out.append(word)
                i += m.end()
                continue
        out.append(word)
        i += m.end()
        at_command = False
    if quote or heredocs or depth != 0 or not values:
        return command, False
    result = "".join(out)
    # Assigned nowhere else and no other word: the walk wrote each value in,
    # so any remaining bare NAME is another assignment, a `read`, a loop, ….
    # Judged on the words as the shell reads them: quotes and backslashes removed,
    # so `a''b` and `a\\b` are the name `ab` (`printf -v a''b …` sets it).
    plain = re.sub(r"['\"\\\\]", "", command)
    for name in values:
        # zsh's `${S::=x}`, `${S:=x}`, `${S=x}` assign inside a use; a name attached
        # to an option (`printf -vS`, `read -rS`) sets it too: leave the command as written
        if re.search(rf"\$\{{{re.escape(name)}(?!\}})", plain) or re.search(
                rf"(?<![\w$.{{/])-[A-Za-z]+{re.escape(name)}(?![\w])", plain):
            return command, False
        bare = re.findall(rf"(?<![\w$.{{/-]){re.escape(name)}(?![\w])", _strip_assignments(plain, values))
        if bare:
            return command, False
    return result, hidden


def _strip_assignments(command: str, values: dict[str, str]) -> str:
    """The command without its `NAME=` assignment words and `$NAME` uses (what is left names NAME otherwise)."""
    text = command
    for name in values:
        text = re.sub(rf"(?<![\w$]){re.escape(name)}=", "", text, count=1)
        text = re.sub(rf"\$\{{{re.escape(name)}\}}|\${re.escape(name)}(?![\w])", "", text)
    return text


def _use(command: str, i: int, values: dict[str, str], out: list[str]) -> int:
    """At a `$`: write a resolved use's value; the index after it, or -1 when
    the use extends past the name (zsh modifiers, subscripts, flags)."""
    m = re.match(r"\$(?:\{([A-Za-z_][A-Za-z0-9_]*)\}|([A-Za-z_][A-Za-z0-9_]*))", command[i:])
    name = m and (m.group(1) or m.group(2))
    if not name or name not in values:
        out.append("$")
        return i + 1
    after = command[i + m.end():i + m.end() + 1]
    if m.group(2) and after and after in ":[({#^=~":
        return -1
    out.append(values[name])
    return i + m.end()


def _continued(out: list[str]) -> bool:
    """The line just ended continues an and-or list or pipeline (`a &&` newline `S=x`)."""
    text = "".join(out).rstrip(" \t\n")
    return text.endswith(("&&", "||", "|", "|&"))


def _body_end(command: str, i: int, delim: str, tabs: bool) -> int:
    """Index just past a heredoc body that starts at i and its end line, or -1."""
    pos = i
    while pos <= len(command):
        nl = command.find("\n", pos)
        line = command[pos:] if nl < 0 else command[pos:nl]
        if (line.lstrip("\t") if tabs else line) == delim:
            return len(command) if nl < 0 else nl + 1
        if nl < 0:
            return -1
        pos = nl + 1
    return -1
