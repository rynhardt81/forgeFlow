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
  cd <the project root> && <anything>   — T1024: judged as the rest alone
      (T1035: or a worktree of it, as above; the rest is judged from there)
  `git stash push` is not a push (T1035): those words alone don't ask
where <name> is letters, digits, `.`, `_`, `-`, `/` (no `..`, no `//`).
Denies (T1024), naming the forge command that does the step whole, with its
checks inside: `gh pr create`/`gh pr new` run as a command (`forge pr open`);
a force push (-f, --force, --force-with-lease, +<branch>) of a ticket branch
to origin, or `git rebase --onto` (`forge restack`); the forge CLI beside a
`cd` or from outside the project root; a ticket-branch push in a chain the
gate asks on. T1027: `gh pr merge` in any form (`forge merge` for tier 1–2;
a PR a person merges is the owner's, with the command forge merge prints);
`rm AGENTS.md` (`forge clean --scratch`). A deny costs no owner time; the
build reads it and switches. T1044: also behind `if`/`then`/`do`/`!`/`{`, a
prefix (env, nohup, timeout …), an assignment or a shell's -c string; only a
plain ticket-branch push there keeps its ask (`PATH=… git push …`).
A push to main, master, origin's HEAD or another remote is never one of
these shapes, so it still asks.
T1055: before any rule, a variable set once to plain text (`S=/tmp/x` on its
own line) is written into later words (hooks/_shell_literals.py), so `git -C
$S/wt …` is judged as the folder it names; a `$` in an interpreter's
single-quoted inline code, `$\\` in a double-quoted rg/grep pattern and a
JavaScript `.push(` call do not count.
T1083: a plain reading command beside git (`git status; tail push.log; echo $i`)
is left out of the push-word and `$` checks when the gate knows every command
on the line and none can use the reader's text (_without_readers).
Asks (fail closed) for the forms it recognises: a command that names `git`
or `gh` and `push` after quotes and backslashes are dropped (the default
branch, HEAD, refspecs, force, delete, mirror, `--mirr`, other remotes,
chains, `env git push`, `gh repo create --push`), an expansion next to push, or one next
to git that can expand (T1022: not a bare `$?`, the forge() shorthand under
any name but a program the gate reads (T1027), or a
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
(`.GIT/./config`), and a `gh pr create`/`gh pr new` it cannot place as a command. A lone
`git commit`, `git add` or forge CLI call with no newline, `$`, backtick, `#`
or operator is exempt, so a message or path that says "push" does not stall.
T987: also asks on pushes that never say "push": `git send-pack`; a `gh api`
write to git/refs, contents, merges or merge-upstream (a branch delete names
`forge restack`), a GraphQL ref, commit or merge mutation, `gh repo sync
<repo>`; a decoder (base64, rev, xxd …) piped into a shell, `xargs git` with no
named git command; `git config edit`, an init or clone template, a glob that
can match .git/config or .git/hooks.
It is not a complete denylist: anything it does not recognise gets no
decision and goes to the permission rules (in auto mode, the classifier).
Not recognised: other disguises (a script file, a brace holding a slash, `curl … | sh`, `eval`, a shell
string or `<(…)` built from decoded text), an address or a GraphQL query that
comes from a variable, a file or stdin, other GitHub calls that move a branch
(update-branch, a rename), curl to GitHub's API, writes to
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
from collections import deque
import os
import re
import posixpath
import shlex
import subprocess
import sys
import tempfile
from fnmatch import translate
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:  # a failed import must still ask, not crash past the guard
    from _hooklib import read_stdin_to_eof  # blocking, deadline: never half an envelope
except Exception as _import_error:  # noqa: BLE001
    def read_stdin_to_eof(timeout: float = 3.0, _e=_import_error):  # type: ignore[misc]
        raise RuntimeError(f"hook library unavailable: {_e}")
try:  # T1055: literal `S=/path` variables written in; without the module every `$` counts, as before
    from _shell_literals import _SHELL_NAMES, readings
except Exception:  # noqa: BLE001
    _SHELL_NAMES = None  # then no assignment or loop is a known command (_plain_name)

    def readings(command: str) -> list[str]:  # type: ignore[misc]
        return [command]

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
# word is a check tool. The program is a plain name (a path names any
# program); its arguments may name test paths. No gh, git, rm or shell
# anywhere, by basename: `gh pr merge 3` as a check would merge at Stop, unseen. Not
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
    if not words or {posixpath.basename(w) for w in words} & _CHECK_NEVER:  # the program: a name in a set below
        return False
    for launcher in _CHECK_LAUNCHERS:
        if tuple(words[:len(launcher)]) == launcher:
            return len(words) > len(launcher) and words[len(launcher)] in _CHECK_TOOLS
    head, sub = words[0], words[1] if len(words) > 1 else ""
    if head in _CHECK_TOOLS:
        return True
    if head in _CHECK_SCRIPTS:  # a package script by name; npm, pnpm and yarn read config from `--key=value`
        named = sub == "run" and len(words) > 2 and bool(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9:_-]*", words[2]))
        return (sub in ("test", "lint", "typecheck", "check") or named) \
            and not (head != "bun" and any("=" in w for w in words))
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


# Three unquoted words, spaces or tabs between, matched on the command as
# written: a quote, newline or `;` inside them (`git\nstash push`) is not it.
_STASH_PUSH = re.compile(r"(?<![^\s;&|(])git[ \t]+stash[ \t]+push(?![^\s;&|)])")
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
    symref to main) would be judged as `feature/x` (T1018 review).
    T1072: each reading of the command is judged and the strictest wins."""
    best, why = "unset", _WHY[0]
    for reading in readings(command):
        verdict = _decide_reading(reading, cwd, root)
        if best == "unset" or _STRICTNESS.get(verdict, 2) > _STRICTNESS.get(best, 2):
            best, why = verdict, _WHY[0]
    _WHY[0] = why
    return best


_STRICTNESS = {"allow": 0, None: 1, "ask": 2, "deny": 3}


def _decide_reading(command: str, cwd: str | None, root: str | None) -> str | None:
    verdict = _decide(command, cwd, root)
    if verdict == "allow" and re.search(r"[^\x20-\x7e\t\n]", command):
        return _ask("a character outside printable ASCII in a git command")
    # T1024: a routine step a forge command does whole is denied, naming the
    # command: a deny costs no owner time, the build reads it and switches.
    # Only exact shapes are replaced (a force push of a ticket branch to
    # origin, not of main), so a real risk with no forge command still asks.
    replaced = _replaced(command, verdict, cwd or os.getcwd())
    if replaced:
        _WHY[0] = f"{replaced}{_DENY_TAIL}"
        return "deny"
    unread = _unread(command)
    if verdict not in ("ask", "deny") and unread and any(_names_step(t) for t in [command, *unread]):
        return _ask("a line the gate cannot parse names a hand-written step")
    if verdict not in ("ask", "deny") and _inner_step(command):
        return _ask("a gh pr create, git push or rebase --onto inside a double-quoted $(…)")
    if verdict not in ("ask", "deny") and (quiet := _quiet_push(command)):
        return _ask(quiet)
    return verdict


_CREATE_PR_PATH = re.compile(r"[\w.-]*/create[-_]pr(?=/|\b)[\w./*-]*|[\w./-]*create[-_]pr/[\w./*-]*")


def _inner_step(command: str) -> bool:
    """Owner, 21 Dec 2026: inside a double-quoted `$(…)` a create, push or
    `rebase --onto` asks (`_replaced` denies only a merge and rm AGENTS.md there)."""
    outer = {tuple(w) for w in _segments(command, inner=False) or []}
    return any(_step_words(w) for w in _segments(command) or [] if tuple(w) not in outer)


def _step_words(words: list[str], depth: int = 0) -> bool:
    """A create, push or `rebase --onto` in one simple command, or in a shell
    `-c` string in it (three deep; deeper, or a string the scan refuses, asks)."""
    names = [posixpath.basename(w).lower() for w in words]
    shell = next((i for i, n in enumerate(names) if n in _SHELLS), None)
    for w in words[shell + 1:] if shell is not None else []:
        inner = _segments(w)
        if depth >= 3 or inner is None or any(_step_words(x, depth + 1) for x in inner):
            return True  # an unread -c string asks too: this path only asks
    # broad, as this only asks: past any prefix, option or `-C dir`
    git = names.index("git") + 1 if "git" in names else None
    gh = names.index("gh") + 1 if "gh" in names else None
    if git and ("push" in names[git:] or ("rebase" in names[git:] and any(
            x.split("=")[0] == "--onto" for x in words[git:]))):
        return True
    return bool(gh and "pr" in names[gh:] and {"create", "new"} & set(names[gh:]))


def _unread(command: str, depth: int = 0) -> list[str]:
    """The texts the gate does not read as commands, so T1045's floor judges
    each (a `-c` string decoded, so its own quoting cannot hide a step):
    the line does not parse (T1045); it holds a comment (owner, 21 Dec 2026:
    a comment naming a step asks, as it did while a comment's apostrophe made
    the line unparseable); or a `bash -c` string in it is unread (T1046:
    `bash -c 'echo ${HOME}; g\\h pr merge 1'`)."""
    segments = _segments(command)
    if segments is None:
        return [command]
    texts = [command] if _commented(command) else []  # and still look inside its -c strings
    for words in segments:
        # every word after the first shell's name, not only the one after -c
        # (`BASH -xc`, `-o x -c`); nested past three shells: unread
        i = next((i for i, w in enumerate(words) if posixpath.basename(w).lower() in _SHELLS), None)
        if i is not None and depth >= 3:
            return [command]
        for w in words[i + 1:] if i is not None else []:
            texts += _unread(w, depth + 1)
    return texts


_FORGE_CLI = re.compile(r"(^|[\s;&|(])python3?\s+\.claude/scripts/")
# T1024: `cd <the project root> && …` (trial 3 #12): a literal absolute path,
# first, then `&&` or `;`: the rest is judged as run from the root.
_CD_ROOT = re.compile(r"cd (/[A-Za-z0-9._/@+-]+) *(?:&&|;) *")


def _decide(command: str, cwd: str | None = None, root: str | None = None) -> str | None:
    at = _CD_ROOT.match(command)
    if at and root and posixpath.normpath(at.group(1).rstrip("/") or "/") == (at.group(1).rstrip("/") or "/"):
        # T1035: a linked worktree of the project is a project root too.
        there = os.path.realpath(root) if os.path.realpath(at.group(1)) == os.path.realpath(root) \
            else _own_worktree(at.group(1), root)
        if there and there != os.path.realpath(root) and _FORGE_CLI.search(command) and not _same_forge(there, root):
            there = None  # a worktree's forge CLI that is not the root's: judged as a cd away
        if there:
            return _decide(command[at.end():], there, there)  # the rest in full: a later cd is judged there
    # The forge CLI / preflight allow rules name a cwd-relative path; from any
    # folder but the project root (or a worktree of it) it is whatever that folder holds.
    if _FORGE_CLI.search(command) and (
            re.search(r"\b(cd|pushd|popd)\b", command)
            or (cwd and root and os.path.realpath(cwd) != os.path.realpath(root)
                and not ((wt := _own_worktree(cwd, root)) and _same_forge(wt, root)))):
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
        return "allow" if _decide(chained.group(1), cwd, root) == "allow" else "ask"
    # T1022: `cd <worktree> && git rev-parse <ref> && <allowed push ...>`.
    before = _BEFORE_PUSH.fullmatch(command.strip())
    if before and (before.group(1) or before.group(2)):
        there = _own_worktree(before.group(1), here) if before.group(1) else here
        if not there:
            return _ask("cd to a folder that is not a worktree of this repo, before a push")
        return "allow" if _decide(before.group(3), there, root) == "allow" else "ask"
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
    # `gh pr create` pushes an unpushed branch itself, to any name. T1024: run
    # as a command it is `forge pr open` (decide() denies it); a mention the
    # parse cannot place (quoted, in backticks) asks.
    flat = re.sub(r"['\"\\]", "", command)
    # T1055: only a path component that says create-pr (`skills/create-pr/`) is no mention
    if re.search(r"\bgh\b.*\bpr\b.*\b(create|new)\b", _CREATE_PR_PATH.sub(" ", flat), re.DOTALL):
        return _ask("gh pr create, not as a command of its own")
    # Fail closed: no guessing which segment runs git (`env git push`,
    # `xargs git push`, `bash -c '...'`). Quotes and backslashes are dropped
    # first (`git pu""sh`), and "push" counts inside a word (`pushInsteadOf`).
    # A search for the text (`rg "git push" docs/`) asks too — rare in a build.
    text = re.sub(r"['\"\\]", "", command).lower()
    # T1035: `git stash push` saves local changes and sends nothing (git never
    # lets an alias shadow a built-in): those words alone are not a push, so a
    # chain that stashes is judged by every check below; any other "push" asks.
    has_git = bool(re.search(r"\bgit\b", text))
    # T1055: `.push(` is a method call in inline JavaScript (`a.push(x)`), never a git subcommand.
    # T1073: unless the command names git or a way to start a program: a git library's push is a `.push(` too.
    named = bool(_STARTS_PROGRAM.search(text))  # the ticket's rule, whatever runs the code (ruby, pypy …)
    starts = named and bool(_INLINE_RUN.search(text))
    unpushed = command if named else _METHOD_PUSH.sub(" ", command)
    # T1083: a reader beside git (`git status; tail push.log; echo $i`) is left out of this check and the `$` ones
    beside = _without_readers(unpushed)
    # T987: `git send-pack` is the program a push runs
    has_push = bool(re.search(r"push|send-pack", re.sub(r"['\"\\]", "", _STASH_PUSH.sub(" ", beside)).lower()))
    if has_push and (has_git or re.search(r"\bgh\b", text)):  # gh repo create --push
        return _ask("a push the gate does not allow: chained, another remote or branch, or a refspec")
    # After the chained-push reason above, which _replaced turns into a deny. Here:
    # nodegit, pygit2, dulwich (no word `git`); `.push (`, `["push"](`, `import push`.
    if starts and has_push:
        return _ask("the word push beside a git library or a way to start a program")
    # Any expansion beside push or git asks: it can spell a hidden push (`${G}t push`,
    # `git $(printf ...)`, `X=pu; Y=sh; git $X$Y`). The exceptions are
    # `$(git config KEY)`, which create-pr reads, and (T1022) a `$` that cannot
    # expand in an rg or grep pattern (_live_expansion).
    if has_push and re.search(r"[$`]", beside):
        return _ask("a $ or backtick beside the word push")
    if has_git and _live_expansion(_SAFE_EXPANSION.sub(r'\1""', beside)):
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
    if re.search(r"\burl\.\S*insteadof|\bremote\.\S*url\b|\binclude(if)?\.|\binit\.templatedir\b|\bgit_template_dir=", text):
        return _ask("a URL rewrite, remote URL, include or template key")
    # The repo's own config or hooks, however the path is spelled (`.git/./config`).
    for word in re.split(r"[\s;&|<>()=]+", unquoted):
        if word and not word.startswith("-") and \
                re.search(r"(^|/)\.git(/(config|hooks)(/.*)?)?$", posixpath.normpath(word), re.IGNORECASE):
            return _ask("a path naming the repo's .git, config or hooks")
        if word and _globs_git(word):
            return _ask("a pattern that can match the repo's .git/config or .git/hooks")
    return None


_FORGE = "python3 .claude/scripts/forge/forge.py"
_DENY_TAIL = "; if that command fails, stop and tell the owner; don't work around it"
_OPEN = (f"open or update a PR with `{_FORGE} pr open <T###> --base <target> --title <title> --body-file "
         "<temp .md>`: it pushes the ticket branch, checks origin holds it, opens the PR (or finds the open "
         "one) and records forge task pr")
_RESTACK = (f"after a PR merged, `{_FORGE} restack <merged PR>` retargets, rebases and force-pushes (with a "
            "lease) every PR stacked on it, then deletes its branch; forge merge runs it itself")
# T1027: the build never merges by hand; a PR a person merges is the owner's.
_MERGE = (f"merge a tier 1 or 2 PR with `{_FORGE} merge <N> --task <T###> --base <target>`: it looks up the full "
          "head, merges only at it once the checks pass, and restacks; a PR a person merges (tier 3, a one-way "
          "door, an override) is the owner's: announce the waiting line forge merge prints, with the command "
          "they run, and leave it to them")
_CLEAN = (f"remove the AGENTS.md a tool wrote into the project root with `{_FORGE} clean --scratch AGENTS.md` "
          "(only while git lists it as untracked)")
# Push options a ticket-branch push may carry; anything else (--mirror,
# --delete, --all, --tags, -o, --repo, ...) is not one of the replaced shapes.
_PUSH_OPTS = {"-u", "--set-upstream", "-q", "--quiet", "-v", "--verbose", "--porcelain"}
_FORCE_OPTS = {"-f", "--force", "--force-with-lease", "--force-if-includes"}


# bash's and zsh's operators, longest first, as they read a run of punctuation:
# zsh's `&>|`, `>>|`, `>>&`, `>&|` clobber or append (bash refuses those lines,
# so nothing runs), and `<(`/`>(` open a process substitution, a command.
_OPERATOR = re.compile(r"&>>|&>\||>>&\||>>&|>>\||>&\||<<<|<\(|>\(|&>|>>|>&|<&|>\||<>|<<|&&|\|\||\|&|;;|[;&|<>()\n]")


_OPERATOR_CHARS = frozenset(";&|<>()\n")


# T1046: one left-to-right scan reads a line as bash and zsh do. Three passes
# (join `\`-newlines, drop heredoc bodies by regex, split words) each misread
# what another had not seen yet: `echo a\\`-newline joined an escaped
# backslash, `<<EOF` inside quotes or a comment dropped the lines after it,
# and a `#` comment holding an apostrophe opened a quote.


def _heredoc_end(text: str, i: int, delim: str, quoted: bool, tabs: bool) -> int:
    """Where the text after a heredoc's body and end line resumes: the body
    starts at `i` (after the newline that ends the `<<` line) and ends at the
    first line equal to `delim` (leading tabs dropped for `<<-`). Unless the
    delimiter was quoted, a `\\`-newline in the body joins two lines first, so
    `a\\`-newline-`EOF` does not end it (bash and zsh alike). No end: the rest
    of the text is body, which bash warns of: -1, so the line is refused."""
    n = len(text)
    while i < n:
        j, line = i, []
        while j < n and text[j] != "\n":
            if not quoted and text[j] == "\\" and j + 1 < n:
                if text[j + 1] == "\n":
                    j += 2
                    continue
                line.append(text[j])
                j += 1
            line.append(text[j])
            j += 1
        line = "".join(line)
        i = j + 1
        if (line.lstrip("\t") if tabs else line) == delim:
            return i
        if (line.lstrip("\t") if tabs else line).startswith(delim + ")"):
            return -1  # bash 3.2 ends a body inside `$(` at `EOF)`, zsh does not: refused anywhere
        if not quoted and ("$(" in line or "`" in line or any(
                not _PLAIN_BRACE.match(line, m.start()) for m in re.finditer(r"\$\{", line))):
            return -1  # an unquoted body runs its substitutions (`${ cmd; }` too): refused, the floor asks
    return -1


# What the scan reads; anything else in these places is refused (T1046).
_PLAIN_DELIMITER = re.compile(r"[\w.-]+|'[\w.-]+'|\"[\w.-]+\"")  # `EOF`, `'END-BODY'`, `"PR_BODY"`
_PLAIN_BRACE = re.compile(  # `${X:-main}`, `${f%%:*}`, `${a[1]}`, `${p//a/b}`; no quote, `\\`, `$` or backquote
    r"\$\{[A-Za-z_]\w*(?:\[[\w@*]*\])?(?:(?::?[-=+?]|##?|%%?|//?)[^\"'`\\$}]*)?\}")
_COMMENT_AFTER = ("", " ", "\t", "\n", ";", "&", "|")  # a `#` after these, outside `(…)`, starts a comment


def _before(text: str, i: int) -> str:
    """The character before `i`, past any `\\`-newlines (they join; `\\\\`
    before a newline is an escaped backslash, which does not)."""
    while text[i - 2:i] == "\\\n":
        k = i - 1
        while k > 0 and text[k - 1] == "\\":
            k -= 1
        if (i - 1 - k) % 2 == 0:  # an even run of backslashes: the last one is escaped
            break
        i -= 2
    return text[i - 1:i]


def _lex(text: str, i: int, nested: int):
    """Words and operator runs from `i` (see _shell_tokens). `nested`: inside
    a `$(` in double quotes (how many deep), which ends at its unmatched `)`.
    Returns (tokens, the tokens of the commands inside double-quoted `$(…)`,
    index after it, whether a comment was dropped). None for what this scan
    does not read: an unbalanced quote, an unclosed `$(` in double quotes, a
    trailing backslash, `$'…'`, `((`, `$[`, a backquote, an unquoted `${` (in
    double quotes, any but _PLAIN_BRACE), a `$` before a continuation, `<<` in
    a subscript, `<< (`, a heredoc delimiter that is not
    _PLAIN_DELIMITER, a heredoc that never ends or holds a line `EOF)`, a `(`
    or `)` while a heredoc is pending, `$(` nested past 20, and a `#` at a
    word start that does not follow _COMMENT_AFTER outside `(…)` (zsh reads
    `(#i)`, `(a)#`, `<1-5>#` as patterns, bash as comments)."""
    tokens: list[tuple[str, bool, bool]] = []
    word: list[str] | None = None
    dash = quoted = False
    heredocs: list[tuple[str, bool, bool]] = []  # delimiter, quoted, <<- : bodies start at the next newline
    want: deque[bool] = deque()  # the `<<`s still waiting for their delimiter word (True for `<<-`)
    subs: list[tuple[str, bool, bool]] = []  # the commands inside a double-quoted `$(…)`
    commented = False  # a `#` comment was dropped (its text is judged by T1045's floor)
    depth, n = 0, len(text)

    def end_word(end: int) -> bool:
        """False for a heredoc delimiter the scan does not read: not a plain
        word, bare or wholly quoted, or one running on into `(`, `<`, `>`."""
        nonlocal word
        if word is not None:
            value = "".join(word)
            tokens.append((value, False, dash))
            if want:
                if not _PLAIN_DELIMITER.fullmatch(text[start:end]) or text[end:end + 1] in ("(", "<", ">"):
                    return False
                heredocs.append((value, quoted, want.popleft()))
            word = None
        return True

    while i < n:
        ch = text[i]
        if ch == "\\" and text.startswith("\n", i + 1):
            i += 2  # a continuation: joins, outside quotes, wherever it sits
            continue
        if word is None and ch == "#" and (depth > 0 or _before(text, i) not in _COMMENT_AFTER):
            return None  # zsh reads `(#i)`, `(a)#`, `<1-5>#` as patterns, bash as comments
        if word is None and ch == "#":
            j = text.find("\n", i)  # a comment, to its newline (a `\` there continues nothing)
            commented = True
            i = n if j < 0 else j
            continue
        if ch in " \t" or ch in _OPERATOR_CHARS:  # not \r: bash keeps it in the word
            adjacent = word is not None and "".join(word)
            if not end_word(i):
                return None
            if ch not in _OPERATOR_CHARS:
                i += 1
                continue
            j = i
            while j < n and text[j] in _OPERATOR_CHARS and not (heredocs and text[j - 1:j] == "\n" and j > i):
                j += 1
            run = text[i:j]
            k = j
            while text.startswith("\\\n", k):
                k += 2
            if k > j and k < n and (text[k] in _OPERATOR_CHARS or (run.endswith("<<") and text[k] == "-")):
                return None  # an operator split by continuations (`<\\`-newline-`<`, `<<\\`-newline-`-`): not read
            if "((" in run or ((want or heredocs) and ("(" in run or ")" in run)):
                # arithmetic `((x<<2))`; or a `(`/`)` while a heredoc waits for its
                # delimiter or body (`echo $(cat <<E)`: the shells end it empty at `)`)
                return None
            for k, c in enumerate(run):
                depth += (c == "(") - (c == ")")
                if depth < 0 and not nested:
                    depth = 0
                elif depth < 0:
                    if run[:k]:
                        tokens.append((run[:k], True, False))
                    return tokens, subs, i + k + 1, commented
            ops = _OPERATOR.findall(run)
            if re.search(r"(?<!<)<<\(", run) and ops.count("<<") > 1:
                return None  # `<<(` beside another `<<`: not read
            for op in ops if not re.search(r"(?<!<)<<\(", run) else []:  # zsh: `<<(` is `< <(…)`
                if op == "<<":
                    if adjacent and adjacent.count("[") > adjacent.count("]"):
                        return None  # `a[1<<EOF]`: arithmetic in a subscript, not a heredoc
                    want.append(False)
            if want and run.endswith("<<") and text[j:j + 1] == "-":
                want[-1] = True
                j += 1
            tokens.append((run, True, False))
            i = j
            if run.endswith("\n") and heredocs:
                for delim, q, tabs in heredocs:
                    i = _heredoc_end(text, i, delim, q, tabs)
                    if i < 0:
                        return None
                heredocs.clear()
            continue
        if word is None:
            word, dash, quoted, start = [], ch == "-", False, i
        if ch == "\\":
            if i + 1 == n:
                return None
            word.append(text[i + 1])
            quoted = True
            i += 2
        elif ch == "'":
            j = text.find("'", i + 1)
            if j < 0:
                return None
            word.append(text[i + 1:j])
            quoted = True
            i = j + 1
        elif ch == "`" or text.startswith("${", i):
            return None  # a `#`, quote or `<<` inside these is not what it is outside: not read
        elif ch == "$" and text.startswith("\\\n", i + 1):
            return None  # `$`, a continuation, then `{`, `'` or `(`: the shells join them
        elif ch == "$" and text[i + 1:i + 2] == "[":
            return None  # `$[…]`, old arithmetic: not read
        elif ch == "$" and text[i + 1:i + 2] == "'":
            return None  # ANSI-C `$'…'`: its escapes can spell anything; T1045's floor asks
        elif ch == "$" and text[i + 1:i + 2] == '"':
            i += 1  # `$"…"` is the string itself (a translation lookup)
        elif ch == '"':
            quoted = True
            i += 1
            while i < n and text[i] != '"':
                if text[i] == "\\" and i + 1 < n and text[i + 1] in '\\"$`\n':
                    if text[i + 1] != "\n":
                        word.append(text[i + 1])
                    i += 2
                    continue
                if text[i] == "$" and text.startswith("\\\n", i + 1):
                    return None  # `$`, a continuation, then `(`: the shells join them
                if text[i] == "`":
                    return None  # a command substitution no rule judges: T1045's text search asks
                if text.startswith("${", i):
                    m = _PLAIN_BRACE.match(text, i)
                    if not m:
                        return None  # a quote, `#` or `$(` inside is not what it is outside
                    word.append(m.group(0))
                    i = m.end()
                    continue
                if text.startswith("$$", i):  # the shell's pid: `"$$("` opens no `$(`
                    word.append("$$")
                    i += 2
                    continue
                if text.startswith("$(", i):
                    if text.startswith("$((", i):
                        return None
                    inner = None if nested > 20 else _lex(text, i + 2, nested + 1)  # no RecursionError
                    if inner is None:
                        return None
                    word.append(text[i:inner[2]])
                    subs.extend([("\n", True, False)] + inner[0] + inner[1])
                    commented = commented or inner[3]
                    i = inner[2]
                    continue
                word.append(text[i])
                i += 1
            if i == n:
                return None
            i += 1
        else:
            word.append(ch)
            i += 1
    if nested or not end_word(i):
        return None  # a `$(` never closed, or a delimiter the scan does not read
    return tokens, subs, i, commented


def _shell_tokens(text: str, inner: bool = True) -> list[tuple[str, bool, bool]] | None:
    """`text` split into words as bash splits them, each with whether it is an
    unquoted run of operator characters (a quoted or escaped `">"` is a word;
    T1042: shlex drops the quotes, so it looked like `>`) and whether a word
    starts with an unquoted `-`. Continuations, `#` comments and heredoc bodies
    are read in the same scan (T1046), so each sees the others' quoting. In
    double quotes `\\` escapes `\\ " $`, a backquote and a newline, and a `$(`
    is read to its `)` (a commit message heredoc inside it may hold a quote);
    with `inner`, its commands follow, after a newline. None when the scan
    cannot read the line (_lex)."""
    lexed = _lex(text, 0, 0)
    return None if lexed is None else lexed[0] + (lexed[1] if inner else [])


def _commented(text: str) -> bool:
    """T1046: the scan dropped a `#` comment from the line (or an inner `$(…)`)."""
    lexed = _lex(text, 0, 0)
    return lexed is not None and lexed[3]


def _segments(command: str, inner: bool = True) -> list[list[str]] | None:
    """The command's simple commands as bash and zsh split them (`;`, `&`,
    `|`, newline, parentheses), each a list of words with redirections and
    heredoc bodies removed; None when it does not parse. Where the two shells
    differ (`>&-x gh`: bash closes stdout and runs `x gh`, zsh writes a file
    named -x and runs `gh`), both readings are given. `inner`: with the
    commands inside a double-quoted `$(…)`."""
    tokens = _shell_tokens(command, inner)
    if tokens is None:
        return None
    bash, zsh = _split(tokens, True), _split(tokens, False)
    seen = {tuple(w) for w in bash}  # a set: a list here is quadratic on 40,000 commands
    return bash + [w for w in zsh if tuple(w) not in seen]


def _split(tokens: list[tuple[str, bool, bool]], bash: bool) -> list[list[str]]:
    segments, words, target, last = [], [], False, ""
    for t, operator, dash in tokens:
        if not operator:
            if bash and target and last in (">&", "<&") and dash and len(t) > 1:
                words.append(t[1:])  # bash ends a `>&`/`<&` target at an unquoted `-`: `<&-gh` runs gh
                target = False
            elif target:  # a redirection's file or descriptor
                target = False
            else:
                words.append(t)
            continue
        # T1042: a run of operator characters is read as bash's operators one
        # by one (`\n<`, `;>&`, `|>`, `<(`), never as one redirect.
        target = False
        for op in _OPERATOR.findall(t):
            if ("<" in op or ">" in op) and not op.endswith("("):
                target, last = True, op
                if words and words[-1].isdigit():  # `2>&1`: the 2 is the descriptor
                    words.pop()
            else:  # a separator, or `<(`/`>(` opening a command: the next word is a command's
                segments.append(words)
                words, target = [], False
    return [w for w in segments + [words] if w]


def _push_shape(words: list[str], default: str) -> str | None:
    """"force" or "plain" for `git push [options] origin <ticket branch>...`
    with only the options above, never the branch origin's HEAD names
    (`default`); None for any other push."""
    refs, forced = [], False
    for word in words[2:]:
        if word in _FORCE_OPTS or word.startswith("--force-with-lease="):
            forced = True
        elif word.startswith("-"):
            if word not in _PUSH_OPTS:
                return None
        else:
            refs.append(word)
    if len(refs) < 2 or refs[0] != "origin":
        return None
    for ref in refs[1:]:
        forced = forced or ref.startswith("+")
        if not re.fullmatch(_BRANCH, ref.removeprefix("+")) or ref.removeprefix("+") == default:
            return None
    return "force" if forced else "plain"


def _gh_pr_sub(words: list[str]) -> str | None:
    """The subcommand of `gh [-R repo] pr [-R repo] <sub>`, or None."""
    rest, seen_pr = iter(words[1:] if words[:1] == ["gh"] else []), False
    for word in rest:
        if word in ("-R", "--repo"):
            next(rest, None)
        elif word.startswith("-"):
            continue
        elif not seen_pr:
            if word != "pr":
                return None
            seen_pr = True
        else:
            return word
    return None


# T1029: what a merge can hide behind. A prefix runs the command after it
# (`env -u X gh …` too); a shell runs its -c string;
# gh api merges by REST or GraphQL. Programs count by lower-case basename
# (/usr/bin/gh; macOS runs `GH` as gh). A list over shell text cannot be
# complete (`G=gh; $G pr merge`, eval, curl): what it misses gets no decision
# here and is on no allow list, so default mode prompts and auto mode's
# classifier decides.
_PREFIXES = {"env", "command", "builtin", "nohup", "exec", "time", "nice", "timeout", "sudo", "xargs"}
_SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}
_API_MERGE = re.compile(r"(^|/)pulls/[^/\s]+/merge(?![\w-])|mergePullRequest|enablePullRequestAutoMerge",
                        re.IGNORECASE)


def _merges(words: list[str], depth: int = 0) -> bool:
    """The words merge a PR: `gh pr merge` written plainly, behind a prefix,
    inside a shell's -c string, or through `gh api` (a PUT on pulls/<N>/merge,
    or a GraphQL merge mutation). A -c string that does not parse counts when
    it names gh and merge. A shell counts in command position only (after
    prefixes, assignments, options and numbers). Not judged here, so no
    decision: a shell reading a script file or stdin, a GraphQL query read
    from a file, a GET of pulls/<N>/merge (a deny halts a run; these prompt)."""
    names = [posixpath.basename(w).lower() for w in words]
    lead = names[0] if names else ""
    if not (lead == "gh" or lead in _PREFIXES or lead in _SHELLS or re.fullmatch(r"[A-Za-z_]\w*=.*", words[0])):
        return False
    for i, name in enumerate(names):
        if name == "gh":
            if _gh_pr_sub(["gh", *words[i + 1:]]) == "merge":
                return True
            args = words[i + 2:]
            graphql = any(posixpath.basename(w).lower() == "graphql" for w in args)
            put = any(w.upper() in ("PUT", "-XPUT", "--METHOD=PUT") for w in args)
            if words[i + 1:i + 2] == ["api"] and (graphql or put) and any(_API_MERGE.search(w) for w in args):
                return True
        if name in _SHELLS and depth < 3 and all(
                n in _PREFIXES or n.startswith("-") or n.isdigit() or re.fullmatch(r"[A-Za-z_]\w*=.*", w)
                for n, w in zip(names[:i], words[:i])):
            flag = next((j for j in range(i + 1, len(words)) if re.fullmatch(r"-[a-z]*c[a-z]*", words[j])), None)
            if flag is None or flag + 1 == len(words):  # a script file or stdin: not judged here
                return False
            inner = _segments(words[flag + 1])
            if inner is None:
                return False  # unread: T1045's floor judges its text and asks (T1046: text never denies)
            return any(_merges(w, depth + 1) for w in inner)
    return False


# T1044: words a shell reads before a command, zsh's precommand modifiers included.
_LEAD_INS = _PREFIXES | {"!", "{", "if", "then", "elif", "else", "do", "while", "until", "coproc", "function",
                         "noglob", "nocorrect", "repeat", "gtimeout", "stdbuf", "setsid", "caffeinate", "doas", "arch"}
_SKIPPED = re.compile(r"[\d.]+[smhd]?|\{\w+\}|\w+(\[.*\])?\+?=.*", re.DOTALL)  # `5s`, `{fd}`, `A=1`
_TEXT_ONLY = {"echo", "printf", "rg", "grep"}


def _shell_string(words: list[str]) -> int | None:
    """Where the -c string is in a shell's own arguments; None for a script file (a `-c`
    after it is the script's) or stdin."""
    flag, value = False, False
    for i, word in enumerate(words):
        if value:
            value = False
        elif word[:1] in ("-", "+") and len(word) > 1:
            flag = flag or bool(re.fullmatch(r"-[a-zA-Z]*c[a-zA-Z]*", word))
            value = word in ("--rcfile", "--init-file") or bool(re.fullmatch(r"[-+][a-zA-Z]*[oO]", word))
        else:
            return i if flag else None
    return None


