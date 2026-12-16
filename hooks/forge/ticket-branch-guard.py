#!/usr/bin/env python3
"""PreToolUse(Bash) hook: the push gate for unattended /run-epic runs.

Approves exactly, as the whole command:
  git push [-u | --set-upstream] origin <feature|fix|chore>/<name>
      — only when <name> is a local branch, not also a tag and not a symref,
        origin has one push URL equal to its configured fetch URL (no
        (push)insteadOf rewrite), push.default is not upstream/tracking (they
        send <name> to the branch it tracks), core.sshCommand is unset, and
        no origin or push setting outside a short known list is set in any
        config file (push.followTags, remote.origin.receivepack, .vcs, .push,
        .pushurl, .mirror all ask)
  git push [-u | --set-upstream] origin <current branch>   git push
      — T1017: the current branch, any safe name, when it is not main,
        master or what origin's HEAD names (and not a tag or symref; with
        origin's HEAD unknown locally, only a feature|fix|chore/ name; any other
        name only while origin does not hold it yet, so a shared branch
        such as release/1.2 asks), under
        the same origin checks; a bare push also needs push.default unset,
        simple or current, no pushRemote / remote.pushDefault but origin,
        and (for simple) an upstream of the same name on origin
  git checkout -b <feature|fix|chore>/<name>   git switch -c <feature|fix|chore>/<name>
  <an allowed push> [2>&1] [| tail -N or | head -N] [&& git rev-parse [--short]
      <ref>... | && git log --oneline -N [<ref>]]...   — T1018: the push as
      above, then only its output filter and read-only checks
  [cd <worktree> && ] [git rev-parse ... && | git log --oneline -N && ]...
      <an allowed push, with its filter and checks>   — T1022: the folder a
      literal absolute path `git worktree list` names, sharing this repo's
      git folder; the push is judged from there
  gh pr create [flags]   — alone, with only known-safe flags (title, body,
      base, labels, reviewers, draft, fill, and --head/-H naming the current
      branch (T1018); each its own token, so `-dR` asks; a body file only if
      it is an existing .md file in the temp folder), on a branch the gate
      pushes whose HEAD origin already holds
where <name> is letters, digits, `.`, `_`, `-`, `/` (no `..`, no `//`).
Asks (fail closed) for the forms it recognises: a command that names `git`
or `gh` and `push` after quotes and backslashes are dropped (the default
branch, HEAD, refspecs, force, delete, mirror, `--mirr`, other remotes,
chains, `env git push`, `gh repo create --push`), an expansion next to push, or one next
to git that can expand (T1022: not a bare `$?`, the forge() shorthand, or a
`$` in single quotes or before `|` or the closing quote of a double-quoted
string when it is an argument of rg or grep whose output reaches only
programs that read text; every other `$` counts, since git -c alias, rebase
-x, trap, let and a zsh glob qualifier all run a quoted string as code), a `git config` write other than exactly `git config forge.<key> <value>`
(T1022; the value holds no `$`, quote, backtick or operator, and a
forge.check.* value is a test or typecheck runner with plain words, starting
no program but a check tool, as the Stop hook runs it in a shell at every
turn end) or a `git remote` write (quotes ignored,
`git con""fig`),
a literal path naming the repo's .git, .git/config or .git/hooks in any case
(`.GIT/./config`), and any other `gh pr create`/`gh pr new`. A lone
`git commit`, `git add` or forge CLI call with no newline, `$`, backtick, `#`
or operator is exempt, so a message or path that says "push" does not stall.
It is not a complete denylist: anything it does not recognise gets no
decision and goes to the permission rules (in auto mode, the classifier).
Not recognised (see the E99 push-gate task): routes with no "push" text
(git send-pack, gh api ref updates, base64 | sh), globs or variables that
expand to .git/config, `git init --template`, `git config edit`, writes to
~/.gitconfig other than a redirect of origin (caught at push time), and a
git alias for push already in the user's gitconfig. An allowed push, commit
or checkout runs the repo's git hooks (.git/hooks, core.hooksPath such as
.husky) as git always does; asking on those would stall every husky project.
Settings ask/deny rules still apply over this hook's allow.

Why a hook: permission rules are prefix globs and git accepts abbreviated
long options, so no glob can say "this branch and nothing after it". An
unreadable, cut-off or malformed envelope asks (fail closed), never allows.
"""

from __future__ import annotations

import json
import os
import re
import posixpath
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:  # a failed import must still ask, not crash past the guard
    from _hooklib import read_stdin_to_eof  # blocking, deadline: never half an envelope
except Exception as _import_error:  # noqa: BLE001
    def read_stdin_to_eof(timeout: float = 3.0, _e=_import_error):  # type: ignore[misc]
        raise RuntimeError(f"hook library unavailable: {_e}")

