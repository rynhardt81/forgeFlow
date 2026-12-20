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
build reads it and switches.
A push to main, master, origin's HEAD or another remote is never one of
these shapes, so it still asks.
Asks (fail closed) for the forms it recognises: a command that names `git`
or `gh` and `push` after quotes and backslashes are dropped (the default
branch, HEAD, refspecs, force, delete, mirror, `--mirr`, other remotes,
chains, `env git push`, `gh repo create --push`), an expansion next to push, or one next
to git that can expand (T1022: not a bare `$?`, the forge() shorthand under
any name but a program the gate reads (T1027), or a
`$` in single quotes or before `|` or the closing quote of a double-quoted
string when it is an argument of rg or grep whose output reaches only
programs that read text; every other `$` counts, since git -c alias, rebase
-x, trap, let and a zsh glob qualifier all run a quoted string as code;
T1026: nor one in a quoted heredoc's body that git commit reads as its
message, cat prints, or cat writes to a .md/.txt file, or in git commit's
`-m "$(cat <<'X' … X)"`, when every other command in the line runs no file
and writes none; not when the command pipes it on, groups, loops, runs exec
or rebinds a name), a `git config` write other than exactly `git config forge.<key> <value>`
(T1022; the value holds no `$`, quote, backtick or operator, and a
forge.check.* value is a test or typecheck runner with plain words, starting
no program but a check tool, as the Stop hook runs it in a shell at every
turn end) or a `git remote` write (quotes ignored,
`git con""fig`),
a literal path naming the repo's .git, .git/config or .git/hooks in any case
(`.GIT/./config`), and a `gh pr create`/`gh pr new` it cannot place as a command. A lone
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
    symref to main) would be judged as `feature/x` (T1018 review)."""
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
    return verdict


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
    # parse cannot place (`env gh pr create`, quoted) asks.
    flat = re.sub(r"['\"\\]", "", command)
    if re.search(r"\bgh\b.*\bpr\b.*\b(create|new)\b", flat, re.DOTALL):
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
    has_push = "push" in re.sub(r"['\"\\]", "", _STASH_PUSH.sub(" ", command)).lower()
    if has_push and (has_git or re.search(r"\bgh\b", text)):  # gh repo create --push
        return _ask("a push the gate does not allow: chained, another remote or branch, or a refspec")
    # Any expansion beside push or git asks: it can spell a hidden push (`${G}t push`,
    # `git $(printf ...)`, `X=pu; Y=sh; git $X$Y`). The exceptions are
    # `$(git config KEY)`, which create-pr reads, (T1022) a `$` that cannot
    # expand in an rg or grep pattern, and (T1026) a quoted heredoc's body that
    # a text reader takes (_live_expansion).
    if has_push and re.search(r"[$`]", command):
        return _ask("a $ or backtick beside the word push")
    if has_git and _live_expansion(command, here):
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


# A heredoc's start: `<<EOF`, `<<-EOF`, `<<'EOF'`, `<<"EOF"` (not `<<<`, and
# not a delimiter with more after its quote, such as `<<'EOF'X`).
_HEREDOC = re.compile(r"(?<!<)<<(-?)[ \t]*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\2(?![\w'\"])")


def _without_heredoc_bodies(command: str) -> str:
    """The command with each heredoc's body and end line removed (a PR body
    written to a file holds any text: apostrophes, `gh pr create`)."""
    lines, kept, i = command.split("\n"), [], 0
    while i < len(lines):
        kept.append(lines[i])
        starts = _HEREDOC.finditer(lines[i])
        i += 1
        for m in starts:
            while i < len(lines) and (lines[i].lstrip("\t") if m.group(1) else lines[i]) != m.group(3):
                i += 1
            i += 1
    return "\n".join(kept)


def _segments(command: str) -> list[list[str]] | None:
    """The command's simple commands as bash splits them (`;`, `&`, `|`,
    newline, parentheses), each a list of words with redirections and
    heredoc bodies removed; None when it does not parse."""
    try:
        lexer = shlex.shlex(_without_heredoc_bodies(command.replace("\\\n", "")), posix=True,
                            punctuation_chars=";&|<>()\n")
        lexer.whitespace, lexer.whitespace_split, lexer.commenters = " \t\r", True, ""
        tokens = list(lexer)
    except ValueError:
        return None
    segments, words, target = [], [], False
    for t in tokens:
        if target:  # a redirection's file or descriptor
            target = False
        elif re.fullmatch(r"[;&|<>()\n]+", t):
            if "<" in t or ">" in t:
                target = True
                if words and words[-1].isdigit():  # `2>&1`: the 2 is the descriptor
                    words.pop()
                continue
            segments.append(words)
            words = []
        else:
            words.append(t)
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
_NAMES_MERGE = re.compile(r"\bgh\b.*\bmerge", re.IGNORECASE | re.DOTALL)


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
                return bool(_NAMES_MERGE.search(words[flag + 1]))
            return any(_merges(w, depth + 1) for w in inner)
    return False


def _replaced(command: str, verdict: str | None, cwd: str) -> str | None:
    """T1024: the deny reason when the command hand-writes a step a forge
    command does: `gh pr create`/`gh pr new`; a force push or `git rebase
    --onto` of a ticket branch; the forge CLI beside a `cd` (or from outside
    the project root); a ticket-branch push in a chain the gate asks on.
    T1027: `gh pr merge` and `rm AGENTS.md`."""
    segments = _segments(command) or []
    if any(_merges(w) for w in segments):
        return f"hand-written gh pr merge: {_MERGE}"
    if any(w[0] == "rm" and {x for x in w[1:] if x not in ("-f", "--")} in ({"AGENTS.md"}, {"./AGENTS.md"})
           for w in segments):
        return f"rm AGENTS.md: {_CLEAN}"
    if any(w[:2] == ["gh", "pr"] and w[2:3] in (["create"], ["new"]) for w in segments):
        return f"hand-written gh pr create: {_OPEN}"
    pushes = [_push_shape(w, _origin_head(cwd)) for w in segments if w[:2] == ["git", "push"]] \
        if any(w[:2] == ["git", "push"] for w in segments) else []
    if "force" in pushes:
        return f"a hand-written force push of a ticket branch: {_RESTACK}"
    if any(w[0] == "git" and "rebase" in w and any(x.split("=")[0] == "--onto" for x in w) for w in segments):
        return f"hand-written git rebase --onto: {_RESTACK}"
    if verdict == "ask" and _WHY[0].startswith("the forge CLI by a relative path"):
        return ("the forge CLI beside a cd or outside the project root: run it from the project root as a "
                f"command of its own (`cd <project root or a worktree of it> && {_FORGE} …` is fine); {_RESTACK}")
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


# T1026: a quoted heredoc (`<<'X'`, `<<"X"`, `<<\X`) is literal text, so a `$`
# or backtick in its body cannot expand. Its body leaves the expansion check
# only when what reads it is one of these, as the whole simple command, not
# piped on: git commit taking the message from stdin; cat printing it; cat
# writing it to a .md or .txt file (a temp folder, or relative with no `..`
# and no dot-folder, from a cwd in none). The commit message
# `-m "$(cat <<'X' … X)"` of a plain git commit is the same text, held in one
# argument. In every case each other command in the line runs no file
# (_runs_no_file) and no command but the document writes sends output to a
# file (_file_writes): git stores a message, and `git log --format=%B | sh` or
# `git show > r.sh` would bring it back as code. Not python or any other file
# cat writes: a program may run that code later in the command, by a name no
# list can hold (`/bin/bash f`, `make`, `bun test`), so those bodies keep asking.
_COMMIT_OPTS = r"(?: (?:-[qas]+|--quiet|--all|--signoff))*"
_HEREDOC_MARK = re.compile(r"<<(-?)[ \t]*(?:'([A-Za-z_]\w*)'|\"([A-Za-z_]\w*)\"|\\([A-Za-z_]\w*))(?=[ \t\n;&|<>()]|$)")  # bash splits on these alone
_COMMIT_MSG = re.compile(r"-[qas]*m \"\$\(cat <<'([A-Za-z_]\w*)'\n(.*?)\n\1\n\)\"(?=[ \t\n;&|)]|$)", re.DOTALL)
_COMMIT_READER = re.compile(rf"[ \t]*git commit{_COMMIT_OPTS} (?:-F ?-|--file[= ]-){_COMMIT_OPTS}[ \t]*")
_CAT_READER = re.compile(r"[ \t]*cat(?: -)?(?: *>>? *([A-Za-z0-9._/@%+,:=-]+))?[ \t]*")
_TEMP_DIRS = ("/tmp/", "/private/tmp/", "/var/folders/", "/private/var/folders/")


def _doc_target(path: str, cwd: str) -> bool:
    """A .md or .txt file in a temp folder, or relative with no `..` and no
    dot-folder, from a cwd inside no dot-folder (never .git, .claude, a shell
    rc file: `.claude/commands/x.md` is a slash command Claude Code runs)."""
    parts = path.split("/")
    if not re.search(r"[^/]\.(md|txt)$", path) or any(p == ".." or p.startswith(".") for p in parts):
        return False
    if path.startswith("/"):  # its folder resolved too: a symlink may point anywhere
        return path.startswith(_TEMP_DIRS) and (os.path.realpath(os.path.dirname(path)) + "/").startswith(_TEMP_DIRS)
    if not cwd:
        return False
    # The cwd as given (Claude Code reads `.claude` by name, linked or not) and
    # the target's folder resolved (`notes -> .claude/commands`).
    folders = (os.path.join(cwd, os.path.dirname(path)), os.path.realpath(os.path.join(cwd, os.path.dirname(path))))
    return not any(p.startswith(".") for f in folders for p in Path(f).parts)


def _reader(segment: str, piped: bool, cwd: str) -> str | None:
    """The simple command around a quoted heredoc (its marker blanked) as a
    reader that only takes the body as text, its output going on to no
    other program: "" for git commit or cat printing it, the file name for
    cat writing a document; None for anything else."""
    if piped:
        return None
    if _COMMIT_READER.fullmatch(segment):
        return ""
    m = _CAT_READER.fullmatch(segment)
    if m and (m.group(1) is None or _doc_target(m.group(1), cwd)):
        return m.group(1) or ""
    return None


def _without_inert_heredocs(text: str, cwd: str = "") -> str:
    """T1026: `text` with each inert quoted heredoc (marker, body and end
    line) and each inert commit message substitution taken out, for the
    expansion check alone. `text` is the command as written, before any
    rewrite. Unchanged when anything is not modelled: an unquoted `#`; a
    backtick or `$(` outside single quotes (but the `-m "$(cat <<'X' … X)"`
    form); a heredoc that is not quoted, has no end line or sits in a reader
    not allowed; a group, loop, if, `exec`/`coproc` or line continuation; a
    `<<` or a character outside printable ASCII left in what remains; a
    rebound name; or, for any cut, another command that may run a file, or a
    file write other than the documents."""
    cuts: list[tuple[int, int, str]] = []  # (start, end, replacement) in `text`
    marks: list[list] = []                 # per marker: [delimiter, <<-, body, start, end]
    pending: list[int] = []                # markers whose body starts at the next newline
    seg_marks: list[int] = []              # markers in the current simple command
    segments: list[tuple[int, int, bool, list[int]]] = []  # start, end, piped on, markers
    quote, seg, i = "", 0, 0
    while i < len(text):
        ch = text[i]
        if quote == "'":
            quote = "" if ch == "'" else quote
        elif ch == "\\":
            i += 1
        elif quote == "" and ch == "-" and (m := _COMMIT_MSG.match(text, i)) \
                and re.fullmatch(rf"\s*git commit{_COMMIT_OPTS} ", text[seg:i]) and _inert_body(m.group(2), m.group(1)) \
                and not re.search(r"['\"`\\#]", m.group(2)):  # bash 3.2 scans $( ) for quotes, `, \ and #: one in the body moves its end
            cuts.append((i, m.end(), '-m "M"'))
            i = m.end()
            continue
        elif ch == "`" or text.startswith("$(", i):
            return text
        elif quote == '"':
            quote = "" if ch == '"' else quote
        elif ch in "'\"":
            quote = ch
        elif ch == "#":
            return text
        elif text.startswith("<<<", i):
            i += 3
            continue
        elif text.startswith("<<", i):
            m = _HEREDOC_MARK.match(text, i)
            if not m:
                return text
            seg_marks.append(len(marks))
            pending.append(len(marks))
            marks.append([m.group(2) or m.group(3) or m.group(4), bool(m.group(1)), "", i, m.end()])
            i = m.end()
            continue
        elif ch in ";&|\n()":
            op = text[i:i + 2] if text[i:i + 2] in ("&&", "||", "|&") else ch
            if seg_marks:
                segments.append((seg, i, op in ("|", "|&"), seg_marks[:]))
                seg_marks.clear()
            i += len(op)
            if op == "\n" and pending:  # the bodies follow in marker order, each up to its delimiter line
                for k in pending:
                    delim, dash, start = marks[k][0], marks[k][1], i
                    while True:
                        end = text.find("\n", i)
                        end = len(text) if end < 0 else end
                        line = text[i:end]
                        if (line.lstrip("\t") if dash else line) == delim:
                            marks[k][2] = text[start:i]
                            cuts.append((start, min(end + 1, len(text)), ""))
                            i = end + 1
                            break
                        if end >= len(text):
                            return text  # no end line
                        i = end + 1
                pending.clear()
            seg = i
            continue
        i += 1
    if quote or pending or not cuts:
        return text
    written = []
    for start, end, piped, ks in segments:
        words, last = "", start
        for k in ks:
            words += text[last:marks[k][3]] + " "
            last = marks[k][4]
        target = _reader(words + text[last:end], piped, cwd)
        if target is None:
            return text
        if target:
            written.append(target)
    cuts += [(mk[3], mk[4], " ") for mk in marks]
    view, last = [], 0
    for a, b, put in sorted(cuts):
        view.append(text[last:a] + put)
        last = b
    out = "".join(view + [text[last:]])
    if "\\\n" in out:  # a line continuation, or `\\` then a newline: the helpers below join them alike
        return text
    # The word readers below strip heredoc bodies without reading quotes, and
    # shlex splits on characters the shell does not (`>&\r1` writes a file):
    # what is left holds no `<<` of any kind and only printable ASCII.
    if "<<" in out or re.search(r"[^\x20-\x7e\t\n]", out):
        return text
    bare = _outside_quotes(out)
    flat = re.sub(r"['\"\\]", "", out).lower()
    # The reader's output goes where the segment's own operator says: not from
    # inside a group, loop or if (`(cat <<X) | perl`, `done | perl`; reserved
    # words count only unquoted), and not after `exec` has moved stdout (a
    # command, so quoted counts too).
    if bare is None or _rebinds(out) or re.search(r"[(){}]|\b(?:do|done|then|fi|else|elif|esac)\b", bare) \
            or re.search(r"\b(?:exec|coproc)\b", flat) or _ZSH_REBIND.search(flat) \
            or any(_rebinding_word(x) for w in _segments(out) or [["?"]] for x in w):
        return text
    # A dropped body is never run, whatever reads it: a written document, and
    # a commit message git stores and prints (`git log -1 --format=%B | sh`,
    # `git commit -m … | sh`). Every other command is one that runs no file,
    # whatever it is named (`echo dm.x | rev | xargs perl` names none), and no
    # command but the writes sends output to a file (`git show > r.sh`).
    if _file_writes(out) != len(written) or not all(_runs_no_file(w) for w in _segments(out) or [["?"]]):
        return text
    return out


# Commands that run no file by a name this line can choose. git only as a
# plain subcommand (no -c, -C or other global option, no difftool, alias or
# submodule foreach), with options from an exact list (_GIT_READ_OPTS, which
# also holds `--`, and `-`/`--file=-` for commit's message from stdin: git
# accepts any unambiguous prefix, and `--outp=` is --output, which writes
# anywhere) or short ones as a cluster of -[qAbmsaF0-9]. commit, checkout and
# switch run hooks, and forge pushes, but a hook lives at a fixed name, never
# a .md/.txt, and a message never reaches one as code.
_NO_FILE_RUNNERS = {"echo", "ls", "head", "tail", "wc", "cat"}  # not cd: it moves a relative target anywhere
# A name rebound by assignment, which _rebinds does not see: a subscripted
# assignment (zsh `functions[cat]=sh`, `commands[cat]=/bin/sh`, bash
# `BASH_CMDS[cat]=…`) or a search path in any case (`path=`, `fpath+=`).
# A builtin that writes a variable by name (`printf -v 'functions[cat]' sh`,
# `read -A path`, zsh's many more) needs that name as a word of its own, so
# the name is refused, whichever builtin and prefix stand before it: any
# subscripted name, and the parameters that pick which program a name runs.
# Each `=`-separated part counts, so a nameref (`declare -n r=path`) is caught.
# The builtins that write by name or load code are refused as words too (a
# second layer); a computed name needs a `$`, which keeps asking anyway.
_REBINDING_NAMES = {"path", "fpath", "cdpath", "commands", "functions", "aliases", "galiases", "saliases",
                    "builtins", "bash_cmds", "bash_aliases", "autoload", "zmodload", "enable", "disable",
                    "?",  # fail closed: the placeholder for a line _segments cannot parse (`or [["?"]]`); keep
                    "read", "printf", "print", "mapfile", "readarray", "getopts", "typeset", "declare", "local",
                    "export", "readonly", "set", "unset", "let", "vared", "zparseopts", "integer", "float",
                    "getln", "pushln", "sysread", "zstat", "strftime", "zformat", "zstyle", "zregexparse",
                    "sysopen", "syserror", "zsystem", "ztcp", "zsocket", "zpty", "pcre_match", "wait"}


def _rebinding_word(word: str) -> bool:
    return bool(re.search(r"\w\[", word)) or any(
        p in _REBINDING_NAMES or p.startswith("dis_") for p in word.lower().split("="))
# A subscripted or search-path assignment, read on the quote-dropped line.
_ZSH_REBIND = re.compile(r"(?<![\w$])(?:[a-z_]\w*\[[^\]]*\]|\w*path|functions|commands|\w*aliases|builtins|dis_\w+)\+?=")
_GIT_READS = {"status", "add", "commit", "log", "diff", "show", "rev-parse", "checkout", "switch", "branch"}
_GIT_READ_OPTS = {"--", "-", "--file=-", "--oneline", "--stat", "--short", "--porcelain", "--cached", "--name-only",
                  "--name-status", "--quiet", "--all", "--no-edit", "--signoff"}


def _runs_no_file(words: list[str]) -> bool:
    if words[0] == "git":
        return words[1:2] != [] and words[1] in _GIT_READS and all(
            not w.startswith("-") or w in _GIT_READ_OPTS or re.fullmatch(r"-[qAbmsaF0-9]+", w) for w in words[2:])
    return words[0] in _NO_FILE_RUNNERS or words[:2] == ["python3", ".claude/scripts/forge/forge.py"]


def _file_writes(text: str) -> int | None:
    """How many output redirects in `text` write a file, read on words as bash
    splits them, quotes removed (`>&1"x"` writes the file 1x): all but a copy
    to a descriptor (`2>&1`, `>&-`) and /dev/null. None when it does not parse."""
    try:
        lexer = shlex.shlex(text.replace("\\\n", ""), posix=True, punctuation_chars=";&|<>()\n")
        lexer.whitespace, lexer.whitespace_split, lexer.commenters = " \t\r", True, ""
        tokens = list(lexer)
    except ValueError:
        return None
    count = 0
    for k, t in enumerate(tokens):
        if ">" in t and re.fullmatch(r"[;&|<>()\n]+", t):
            target = tokens[k + 1] if k + 1 < len(tokens) else ""
            dup = t.endswith(">&") and re.fullmatch(r"\d+|-", target)
            count += not (dup or target == "/dev/null")
    return count


def _outside_quotes(text: str) -> str | None:
    """The characters bash reads unquoted: single- and double-quoted text and
    every backslash-escaped character dropped. None for an unclosed quote."""
    out, quote, i = [], "", 0
    while i < len(text):
        ch = text[i]
        if quote == "'":
            quote = "" if ch == "'" else quote
        elif ch == "\\":
            i += 1  # an escaped character, in double quotes or out, is never syntax
        elif quote == '"':
            quote = "" if ch == '"' else quote
        elif ch in "'\"":
            quote = ch
        else:
            out.append(ch)
        i += 1
    return None if quote else "".join(out)


def _live_expansion(command: str, cwd: str = "") -> bool:
    """T1022: a `$` or backtick in the command may expand. Not counted: a bare
    `$?` (only ever digits), the documented forge() shorthand, and a `$` that
    cannot expand (inside single quotes, or inside double quotes right before
    `|` or the closing quote, as bash and zsh read it) when it sits in an
    argument of rg or grep, as a whole simple command whose output goes, if
    anywhere, only to programs that read text (_inert_segment), and (T1026)
    the body of a quoted heredoc (or git commit's `-m "$(cat <<'X' … X)"`)
    that a text reader takes, beside commands that run no file and write
    none (_without_inert_heredocs). `$(git config KEY)` is not counted either.
    Everything else counts: a backtick, any other `$`, and what the scan does
    not model: any other `<<` (a heredoc), `#` (a comment can hold a quote),
    `<(`/`>(` or an unbalanced quote."""
    # The heredoc cut reads the command as written, before any rewrite: a
    # rewritten `$?` or `$(git config K)` could forge a marker or an end line
    # (`<<$?'EOF'`, `EOF$?`). The rewrites then apply to what is left, as "0":
    # removed outright, a backslash before them would escape the next `$`
    # (`\$?$(id)` runs id).
    text = _without_inert_heredocs(command, cwd)
    text = _SAFE_EXPANSION.sub("0", text)
    text = _FORGE_FN.sub(lambda m: m.group(0) if m.group(1) in _SHADOWED else "", text).replace("$?", "0")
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
    if inert and _rebinds(text):  # rg or grep may not be rg or grep: every $ counts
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