def _commands(words: list[str], inner: bool = True, depth: int = 0) -> list[list[str]]:
    """The segment, and the rm, git and gh commands behind what comes first in it: a lead-in,
    an assignment, options and numbers (T1044, T1048, T1059), or a shell's -c string (three
    deep). A word after an option may be its value or the command: read as both. `inner` as for _segments."""
    found, starts, read = [words], [], set()
    end = len(words) - 1 if words[-1] == "}" else len(words)  # zsh: `{ rm x }`
    for i, word in enumerate(words):
        name = posixpath.basename(word.lstrip("!{") or word).lower()  # zsh: `!gh` and `{gh` run gh
        before = words[i - 1] if i else ""
        if name in ("rm", "git", "gh"):
            starts.append((name, i))
        elif name in _SHELLS and depth < 3:
            at = _shell_string(words[i + 1:i + 401])  # a bound, so many shells stay fast
            if at is not None and i + at not in read:  # once: two shells can lead to one string
                read.add(i + at)
                for segment in _segments(words[i + 1 + at], inner) or []:
                    found += _commands(segment, inner, depth + 1)
        if (name in _TEXT_ONLY and before != "-u") or (before == "command" and word in ("-v", "-V")) or not (
                name in _LEAD_INS or word.startswith("-") or _SKIPPED.fullmatch(word)
                or (i and word.startswith("$"))  # `timeout $T …`; a leading `$DRY` may be echo
                or before.startswith("-") or before == "function"):
            break
    # the walk ends at the command, so it is among the last; all would be quadratic on `env - rm - rm …`
    return found + [[name, *words[i + 1:end]] for name, i in starts[-50:]]