_BRANCH = r"(?:feature|fix|chore)/(?!.*\.\.)(?!.*//)[A-Za-z0-9._/-]*[A-Za-z0-9_-]"
_ALLOW = re.compile(
    rf"git push (?:-u |--set-upstream )?origin {_BRANCH}"
    rf"|git (?:checkout -b|switch -c) {_BRANCH}"
)
# T1017: any current branch name an unattended run may push (no leading `-`).
_NAME = r"(?!-)(?!.*\.\.)(?!.*//)[A-Za-z0-9._/-]*[A-Za-z0-9_-]"
_PUSH_CURRENT = re.compile(rf"git push(?: -u| --set-upstream)? origin ({_NAME})")
# Never pushed unprompted, whatever origin's HEAD says (it may not be known locally).
_DEFAULT_NAMES = {"main", "master"}
# T1018: an allowed push may be followed by its output filter and read-only
# checks, nothing else: `2>&1`, `| tail -N` or `| head -N`, then any number of
# `&& git rev-parse [--short] <ref>...` or `&& git log --oneline -N [<ref>]`
# (no other git log option: `--output=<file>` writes anywhere). The push part
# holds no operator and must be allowed alone.
_CHECK = rf"git rev-parse(?: --short)?(?: {_NAME})+|git log --oneline -[0-9]+(?: {_NAME})?"
_PUSH_THEN_CHECKS = re.compile(
    rf"(git push[^\n\r|&;<>]*?)(?: 2>&1)?(?: \| (?:tail|head) -(?:n )?[0-9]+)?(?: && (?:{_CHECK}))*")
# T1022: an allowed push may also come after `cd <worktree of this repo> &&` (a
# literal absolute path: a relative one goes through CDPATH) and the same
# read-only checks. The rest, from `git push` on, is judged as above from there.
_BEFORE_PUSH = re.compile(rf"(?:cd (/[A-Za-z0-9._/@+-]+) && )?((?:(?:{_CHECK}) && )*)(git push\b.*)", re.DOTALL)
# T1022: `git config forge.<key> <value>`, Forge's own settings (forge.check.*).
# The Stop hook runs forge.check values in a shell at every turn end, outside
# every hook and permission rule, so a value holds no `$`, backtick,
# backslash, operator, quote or newline; no flag, no -c/-C, nothing after the
# value but the end of the command or `&&`, `;`, `||` (_forge_set_ok has more).
_FORGE_SET = re.compile(
    r"(^|(?:&&|;|\|\||\n)[ \t]*)git config (forge(?:\.[A-Za-z0-9-]+)+) "
    r"(\"[^\"$`\\;&|<>()'\n]*\"|'[^'$`\\;&|<>()\"\n]*'|[A-Za-z0-9._/{}:=@+,-]+)(?=[ \t]*(?:$|&&|;|\|\||\n))")
# A forge.check.* value is a test or typecheck command, parsed strictly: a
# check tool with plain arguments; a package manager running `test`/`lint`/
# `typecheck`/`check` or `run|task <script name>`; go/cargo/... with a check
# subcommand; or a launcher (bunx, npx, uv run, python -m, ...) whose next
# word is a check tool. No option between a runner and its subcommand, no
# path (a `/` names any program, except Go's `./...`), and no gh, git, rm or
# shell anywhere: `gh pr merge 3` as a check would merge at Stop, unseen. Not
# a boundary: a check runs project code the agent can edit (package.json
# scripts, tests); it keeps owner-gated CLIs off the list.
_CHECK_TOOLS = {"tsc", "eslint", "biome", "prettier", "vitest", "jest", "pytest", "ruff", "mypy", "pyright"}
_CHECK_SCRIPTS = {"bun", "npm", "pnpm", "yarn"}
_CHECK_SUBCOMMANDS = {"go": {"test", "vet"}, "cargo": {"test", "check", "clippy"}, "dotnet": {"test", "build"},
                      "mvn": {"test", "verify"}, "gradle": {"test", "check"}, "mix": {"test"},
                      "rake": {"test", "spec"}, "composer": {"test"}, "deno": {"test", "task"}}
_CHECK_LAUNCHERS = {("bunx",), ("npx",), ("uvx",), ("bun", "x"), ("uv", "run"), ("python", "-m"), ("python3", "-m"),
                    ("pnpm", "exec"), ("npm", "exec"), ("yarn", "exec")}
_CHECK_NEVER = {"gh", "git", "rm", "sh", "bash", "zsh", "eval", "exec", "source", "xargs", "curl", "wget",
                "ssh", "sudo", "env", "dlx", "x"}


def _check_command_ok(words: list[str]) -> bool:
    if not words or any(("/" in w or w.startswith(".")) and w not in (".", "./...") for w in words):
        return False
    for launcher in _CHECK_LAUNCHERS:
        if tuple(words[:len(launcher)]) == launcher:
            rest = words[len(launcher):]
            return bool(rest) and rest[0] in _CHECK_TOOLS and not set(rest) & _CHECK_NEVER
    if set(words) & _CHECK_NEVER:
        return False
    head, sub = words[0], words[1] if len(words) > 1 else ""
    if head in _CHECK_TOOLS:
        return True
    if head in _CHECK_SCRIPTS:  # a package script by name; no `--key=value` (npm reads its config from them)
        named = sub == "run" and len(words) > 2 and bool(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9:_-]*", words[2]))
        return (sub in ("test", "lint", "typecheck", "check") or named) and not any("=" in w for w in words)
    if head == "make":
        return len(words) == 2 and bool(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_-]*", sub))
    if head in _CHECK_SUBCOMMANDS:
        return sub in _CHECK_SUBCOMMANDS[head]
    return False


def _forge_set_ok(m: re.Match) -> str:
    """`true` in place of an allowed forge setting, else the text unchanged."""
    key, words = m.group(2).lower(), m.group(3).strip("'\"").split()
    if key == "forge.check.timeout":
        ok = len(words) == 1 and words[0].isdigit()
    elif key.startswith("forge.check."):
        ok = _check_command_ok(words)
    else:
        ok = True
    return m.group(1) + "true" if ok else m.group(0)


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


_WHY = ["not a ticket-branch step the gate allows"]


def _ask(why: str) -> str:
    """Return "ask" and record why, for the hook's reason (T1022: the replay
    tool counts asks by cause). A nested decide() keeps the inner cause."""
    _WHY[0] = why
    return "ask"


def decide(command: str, cwd: str | None = None, root: str | None = None) -> str | None:
    """The hook's verdict. Never "allow" for a git command holding a character
    outside printable ASCII, tab and newline: Python's strip()/split() drop a
    non-breaking space the shell keeps in a word, so `feature/x<NBSP>` (a
    symref to main) would be judged as `feature/x` (T1018 review). Not for
    `gh pr create`: it splits on ASCII whitespace only (shlex) and compares
    --head exactly, and a PR title may hold an em dash."""
    verdict = _decide(command, cwd, root)
    if verdict == "allow" and re.search(r"[^\x20-\x7e\t\n]", command) \
            and not re.match(r"gh pr create ", command):
        return _ask("a character outside printable ASCII in a git command")
    return verdict