# T987: pushes that never say "push". Owner, 27 Dec 2026: these ask, a branch delete too.
_API_VALUE = {"-F": "data", "-f": "data", "-X": "method", "-H": "", "-q": "", "-t": "", "-p": "",
              "--field": "data", "--raw-field": "data", "--input": "data", "--method": "method",
              "--header": "", "--jq": "", "--template": "", "--preview": "", "--hostname": "", "--cache": ""}
_API_PUSH = re.compile(r"(?:/|%2f)(?:git(?:/|%2f)refs|contents|merges|merge-upstream|pulls/[^/\s]+/merge)(?![\w-])", re.IGNORECASE)
_GRAPHQL_PUSH = re.compile(r"\b(?:createRef|updateRefs?|deleteRef|createCommitOnBranch|mergeBranch|mergePullRequest"
                           r"|enablePullRequestAutoMerge)\b")
_GIT_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env", "--attr-source", "--super-prefix"}
_DECODERS = {"base64", "base32", "rev", "xxd", "openssl", "uudecode"}
_BRACED = re.compile(r"\$\{[^{}'\"`\\$]*\}")  # `${R}`, `${R:-x}`: judged as `$R`, which the gate can split
# The same on a line the gate still cannot split (a backtick, an open quote): all of a row, anywhere in the text.
_QUIET_TEXT = [
    [re.compile(r"\bgh\b", re.I), re.compile(r"\bapi\b"), _API_PUSH,
     re.compile(r"\s-i*X(?![ =]*(?:GET|HEAD))|\s-[fF][ =]*[\w\[\]]+=|--(?:field|raw-field|input)\b|--method(?![ =]*(?:GET|HEAD))")],
    [re.compile(r"\bgh\b", re.I), re.compile(r"\bapi\b"), _GRAPHQL_PUSH],
    [re.compile(r"\bgh\s+repo\s+sync\b[^;&|\n]{0,200}\s[^-\s;&|][^\s;&|]*[/$`]", re.I)],
    [re.compile(rf"\b(?:{'|'.join(sorted(_DECODERS))})\b"), re.compile(r"\|&?\s*(?:[^\s|;&]*/)?(?:ba|z|da|k)?sh\b")]]


def _gh_push(words: list[str]) -> str | None:
    """Why a `gh …` command that writes a branch on GitHub asks, or None. gh takes options before
    the subcommand too, and sends a POST when a field or input is given and no method is."""
    named = [w for before, w in zip(words, words[1:])
             if not w.startswith("-") and before not in ("-b", "--branch", "-s", "--source")]
    if named[:2] == ["repo", "sync"]:  # with no repo named it only updates the local branch
        return "gh repo sync writes a branch on GitHub" if named[2:] else None
    method, data, plain, rest = "", False, [], iter(words[1:])
    for word in rest:
        short = re.fullmatch(r"-i*([FfXHqtp])=?(.*)", word, re.DOTALL)
        name, eq, value = ("-" + short[1], short[2], short[2]) if short else word.partition("=")
        if name in _API_VALUE:
            value = value if eq else next(rest, "")
            data = data or _API_VALUE[name] == "data"
            method = value.upper() if _API_VALUE[name] == "method" else method
        elif not word.startswith("-"):
            plain.append(word)
    if plain[:1] != ["api"]:
        return None
    if any(posixpath.basename(p).lower() == "graphql" for p in plain):
        return "a GraphQL call that writes a branch" if any(_GRAPHQL_PUSH.search(w) for w in words) else None
    if (method or ("POST" if data else "GET")) in ("GET", "HEAD") or not any(_API_PUSH.search(p) for p in plain):
        return None
    if method == "DELETE" and any("refs" in p.lower() for p in plain):
        return f"gh api deletes a branch on GitHub; after a PR merged, `{_FORGE} restack <merged PR>` deletes its branch"
    return "a gh api call that writes a branch on GitHub"