def _decide(command: str, cwd: str | None = None, root: str | None = None) -> str | None:
    # The forge CLI / preflight allow rules name a cwd-relative path; from any
    # folder but the project root it is whatever that folder holds.
    if re.search(r"(^|[\s;&|(])python3?\s+\.claude/scripts/", command) and (
            re.search(r"\b(cd|pushd|popd)\b", command)
            or (cwd and root and os.path.realpath(cwd) != os.path.realpath(root))):
        return _ask("the forge CLI by a relative path from outside the project root")
    here = cwd or os.getcwd()
    if _ALLOW.fullmatch(command.strip()):
        # Allow the push only while origin pushes where it fetches: a pushurl,
        # (push)insteadOf or second URL set in any config file redirects it.
        if command.strip().startswith("git push") and not (
                _origin_is_plain(here) and _pushable(command.split()[-1], here)):
            return _ask("a push the gate does not allow: the branch or origin's settings")
        return "allow"
    # T1017: the current branch, whatever its name, unless it is the default.
    current = _PUSH_CURRENT.fullmatch(command.strip())
    if current:
        name = current.group(1)
        return "allow" if name == _current_branch(here) and _pushable(name, here) \
            and _origin_is_plain(here) else _ask("a push the gate does not allow: the branch or origin's settings")
    if command.strip() == "git push":
        return "allow" if _bare_push_ok(here) else _ask("a bare git push the gate does not allow")
    # `git push [-u] origin` names the remote, not the branch: under push.default
    # simple or current git sends the current branch to the same name.
    if re.fullmatch(r"git push(?: -u| --set-upstream)? origin", command.strip()):
        name = _current_branch(here)
        return "allow" if name and _pushable(name, here) and _origin_is_plain(here) \
            and _push_default(here) in ("simple", "current") \
            else _ask("a push the gate does not allow: the branch or origin's settings")
    # T1018: `<allowed push> 2>&1 | tail -1 && git rev-parse <ref>`; the push
    # alone is judged by the rules above, so the suffix never loosens them.
    chained = _PUSH_THEN_CHECKS.fullmatch(command.strip())
    if chained and chained.group(1).strip() != command.strip():
        return "allow" if decide(chained.group(1), cwd, root) == "allow" else "ask"
    # T1022: `cd <worktree> && git rev-parse <ref> && <allowed push ...>`.
    before = _BEFORE_PUSH.fullmatch(command.strip())
    if before and (before.group(1) or before.group(2)):
        there = _own_worktree(before.group(1), here) if before.group(1) else here
        if not there:
            return _ask("cd to a folder that is not a worktree of this repo, before a push")
        return "allow" if decide(before.group(3), there, root) == "allow" else "ask"
    if _plain(command):
        return None
    # The usual commit shape, in full and nothing else: its message is a
    # quoted-delimiter heredoc (literal text), so its words are not searched.
    # bash ends a heredoc at the FIRST delimiter line, so no body line may start
    # with it; older shells (macOS bash 3.2) can end `$( )` at an unbalanced `)`
    # in the body, so its parentheses must balance. The regex pins every
    # character outside the body, so nothing else is left to check.
    m = _COMMIT_HEREDOC.fullmatch(command)
    if m and _inert_body(m.group(2), m.group(1)):
        return None
    # `gh pr create` has no allow rule: it pushes an unpushed branch itself, to
    # any name. The hook allows only the lone command with nothing to push.
    flat = re.sub(r"['\"\\]", "", command)
    if re.search(r"\bgh\b.*\bpr\b.*\b(create|new)\b", flat, re.DOTALL):
        _WHY[0] = "gh pr create with something besides known-safe flags, or chained"
        if not _lone_gh_pr_create(command, here):  # may name a narrower cause
            return "ask"
        return "allow" if _nothing_to_push(command, here) \
            else _ask("gh pr create on a branch it would push (not the pushed current branch)")
    # Fail closed: no guessing which segment runs git (`env git push`,
    # `xargs git push`, `bash -c '...'`). Quotes and backslashes are dropped
    # first (`git pu""sh`), and "push" counts inside a word (`pushInsteadOf`).
    # A search for the text (`rg "git push" docs/`) asks too — rare in a build.
    text = re.sub(r"['\"\\]", "", command).lower()
    has_git, has_push = bool(re.search(r"\bgit\b", text)), "push" in text
    if has_push and (has_git or re.search(r"\bgh\b", text)):  # gh repo create --push
        return _ask("a push the gate does not allow: chained, another remote or branch, or a refspec")
    # Any expansion beside push or git asks: it can spell a hidden push (`${G}t push`,
    # `git $(printf ...)`, `X=pu; Y=sh; git $X$Y`). The exceptions are
    # `$(git config KEY)`, which create-pr reads, and (T1022) a `$` that cannot
    # expand in an rg or grep pattern (_live_expansion).
    if has_push and re.search(r"[$`]", command):
        return _ask("a $ or backtick beside the word push")
    if has_git and _live_expansion(_SAFE_EXPANSION.sub("", command)):
        return _ask("a $ or backtick that can expand, in a command that runs git")
    # Repointing origin redirects an allowed push: a `git config` or `git remote`
    # write, an inline URL/include key (`git -c url.X.insteadOf=...`), or a
    # write to the repo's own config or hooks.
    # Quotes are dropped first: `git con""fig` is `git config`. T1022: the exact
    # `git config forge.<key> <value>` shape is taken out first.
    unquoted = re.sub(r"['\"\\]", "", _FORGE_SET.sub(_forge_set_ok, command))
    if has_git and _config_writes(unquoted):
        return _ask("a git config write outside forge.<key> <value>")
    if has_git and _remote_writes(text):
        return _ask("a git remote write")
    if re.search(r"\burl\.\S*insteadof|\bremote\.\S*url\b|\binclude(if)?\.", text):
        return _ask("a URL rewrite, remote URL or include key")
    # The repo's own config or hooks, however the path is spelled (`.git/./config`).
    for word in re.split(r"[\s;&|<>()=]+", unquoted):
        if word and not word.startswith("-") and \
                re.search(r"(^|/)\.git(/(config|hooks)(/.*)?)?$", posixpath.normpath(word), re.IGNORECASE):
            return _ask("a path naming the repo's .git, config or hooks")
    return None


# The documented forge shorthand (CLAUDE.md): its "$@" passes the function's
# own arguments to the forge CLI, the same as calling it directly.
_FORGE_FN = 'forge() { python3 .claude/scripts/forge/forge.py "$@"; }'
# T1022: the programs whose arguments may hold a `$` that cannot expand
# (`rg "pass$|fail$"`): they read a pattern and never run it or print it back.
# A program that might run text as shell code (git -c alias, rebase -x, trap,
# let, printf -v, a zsh glob qualifier, bash -c) is simply not on the list.
_INERT_PROGRAMS = {"rg", "grep"}
# What their output may be piped into: programs that only read text.
_PIPE_READERS = {"rg", "grep", "head", "tail", "wc", "uniq", "cut", "tr"}
# Anything that can make `rg` run something else: a function definition, a
# changed PATH, or a simple command that starts with a builtin that rebinds a
# name or reads code from elsewhere. Judged on each command's first word
# after assignments, keywords, options and redirections, with quotes, backslashes and line
# continuations removed as bash removes them (`'al'ias`, `"alias"`, `ali\\<nl>as`).
_REBINDERS = {"hash", "alias", "enable", "function", "eval", "source", ".", "builtin", "command", "unalias"}
_LEADERS = {"then", "do", "else", "elif", "if", "while", "until", "!", "{", "}", "time"}
_QUOTED = re.compile(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"")