def _git_sub(words: list[str]) -> str:
    """The subcommand of `git [options] <sub>`, or ""."""
    rest = iter(words[1:])
    for word in rest:
        if word in _GIT_VALUE:
            next(rest, None)
        elif not word.startswith("-"):
            return word
    return ""


def _reads_stdin(args: list[str]) -> bool:
    """A shell with these arguments runs what is piped to it: no -c string and no script file."""
    if _shell_string(args) is not None:
        return False
    files = [w for before, w in zip(["", *args], args) if w[:1] not in ("-", "+")
             and before not in ("--rcfile", "--init-file") and not re.fullmatch(r"[-+][a-zA-Z]*[oO]", before)]
    return not files or files[0] == "/dev/stdin" or any(re.fullmatch(r"-[a-zA-Z]*s[a-zA-Z]*", w) for w in args)


def _decoded_to_shell(command: str, depth: int = 0) -> bool:
    """`… | base64 -d | sh`: a decoder runs, and later a shell reads its commands from a pipe."""
    decoded, piped, target, words = False, False, False, []
    for text, operator, _ in [*(_shell_tokens(command) or []), (";", True, False)]:
        if not operator:
            words += [] if target else [text]
            target = False
            continue
        for op in _OPERATOR.findall(text):
            if ("<" in op or ">" in op) and not op.endswith("("):  # a redirection: its target is no argument
                target = True
                if words and words[-1].isdigit():
                    words.pop()
                continue
            target = False
            for i, word in enumerate(words):
                name = posixpath.basename(word).lower()
                if name in _SHELLS:
                    args = words[i + 1:]
                    if decoded and piped and _reads_stdin(args):
                        return True
                    at = _shell_string(args)
                    if at is not None and depth < 3 and _decoded_to_shell(args[at], depth + 1):
                        return True
                decoded = decoded or (name in _DECODERS and (name != "openssl" or bool({"base64", "enc"} & set(words))))
                if not (name in _LEAD_INS or word.startswith("-") or _SKIPPED.fullmatch(word)
                        or words[i - 1 if i else 0].startswith("-")):
                    break
            piped = op in ("|", "|&") or (piped and not words and op in ("(", "\n"))  # `| (sh)`, `|⏎sh`
            words = []
    return False


def _quiet_push(command: str) -> str | None:
    command = _BRACED.sub("$X", command)
    for words in _segments(command) or []:
        names = [posixpath.basename(w).lower() for w in words]
        xargs = "xargs" in names
        start = names.index("xargs") if xargs else len(words)
        end = names.index("git", start) if "git" in names[start:] else len(words)
        # what xargs writes its input over: `-I x`, `-0Ix`, `-J x`, `--replace=x`
        filled = [m[1] or after for w, after in zip(words[start:end], [*words[start + 1:], ""])
                  if (m := re.fullmatch(r"(?:-\w*?[IJ]|-i|--replace=)(.*)", w))]
        for w in _commands(words):
            if w[0] == "gh" and (why := _gh_push(w)):
                return why
            if w[0] != "git":
                continue
            sub = _git_sub(w)
            if xargs and (not re.fullmatch(r"[a-z][a-z-]*", sub) or any(f and f in sub for f in filled)):
                return "xargs git with no named git command: its input can be a push"
            if sub in ("init", "clone") and any(
                    len(x) > 2 and "--template".startswith(x) for x in (y.split("=")[0] for y in w)):
                return "a git template can install a push hook"
    if _decoded_to_shell(command):
        return "decoded text run by a shell: the gate cannot read it"
    for text in _unread(command):
        if _segments(text) is not None and _commented(text):
            continue  # read above; what is left does not parse, or sits in shells nested too deep
        flat = re.sub(r"['\"\\]", "", text.replace("\\\n", ""))
        if any(all(r.search(flat) for r in row) for row in _QUIET_TEXT):
            return "a line the gate cannot parse names a write to GitHub, or decoded text for a shell"
    return None


def _globs_git(word: str) -> bool:
    """`.gi?/hooks/x`, `.git/conf*`, `.gi{t,x}/config`: a pattern whose match is .git/config or .git/hooks (not `.git/**`)."""
    def matches(pattern: str, *names: str) -> bool:
        if len(pattern) > 200 or pattern.count("{") > 4:  # `.{,}{,}…` doubles the work with each brace
            return True
        pattern = re.sub(r"\[[^][]*\[:[^]]*:\][^]]*\]", "?", pattern).replace("[^", "[!")  # `[[:alpha:]]`
        try:  # translate() escapes braces: `{a,b}` becomes an alternation
            regex = re.compile(re.sub(r"\\\{(.*?)\\\}", lambda m: f"(?:{m[1].replace(',', '|')})", translate(pattern)))
        except re.error:  # `[z-a]` on Python 3.9: unread, so it asks
            return True
        return any(regex.match(n) for n in names)

    parts = posixpath.normpath(word.lower()).split("/")
    return any(a[:1] == "." and b.strip("*") and re.search(r"[*?[{]", a + b) and matches(a, ".git")
               and matches(b, "config", "hooks") for a, b in zip(parts, parts[1:]))


# T1045: the hand-written steps `_replaced` denies, as text: on a line the
# splitter cannot parse (an unclosed quote, a trailing backslash), any of them
# anywhere asks. bash still runs every line before the one it cannot finish,
# and no reading of an unparseable line is exact, so no splitting and no
# lead-word test: no literal spelling of a step runs unasked (an expansion
# that builds one, `${x:-g}h`, is missed here as on a line that parses), and
# text is never denied.
# Each step as words in order: a forward search per word, never `.*`, so a
# huge line costs one pass (`gh.*pr.*create` backtracks past the hook's 5 s).
_STEP_WORDS = [[re.compile(w, re.IGNORECASE) for w in words] for words in (
    [r"\bgh\b", r"\bmerge"], [r"pulls/[^/\s]*/merge|mergePullRequest|enablePullRequestAutoMerge"],
    [r"\brm\b", r"\bAGENTS\.md"], [r"\bgh\b", r"\bpr\b", r"\b(?:create|new)\b"],
    [r"\bpush\b", r"\s-\w*f|--force|\s\+"], [r"\brebase\b", r"--onto"])]


def _in_order(text: str, words: list[re.Pattern[str]]) -> bool:
    pos = 0
    for word in words:
        m = word.search(text, pos)
        if not m:
            return False
        pos = m.end()
    return True


def _names_step(command: str) -> bool:
    """Quotes and backslashes dropped, on the text as written and with every
    backslash-newline and empty `$""` joined, backslashes paired first
    (bash joins `g\\⏎h` into gh, but `a\\\\⏎` is an escaped backslash
    then a newline). Both texts, since a join can also glue two words. Any
    `$'` asks (its escapes can spell any step: `$'\\x67'h` is gh), and so
    does a `#` beside a continuation."""
    unwrapped = re.sub(r"\\\\|\\\n", lambda m: m.group(0) if m.group(0) == "\\\\" else "", command)
    # a comment ends at its newline even after a backslash, so a join could
    # glue it to the next word (`# it's\\⏎g\\⏎h` runs gh): ask on both
    if "$'" in unwrapped or ("#" in command and unwrapped != command):
        return True
    joined = re.sub(r"\$(?=\")", "", unwrapped)
    return any(_in_order(re.sub(r"[\"'\\]", "", t), words) for t in (command, joined) for words in _STEP_WORDS)


def _replaced(command: str, verdict: str | None, cwd: str) -> str | None:
    """T1024: the deny reason when the command hand-writes a step a forge
    command does: `gh pr create`/`gh pr new`; a force push or `git rebase
    --onto` of a ticket branch; the forge CLI beside a `cd` (or from outside
    the project root); a ticket-branch push in a chain the gate asks on.
    T1027: `gh pr merge` and `rm AGENTS.md`."""
    segments = [c for w in _segments(command) or [] for c in _commands(w)]
    # owner, 21 Dec 2026: inside a double-quoted `$(…)` only a merge and rm
    # AGENTS.md are denied; a create, force push or rebase there keeps its ask
    plain = _segments(command, inner=False) or []
    outer = [c for w in plain for c in _commands(w, inner=False)]
    if any(_merges(w) for w in segments):
        return f"hand-written gh pr merge: {_MERGE}"
    if any(w[0] == "rm" and {x for x in w[1:] if x not in ("-f", "--")} in ({"AGENTS.md"}, {"./AGENTS.md"})
           for w in segments):
        return f"rm AGENTS.md: {_CLEAN}"
    if any(w[:2] == ["gh", "pr"] and w[2:3] in (["create"], ["new"]) for w in outer):
        return f"hand-written gh pr create: {_OPEN}"
    default = _origin_head(cwd) if any(w[:2] == ["git", "push"] for w in outer) else ""
    if any(w[:2] == ["git", "push"] and _push_shape(w, default) == "force" for w in outer):
        return f"a hand-written force push of a ticket branch: {_RESTACK}"
    if any(w[0] == "git" and "rebase" in w and any(x.split("=")[0] == "--onto" for x in w) for w in outer):
        return f"hand-written git rebase --onto: {_RESTACK}"
    if verdict == "ask" and _WHY[0].startswith("the forge CLI by a relative path"):
        return ("the forge CLI beside a cd or outside the project root: run it from the project root as a "
                f"command of its own (`cd <project root or a worktree of it> && {_FORGE} …` is fine); {_RESTACK}")
    # as written only: `PATH=… git push origin feature/x` keeps its ask, the owner may want that setting
    pushes = [_push_shape(w, default) for w in plain if w[:2] == ["git", "push"]]
    if verdict == "ask" and _WHY[0].startswith("a push the gate does not allow: chained") \
            and pushes and all(p == "plain" for p in pushes):
        return ("a ticket-branch push chained with other commands: run `git push -u origin <ticket branch>` "
                f"as a command of its own, or {_OPEN}")
    return None