def _rebinds(text: str, starts: list[int], ends: list[int]) -> bool:
    if re.search(r"\(\s*\)", _QUOTED.sub("", text)):  # name() { ...; }
        return True
    for start, end in zip(starts, ends):
        words = [re.sub(r"['\"\\]", "", w) for w in text[start:end].replace("\\\n", "").split()]
        if any(re.match(r"PATH\+?=", w) for w in words):
            return True
        while words and (words[0] in _LEADERS or re.fullmatch(r"[A-Za-z_]\w*\+?=.*|-\w+", words[0])
                         or re.fullmatch(r"\d*(?:[<>]{1,2}|&>>?|<>)&?\S*", words[0])):
            if re.fullmatch(r"\d*(?:[<>]{1,2}|&>>?|<>)&?", words.pop(0)) and words:
                words.pop(0)  # a redirection's target
        if words and words[0] in _REBINDERS:
            return True
    return False


_FD_REDIRECT = re.compile(r"\d?>&\d|\d?>>?/dev/null")


def _inert_segment(segment: str, programs: set[str]) -> bool:
    """One simple command whose literal first word is in `programs`, with no
    unquoted glob, brace, tilde or redirect to a file (a `$` string written
    to a file can run later), and no option that runs or prints its argument
    (`rg --pre`, `rg --replace`)."""
    words = segment.split()
    if not words or words[0] not in programs:
        return False
    outside = _FD_REDIRECT.sub("", _QUOTED.sub("", segment))
    return not re.search(r"[*?\[\]{}~<>]", outside) and not re.search(
        r"(?:^|\s)['\"]?(?:--pre|--replace|-r)\b", segment)


def _live_expansion(command: str) -> bool:
    """T1022: a `$` or backtick in the command may expand. Not counted: a bare
    `$?` (only ever digits), the documented forge() shorthand, and a `$` that
    cannot expand (inside single quotes, or inside double quotes right before
    `|` or the closing quote, as bash and zsh read it) when it sits in an
    argument of rg or grep, as a whole simple command whose output goes, if
    anywhere, only to programs that read text (_inert_segment). Everything
    else counts: a backtick, any other `$`, and what the scan does not model:
    an unquoted `<<` (a heredoc), `#` (a comment can hold a quote), `<(`/`>(`
    or an unbalanced quote."""
    text = command.replace(_FORGE_FN, "").replace("$?", "")
    if not re.search(r"[$`]", text):
        return False
    starts, ops, inert = [0], [], set()  # each simple command's start; the operator after it
    quote, i = "", 0
    while i < len(text):
        ch, nxt = text[i], text[i + 1:i + 2]
        if quote == "'":
            if ch == "'":
                quote = ""
            elif ch == "$":
                inert.add(len(starts) - 1)
        elif ch == "\\":
            i += 1  # the next character is literal
        elif ch == "`":
            return True
        elif ch == "$":
            if not (quote == '"' and nxt in ('|', '"')):
                return True
            inert.add(len(starts) - 1)
        elif quote == '"':
            quote = "" if ch == '"' else quote
        elif ch in "'\"":
            quote = ch
        elif ch == "#" or text.startswith("<<", i) or (ch in "<>" and nxt == "("):
            return True
        elif ch in ";&|\n()" and not (ch == "&" and (text[i - 1:i] in ("<", ">") or nxt == ">")):
            op = text[i:i + 2] if text[i:i + 2] in ("&&", "||", "|&") else ch
            ops.append(op)
            starts.append(i + len(op))
            i += len(op)
            continue
        i += 1
    if quote:
        return True
    ends = [starts[k + 1] - len(ops[k]) for k in range(len(ops))] + [len(text)]
    if inert and _rebinds(text, starts, ends):  # rg or grep may not be rg or grep: every $ counts
        return True
    ops.append("")
    for k in inert:
        if not _inert_segment(text[starts[k]:ends[k]], _INERT_PROGRAMS):
            return True
        while ops[k] in ("|", "|&"):  # every program its output reaches only reads it
            k += 1
            if not _inert_segment(text[starts[k]:ends[k]], _PIPE_READERS):
                return True
    return False


def _own_worktree(path: str, cwd: str) -> str | None:
    """T1022: `path` resolved, when it is the root of a worktree of the repo at
    `cwd` (`git worktree list`) sharing its git folder; otherwise None. The
    path must already be canonical (no `.`, `..` or `//`): bash's cd resolves
    `link/..` by text, realpath through the link, and they can differ."""
    def common(where: str) -> str:
        out = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=where,
                             capture_output=True, text=True, timeout=2, check=True).stdout.strip()
        return os.path.realpath(out)
    trimmed = path.rstrip("/") or "/"
    if posixpath.normpath(trimmed) != trimmed:
        return None
    try:
        real = os.path.realpath(path)
        listed = subprocess.run(["git", "worktree", "list", "--porcelain"], cwd=cwd, capture_output=True,
                                text=True, timeout=2, check=True).stdout
        roots = {os.path.realpath(line[9:]) for line in listed.splitlines() if line.startswith("worktree ")}
        if real in roots and os.path.isdir(real) and common(real) == common(cwd):
            return real
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def _remote_writes(text: str) -> bool:
    """Any `git ... remote` but the read-only forms: bare, `-v`, `get-url`, `show`."""
    for m in re.finditer(_GIT_SUB + r"remote\b([^;&|\n]*)", text):
        args = [a for a in m.group(1).split() if a not in ("-v", "--verbose")]
        if args and args[0] not in ("get-url", "show"):
            return True
    return False


# `gh pr create` flags allowed unattended, each as its own token (a short-flag
# cluster like `-dR` asks): nothing that names another repo, head or editor.
_GH_BOOL = {"--fill", "-f", "--fill-first", "--fill-verbose", "--draft", "-d",
            "--no-maintainer-edit", "--dry-run"}
_GH_VALUED = {"--title", "-t", "--body", "-b", "--body-file", "-F", "--base", "-B", "--label", "-l",
              "--assignee", "-a", "--reviewer", "-r", "--milestone", "-m", "--project", "-p"}


def _lone_gh_pr_create(command: str, cwd: str) -> bool:
    """`gh pr create` with only known-safe flags, and nothing else: no
    expansion, operator or newline."""
    if re.search(r"[\n\r$`]", command) or _unquoted_expansion(command):
        return False
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|<>()")
        lexer.whitespace_split = True
        lexer.commenters = ""  # `#` is checked as a word like any other
        tokens = list(lexer)
    except ValueError:
        return False
    if tokens[:3] != ["gh", "pr", "create"] or any(re.fullmatch(r"[;&|<>()]+", t) for t in tokens):
        return False
    i, rest = 0, tokens[3:]
    current = _current_branch(cwd)
    while i < len(rest):
        t = rest[i]
        if t in _GH_BOOL:
            i += 1
        # T1018: --head only as the current branch (never another branch or
        # `owner:branch`); _nothing_to_push then checks origin holds its HEAD.
        elif t in ("--head", "-H") and i + 1 < len(rest):
            if not current or rest[i + 1] != current:
                _WHY[0] = "gh pr create --head naming a branch other than the current one"
                return False
            i += 2
        elif t.startswith("--head="):
            if not current or t.split("=", 1)[1] != current:
                _WHY[0] = "gh pr create --head naming a branch other than the current one"
                return False
            i += 1
        elif t in _GH_VALUED and i + 1 < len(rest):
            if t in ("-F", "--body-file") and not _temp_md(os.path.join(cwd, rest[i + 1])):
                return False
            i += 2
        elif t.startswith("--") and "=" in t and t.split("=", 1)[0] in _GH_VALUED:
            if t.startswith("--body-file=") and not _temp_md(os.path.join(cwd, t.split("=", 1)[1])):
                return False
            i += 1
        else:
            return False
    return True


def _temp_md(path: str) -> bool:
    """A body file gh posts into a public PR: only an existing .md file in the
    temp folder, where create-pr writes it (`-F .env` or `-F -` asks). Resolved
    through symlinks, so a link in /tmp to a secret asks."""
    real = os.path.realpath(path)
    temps = {os.path.realpath(d) + "/" for d in ("/tmp", tempfile.gettempdir())}
    return real.endswith(".md") and os.path.isfile(real) and real.startswith(tuple(temps))


# The only origin and push settings an allowed push may run with; anything
# else (push.followTags, remote.origin.receivepack, .vcs, .push, .pushurl,
# .mirror) changes what the push sends or runs, so it asks.
_PUSH_CONFIG_OK = {"remote.origin.url", "remote.origin.fetch", "remote.origin.gh-resolved",
                   "remote.origin.prune", "push.default", "push.autosetupremote"}
# push.default upstream/tracking sends `<name>` to the branch it tracks (main).
_PUSH_DEFAULT_OK = {"simple", "current", "matching", "nothing"}