# The documented forge shorthand (CLAUDE.md): its "$@" passes the function's
# own arguments to the forge CLI, the same as calling it directly. T1027: under
# any name (`f() { …; }`, trial 4), but never one the gate reads as a program
# (`git() { …; }` would make `git push` look like a push it is not).
_FORGE_FN = re.compile(r'(?<![^\s;&|(])([A-Za-z_][A-Za-z0-9_]*)\(\) \{ python3 \.claude/scripts/forge/forge\.py "\$@"; \}')
# T1022: the programs whose arguments may hold a `$` that cannot expand
# (`rg "pass$|fail$"`): they read a pattern and never run it or print it back.
# A program that might run text as shell code (git -c alias, rebase -x, trap,
# let, printf -v, a zsh glob qualifier, bash -c) is simply not on the list.
_INERT_PROGRAMS = {"rg", "grep"}
# What their output may be piped into: programs that only read text.
_PIPE_READERS = {"rg", "grep", "head", "tail", "wc", "uniq", "cut", "tr"}
# Anything that can make `rg` run something else: a function definition, a
# changed PATH, or a builtin that rebinds a name or reads code from elsewhere,
# as any word of the command wherever it stands (a redirection or keyword may
# come first in many forms). Words are read as bash reads them, quotes and
# backslashes removed (`'al'ias`, `"alias"`, `ev\\al`); a quoted message is one
# word, so its text never matches. `.` counts when a file name follows it.
_REBINDERS = {"hash", "alias", "enable", "function", "eval", "source", "builtin", "command", "unalias"}
_SHADOWED = {"git", "gh", "cd", "pushd", "popd", "python", "python3", "rm"} | _INERT_PROGRAMS \
    | _PIPE_READERS | _REBINDERS | _CHECK_NEVER
_QUOTED = re.compile(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"")


def _rebinds(text: str) -> bool:
    if re.search(r"\(\s*\)", _QUOTED.sub("", text)):  # name() { ...; }
        return True
    try:
        lexer = shlex.shlex(text.replace("\\\n", ""), posix=True, punctuation_chars=";&|<>()\n")
        lexer.whitespace, lexer.whitespace_split, lexer.commenters = " \t\r", True, ""
        words = list(lexer)
    except ValueError:
        return True
    first = None  # the first word of the current simple command
    for k, word in enumerate(words):
        if re.fullmatch(r"[;&|<>()\n]+", word):
            first = None
            continue
        first = first or word
        if word in _REBINDERS or re.match(r"PATH\+?=", word):
            return True
        # T1024: `git diff -- . ':!docs/'` (trial 3 #116): a `.` git reads as a
        # path. Anywhere else, `.` followed by a word may read a file.
        if word == "." and first != "git" and k + 1 < len(words) \
                and not re.fullmatch(r"[;&|<>()\n]+", words[k + 1]):
            return True
    return False


_FD_REDIRECT = re.compile(r"\d?>&\d|\d?>>?/dev/null")


# T1055: an interpreter's inline code as one single-quoted argument, alone or
# with `2>&1`. A `$` there is JavaScript or Python text the shell never
# expands; code that runs a push needs no `$` (the push-word search still reads it).
_METHOD_PUSH = re.compile(r"\.push\(", re.IGNORECASE)
# T1073: a command that runs an interpreter (any form: inline flags, stdin, a
# heredoc) and holds one of these stems anywhere: a git library or a program
# starter, not after a letter: `posix_spawn`, `create_subprocess_exec`,
# `Deno.Command`, `isomorphic-git` count, `digits` and `filesystem` do not.
_INLINE_RUN = re.compile(r"\b(?:nodejs|node|bun|deno|python[\d.]*|pypy[\d.]*|ipython[\d.]*|tsx|ts-node|ruby|irb|perl|php)\b")
_STARTS_PROGRAM = re.compile(r"(?<![a-z])(?:git|dulwich|child_process|exec|spawn|fork|subprocess|popen|system|command)"
                             r"|nodegit|pygit|\$`")
_INLINE_CODE = re.compile(r"[ \t]*(?:bun|node)[ \t]+(?:-e|--eval|-p|--print)[ \t]+'[^']*'(?:[ \t]+2>&1)?[ \t]*"
                          r"|[ \t]*python3?[ \t]+-c[ \t]+'[^']*'(?:[ \t]+2>&1)?[ \t]*")


def _inline_code(segment: str) -> bool:
    return bool(_INLINE_CODE.fullmatch(segment))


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


# T1083: programs that print what they are given and have no option that runs a
# program or writes a file, so any argument is fine.
_PRINTERS = {"basename", "cat", "cut", "date", "dirname", "echo", "head", "ls", "pwd", "sleep", "tail", "tr", "wc"}
# Readers that can run or write: only these options, spelled out. (Claude Code's
# grep is ugrep, whose --filter runs a program; rg has --pre, fd -x, sort -o.)
_READER_OPTIONS = {
    "rg": r"-[A-Za-z0-9]+|--(?:files|hidden|heading|no-heading|no-filename|no-ignore|json|count|multiline)",
    "grep": r"-[ABCEFHLcehilmnoqsvwx0-9]+",
    "fd": r"-[0-9EHILadegipstu]+|--(?:hidden|no-ignore|max-depth|type)",
    "sort": r"-[bdfghiMnRrsuVz]+",
    "uniq": r"-[cdiu]+",
}
_SED_ADDRESS = r"(?:[0-9]+|\$|/(?:[^/\\]|\\.)*/)"
_SED_PRINT = re.compile(rf"{_SED_ADDRESS}(?:,{_SED_ADDRESS})?p")
# The scan writes an expansion as _FILLED and an unquoted glob character as
# _GLOB, so a word shows where text the gate cannot see may stand.
_FILLED, _GLOB = "\x01", "\x02"
# An expansion that only fills in text: a plain name (not `$_`, the last word of
# the command before), `$?`, `$1`, or `$(...)` holding literal readers.
_PLAIN_EXPANSION = re.compile(
    r"\$(?:(?!_\b)[A-Za-z_][A-Za-z0-9_]*(?![A-Za-z0-9_\[])|\{(?!_\})[A-Za-z_][A-Za-z0-9_]*\}|[0-9?](?!\[)"
    r"|\((?P<inner>[^()$`'\"\\<>;&#\n{}]*)\))")
# `2>&1`, `>/dev/null` as whole words: `>&2x` writes a file named 2x
_PLAIN_REDIRECT = re.compile(r"(?<![^ \t\n])[12]?(?:>&[12]|>>?[ \t]*/dev/null)(?![^ \t\n;|])")
_LOOP = re.compile(r"for ([a-z][a-z0-9_]*) in(?: .*)?", re.DOTALL)
_ASSIGNED = re.compile(r"([a-z][a-z0-9_]*|[A-Z])=.*", re.DOTALL)
_KEYWORD = re.compile(r"[ \t]*(?:(?:do|then|else|if|elif)[ \t]+)?")


def _reads_only(words: list[str]) -> bool:
    """The simple command prints and does nothing else, whatever its
    expansions and globs turn into."""
    name, args = (words[0], words[1:]) if words else ("", [])
    if any(re.search(r"\b(?:git|gh)\b", w, re.IGNORECASE) for w in args):
        return False
    if name in _PRINTERS:
        return True
    # an expansion can become an option (`$X`, or `f$X` where bash splits it),
    # and so can a glob that starts a word
    if name not in _READER_OPTIONS and name != "sed" or any(
            _FILLED in w or w.startswith(_GLOB) or (w.startswith("-") and _GLOB in w) for w in args):
        return False
    if name == "sed":  # `-n '<address>p' <files>` only: `e`, `w` and `s///e` run or write
        return len(args) > 1 and args[0] == "-n" and bool(_SED_PRINT.fullmatch(args[1])) \
            and not any(w.startswith("-") for w in args[2:])
    if name == "uniq" and any(not w.startswith("-") for w in args):  # `uniq in out` writes a file
        return False
    return all(re.fullmatch(_READER_OPTIONS[name], w) for w in args if w.startswith("-"))