def _unquoted_expansion(command: str) -> bool:
    """A brace, glob or tilde outside quotes: bash expands it after the hook has
    read the words (`-t {x,-R,evil/r}` runs as `-t x -R evil/r`)."""
    quote, escaped = "", False
    for ch in command:
        if escaped:
            escaped = False
        elif ch == "\\" and quote != "'":
            escaped = True
        elif quote:
            quote = "" if ch == quote else quote
        elif ch in "'\"":
            quote = ch
        elif ch in "{}*?[]~":
            return True
    return False


def _is_local_branch(name: str, cwd: str) -> bool:
    """`name` is a local branch, not also a tag (a tag push can start release CI)
    and not a symref (`feature/x` -> refs/heads/main pushes main)."""
    def ref_exists(ref: str) -> bool:
        return subprocess.run(["git", "show-ref", "--verify", "--quiet", ref], cwd=cwd,
                              capture_output=True, timeout=2).returncode == 0
    try:
        full = subprocess.run(["git", "rev-parse", "--symbolic-full-name", f"refs/heads/{name}"], cwd=cwd,
                              capture_output=True, text=True, timeout=2).stdout.strip()
        return ref_exists(f"refs/heads/{name}") and not ref_exists(f"refs/tags/{name}") \
            and full == f"refs/heads/{name}"
    except (OSError, subprocess.SubprocessError):
        return False


def _origin_is_plain(cwd: str) -> bool:
    """origin has one push URL and it is its configured fetch URL, unrewritten,
    and no origin or push setting outside _PUSH_CONFIG_OK is set in any scope."""
    try:
        def git(*args: str) -> str:
            return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True,
                                  timeout=2, check=True).stdout.strip()
        # core.sshCommand runs on every ssh push; .git/hooks and core.hooksPath
        # (husky) run too, and are left to the documented known limits.
        found = subprocess.run(["git", "config", "--get-regexp", r"^(remote\.origin\.|push\.|core\.sshcommand$)"],
                               cwd=cwd, capture_output=True, text=True, timeout=2)
        if found.returncode not in (0, 1):  # 1: nothing set
            return False
        for line in found.stdout.splitlines():
            key, _, value = line.partition(" ")
            if key.lower() not in _PUSH_CONFIG_OK or \
                    (key.lower() == "push.default" and value.strip().lower() not in _PUSH_DEFAULT_OK):
                return False
        urls = git("remote", "get-url", "--push", "--all", "origin").splitlines()
        return len(urls) == 1 and urls[0] == git("config", "--get", "remote.origin.url")
    except (OSError, subprocess.SubprocessError):
        return False


def _nothing_to_push(command: str, cwd: str) -> bool:
    """True when `gh pr create` would push nothing: the current branch is one
    the gate pushes (_pushable) and HEAD is what origin/<same name> holds
    (pushed with or without -u)."""

    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True,
                              timeout=2, check=True).stdout.strip()
    try:
        branch = git("symbolic-ref", "--short", "HEAD")
        return _pushable(branch, cwd, pushing=False) \
            and git("rev-parse", "HEAD") == git("rev-parse", f"refs/remotes/origin/{branch}")
    except (OSError, subprocess.SubprocessError):
        return False


def _current_branch(cwd: str) -> str | None:
    try:
        out = subprocess.run(["git", "symbolic-ref", "--short", "-q", "HEAD"], cwd=cwd,
                             capture_output=True, text=True, timeout=2)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() or None if out.returncode == 0 else None


def _pushable(name: str, cwd: str, pushing: bool = True) -> bool:
    """A branch the gate may push: a safe name, a local branch (not a tag or a
    symref), not main or master, and not what origin's HEAD names. With
    origin's HEAD unknown locally (a repo pushed, never cloned) the default
    could be any name (`develop`), so only a feature/ or fix/ name passes.
    A name outside feature/ and fix/ is pushed only while origin does not
    hold it yet: a branch someone else shares (`release/1.2`, `production`)
    is a PR target, not a ticket branch. `pushing=False` (gh pr create, which
    pushes nothing) skips that last check."""
    if not re.fullmatch(_NAME, name) or name in _DEFAULT_NAMES:
        return False
    try:
        head = subprocess.run(["git", "symbolic-ref", "--short", "-q", "refs/remotes/origin/HEAD"], cwd=cwd,
                              capture_output=True, text=True, timeout=2).stdout.strip()
        ticket = re.fullmatch(_BRANCH, name)
        if not ticket and (not head or (pushing and subprocess.run(
                ["git", "show-ref", "--verify", "--quiet", f"refs/remotes/origin/{name}"],
                cwd=cwd, capture_output=True, timeout=2).returncode == 0)):
            return False
    except (OSError, subprocess.SubprocessError):
        return False
    return head != f"origin/{name}" and _is_local_branch(name, cwd)