def _plain_name(m: re.Match | None) -> bool:
    """The name a loop or assignment sets means nothing to zsh (`path`, `module_path`, `histchars` do)."""
    return bool(m) and _SHELL_NAMES is not None and m.group(1) not in _SHELL_NAMES


def _known(words: list[str]) -> bool:
    """A command beside a reader that cannot use its text or change what a
    later name runs: git and the forge CLI (still judged by every check), a
    literal read of a PR, cd, a loop's own words, `set -e`, a plain assignment."""
    line = " ".join(words)
    return not words or words[0] in ("git", "cd") or words in (["do"], ["done"], ["then"], ["else"], ["fi"], ["true"],
                                                               [":"], ["set", "-e"]) \
        or words[:2] == ["python3", ".claude/scripts/forge/forge.py"] \
        or (words[:2] == ["gh", "pr"] and words[2:3] in (["view"], ["checks"], ["list"], ["diff"]) and _FILLED not in line) \
        or _plain_name(_LOOP.fullmatch(line)) or (len(words) == 1 and _plain_name(_ASSIGNED.fullmatch(words[0])))


def _plain_expansion(text: str, i: int) -> int | None:
    """Where the expansion at `text[i]` ends, when it only fills in text."""
    m = _PLAIN_EXPANSION.match(text, i)
    if not m:
        return None
    inner = m.group("inner")
    if inner is not None and not all(
            _reads_only(re.sub(r"[*?\[]", _GLOB, part).split()) for part in inner.split("|")):
        return None
    return m.end()


def _without_readers(command: str) -> str:
    """T1083: the line with each reading command replaced by `:`, for the
    checks that look for the word push or a `$` beside git. `git status; tail
    push.log` then holds no push, and `git log -1; echo $i` no `$`.

    Only when every command on the line is a reader (_reads_only) or one that
    cannot use a reader's text (_known), and every pipe ends in a reader; else
    the line comes back as it is and is judged as before. So does a line with
    anything the scan does not model: a redirect but `2>&1` and `/dev/null`, a
    parenthesis or brace outside a plain expansion, a comment, a backtick, a
    continuation, a blank other than space, tab and newline."""
    if len(command) > 20_000 or re.search(r"\\\n|[\x00-\x08]", command) \
            or any(ch.isspace() and ch not in " \t\n" for ch in command):
        return command
    text = _PLAIN_REDIRECT.sub(lambda m: " " * len(m.group(0)), command)
    parts, spans, ops = [""], [], []  # each simple command as the scan writes it, where it stands, what follows it
    quote, i, start = "", 0, 0
    while i < len(text):
        ch = text[i]
        if quote == "'":
            quote = "" if ch == "'" else quote
        elif ch == "\\":
            parts[-1] += text[i:i + 2]
            i += 2
            continue
        elif ch == "`":
            return command
        elif ch == "$" and not (quote == '"' and text[i + 1:i + 2] in ('"', "|")):
            end = _plain_expansion(text, i)
            if end is None:
                return command
            parts[-1] += _FILLED
            i = end
            continue
        elif quote == '"':
            quote = "" if ch == '"' else quote
        elif ch in "'\"":
            quote = ch
        elif ch in "()<>{}#":
            return command
        elif ch in "*?[":
            ch = _GLOB
        elif ch in ";&|\n":
            op = text[i:i + 2] if text[i:i + 2] in ("&&", "||", "|&") else ch
            spans.append((start, i))
            ops.append(op)
            parts.append("")
            i += len(op)
            start = i
            continue
        parts[-1] += ch
        i += 1
    if quote:
        return command
    spans.append((start, len(text)))
    kept, piped = "", False
    for part, (a, b), op in zip(parts, spans, [*ops, ""]):
        lead = _KEYWORD.match(part).end()  # as long in `text`: a keyword holds no expansion
        if piped and part[:lead].strip():  # `| if cat; then git ...`: every command to the `fi` reads the pipe
            return command
        try:
            words = shlex.split(part[lead:])
        except ValueError:  # a trailing backslash
            return command
        reads = _reads_only(words)
        if not reads and (piped or not _known(words)):
            return command
        kept += (text[a:a + lead] + ":" if reads else text[a:b]) + op
        piped = op in ("|", "|&")
    return kept


def _live_expansion(command: str) -> bool:
    """T1022: a `$` or backtick in the command may expand. Not counted: a bare
    `$?` (only ever digits), the documented forge() shorthand, and a `$` that
    cannot expand (inside single quotes, or inside double quotes right before
    `|` or the closing quote, as bash and zsh read it) when it sits in an
    argument of rg or grep, as a whole simple command whose output goes, if
    anywhere, only to programs that read text (_inert_segment). Everything
    else counts: a backtick, any other `$`, and what the scan does not model:
    an unquoted `<<` (a heredoc), `#` (a comment can hold a quote), `<(`/`>(`
    or an unbalanced quote. A skipped `$?` (as `$(git config K)` before this
    runs, _SAFE_EXPANSION) becomes `""`, and only where its `$` is unescaped
    (T1043): `\\$?` is literal text and stays, so its backslash is never handed
    to the next `$`; `""` adds nothing to the word before it (`hash""` is still
    `hash`, `--pre""` still `--pre`) and makes no fd (`>&""`)."""
    text = _FORGE_FN.sub(lambda m: m.group(0) if m.group(1) in _SHADOWED else "", command)
    text = re.sub(_UNESCAPED + r"\$\?", r'\1""', text)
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
            # T1055: `$\` in double quotes is a literal `$` too (not before `\`-newline, which joins lines)
            if not (quote == '"' and (nxt in ('|', '"') or (nxt == "\\" and text[i + 2:i + 3] != "\n"))):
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
    if inert and _rebinds(text):  # rg or grep may not be rg or grep: every $ counts
        return True
    ops.append("")
    for k in inert:
        if not (_inert_segment(text[starts[k]:ends[k]], _INERT_PROGRAMS) or _inline_code(text[starts[k]:ends[k]])):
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


def _same_forge(there: str, root: str) -> bool:
    """T1035: the worktree's `.claude/scripts/` is the root's committed tree
    and has no change, added file or untracked file, so the allow rule runs
    the same forge CLI from either folder (a branch may carry an edited one).
    fsmonitor is off and no file may be marked skip-worktree or
    assume-unchanged: either would make status call an edited file clean.
    Ignored files (`__pycache__`) are not compared, as at the project root."""
    def run(where: str, *args: str) -> str:
        return subprocess.run(["git", "-c", "core.fsmonitor=false", "-c", "core.untrackedCache=false", *args],
                              cwd=where, capture_output=True, text=True, timeout=2, check=True).stdout.strip()
    try:
        flags = run(there, "ls-files", "-v", "--", ".claude/scripts").splitlines()
        return all(line.startswith("H ") for line in flags) \
            and not run(there, "status", "--porcelain", "--", ".claude/scripts") \
            and run(there, "rev-parse", "HEAD:.claude/scripts") == run(root, "rev-parse", "HEAD:.claude/scripts")
    except (OSError, subprocess.SubprocessError):
        return False


def _remote_writes(text: str) -> bool:
    """Any `git ... remote` but the read-only forms: bare, `-v`, `get-url`, `show`."""
    for m in re.finditer(_GIT_SUB + r"remote\b([^;&|\n]*)", text):
        args = [a for a in m.group(1).split() if a not in ("-v", "--verbose")]
        if args and args[0] not in ("get-url", "show"):
            return True
    return False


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


def _origin_head(cwd: str) -> str:
    """The branch origin's HEAD names locally (`main`), or ""."""
    try:
        out = subprocess.run(["git", "symbolic-ref", "--short", "-q", "refs/remotes/origin/HEAD"], cwd=cwd,
                             capture_output=True, text=True, timeout=2).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.removeprefix("origin/")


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


# A `$` with an even run of backslashes before it (none counts): unescaped.
_UNESCAPED = r"(?<!\\)((?:\\\\)*)"
_SAFE_EXPANSION = re.compile(_UNESCAPED + r"\$\(git config [\w.-]+\)")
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
        if len(operands) >= 2 or operands == ["edit"]:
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
    if verdict in ("ask", "deny"):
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