def _push_default(cwd: str) -> str:
    """push.default as git reads it (unset is simple), or "" when unreadable."""
    try:
        out = subprocess.run(["git", "config", "--get", "push.default"], cwd=cwd, capture_output=True,
                             text=True, timeout=2)
    except (OSError, subprocess.SubprocessError):
        return ""
    return {0: out.stdout.strip().lower(), 1: "simple"}.get(out.returncode, "")


def _bare_push_ok(cwd: str) -> bool:
    """`git push` with no arguments sends exactly the current branch to the
    same name on origin: a pushable current branch, a plain origin, push.default
    unset, simple or current (matching would push main too), no pushRemote
    or remote.pushDefault but origin, and for simple an upstream of the same
    name on origin."""
    branch = _current_branch(cwd)
    if not branch or not _pushable(branch, cwd) or not _origin_is_plain(cwd):
        return False
    def get(key: str, default: str | None = None) -> str | None:
        """git's own lookup: the section and name ignore case, the branch
        (subsection) does not, so another branch's settings never stand in."""
        out = subprocess.run(["git", "config", "--get", key], cwd=cwd, capture_output=True, text=True, timeout=2)
        if out.returncode not in (0, 1):
            raise subprocess.SubprocessError(out.stderr)
        return out.stdout.strip() if out.returncode == 0 else default

    try:
        mode = (get("push.default", "simple") or "").lower()
        if mode not in ("simple", "current") or get("remote.pushDefault", "origin") != "origin" \
                or get(f"branch.{branch}.pushRemote", "origin") != "origin":
            return False
        remote, merge = get(f"branch.{branch}.remote"), get(f"branch.{branch}.merge")
    except (OSError, subprocess.SubprocessError):
        return False
    tracks_same = remote == "origin" and merge == f"refs/heads/{branch}"
    return tracks_same or (mode == "current" and remote in (None, "origin"))


_SAFE_EXPANSION = re.compile(r"\$\(git config [\w.-]+\)")
_COMMIT_HEREDOC = re.compile(
    r"git commit(?: -[\w-]+)* -m \"\$\(cat <<'(\w+)'\n(.*)\n\1\n\)\"\s*", re.DOTALL)


def _inert_body(body: str, delimiter: str) -> bool:
    depth = 0
    for ch in body:
        depth += {"(": 1, ")": -1}.get(ch, 0)
        if depth < 0:
            return False
    return depth == 0 and not any(line.startswith(delimiter) for line in body.split("\n"))


_GIT_SUB = r"\bgit(?:\s+-\S+(?:\s+\S+)?)*?\s+"
_CONFIG_READ_FLAGS = {"--get", "--get-all", "--get-regexp", "--get-urlmatch", "--list", "-l",
                      "--show-origin", "--show-scope", "--name-only", "--null", "-z", "--type",
                      "--bool", "--int", "--path", "--default", "--global", "--local", "--system",
                      "--worktree", "--file", "-f", "--blob", "--includes", "--no-includes"}


def _config_writes(command: str) -> bool:
    """True when some `git ... config` in the command may write: any option
    outside the read set, or two or more operands (`key value`). Unparseable
    means it may."""
    for m in re.finditer(_GIT_SUB + r"config\b([^;&|\n]*)", command, re.IGNORECASE):
        args = None
        # Inside `"$(git config key)"` the capture ends with `)"`; trim that once.
        for text in (m.group(1), m.group(1).rstrip(")\"' ")):
            try:
                args = shlex.split(text)
                break
            except ValueError:
                continue
        if args is None:
            return True
        operands, i = [], 0
        while i < len(args):
            a = args[i]
            if a.startswith("-"):
                key = a.split("=", 1)[0]
                if key not in _CONFIG_READ_FLAGS:
                    return True
                if key in {"--file", "-f", "--blob", "--type", "--default"} and "=" not in a:
                    i += 1  # the option's value
            else:
                operands.append(a)
            i += 1
        if len(operands) >= 2:
            return True
    return False


def _decision() -> tuple[str, str] | None:
    raw = read_stdin_to_eof()
    if raw is None or not raw.strip():
        return None  # no envelope: not a tool call (a manual run)
    envelope = json.loads(raw)
    command = (envelope.get("tool_input") or {}).get("command")
    if not isinstance(command, str):
        raise ValueError("Bash call without a command")
    _WHY[0] = "not a ticket-branch step the gate allows"
    verdict = decide(command, cwd=envelope.get("cwd"), root=os.environ.get("CLAUDE_PROJECT_DIR"))
    if verdict == "allow":
        return verdict, "a ticket-branch step an unattended run may take"
    if verdict == "ask":
        return verdict, f"push gate: {_WHY[0]} (hooks/forge/ticket-branch-guard.py)"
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
