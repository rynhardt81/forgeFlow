# /// script
# requires-python = ">=3.8"
# dependencies = ["pyyaml"]
# ///
"""
Claude Forge Security Firewall - Bash Tool Hook
================================================

Defense-in-depth protection combining:
1. Command allowlist (deny by default)
2. Pattern blocking (dangerous command patterns)
3. Path protection (zero-access, read-only, no-delete)
4. Special validators (pkill, chmod, curl)

Exit codes:
  0 = Allow command (or JSON output with permissionDecision)
  2 = Block command (stderr fed back to Claude)

JSON output for ask patterns:
  {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask", "permissionDecisionReason": "..."}}
"""

import json
import sys
import re
import os
import shlex
import subprocess
import tempfile
import fnmatch
import glob
import itertools
from pathlib import Path
from typing import Tuple, List, Dict, Any, Iterator

import yaml

# T1055: the push gate's reading of literal `S=/path` variables, shared from
# .claude/hooks/ (installed) or the framework's hooks/ (this skill's own copy).
for _lib in (Path(__file__).resolve().parent.parent, Path(__file__).resolve().parents[4] / "hooks"
             if len(Path(__file__).resolve().parents) > 4 else Path(__file__).resolve().parent):
    if (_lib / "_shell_literals.py").is_file():
        sys.path.append(str(_lib))  # after the standard library: a planted json.py there shadows nothing
        break
try:
    from _shell_literals import readings
except Exception:  # noqa: BLE001 — without it every `$` counts, as before
    def readings(command: str) -> List[str]:
        return [command]


# ============================================================================
# OPERATION PATTERNS - For path protection
# ============================================================================

WRITE_PATTERNS = [
    (r'>\s*{path}', "write"),
    (r'\btee\s+(?!.*-a).*{path}', "write"),
]

APPEND_PATTERNS = [
    (r'>>\s*{path}', "append"),
    (r'\btee\s+-a\s+.*{path}', "append"),
]

EDIT_PATTERNS = [
    (r'\bsed\s+-i.*{path}', "edit"),
    (r'\bperl\s+-[^\s]*i.*{path}', "edit"),
]

MOVE_COPY_PATTERNS = [
    (r'\bmv\s+.*\s+{path}', "move"),
    (r'\bcp\s+.*\s+{path}', "copy"),
]

DELETE_PATTERNS = [
    (r'\brm\s+.*{path}', "delete"),
    (r'\bunlink\s+.*{path}', "delete"),
    (r'\brmdir\s+.*{path}', "delete"),
]

PERMISSION_PATTERNS = [
    (r'\bchmod\s+.*{path}', "chmod"),
    (r'\bchown\s+.*{path}', "chown"),
]

READ_ONLY_BLOCKED = (
    WRITE_PATTERNS +
    APPEND_PATTERNS +
    EDIT_PATTERNS +
    MOVE_COPY_PATTERNS +
    DELETE_PATTERNS +
    PERMISSION_PATTERNS
)

NO_DELETE_BLOCKED = DELETE_PATTERNS


# ============================================================================
# CONFIGURATION LOADING
# ============================================================================

def get_config_path() -> Path:
    """Get path to patterns.yaml, checking multiple locations."""
    # 1. Check project hooks directory (installed location)
    project_dir = os.environ.get("CLAUDE_PROJECT_DIR")
    if project_dir:
        project_config = Path(project_dir) / ".claude" / "hooks" / "damage-control" / "patterns.yaml"
        if project_config.exists():
            return project_config

    # 2. Check script's own directory (installed location)
    script_dir = Path(__file__).parent
    local_config = script_dir / "patterns.yaml"
    if local_config.exists():
        return local_config

    # 3. Check skill root directory (development location)
    skill_root = script_dir.parent.parent / "patterns.yaml"
    if skill_root.exists():
        return skill_root

    return local_config


def load_config() -> Dict[str, Any]:
    """Load patterns from YAML config file."""
    config_path = get_config_path()

    if not config_path.exists():
        print(f"Warning: Config not found at {config_path}", file=sys.stderr)
        return {
            "allowedCommands": [],
            "bashToolPatterns": [],
            "zeroAccessPaths": [],
            "readOnlyPaths": [],
            "noDeletePaths": [],
            "specialValidators": {}
        }

    with open(config_path, "r") as f:
        return yaml.safe_load(f) or {}


# ============================================================================
# COMMAND PARSING (from Claude Forge security.py)
# ============================================================================

# S1. The allowlist auto-allows only SIMPLE commands: every command in the
# string is on the allowlist and none can run code the hook cannot see.
# Anything else asks (or blocks where a rule already blocks). The hook does
# not try to understand launchers, interpreters, runners, substitutions or
# quoting tricks: two rounds of review showed a parser that models them keeps
# losing, so where it is unsure it fails closed instead.

# Run arbitrary code: never auto-allowed, whatever their arguments.
# make runs any recipe, and `make --eval`/`-f` take code on the command line.
CODE_RUNNERS = {"sh", "bash", "zsh", "dash", "python", "python3", "node", "tsx",
                "ts-node", "deno", "perl", "ruby", "npx", "bunx", "make"}
# Subcommands that run arbitrary code or packages.
RUNNER_SUBCOMMANDS = {"bun": {"x", "run", "-e", "--eval", "-p", "--print"}}
# Fail closed: for these tools the FIRST argument must be a listed subcommand
# (an option before it asks: `npm --prefix ls exec …` reads `ls` as the
# option's value), and where SAFE_OPTIONS lists a tool, any other option asks
# (`npm help --browser=…`, `pip --python=…` run a program). `npm install`/
# `run`/`test`, `pip install`, `uv sync`, `docker create` and most git
# subcommands run scripts, hooks, builds or containers. bun's list keeps the
# test runner and package management; anything else (`bun file.ts`) runs code.
BUN_SAFE = {"test", "install", "i", "add", "remove", "rm", "build", "pm", "outdated",
            "update", "upgrade", "audit", "init", "link", "unlink", "why"}
NPM_SAFE = {"ls", "list", "outdated", "view", "info", "why", "explain", "search"}
PIP_SAFE = {"list", "show", "freeze", "check"}
NPM_OPTIONS = {"--json", "--depth", "--all", "-a", "--long", "-l", "--parseable", "-p",
               "--global", "-g", "--omit", "--include", "--workspace", "-w"}
PIP_OPTIONS = {"--outdated", "-o", "--uptodate", "-u", "--format", "--files", "-f",
               "--verbose", "-v", "--not-required", "--local", "-l", "--user",
               "--exclude-editable", "--all"}
VERSION_HELP = {"--version", "-v", "-V", "--help", "-h"}
GIT_SAFE = {"status", "diff", "log", "show", "add", "commit", "branch", "checkout",
            "switch", "restore", "fetch", "pull", "push", "stash", "rev-parse",
            "rev-list", "ls-files", "blame", "tag", "remote", "merge", "rebase",
            "cherry-pick", "reset", "grep", "shortlog", "describe",
            "ls-remote", "merge-base", "cat-file", "mv", "rm",
            "reflog", "range-diff", "notes", "revert"}
# docker is root on the host; uv and poetry build packages and run interpreters.
SAFE_SUBCOMMANDS = {"bun": BUN_SAFE, "npm": NPM_SAFE, "pnpm": NPM_SAFE - {"explain"},
                    "pip": PIP_SAFE, "pip3": PIP_SAFE,
                    "docker": {"ps", "images", "logs", "inspect", "version", "info"},
                    "docker-compose": {"ps", "logs", "images", "version"},
                    "uv": set(), "poetry": {"version", "show", "check", "about"}}
SAFE_OPTIONS = {"npm": NPM_OPTIONS, "pnpm": NPM_OPTIONS, "pip": PIP_OPTIONS, "pip3": PIP_OPTIONS}
# Shell syntax that runs code inside another command. A newline outside
# quotes asks too (_newline_reason): comments and heredoc delimiters can make
# the scanner and bash disagree on where a line ends.
# T1001: `${(` starts zsh parameter flags: `(e)` evaluates the value and `(#)`
# turns numbers into characters, so `${(e)…}` runs code with no `$(` in the
# text. bash 4.4+ `${…@P}` expands a value as a prompt, which can run code
# (matched by its end, `@P}`: a subscript can hold a `}`).
HIDDEN_CODE = ("$(", "`", "$'", "<(", ">(", "${(", "@P}")
# zsh `${~x}` / `$~x`, also combined (`${^~x}`, `$=~x`): GLOB_SUBST, so a
# `*(e:cmd:)` glob qualifier in the value runs.
_GLOB_SUBST = re.compile(r"\$\{?[\^=]*~")
# zsh reads `<->` / `<N-M>` as a glob of all-digit file names, not redirects.
_ZSH_RANGE = re.compile(r"<\d*-\d*>")
# Clobber redirects (`>|`, `>>|`, `&>|`, `>&|`, zsh's `>!` family): bash and
# zsh read `>! word` differently (zsh writes `word`, bash writes `!` and runs
# `word`), and `>|` looks like a pipe to the scanner. Not modelled: refused.
_CLOBBER = re.compile(r">&?[!|]")
SAFE_ENV = re.compile(r"^(NODE_ENV|CI|FORCE_COLOR|NO_COLOR|TZ|LANG|LC_\w+)$")
# Options that make an allowlisted tool run a program or write a file the path
# rules can't see: (long names, short letters). Long names match by prefix
# both ways, because git accepts unambiguous abbreviations (`--upload-p`) and
# every tool accepts `--opt=value`; short letters match anywhere in a bundled
# short option (`-qu…`). Both can over-ask, never under-ask. Scanning stops at
# `--`, after which every word is a path or pattern.
FIND_RUNS = {"-exec", "-execdir", "-ok", "-okdir", "-delete",
             "-fprint", "-fprint0", "-fprintf", "-fls"}
TOOL_RUNS = {
    "rg": ({"--pre", "--pre-glob", "--search-zip", "--hostname-bin"}, "z"),
    "fd": ({"--exec", "--exec-batch"}, "xX"),
    # curl options that write a file (or read a config that can) anywhere.
    "curl": ({"--output", "--output-dir", "--remote-name", "--remote-name-all",
              "--config", "--dump-header", "--cookie-jar", "--trace", "--trace-ascii",
              "--libcurl", "--stderr", "--etag-save", "--hsts", "--alt-svc",
              "--write-out", "--ssl-sessions"}, "oOKDcw"),
    # -t puts the destination first, past the path rules' "last argument" match.
    "cp": ({"--target-directory"}, "t"),
    # T999: printf -v sets a shell variable (PATH, so later commands resolve
    # elsewhere). sort has its own option list (_sort_ok).
    "printf": (set(), "v"),
    "mv": ({"--target-directory"}, "t"),
}
# git: any subcommand outside GIT_SAFE asks, which also covers aliases (a repo
# can define `git st` as `!cmd`). Hooks the project itself installs still run
# on commit, checkout, merge and push: they are the project's own code.
GIT_VALUED_GLOBALS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace",
                      "--super-prefix", "--config-env", "--attr-source"}
# --work-tree writes checkouts anywhere; --git-dir runs another repo's config.
GIT_GLOBAL_RUNS = ({"--config-env", "--exec-path", "--work-tree", "--git-dir"}, "c")
GIT_LONG_RUNS = {"--exec", "--upload-pack", "--receive-pack", "--extcmd",
                 "--open-files-in-pager", "--template", "--config", "--output"}
GIT_SHORT_RUNS = {"rebase": "x", "fetch": "u", "pull": "u", "ls-remote": "u",
                  "clone": "uc", "grep": "O"}
KEYWORDS_DROP = {"if", "then", "else", "elif", "fi", "while", "until", "do",
                 "done", "!", "{", "}", "time", "esac"}
KEYWORDS_NO_COMMAND = {"for", "case", "select", "in"}
_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\[[^\]]*\])?\+?=")
_REDIRECT_OP = re.compile(r"^\d*(>>?|<<?-?|<<<|&>>?|>&|<&|>\|)$")
_REDIRECT_ATTACHED = re.compile(r"^\d*(>>?|<<?|&>>?|>&|<&)\S")


class ParseError(ValueError):
    pass


# T1055: one reading of a heredoc for _scan and _literal_mask. Only plain
# delimiters (`'EOF'`, `"EOF"`, `\EOF` quoted; `EOF` unquoted), so a body ends
# where bash ends it (`<<E"O"F` is EOF to bash: refused). This hook stands
# alone (it must work without hooks/_shell_literals.py), so that module keeps
# its own copy for the push gate.
_HEREDOC = re.compile(r"<<(-?)[ \t]*(?:'([\w.-]+)'|\"([\w.-]+)\"|\\([\w.-]+)|([\w.-]+))(?=[\s;&|()<>]|$)")


def _heredoc_at(text: str, i: int) -> "Tuple[str, bool, bool, int] | None":
    """At a `<<` (not `<<<`): (delimiter, quoted, strips tabs, index after it), or None."""
    m = _HEREDOC.match(text, i)
    if not m:
        return None
    quoted = m.group(5) is None
    return (m.group(2) or m.group(3) or m.group(4) or m.group(5)), quoted, m.group(1) == "-", m.end()


_CLOSED = re.compile(r"\$\{(?:[^\s(){}`\"']*|[^(){}`\"'#]*)\}|([=$<>]?)\(([^(){}`#]*)\)")  # an innermost `${…}` or `(…)`


def _drop_closed(text: str) -> str:
    """`text` without its closed `${…}` and `(…)`, innermost first. A subshell leaves a `;`,
    and an array holding an operator stays open: bash drops that line and runs the next."""
    def drop(m: "re.Match[str]") -> str:
        if m[2] is None or m[1] in ("$", "<", ">"):
            return "\0"
        return (("=((" if re.search(r"[;|&<>]", m[2]) else "\0") if m[1] else ";")

    for _ in range(50):  # nested deeper than this counts as open
        text, dropped = _CLOSED.subn(drop, text)
        if not dropped:
            break
    return text


def _shift_not_heredoc(text: str, after: bool = False) -> bool:
    """T1075: whether `text` (literal text blanked), up to a `<<` or to the newline its body
    would start after, leaves open a construct the shell reads on through, so the lines after
    it run: `${`, `((`, `a=(`, a `(` that starts no command (zsh reads a glob). A `$(`, `<(` or `>(` counts only `after` the `<<`
    (`X=$(cat <<'E'` is a heredoc). One this cannot read as closed counts as open. Any `$[`
    (a `}` or `)` in it closes nothing) or here-string counts too."""
    text = text.replace("\\\n", "")
    if "$[" in text:
        return True
    text = re.sub(r'"([^"]*)"', lambda m: "${" if re.search(
        r"\$[({]|`", _drop_closed(re.sub("`[^`]*`", "", m[1]))) else "\0", text)
    if not re.search(r"\bcase\s.*\sin[\s(]", text, re.S):  # its `a)` closes nothing
        text = _drop_closed(text)
    return "<<<" in text or bool(re.search(r"\$\{|\(\(|[^\s;&|$<>(][ \t]*\(", text)) \
        or (after and (bool(re.search(r"[$<>]\(", text)) or text.count("`") % 2 == 1))


def _body_end(text: str, i: int, delim: str, tabs: bool) -> int:
    """Index just past a heredoc body starting at i and its end line, or -1 when it never ends."""
    while i < len(text):
        e = text.find("\n", i)
        e = len(text) if e < 0 else e
        if (text[i:e].lstrip("\t") if tabs else text[i:e]) == delim:
            return min(e + 1, len(text))
        i = e + 1
    return -1


def _scan(s: str, seps: "List[str] | None" = None) -> List[str]:
    """Split a shell string into command segments (quote-, escape- and
    heredoc-aware). `(` and `)` are separators; no substitution is modelled —
    any is caught by HIDDEN_CODE before this verdict can allow. `seps`, when
    given, gets the operator text at each boundary: before the first segment,
    between each two, and after the last (`a && b |c` → ["", "&&", "|", ""];
    an unquoted newline is "\n")."""
    segs: List[str] = []
    buf: List[str] = []
    ops: List[str] = []
    quote = None
    heredocs: List[Tuple[str, bool]] = []
    i, n = 0, len(s)

    def flush() -> None:
        seg = "".join(buf).strip()
        if seg:
            segs.append(seg)
            if seps is not None:
                seps.append("".join(ops))
            ops.clear()
        buf.clear()

    prev_gt = False  # the character before this one was an unquoted, unescaped `>`
    while i < n:
        ch = s[i]
        gt, prev_gt = prev_gt, False
        if quote == "'":
            buf.append(ch)
            quote = None if ch == "'" else quote
            i += 1
            continue
        if ch == "\\" and i + 1 < n:
            buf.append(s[i:i + 2])
            i += 2
            continue
        if quote == '"':
            buf.append(ch)
            quote = None if ch == '"' else quote
            i += 1
            continue
        if ch in "'\"":
            quote = ch
            buf.append(ch)
            i += 1
            continue
        if s.startswith("<<<", i):  # a here-string: its last two `<` open no heredoc (T1075)
            buf.append("<<<")
            i += 3
            continue
        if s.startswith("<<", i):
            found = _heredoc_at(s, i)
            if not found:
                raise ParseError("bad heredoc")
            heredocs.append((found[0], found[2]))
            buf.append(s[i:found[3]])
            i = found[3]
            continue
        if ch == "\n":
            flush()
            ops.append(ch)
            i += 1
            for delim, tabs in heredocs:  # skip each body up to its delimiter line, exactly as bash reads it
                i = _body_end(s, i, delim, tabs)
                if i < 0:
                    raise ParseError("unterminated heredoc")
            heredocs = []
            continue
        # A redirect (`>&`, `&>`), not a separator — only right after a real
        # `>`: an escaped `\>` is a word, so `echo \>& cmd` runs cmd (T1000).
        if ch == "&" and (gt or s[i + 1:i + 2] == ">"):
            buf.append(ch)
            i += 1
            continue
        if ch in ";|&()":
            flush()
            ops.append(ch)
            i += 1
            continue
        buf.append(ch)
        prev_gt = ch == ">"
        i += 1
    if quote or heredocs:
        raise ParseError("unterminated quote or heredoc")
    flush()
    if seps is not None:
        seps.append("".join(ops))
    return segs


# A chain whose parts each run on their own: pipes, `&&`, `||` and `;` only
# (no background `&`, `|&` or subshell; a newline is `;`, T1055).
CHAIN_OPS = {"|", "&&", "||", ";", "\n"}  # T1055: a line break ends a command like `;`


def _pipeline_heads(seps: List[str]) -> "List[bool] | None":
    """For each segment, whether it starts a pipeline; None when the command
    is not a plain chain (a trailing `;` is fine)."""
    # T1055: a line break is `;` (`;` then a newline too, and `&&` before one continues the list)
    seps = [x.replace("\n", "") or (";" if x else "") for x in seps]
    if seps[-1] not in ("", ";") or not set(seps[1:-1]) <= CHAIN_OPS:  # a leading ( ends in a ) here
        return None
    return [k == 0 or seps[k] != "|" for k in range(len(seps) - 1)]


# `timeout [options] DURATION cmd …` runs cmd: it is judged as cmd (GNU and
# Homebrew's gtimeout). An option or duration outside this shape leaves
# `timeout` as the command, which is not on the allowlist.
_DURATION = re.compile(r"\d+(\.\d+)?[smhd]?")


def _unwrap(words: List[str]) -> List[str]:
    """The command a `timeout` prefix runs, or `words` unchanged."""
    while words and words[0] in ("timeout", "gtimeout"):
        i = 1
        while i < len(words) and words[i].startswith("-"):
            w = words[i]
            if w in ("--preserve-status", "--foreground", "-v", "--verbose"):
                i += 1
            elif w in ("-s", "--signal", "-k", "--kill-after"):
                i += 2
            elif re.fullmatch(r"(-s|-k)\w+|--(signal|kill-after)=\S+", w):
                i += 1
            else:
                return words
        if i + 1 >= len(words) or not _DURATION.fullmatch(words[i]):
            return words
        words = words[i + 1:]
    return words


def _argv(segment: str) -> Tuple[List[str], List[str]]:
    """(argv, env assignments) with redirects and keywords removed. A quoted or
    escaped operator character is a word (T1006: `find src '>' -delete` hid
    -delete from the find check)."""
    out: List[str] = []
    env: List[str] = []
    skip_next = False
    for raw in shlex.split(_shield_quoted_ops(segment)):
        tok = raw.translate(_RESTORE)
        if skip_next:
            skip_next = False
            continue
        if _REDIRECT_OP.match(raw):
            skip_next = True
            continue
        if _REDIRECT_ATTACHED.match(raw):
            continue
        if not out:
            if _ASSIGN.match(tok):
                env.append(tok.split("=", 1)[0].rstrip("+"))
                continue
            if tok in KEYWORDS_DROP:
                continue
            if tok in KEYWORDS_NO_COMMAND:
                return [], env
        out.append(tok)
    return _unwrap(out), env


def _runs(args: List[str], longs: set, shorts: str) -> bool:
    """True when any option before `--` is one of `longs` (prefix either way)
    or a short-option word containing one of `shorts`."""
    for a in args:
        if a == "--":
            return False
        if a.startswith("--"):
            n = a.split("=", 1)[0]
            if any(n.startswith(x) or (len(n) >= 4 and x.startswith(n)) for x in longs):
                return True
        elif a.startswith("-") and len(a) > 1 and any(c in a[1:] for c in shorts):
            return True
    return False


def _safe_sub_reason(name: str, args: List[str]) -> str:
    """Why this call of a SAFE_SUBCOMMANDS tool can run code, or "" when it can't."""
    if not args:
        return ""
    sub = args[0]
    if sub.startswith("-"):
        return "" if set(args) <= VERSION_HELP else f"{name}: an option before the subcommand can change what runs"
    if sub not in SAFE_SUBCOMMANDS[name]:
        return f"{name} {sub} can run scripts the hook cannot check"
    allowed = SAFE_OPTIONS.get(name)
    if allowed is not None and any(a.split("=", 1)[0] not in allowed for a in args[1:] if a.startswith("-")):
        return f"an option on {name} {sub} is not on the safe option list"
    if name == "bun" and ("trust" in args or any(a.startswith("--trust") for a in args)):
        return "bun --trust / pm trust runs a package's install scripts"
    return ""


def _git_reason(args: List[str]) -> str:
    """Why this git call can run a program, or "" when it can't."""
    sub, rest = _git_sub(args)
    globals_ = args[:len(args) - len(rest) - (1 if sub is not None else 0)]
    if _runs(globals_, *GIT_GLOBAL_RUNS):
        return "git -c/--config-env/--exec-path can run a program"
    if sub is None:
        return ""
    if sub == "worktree" and rest[:1] == ["list"]:
        return ""
    if sub not in GIT_SAFE:
        return f"git {sub} is not on the safe subcommand list"
    if any(a.lower().startswith("alias.") for a in rest) or _runs(rest, GIT_LONG_RUNS, GIT_SHORT_RUNS.get(sub, "")):
        return f"this git {sub} option can run a program"
    return ""


# T986: the framework's own CLI, which an unattended run calls on every task.
FORGE_CLI = ["python3", ".claude/scripts/forge/forge.py"]
# The subcommands the loop uses; each runs only read-only git, except `merge`
# (T1005), which merges a tier 1 or 2 PR only after its own checks (scripts/
# forge/forge.py cmd_merge), `clean` (T1017), which deletes only fixed
# build-output folder names inside the project root (cmd_clean), and `pr` and
# `restack` (T1024), which push only a ticket branch to a plain origin and
# force-push only stacked ticket branches with a lease (scripts/forge/
# pr_flow.py); the push gate denies their hand-written forms. Others ask
# (`preflight enable-git-hook` runs .forge/venv/bin/python, which is not protected).
FORGE_SUBCOMMANDS = {"task", "epic", "merge-tier", "merge", "memory", "clean", "pr", "restack", "docker"}
_INERT = re.compile(r"(^|/)(\.DS_Store|[^/]*\.sw[a-p]|[^/]*~)$")  # Finder and editor strays


def _exact_forge_cli(segment: str, cwd: str) -> bool:
    """`python3 .claude/scripts/forge/forge.py <loop subcommand> …` — judged on
    the segment's raw words, before redirects are dropped (`python3 '>x' …`
    runs the file `>x`) — run from the project root or (T1036) a worktree of
    it whose committed .claude/scripts/ is the root's (elsewhere the relative
    path is whatever that folder holds), with
    forge.py tracked and nothing under .claude/scripts/ differing from the
    commit: .claude/ is no-delete, not read-only, so an edited forge.py or a
    module planted beside it (python puts the script's folder first on
    sys.path), ignored or not, must not run unprompted. Compiled caches are
    not checked, and HEAD is the anchor: an agent that commits its edit first
    gets through, like any file it writes and runs through an allowed tool
    (ARCHITECTURE.md: the boundary against a determined agent is the sandbox)."""
    root = os.environ.get("CLAUDE_PROJECT_DIR", "")
    try:
        words = shlex.split(segment)
    except ValueError:
        return False
    if words[:2] != FORGE_CLI or len(words) < 3 or words[2] not in FORGE_SUBCOMMANDS or not root:
        return False
    # T1036: a worktree of the project too, when its committed .claude/scripts/
    # is the root's (a branch may carry an edited forge CLI); the checks below
    # then run in the worktree.
    here = os.path.realpath(cwd)
    worktree = here != os.path.realpath(root)
    if worktree and not _own_worktree(cwd, root):
        return False
    try:
        def git(*a: str, where: str = here) -> subprocess.CompletedProcess:
            return subprocess.run(["git", "-c", "core.fsmonitor=false", "-C", where, *a], capture_output=True,
                                  text=True, timeout=3)
        tracked = git("ls-files", "--error-unmatch", "--", FORGE_CLI[1])
        status = git("status", "--porcelain", "-z", "--untracked-files=all", "--ignored", "--", ".claude/scripts/")
        flags = git("ls-files", "-v", "--", ".claude/scripts/")
        trees = [git("rev-parse", "HEAD:.claude/scripts", where=w) for w in ((here, root) if worktree else ())]
    except (OSError, subprocess.SubprocessError):
        return False
    # skip-worktree and assume-unchanged would make status call an edited file clean.
    if flags.returncode or any(not line.startswith("H ") for line in flags.stdout.splitlines()):
        return False
    if trees and (any(t.returncode for t in trees) or trees[0].stdout != trees[1].stdout):
        return False
    # Any change counts (-z: names unquoted; -uall: each file, ignored ones
    # too) but python's own __pycache__ and known-inert strays: a symlink or
    # a file without .py can still be imported.
    changed = [e for e in status.stdout.split("\0") if e and "/__pycache__/" not in "/" + e[3:]
               and not _INERT.search(e[3:])]
    return tracked.returncode == 0 and status.returncode == 0 and not changed


# T997: the routine steps of an unattended build on a bun + Supabase project
# (reading PRs and CI, opening the PR, the local stack, package scripts, a
# locked package's tool). Each runs unprompted only alone (no chain or pipe;
# HIDDEN_CODE asks for substitutions), from inside the project, redirecting
# only to /dev/null or inside it, and in a form listed here; anything else
# asks. Owner's rationale: bun test already runs project code unprompted, so
# `bun run <script>` adds no new risk; the sandbox stays the boundary against
# a determined agent (ARCHITECTURE.md).
GH_READS = {"pr": {"view", "checks", "diff", "list"}, "run": {"list", "view", "watch"}, "repo": {"view"}}
# gh pr create: the push gate's flags (hooks/forge/ticket-branch-guard.py).
GH_CREATE_BOOL = {"--fill", "-f", "--fill-first", "--fill-verbose", "--draft", "-d",
                  "--no-maintainer-edit", "--dry-run"}
GH_CREATE_VALUED = {"--title", "-t", "--body", "-b", "--body-file", "-F", "--base", "-B", "--label", "-l",
                    "--assignee", "-a", "--reviewer", "-r", "--milestone", "-m", "--project", "-p"}
# supabase: this project's local stack only, so options are listed per
# subcommand (bool, valued); --linked, --db-url, --workdir, --project-id,
# --all and the rest ask: they reach a cloud database or another project's.
SUPABASE_SAFE = {
    ("start",): ({"--ignore-health-check"}, {"-x", "--exclude"}),
    ("status",): (set(), {"--override-name"}),
    ("stop",): ({"--no-backup"}, set()),
    ("db", "reset"): ({"--local", "--no-seed"}, {"--version"}),
}
SUPABASE_ANY = ({"--debug", "--yes"}, {"-o", "--output"})
# playwright test, only through bunx/npx of the locked package: filters and
# run settings. --output (cleared recursively before the run), -c/--config,
# --tsconfig, a reporter module path, --ui and --debug ask.
PLAYWRIGHT_TEST = ({"--headed", "--list", "--forbid-only", "--fully-parallel", "--pass-with-no-tests",
                    "--quiet", "--last-failed", "--fail-on-flaky-tests", "-x"},
                   {"--project", "--grep", "-g", "--grep-invert", "--workers", "-j", "--retries",
                    "--repeat-each", "--max-failures", "--timeout", "--shard", "--trace", "--reporter"})
PLAYWRIGHT_REPORTERS = {"list", "line", "dot", "json", "junit", "html", "github", "null", "blob"}
PACKAGE_RUNNERS = {"bunx", "npx"}  # and `bun x`
PACKAGE_TOOLS = {"playwright", "supabase"}  # what bunx/npx may run, when the lockfile names it
ROUTINE = {"gh", "supabase"} | PACKAGE_RUNNERS
# T1002: what a routine step may be piped into. Each is still judged by the
# usual rules (`rg --pre` asks); a `$`, glob or redirect in one asks.
PIPE_FILTERS = {"tail", "head", "wc", "grep", "rg"}
LOCKFILES = ("bun.lock", "package-lock.json", "pnpm-lock.yaml", "yarn.lock")  # bun.lockb is binary: asks


def _routine_reason(segment: str, cwd: str) -> str:
    """"" when `segment` is a routine build step that runs unprompted, else why it asks."""
    root = os.environ.get("CLAUDE_PROJECT_DIR", "")
    if not root:
        return "no project folder (CLAUDE_PROJECT_DIR is unset)"
    # A variable can hold a secret (`--body "$GH_TOKEN"`) or, in zsh, run code
    # (`${(e)…}`); HIDDEN_CODE sees only `$(` and backticks.
    if "$" in segment:
        return "a variable or expansion in a routine step"
    # The shell expands a glob into words the checks below never see: a file
    # named `--output=..` turns `playwright test *` into an option. (Brace
    # expansion asks in the path rules, _path_verdict.)
    if _globbed_words(segment):
        return "a glob in a routine step"
    masked = _mask_quotes(segment)
    # Judged on the words bash passes, not _argv's, which drops a quoted `'>'`
    # as a redirect and hides the word after it. A quoted or escaped < > or &
    # asks: the lexer below cannot tell it from an operator.
    if sum(map(segment.count, "<>&")) != sum(map(masked.count, "<>&")):
        return "a quoted <, > or & in a routine step"
    # No routine step reads input, and zsh reads `<->` / `<0-9>` as a glob of
    # all-digit file names, not as two redirects: the word after it is an argument.
    if "<" in masked:
        return "input redirection or a zsh <N-M> glob in a routine step"
    root, cwd = os.path.realpath(root), os.path.realpath(cwd)
    if _outside(cwd, root):
        return "a routine step run from outside the project"
    try:
        lex = shlex.shlex(segment, posix=True, punctuation_chars="<>&")
        lex.whitespace_split = True
        lex.commenters = ""
        toks = list(lex)
    except ValueError:
        return "could not parse the command"
    words: List[str] = []
    i = 0
    while i < len(toks):
        tok = toks[i]
        if tok and set(tok) <= set("<>&"):  # every < > & is unquoted (checked above): a redirect
            if words and words[-1].isdigit() and re.search(rf"(^|\s){words[-1]}{re.escape(tok)}", masked):
                words.pop()  # the fd of `2>`, not an argument
            target = toks[i + 1] if i + 1 < len(toks) else ""
            # A plain path only: zsh reads `>!x` as a clobber redirect to x and
            # `~HOME/x` as a named directory. `>&1` names a file `1` here, inside.
            # T1055: the temp folder too (a build's logs), as for any other command
            if target != "/dev/null" and (not re.fullmatch(r"[\w./-]+", target)
                                          or (_outside(os.path.realpath(_resolve(target, cwd)[0]), root)
                                              and not _in_temp(os.path.abspath(_resolve(target, cwd)[0])))):
                return f"a redirect to {target or 'nothing'}: only /dev/null or a plain path inside the project"
            i += 2
            continue
        words.append(tok)
        i += 1
    while words and (_ASSIGN.match(words[0]) or words[0] in KEYWORDS_DROP):
        words.pop(0)  # SAFE_ENV is checked by the caller
    words = _unwrap(words)
    return _routine_form(words, cwd, root) if words else "no command"


def _routine_form(words: List[str], cwd: str, root: str) -> str:
    name, args = words[0], words[1:]
    if name == "gh":
        if len(args) >= 2 and args[1] in GH_READS.get(args[0], ()):
            return ""
        if args[:2] == ["pr", "create"] and _gh_create_ok(args[2:], cwd):
            return ""
        return "gh: only reading PRs, runs and the repo, or a plain gh pr create, runs unprompted"
    if name == "supabase":
        for sub, (flags, valued) in SUPABASE_SAFE.items():
            if tuple(args[:len(sub)]) == sub:
                ok = _options_ok(args[len(sub):], flags | SUPABASE_ANY[0], valued | SUPABASE_ANY[1], False)
                return "" if ok else f"supabase {' '.join(sub)}: an option not on the local-stack list"
        return "supabase: only start, status, stop and db reset of the local stack run unprompted"
    if name == "playwright":
        reporters = [a.split("=", 1)[1] if "=" in a else b for a, b in zip(args, args[1:] + [""])
                     if a.split("=", 1)[0] == "--reporter"]
        if args[:1] == ["test"] and _options_ok(args[1:], *PLAYWRIGHT_TEST, True) and all(
                set(r.split(",")) <= PLAYWRIGHT_REPORTERS for r in reporters):
            return ""
        return "playwright: only `playwright test` with filters and run settings runs unprompted"
    if name == "bun" and args[:1] == ["run"]:
        # No extra arguments: they are appended to the script (`test:e2e --output ~`).
        if len(args) == 2 and args[1] in _scripts(cwd):
            return ""
        return "bun run: only a script named in this folder's package.json, with no arguments, runs unprompted"
    if name in PACKAGE_RUNNERS or (name == "bun" and args[:1] == ["x"]):
        tool = args[1:] if name == "bun" else args
        # An option, a version, a path or a URL is never one of these names.
        if not tool or tool[0] not in PACKAGE_TOOLS or not _in_lockfile(tool[0], root):
            return f"{name}: only playwright or supabase, named in the project's lockfile, runs unprompted"
        return _routine_form(tool, cwd, root)
    return f"{name} is not a routine step"


def _expands(segment: str) -> bool:
    """A `$` the shell expands: outside single quotes and not escaped. A value
    the hook cannot see can be a sed script (`w file`) or an option (`-v`)."""
    quote, i = "", 0
    while i < len(segment):
        ch = segment[i]
        if quote == "'":
            quote = "" if ch == "'" else quote
        elif ch == "\\":
            i += 1
        elif ch == "$":
            return True
        elif ch in "'\"":
            quote = "" if quote == ch else (quote or ch)
        i += 1
    return False


_COUNT_ARG = re.compile(r"-[ncqv]*\d*|\+?\d+|--(lines|bytes)=\+?\d+|--(quiet|silent|verbose)")


def _filter_reads_the_pipe(argv: List[str]) -> bool:
    """The filter takes no file operand, so it reads what the routine step
    pipes in: `| grep -r BEGIN ~` searches the home folder instead, and
    `| tail -f notes.txt` hangs the run."""
    name, args = argv[0], argv[1:]
    if name in ("tail", "head"):
        return all(_COUNT_ARG.fullmatch(a) for a in args)
    if name == "wc":
        return all(re.fullmatch(r"-[lwcmL]+", a) for a in args)
    recursive = name == "grep" and (_short_has(args, "rRd") or _long_is(args, "--recursive")
                                    or _long_is(args, "--dereference-recursive")
                                    or _long_is(args, "--directories"))
    return not recursive and not _read_operands(name, args)


def _pipe_filter(segment: str, argv: List[str]) -> bool:
    """A text filter a routine step may feed: it reads the pipe (no file
    operand) and holds no expanded `$`, glob or redirect but `2>&1` /
    `>/dev/null`. A glob in grep's pattern slot expands to file names: the
    first becomes the pattern, the rest files it reads instead of the pipe."""
    # Whole words only: zsh reads `>&1/../x` or `2>&1x` as a redirect to a file.
    masked = re.sub(r"(?<!\S)(\d*>&\d+|\d*>>?\s*/dev/null)(?!\S)", "", _mask_quotes(segment))
    return (bool(argv) and argv[0] in PIPE_FILTERS and _filter_reads_the_pipe(argv) and not _expands(segment)
            and not any(c in masked for c in "<>") and not _globbed_words(segment))


# T999: sed reads its files and prints; a script that writes (w, W, s///w),
# reads another file (r, R) or runs one (e, s///e) asks, and -i is refused.
# Addresses: a line number, `first~step`, $, or /regex/, optionally a range
# (`,addr`, `,+N`, `,~N`) and `!`.
_SED_ADDR = r"(?:\d+~\d+|\d+|\$|/(?:[^/\\\n]|\\.)*/I?)"
_SED_ADDRS = re.compile(rf"(?:{_SED_ADDR}(?:\s*,\s*(?:{_SED_ADDR}|[+~]\d+))?)?\s*!?\s*")
_SED_PRINT = set("pdqQ=lnNPDhHgGx")  # print, delete, quit, pattern and hold space
_SED_FLAGS = set("gpiImM0123456789")
# s/y delimiters: none may appear inside a bracket (see _sed_brackets_ok).
_SED_DELIMS = set("/|#,:@!%")


def _sed_brackets_ok(script: str) -> bool:
    """Every `[...]` holds no delimiter, backslash, `[` (but a `[:class:]` /
    `[.x.]` / `[=x=]` unit) or newline (T1055: before, any punctuation asked).
    BSD sed reads a delimiter
    inside brackets as a literal and GNU does not, so `s/[/]/;s/w /tmp/p` is
    one command with a w flag on macOS; a delimiter is one of _SED_DELIMS."""
    i, n = 0, len(script)
    while i < n:
        if script[i] == "\\":
            i += 2
            continue
        if script[i] != "[":
            i += 1
            continue
        i += 1
        i += script[i:i + 1] == "^"
        i += script[i:i + 1] == "]"  # a leading ] is a literal member
        while i < n and script[i] != "]":
            if script[i] == "[" and script[i + 1:i + 2] in (":", ".", "="):
                end = script.find(script[i + 1] + "]", i + 2)
                if end < 0 or not script[i + 2:end].isalnum():  # [./.] is a valid `/`
                    return False
                i = end + 2
            elif script[i].isalnum() or script[i] in " _-^":
                i += 1
            elif script[i] not in _SED_DELIMS and script[i] not in "\\[\n":
                # T1055: `[0-9;]`: punctuation that is no delimiter reads the same in
                # both seds (an s command is split at its delimiter first)
                i += 1
            else:
                return False
        i += 1  # past the closing ] (an unclosed bracket is a sed error)
    return True


def _sed_script_ok(script: str) -> bool:
    """Every command in the script only prints, read left to right so a `;`
    inside `s/;/,/` or a regex address is not a separator; a newline is one
    (the address reader skips it as white space).
    `a`/`i`/`c` take the rest of their line as text, which is only printed,
    and a line ending in an odd number of backslashes carries the text on
    (`1a\\` then the text on the next line, BSD's form): reading resumes on
    the line after the text."""
    if not _sed_brackets_ok(script):
        return False
    i, n = 0, len(script)
    while i < n:
        if script[i] in " \t;{}":
            i += 1
            continue
        i = _SED_ADDRS.match(script, i).end()
        if i >= n:
            return False
        c = script[i]
        if c == "{":
            i += 1
            continue
        if c in "aic":
            # Skip the text: to the end of the line, and on while a line ends
            # in an odd number of backslashes (an even number is escaped ones).
            while True:
                end = script.find("\n", i)
                if end < 0:
                    return True
                line = script[i:end]
                i = end + 1
                if (len(line) - len(line.rstrip("\\"))) % 2 == 0:
                    break
            continue
        if c in _SED_PRINT:
            i += 1
        elif c in "sy" and i + 1 < n and script[i + 1] in _SED_DELIMS:
            delim, parts, i = script[i + 1], 0, i + 2
            while i < n and parts < 2:
                if script[i] == "\\":
                    i += 2
                    continue
                parts += script[i] == delim
                i += 1
            if parts < 2:  # pattern and replacement, each closed by the delimiter
                return False
            while c == "s" and i < n and script[i] in _SED_FLAGS:
                i += 1
        else:
            return False  # also what follows a command: `pw file`, `s/a/b/w file`, `s/a/b/e`
    return True


def _sed_parts(args: List[str]) -> Dict[str, Any]:
    """sed's scripts and file operands, whether it edits in place, and why
    it asks ("" when every option is known and every script only prints)."""
    scripts: List[str] = []
    positionals: List[str] = []
    in_place, why, i = False, "", 0
    while i < len(args):
        a = args[i]
        nxt = args[i + 1] if i + 1 < len(args) else ""
        if a == "--":
            positionals += args[i + 1:]
            break
        if a.startswith("--"):
            key, has_value = a.split("=", 1)[0], "=" in a
            if len(key) >= 3 and "--in-place".startswith(key):
                in_place = True
            elif key == "--expression":
                scripts.append(a.split("=", 1)[1] if has_value else nxt)
                i += 0 if has_value else 1
            elif key not in ("--quiet", "--silent", "--regexp-extended", "--null-data", "--unbuffered",
                             "--separate", "--posix", "--sandbox", "--debug", "--version", "--help"):
                why = why or f"sed {key} is not on the safe option list"
        elif a.startswith("-") and len(a) > 1:
            for j, c in enumerate(a[1:], start=1):
                if c in "iI":
                    in_place = True
                    break  # the rest is the backup suffix
                if c == "e":
                    scripts.append(a[j + 1:] or nxt)
                    i += 0 if a[j + 1:] else 1
                    break
                if c not in "nErsuz":
                    why = why or f"sed -{c} is not on the safe option list (-f reads a script file)"
        else:
            positionals.append(a)
        i += 1
    if not scripts:
        scripts, positionals = positionals[:1], positionals[1:]
    if not why and not all(_sed_script_ok(script) for script in scripts):
        why = "this sed script writes, reads another file or runs a command (w, r, e)"
    return {"scripts": scripts, "files": positionals, "in_place": in_place, "why": why}


# T999: sort's ordering and key options. -o/--output, -T, --files0-from,
# --random-source, --compress-program and anything unlisted ask.
SORT_FLAGS = set("bdfghiMnRrsuVcCmz")
SORT_VALUED = set("ktS")
SORT_LONG_FLAGS = {"--ignore-leading-blanks", "--dictionary-order", "--ignore-case", "--general-numeric-sort",
                   "--human-numeric-sort", "--ignore-nonprinting", "--month-sort", "--numeric-sort",
                   "--random-sort", "--reverse", "--version-sort", "--check", "--merge", "--stable",
                   "--unique", "--zero-terminated"}
SORT_LONG_VALUED = {"--key", "--field-separator", "--buffer-size", "--parallel", "--sort"}


def _sort_ok(args: List[str]) -> bool:
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--":
            return True
        if a.startswith("--"):
            key = a.split("=", 1)[0]
            if key in SORT_LONG_VALUED:
                i += 1 if "=" in a else 2
                continue
            if key not in SORT_LONG_FLAGS or "=" in a:
                return False
        elif a.startswith("-") and len(a) > 1:
            for j, c in enumerate(a[1:], start=1):
                if c in SORT_VALUED:
                    i += 0 if a[j + 1:] else 1
                    break
                if c not in SORT_FLAGS:
                    return False
        i += 1
    return True


def _options_ok(rest: List[str], flags: set, valued: set, positionals: bool) -> bool:
    """Every option is listed (a valued one takes a value that is not an
    option); a word that is not an option is allowed only if `positionals`."""
    i = 0
    while i < len(rest):
        a = rest[i]
        key, has_value = a.split("=", 1)[0], "=" in a
        if key in flags:
            i += 1
        elif key in valued and (has_value or (i + 1 < len(rest) and not rest[i + 1].startswith("-"))):
            i += 1 if has_value else 2
        elif positionals and not a.startswith("-"):
            i += 1
        else:
            return False
    return True


def _gh_create_ok(rest: List[str], cwd: str) -> bool:
    """The push gate's `gh pr create` form: known flags, body file a temp .md."""
    i = 0
    while i < len(rest):
        t = rest[i]
        if t in GH_CREATE_BOOL:
            i += 1
            continue
        if t.startswith("--") and "=" in t:
            (key, value), step = t.split("=", 1), 1
        elif i + 1 < len(rest):
            key, value, step = t, rest[i + 1], 2
        else:
            return False
        if key in ("--head", "-H"):  # T1018: only the current branch, never another or `owner:branch`
            if value != _current_branch(cwd):
                return False
        elif key not in GH_CREATE_VALUED or (key in ("-F", "--body-file")
                                             and not _temp_md(os.path.join(cwd, value))):
            return False
        i += step
    return True


def _current_branch(cwd: str) -> "str | None":
    try:
        out = subprocess.run(["git", "-C", cwd, "symbolic-ref", "--short", "-q", "HEAD"],
                             capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.SubprocessError):
        return None
    return (out.stdout.strip() or None) if out.returncode == 0 else None


def _temp_md(path: str) -> bool:
    """An existing .md file in the temp folder, resolved through symlinks
    (`-F .env`, `-F -` or a link in /tmp to a secret asks)."""
    real = os.path.realpath(path)
    temps = {os.path.realpath(d) + "/" for d in ("/tmp", tempfile.gettempdir())}
    return real.endswith(".md") and os.path.isfile(real) and real.startswith(tuple(temps))


def _scripts(cwd: str) -> dict:
    """The scripts of the package.json in `cwd` (bun run's own lookup)."""
    try:
        data = json.loads(Path(cwd, "package.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    scripts = data.get("scripts") if isinstance(data, dict) else None
    return scripts if isinstance(scripts, dict) else {}


def _in_lockfile(name: str, root: str) -> bool:
    """A package entry of exactly `name` in the project's lockfile (bun.lock,
    package-lock.json, pnpm or yarn), transitive ones included."""
    n = re.escape(name)
    entry = re.compile(rf'^\s*"{n}": \["{n}@|"node_modules/{n}":|^\s*[\'"]?/?{n}@', re.M)
    for lockfile in LOCKFILES:
        try:
            if entry.search(Path(root, lockfile).read_text(encoding="utf-8")):
                return True
        except (OSError, UnicodeDecodeError):
            continue
    return False


# T1055: at command position only (after an operator, a newline, `{`, a backtick or a
# keyword): `bun scripts/x.ts test src` passes `test` as a word, not the builtin.
_ARITH = re.compile(r"(^|[;&|(\n{`]|\b(?:then|do|else|elif|time|!|exec|builtin|command|nocorrect|noglob))"
                    r"[ \t]*(?:[A-Za-z_]\w*=\S*[ \t]+)*(printf|break|continue|test|\[)(?=\s|$)")
_ARITH_NAMES = {"printf", "break", "continue", "test", "["}


def _mask_single(command: str) -> str:
    """The command with single-quoted text and escaped characters masked
    (`Q`); double-quoted text stays, since `$(` and backticks run there."""
    out, quote, i = [], None, 0
    while i < len(command):
        ch = command[i]
        if ch == "\\" and quote != "'":
            out.append("QQ")
            i += 2
            continue
        if quote == "'":
            quote = None if ch == "'" else quote
            out.append("Q")
        elif quote == '"':
            quote = None if ch == '"' else quote
            out.append(ch)
        elif ch == "'":
            quote = "'"
            out.append("Q")
        else:
            quote = '"' if ch == '"' else None
            out.append(ch)
        i += 1
    return "".join(out)


def _newline_reason(command: str) -> str:
    """"" for a multi-line command the scanner reads as the shell does: each
    unquoted newline ends a command like `;` (T1055: before, any asked), and
    _scan skips quoted heredoc bodies. Why it asks otherwise: a backslash-
    newline joins lines, and a `#` comment can hide a quote from the scanner."""
    command = command.rstrip()  # a trailing newline starts no second command
    if "\n" not in command:
        return ""
    # A heredoc whose delimiter is unquoted expands its body: `$(…)` there runs, and a
    # quote there is a plain character, so no mask can show it (T1055 review)
    if "<<" in command and _literal_mask(command) is None:
        return "a heredoc with an unquoted delimiter, or a `<<` inside `((`, `$[`, `${` or `=(`: the hook cannot tell what runs"
    quote, i = None, 0
    while i < len(command):
        ch = command[i]
        if ch == "\\" and quote != "'":
            if command[i + 1:i + 2] == "\n":
                return "a backslash-newline continues a line the hook cannot split reliably"
            i += 2
            continue
        if quote:
            quote = None if ch == quote else quote
        elif ch in "'\"":
            quote = ch
        elif ch == "\n":
            pass  # T1055: a line break separates commands like `;` (_scan reads heredoc bodies)
        elif ch == "#":  # a comment starts after a space, `;`, `|`, `>` …: any asks
            return "a # comment in a multi-line command can hide a quote from the hook"
        i += 1
    return ""


# A `for`/`select` loop sets its variable for the body: a name the
# environment already uses (PATH, IFS, BASH_ENV, http_proxy, anything set)
# changes what the body's tools do, so only a short lowercase name that is
# not set and not a proxy setting passes.
def _loop_vars(segment: str) -> List[str]:
    """The names a `for`/`select` header sets, after leading keywords
    (`do for x in …`): every word up to `in` or a `(` (zsh takes several,
    `for a b in …`, and a short form, `for x (a b)`)."""
    try:
        words = shlex.split(segment)
    except ValueError:
        return []
    while words and words[0] in KEYWORDS_DROP:
        words.pop(0)
    if words[:1] not in (["for"], ["select"]):
        return []
    names = []
    for w in words[1:]:
        if w == "in" or w.startswith("("):
            break
        names.append(w)
    return names


def _loop_var_ok(v: str) -> bool:
    return bool(re.fullmatch(r"[a-z][a-z0-9_]{0,15}", v)) and "proxy" not in v and \
        v.upper() not in {k.upper() for k in os.environ}


# Commands that change no file: what may come before the forge CLI in a chain,
# whose check reads .claude/scripts/ before the chain runs.
_NO_WRITE = {"echo", "sleep", "test", "[", "[[", "true", "false"}
_GIT_NO_WRITE = {"status", "diff", "log", "show", "add", "commit"}


def _writes_nothing(segment: str, argv: List[str]) -> bool:
    masked = re.sub(r"(?<!\S)(\d*>&\d+|\d*>>?\s*/dev/null)(?!\S)", "", _mask_quotes(segment))
    if ">" in masked:
        return False
    if not argv:
        return True
    name = os.path.basename(argv[0])
    return (name in _NO_WRITE or argv[:2] == FORGE_CLI
            or (name == "git" and len(argv) > 1 and argv[1] in _GIT_NO_WRITE))


# T1003: a read of one of Forge's own settings (`git config forge.reviewBot`,
# `git config --get forge.localReview`); any other git config use asks.
_FORGE_CONFIG_READ = re.compile(r"forge(\.[A-Za-z][\w-]*)+")


def _forge_config_read(args: List[str]) -> bool:
    """`git config [--get] forge.<key>` (nested keys too: forge.check.test).
    T1023: setting one still asks here, though the push gate allows
    `git config forge.<key> <value>`: a forge.check.* value is a command the
    Stop hook runs at every turn end, and forge.reviewBot picks whose review
    counts (T1003: this opt-in layer allows reads only, on purpose)."""
    rest = args[2:] if args[1:2] == ["--get"] else args[1:]
    return args[:1] == ["config"] and len(rest) == 1 and bool(_FORGE_CONFIG_READ.fullmatch(rest[0]))


# ============================================================================
# CATEGORIES (T1055)
# ============================================================================

# The owner chooses, per category, whether an ask in it still asks ("ask",
# the default) or lets the command run ("allow"): `forge damage-control
# categories`, from their own terminal, writes CATEGORY_FILE (read-only to the
# agent; a refresh never touches .claude/hooks/damage-control/). Every ask is
# tagged with the category of the command that caused it. Two tags are never
# lifted, whatever the file says: "destructive" (deletes, kills, permission
# changes, a write outside the project, force or history rewrites, merging or
# deleting on GitHub) and "unseen" (what the hook cannot see: a shell, an
# unresolved path a secret could hide behind, PATH or NODE_OPTIONS, `~user`,
# substitutions it cannot read). A block is never lifted.
# Kept in step with scripts/forge/damage_control_rules.py (CATEGORIES_FILE, CATEGORY_HELP): this hook stands alone.
CATEGORY_FILE = Path(".claude") / "hooks" / "damage-control" / "categories.json"
CATEGORIES = ("read", "write", "tests", "tools", "git", "network")


def trusted_categories() -> frozenset:
    """The categories the owner set to "allow" (none when unset or unreadable)."""
    root = os.environ.get("CLAUDE_PROJECT_DIR")
    if not root:
        return frozenset()
    try:
        data = json.loads((Path(root) / CATEGORY_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return frozenset()
    if not isinstance(data, dict):
        return frozenset()
    return frozenset(c for c in CATEGORIES if data.get(c) == "allow")


_READ_CMDS = {"cat", "head", "tail", "wc", "ls", "grep", "rg", "fd", "find", "sed", "sort", "cut", "echo", "printf",
              "test", "[", "true", "false", "pwd", "lsof", "ps", "sleep", "wait", "cd", "pushd", "popd", "uniq", "tr",
              "basename", "dirname", "date", "diff", "jq", "stat", "file", "which", "du", "df", "tree", "realpath",
              "readlink", "nl", "column", "comm", "paste", "break", "continue", "time"}
_WRITE_CMDS = {"mkdir", "touch", "cp", "mv", "ln", "tee"}
_DESTRUCTIVE_CMDS = {"rm", "rmdir", "unlink", "shred", "trash", "chmod", "chown", "chgrp", "kill", "pkill",
                     "killall", "dd", "truncate"}
# Test, lint and type-check tools, run directly or through bunx/npx/bun x.
TEST_TOOLS = {"tsc", "biome", "eslint", "prettier", "vitest", "jest", "mocha", "pytest", "jscpd", "ruff", "mypy",
              "pyright", "knip"}
_TEST_SCRIPT = re.compile(r"(test|tests|lint|typecheck|types|check|format|e2e)([:.-][\w:.-]+)?")
_GIT_READ = {"status", "diff", "log", "show", "rev-parse", "rev-list", "ls-files", "ls-tree", "blame", "grep",
             "shortlog", "describe", "merge-base", "cat-file", "reflog", "range-diff", "for-each-ref", "show-ref",
             "name-rev", "cherry", "count-objects"}
_GIT_WRITE = {"add", "commit", "checkout", "switch", "restore", "stash", "merge", "cherry-pick", "mv", "tag",
              "branch", "worktree", "notes", "revert", "init"}
_GIT_NETWORK = {"fetch", "pull", "ls-remote", "clone"}
_RUNTIMES = {"node", "python", "python3", "deno", "tsx", "ts-node", "npm", "pnpm", "yarn", "pip", "pip3", "uv",
             "poetry", "next", "vite", "webpack", "esbuild", "rollup", "make", "bun", "bunx", "npx", "supabase"}
# Environment names a project's own tools read (its local stack, its test
# runner, its framework): settable before a tools or tests command.
_STACK_ENV = re.compile(r"(SUPABASE|NEXT|NEXT_PUBLIC|VITE|PLAYWRIGHT|PW|BUN|DATABASE|POSTGRES|PG|TEST|DEBUG|PORT|"
                        r"HOST|APP|E2E|BASE_URL|API_URL)(_\w+)?")
_NEVER_ENV = re.compile(r"PATH|.*PATH$|NODE_OPTIONS|NODE_PATH|LD_\w+|DYLD_\w+|BASH_ENV|ENV|ZDOTDIR|SHELL|HOME|"
                        r"IFS|PS4|PROMPT_COMMAND|GIT_\w+|\w*_proxy|\w*_PROXY|BUN_OPTIONS|BUN_INSTALL|PYTHON\w*",
                        re.IGNORECASE)
_POINTER_ENV = re.compile(r"URL|URI|DSN|REGISTRY|CONFIG|TOKEN|KEY|SECRET|PASSWORD|PASS|HOST|PROXY|ENDPOINT")
_LOCAL_URL = re.compile(r"(https?://)?(localhost|127\.0\.0\.1|\[::1\]|0\.0\.0\.0)(:\d+)?(/\S*)?", re.IGNORECASE)


def _git_sub(args: List[str]) -> Tuple["str | None", List[str]]:
    i = 0
    while i < len(args) and args[i].startswith("-"):
        i += 2 if args[i] in GIT_VALUED_GLOBALS else 1
    return (args[i], args[i + 1:]) if i < len(args) else (None, [])


def _git_config_read(rest: List[str]) -> bool:
    """A read-only `git config`: --list/-l, --get/--get-all/--get-regexp, or one
    key, with only --local/--show-origin/--show-scope/--name-only/-z beside it."""
    flags = [a for a in rest if a.startswith("-")]
    plain = [a for a in rest if not a.startswith("-")]
    readers = {"--list", "-l", "--get", "--get-all", "--get-regexp"}
    extra = {"--local", "--show-origin", "--show-scope", "--name-only", "-z", "--null", "--includes"}
    if not set(flags) <= readers | extra:
        return False
    if set(flags) & {"--list", "-l"}:
        return not plain
    if set(flags) & {"--get-regexp", "--get", "--get-all"}:
        return 1 <= len(plain) <= 2 if "--get-regexp" in flags else len(plain) == 1
    return len(plain) == 1 and "." in plain[0]


def _package(words: List[str]) -> str:
    """The package a bunx/npx/bun x call runs, without a version (`jscpd@5.4.3`)."""
    for w in words:
        if not w.startswith("-"):
            return re.sub(r"(?<=.)@[^/]*$", "", w)
    return ""


def _pinned(words: List[str]) -> bool:
    w = next((x for x in words if not x.startswith("-")), "")
    return bool(re.fullmatch(r"(@[\w.-]+/)?[\w.-]+@\d+\.\d+\.\d+", w))


def command_category(argv: List[str], cwd: str = "") -> str:
    """The category an ask from this simple command belongs to (see CATEGORIES)."""
    if not argv:
        return "read"  # assignments and keywords only
    name, args = os.path.basename(argv[0]), argv[1:]
    root = os.path.realpath(os.environ.get("CLAUDE_PROJECT_DIR") or "/nonexistent")
    if "/" in argv[0]:  # a program named by path: the project's own, or anything
        path = os.path.realpath(os.path.join(cwd or os.getcwd(), argv[0]))
        return "unseen" if _outside(path, root) else "tools"
    if name in _DESTRUCTIVE_CMDS:
        return "destructive"
    if name in _WRITE_CMDS:
        return "write"
    if name in ("bun", "bunx") and any(_BUN_LOADER.match(a) for a in args):
        return "unseen"  # a preload, config or folder from anywhere (`bun run test --preload x`)
    if name == "git":
        sub, rest = _git_sub(args)
        if sub is None or sub in _GIT_READ:
            return "git"
        if sub == "config":
            return "git" if _git_config_read(rest) else "unseen"
        if sub == "init" or (sub == "worktree" and rest[:1] == ["add"]):
            return "unseen"  # T1055 review: where it lands is not checked, so it always asks, as on main
        if sub == "worktree":
            if rest[:1] == ["list"]:
                return "git"
            return "destructive" if rest[:1] in (["remove"], ["prune"]) and (
                _short_has(rest, "f") or _long_is(rest, "--force")) else "write"
        if sub == "stash" and rest[:1] in (["list"], ["show"]):
            return "git"
        if sub == "branch":
            if any(re.fullmatch(r"-[a-zA-Z]*[DdMmCcf][a-zA-Z]*", a) for a in rest) or any(
                    _long_is([a], x) for a in rest if a.startswith("--") for x in ("--delete", "--move", "--copy",
                                                                                 "--force")):
                return "destructive"
            return "git" if all(a.startswith("-") for a in rest) else "write"
        if sub in _GIT_WRITE:
            return "write"
        if sub in _GIT_NETWORK:
            return "network"
        return "destructive"  # push, reset, clean, rm, gc, rebase -i … and anything unknown
    if name == "gh":
        # reading is network; anything that changes GitHub is outward, so destructive here
        steps = [a for a in args if not a.startswith("-")][:2]
        reads = steps[1:2] and steps[1] in ("view", "list", "status", "checks", "diff", "watch")
        if any(a.startswith("--show-token") or a == "-t" for a in args):
            return "destructive"  # prints the token
        return "network" if reads and steps[0] != "api" or steps == ["auth", "status"] else "destructive"
    if name in ("curl", "wget"):
        urls = [a for a in args if not a.startswith("-") and re.match(r"(https?://|localhost|127\.|\[::1\])", a, re.I)]
        local = bool(urls) and all(_LOCAL_URL.fullmatch(u) for u in urls)
        sends = any(re.fullmatch(r"-[a-zA-Z]*[dFTX][a-zA-Z]*", a) or a.split("=")[0] in (
            "--data", "--data-raw", "--data-binary", "--data-urlencode", "--json", "--form", "--upload-file",
            "--request", "--post-data", "--post-file", "--method") for a in args)
        return "tools" if local else ("destructive" if sends else "network")
    if name in ("ssh", "scp", "rsync", "nc", "ncat", "telnet", "ftp", "sftp"):
        return "network"
    if name in TEST_TOOLS:
        return "tests"
    if name == "bun" and args[:1] == ["test"]:
        return "tests"
    if name == "bun" and args[:1] == ["run"] and len(args) > 1 and _TEST_SCRIPT.fullmatch(args[1]):
        return "tests"
    if name in ("bunx", "npx") or (name == "bun" and args[:1] == ["x"]):
        tool = args[1:] if name == "bun" else args
        pkg = _package(tool)
        root_dir = os.environ.get("CLAUDE_PROJECT_DIR", "")
        local = bool(pkg) and root_dir and (_in_lockfile(pkg, root_dir) or os.path.isfile(
            os.path.join(root_dir, "node_modules", ".bin", pkg.split("/")[-1])))
        bin_name = pkg.split("/")[-1] if pkg else ""
        if not pkg or not (local or (_pinned(tool) and bin_name in TEST_TOOLS)):
            # fetched from the registry and run: code the project never chose (a pinned
            # version of a known checker, `jscpd@5.4.3`, excepted)
            return "unseen"
        at = next(k for k, x in enumerate(tool) if not x.startswith("-"))
        inner = command_category([bin_name] + tool[at + 1:], cwd)  # its options too (`--linked`)
        return inner if inner in ("tests", "tools", "destructive", "network") else "unseen"
    if name in ("node", "deno", "python", "python3", "tsx", "ts-node") or (
            name == "bun" and args and (args[0].startswith("-") or args[0] not in _BUN_SUBCOMMANDS)):
        # T1055 review: what an interpreter runs is lifted only in shapes listed here — a
        # project script file as its first word (what follows is that script's own), the
        # forge CLI, a checker module. Inline code, a stdin heredoc, any interpreter option,
        # a URL or a file outside the project: unseen (no word list can show what code does).
        if name.startswith("python") and args[:1] == ["-m"] and args[1:2] and args[1] in ("pytest", "mypy", "ruff"):
            return "tests"
        return "tools" if args and _project_file(args[0], cwd, root) else "unseen"
    if name == "playwright":
        return "tools" if args[:1] == ["install"] else "tests"
    if name == "supabase":
        # the cloud project (link, db push, --linked …) is outward: never lifted
        cloud = {"link", "login", "logout", "projects", "orgs", "secrets", "branches", "push", "deploy", "sso",
                 "domains", "vanity-subdomains", "network-bans", "network-restrictions", "postgres-config",
                 "snippets", "storage", "repair", "--linked", "--db-url", "--project-ref", "--experimental",
                 "--workdir", "--project-id", "--all"}
        return "destructive" if cloud & {a.split("=")[0] for a in args} else "tools"
    if name in ("docker", "docker-compose"):
        sub = args[:1]
        if sub in (["ps"], ["logs"], ["inspect"], ["images"], ["version"], ["info"]):
            return "tools"
        return "unseen"  # T1055 review: docker exec runs anything in a container; it always asks, as on main
    if name in ("npm", "pnpm", "yarn", "bun", "pip", "pip3", "uv", "poetry") and args[:1] and args[0] in (
            "install", "i", "add", "ci", "sync", "update", "upgrade", "remove", "rm", "uninstall", "link"):
        # from the lockfile only: no package named, and no option but these (`-r file`,
        # `--index-url`, `--registry` fetch from elsewhere)
        named = [a for a in args[1:] if not a.startswith("-")]
        safe = {"--frozen-lockfile", "--locked", "--no-audit", "--no-fund", "--silent", "--production", "--ci",
                "-q", "--quiet", "--frozen", "--no-progress", "--prefer-offline", "--offline"}
        frozen = not named and args[0] in ("install", "i", "ci", "sync") and all(a in safe for a in args[1:])
        return "tools" if frozen else "unseen"
    if name in ("npm", "pnpm", "yarn"):
        # exec/dlx fetch and run any package; an option before the subcommand or a folder
        # option (`--prefix`, `-C`) runs another folder's scripts
        if not args or args[0] in ("exec", "x", "dlx") or (args[0].startswith("-") and set(args) - VERSION_HELP) \
                or any(a.split("=")[0] in ("--prefix", "-C", "--dir", "--cwd", "--filter", "-w", "--workspace")
                       for a in args):
            return "unseen" if args else "tools"
    if name == "make":
        return "unseen" if any(a.startswith("-") for a in args) else "tools"  # -f/-C run another Makefile
    if name in ("uv", "uvx", "poetry", "pip", "pip3"):
        return "unseen"
    if name in _RUNTIMES:
        return "tools"
    if name in _READ_CMDS:
        return "read"
    return "unseen"


_BUN_SUBCOMMANDS = {"test", "run", "x", "install", "i", "add", "remove", "rm", "build", "pm", "outdated", "update",
                    "upgrade", "audit", "init", "link", "unlink", "why", "create", "publish", "patch"}
# bun options that load code or move the folder it runs in, attached or not
_BUN_LOADER = re.compile(r"--(preload|require|import|config|cwd|tsconfig-override|env-file|loader)\b|-[rl](?![-\w]*=)")


def _project_file(word: str, cwd: str, root: str) -> bool:
    """A plain word naming an existing file inside the project (not an option, not a URL)."""
    if not word or word.startswith("-") or re.match(r"[A-Za-z][\w+.-]*:", word):
        return False
    path = os.path.realpath(os.path.join(cwd or os.getcwd(), word))
    return os.path.isfile(path) and not _outside(path, root)


def _inline_code(args: List[str]) -> str:
    """The code an interpreter runs from its own arguments (`-e`, `-c`, `--eval`, `-p`), or ""."""
    for i, a in enumerate(args[:-1]):
        if a in ("-e", "-c", "--eval", "-p", "--print", "eval"):
            return args[i + 1]
    return ""


# T1055 review: a category lifts only the routine reasons listed for it. Every
# other ask (an option that writes, a folder flag, a fetch, a script given extra
# arguments, a pipe into something that reads files, any write) encodes a
# specific danger and stays, whatever the owner chose.
_LIFTABLE = {
    "read": re.compile(r"^cd \S+ enters or sits above a protected path$|^brace expansion: "),
    "git": re.compile(r"^git (config|ls-tree|for-each-ref|show-ref|name-rev|cherry|count-objects) is not on the "
                      r"safe subcommand list$"),
    "tests": re.compile(r"^(bun|bunx|npx) runs unprompted only at the head of a pipeline|^setting \w+ is not on the "
                        r"safe environment list$"),
    "tools": re.compile(r"^(bun|bunx|npx|supabase) runs unprompted only at the head of a pipeline|^setting \w+ is not "
                        r"on the safe environment list$"),
    # T1055 re-review: gh reads, programs run by path, interpreter runs (a project script
    # included), lockfile packages beyond the named few and the database CLI's other
    # forms are no longer lifted: each opened a bypass
}


def lifted(asks: List[Tuple[str, str]], trusted: frozenset) -> List[str]:
    """The reasons that still ask: each whose category is not trusted, or is
    trusted but the reason is not one that category lifts (_LIFTABLE)."""
    def lifts(reason: str, category: str) -> bool:
        parts = category.split("+")
        return all(c in trusted and c in _LIFTABLE and _LIFTABLE[c].search(reason) for c in parts) or (
            len(parts) > 1 and all(c in trusted for c in parts) and _LIFTABLE["read"].search(reason))
    return [r for r, c in asks if not lifts(r, c)]


def _shell_local(name: str) -> bool:
    """A name whose plain assignment changes no program's environment and no
    shell behaviour: not exported here, not PATH/IFS/HOME/… or a zsh special."""
    try:
        from _shell_literals import _SHELL_NAMES as shell_names
    except Exception:  # noqa: BLE001
        return False
    return name not in os.environ and not _NEVER_ENV.fullmatch(name) and name not in shell_names \
        and not re.fullmatch(r"[A-Z_]*(PATH|OPTS|OPTIONS|ENV|RC|PS\d|PROMPT\w*|HIST\w*|TMOUT|FIGNORE|MAIL\w*)", name)


def _filters_after(k: int, segments: List[str], parsed: list, seps: List[str]) -> bool:
    """Every part piped after segment k (up to the next non-pipe operator) is a plain text filter."""
    j = k + 1
    while j < len(segments) and seps[j].replace("\n", "") in ("|", "|&"):
        if seps[j] == "|&" or not _pipe_filter(segments[j], parsed[j][0]):
            return False
        j += 1
    return True


def _routine_category(why: str, cat: str) -> str:
    """A routine step's ask is its command's category, but for what reaches
    past the project or what the hook cannot see in it."""
    if why.startswith("a redirect to "):
        target = why[len("a redirect to "):].split(":", 1)[0]
        return "write" if _in_temp(target) else "destructive"
    if why.startswith(("a routine step run from outside", "a variable", "a glob", "a quoted", "input redirection",
                       "no project folder", "could not parse")):
        return "unseen"
    return cat


def _temp_roots() -> Tuple[str, ...]:
    """The temp folders: the system ones and this session's TMPDIR."""
    return _TEMP_ROOTS + (os.path.realpath(os.environ.get("TMPDIR") or "/tmp") + "/",)


def _in_temp(path: str) -> bool:
    """A path in the temp folder (where a build keeps logs and review copies), not a link."""
    if not path.startswith("/"):
        return False
    real = os.path.realpath(path)
    temps = _temp_roots()
    root = os.path.realpath(os.environ.get("CLAUDE_PROJECT_DIR") or "/nonexistent") + "/"
    return (real + "/").startswith(temps) and not root.startswith(temps) and not os.path.islink(path)


def _curl_status_only(args: List[str]) -> bool:
    """curl's only writing options are `-o /dev/null` and a `-w` format that
    prints to stdout (no `%output{…}` or `%{stderr}` file switch, no `@file`).
    T1076: a bundle ends in -o or -w only after letters that take no value (`-Kw`
    reads the config file `w`), and a value that looks like an option may be one
    (`-H -w -Kcfg`: -w is the header)."""
    i = 0
    while i < len(args):
        a = args[i]
        value = None
        if a in ("-o", "--output", "-w", "--write-out"):
            value = args[i + 1] if i + 1 < len(args) else ""
            i += 1
        elif re.fullmatch(r"-[BfgGiIjklLnNpqsSvZ]*[ow]", a):
            value = args[i + 1] if i + 1 < len(args) else ""
            i += 1
            a = "-" + a[-1]
        elif _runs([a], *TOOL_RUNS["curl"]):
            return False  # any other writing option
        if value is not None:
            if re.match(r"--?[\w#:]", value):
                return False
            if a in ("-o", "--output") and value != "/dev/null":
                return False
            if a in ("-w", "--write-out") and (value.startswith("@") or re.search(r"%(output|\{stderr)", value)):
                return False
        i += 1
    return True


# T1066: curl's long options that send a body, and the everyday others: with a value, and without.
_CURL_SENDS = {"--data", "--data-ascii", "--data-binary", "--data-raw", "--data-urlencode", "--json", "--form", "--form-string",
               "--quote"}  # and -Q: a command to an FTP server
_CURL_LONG_VALUE = _CURL_SENDS | {
    "--request", "--header", "--user", "--user-agent", "--referer", "--cookie", "--cookie-jar", "--output", "--write-out",
    "--max-time", "--connect-timeout", "--retry", "--retry-delay", "--retry-max-time", "--url-query", "--range", "--cacert", "--dump-header"}
_CURL_LONG_FLAG = {
    "--silent", "--show-error", "--fail", "--fail-with-body", "--location", "--insecure", "--include", "--head", "--verbose", "--get",
    "--compressed", "--no-buffer", "--no-progress-meter", "--progress-bar", "--globoff", "--http1.1", "--http2", "--ipv4", "--ipv6",
    "--retry-connrefused", "--retry-all-errors", "--next", "--url"}  # --url: the next word is the address


def _curl_sends_away(args: List[str]) -> bool:
    """This curl sends a body, or uses a method other than GET, HEAD or OPTIONS, and not
    provably to this computer alone: every address must be local, with no proxy and no
    option this does not know (its value could be read as the address, or move it)."""
    sends, away, urls = False, False, []
    words = iter(args)
    for word in words:
        if word.startswith("--"):
            name, eq, value = word.partition("=")
            if name in _CURL_LONG_VALUE:
                value = value if eq else next(words, "")
            elif name == "--url" and eq:
                urls.append(value)
            elif name not in _CURL_LONG_FLAG:
                away = True
                full = re.sub(r"^--expand-", "--", name)  # older curl takes a prefix: `--dat`, `--reque`
                sends = sends or (len(full) > 2 and any(x.startswith(full) for x in _CURL_SENDS | {"--request"}))
            sends = sends or name in _CURL_SENDS or (name == "--request" and value.upper() not in ("GET", "HEAD", "OPTIONS"))
        elif word.startswith("-") and len(word) > 1:
            letter = re.search(rf"[{_CURL_VALUE_LETTERS}]", word[1:])
            if not letter:
                continue
            value = word[letter.end() + 1:] or next(words, "")
            sends = sends or letter[0] in "dFQ" or (letter[0] == "X" and value.upper() not in ("GET", "HEAD", "OPTIONS"))
            away = away or letter[0] in "xKQT"
        else:
            urls.append(word)
    return sends and (away or not urls or not all(_LOCAL_URL.fullmatch(u) for u in urls))


def analyze_command(command: str, allowed: set, cwd: str = "", trusted: frozenset = frozenset()
                    ) -> Tuple[List[str], str, str]:
    """Returns (names, verdict, reason); verdict is "allow", "ask" or "block".

    "allow" only when every command is allowlisted and simple.
    """
    seps: List[str] = []
    try:
        segments = _scan(command, seps)
        parsed = [_argv(seg) for seg in segments]
    except ValueError as exc:
        return [], "block", f"Could not parse command for security validation ({exc})"
    # A routine step or the forge CLI runs unprompted where it starts a
    # pipeline in a plain chain (`;`, `&&`, `||`, `|`) and every later part
    # of its pipeline is a text filter (T1002, T1007); a `cd` earlier in the
    # chain moves the folder its checks assume.
    heads = _pipeline_heads(seps)
    moved = False
    here = cwd or os.getcwd()
    rooted: set = set()  # T1036: the `cd`s that land on the project root or a worktree of it

    def placed(k: int) -> bool:
        if heads is None or not heads[k] or moved:
            return False
        end = next((j for j in range(k + 1, len(segments)) if heads[j]), len(segments))
        return all(_pipe_filter(segments[j], parsed[j][0]) for j in range(k + 1, end))

    names: List[str] = []
    # Single-quoted text is literal: a backtick in `git commit -m '… `x` …'`
    # runs nothing. `$'` is ANSI-C quoting itself, so it is looked for as written.
    # Not where zsh evaluates arguments as arithmetic (printf %d, break,
    # continue, test -eq), which runs a `$(…)` from single quotes too.
    # Decided on the parsed words too: a quoted or escaped name (`'printf'`,
    # `\printf`) runs the same builtin (T1016).
    arith = _ARITH.search(_mask_quotes(command)) or any(
        argv and os.path.basename(argv[0]) in _ARITH_NAMES for argv, _env in parsed)
    # quoted heredoc bodies are literal too; with a heredoc the mask cannot read, everything counts
    mask = _literal_mask(command)
    literal = command if arith or (mask is None and "<<" in command) else (mask or _mask_single(command))
    # T1055: each ask is (reason, category); `trusted` lifts those whose
    # category the owner set to allow (never "destructive" or "unseen").
    asks: List[Tuple[str, str]] = [(f"{h!r} can run code the hook cannot check", "unseen") for h in HIDDEN_CODE
                                   if (h in command if h == "$'" else h in literal)]
    newline = _newline_reason(command)
    if newline:
        asks.append((newline, "unseen"))
    if _GLOB_SUBST.search(command):
        asks.append(("zsh ${~…} turns on glob substitution, which can run code", "unseen"))
    if _ZSH_RANGE.search(_mask_quotes(command)):
        asks.append(("zsh reads <N-M> as a glob of numbered files, not as redirects", "unseen"))
    for k, (seg, (argv, env)) in enumerate(zip(segments, parsed)):
        cat = command_category(argv, here)
        for v in env:
            if not argv and _shell_local(v):
                continue  # T1055: `S=/tmp/x` alone sets a shell variable no program sees
            if not SAFE_ENV.match(v):
                # T1055: a name the project's own tools read, before one of its tools or tests
                # a name that points a tool elsewhere (a URL, registry, config, credentials) only with a local value
                value = (re.search(rf"(?:^|\s){re.escape(v)}=(\S*)", seg) or [None, ""])[1].strip("'\"")
                pointer = bool(_POINTER_ENV.search(v)) and not _LOCAL_URL.fullmatch(value)
                stack = bool(_STACK_ENV.fullmatch(v)) and not _NEVER_ENV.fullmatch(v) and not pointer \
                    and cat in ("tests", "tools")
                asks.append((f"setting {v} is not on the safe environment list", cat if stack else "unseen"))
        for v in _loop_vars(seg):
            if not _loop_var_ok(v):
                asks.append((f"a loop that sets {v}: only a short lowercase name not already set", "unseen"))
        if not argv:
            continue
        name = os.path.basename(argv[0])
        names.append(name)
        if name not in allowed:
            return names, "block", f"Command '{name}' is not in the allowed commands list"
        args = argv[1:]
        runner_sub = RUNNER_SUBCOMMANDS.get(name, set()).intersection(args)
        if "/" in argv[0]:
            asks.append((f"{argv[0]} runs a file by path, not the allowlisted command", cat))
        elif name in ROUTINE or (name == "bun" and args[:1] in (["run"], ["x"])):
            why = (_routine_reason(seg, here) if placed(k)
                   else f"{name} runs unprompted only at the head of a pipeline into "
                        f"{', '.join(sorted(PIPE_FILTERS))}, in a chain of ;, &&, || with no cd before it")
            if why:
                tag = _routine_category(why, cat)
                if not placed(k) and not _filters_after(k, segments, parsed, seps):
                    tag = "unseen"  # piped into something other than a plain text filter
                elif not placed(k):
                    inner = _routine_reason(seg, here)  # the shape around it is the only reason: its own form still counts
                    if inner:
                        why, tag = inner, _routine_category(inner, cat)
                asks.append((why, tag))
        elif name in CODE_RUNNERS and not (placed(k) and all(_writes_nothing(segments[j], parsed[j][0])
                                                            or j in rooted for j in range(k))
                                           and _exact_forge_cli(seg, here)):
            asks.append((f"{name} runs code the hook cannot check", cat))
        elif runner_sub:
            asks.append((f"{name} {sorted(runner_sub)[0]} runs code the hook cannot check", cat))
        elif name in SAFE_SUBCOMMANDS:
            reason = _safe_sub_reason(name, args)
            if reason:
                asks.append((reason, cat))
        if name in ("sed", "sort", "printf", "uniq") and _expands(seg):
            asks.append((f"a variable in {name}: its value can be a script or an option the hook cannot see", "unseen"))
        # Any glob: its matches can be named like options (`-v`, `-o`), and a
        # hook-side expansion would differ from zsh's (`[^…]`, an earlier cd).
        if name in ("sed", "sort", "printf", "uniq") and _globbed_words(seg):
            asks.append((f"a glob in {name} can expand to a file named like an option (`-v`, `-o`)", "unseen"))
        # T1074: a redirect touching a word (`'1'>x`, `\\1>x`, `10>x`) may or may not
        # take a uniq operand with it; only a lone 2 (`2>&1`) is read as a descriptor.
        # (on the quote-masked text, so an escaped blank before `2>` is a word: `x\\ 2>y`)
        if name == "uniq" and (re.search(r"(?<![ \t\n]2)(?<=[^ \t\n<>&])[<>]|(?<=[^ \t\n])&>", _mask_quotes(seg))
                               or re.search(r"[\x00-\x08\x0b-\x1f\x7f]", seg)):  # and `1&>x`; a CR is part of a word
            asks.append(("a redirect touching a word in uniq: the hook cannot tell which file it writes", "unseen"))
        if name == "sort" and not _sort_ok(args):
            asks.append(("a sort option not on the safe list (-o writes a file, --files0-from reads a list of them)",
                         "unseen"))
        if name == "sed":
            parts = _sed_parts(args)
            if parts["in_place"]:
                return names, "block", "sed -i edits files in place (use the Edit tool)"
            if parts["why"]:
                asks.append((parts["why"], "unseen"))
        if name == "find" and FIND_RUNS.intersection(args):
            asks.append(("find -exec/-delete runs or deletes beyond the allowlist", "destructive"))
        # T1076: in curl a `--` can be another option's value (`-H -- -Kcfg`), and
        # `--expand-config` is --config with variables, whose values this cannot see
        opts = [re.sub(r"^--expand-", "--", a) for a in args if a != "--"] if name == "curl" else args
        if name in TOOL_RUNS and _runs(opts, *TOOL_RUNS[name]) and not (
                name == "curl" and not any(a.startswith("--expand-") for a in args) and _curl_status_only(opts)):
            asks.append((f"this {name} option runs a program", "unseen"))
        if name == "curl" and _curl_sends_away(args):  # T1066
            asks.append(("curl sends data to, or changes something on, another computer, or beside an option the hook does not know (a plain localhost request is free)", "destructive"))
        if name == "git" and not _forge_config_read(args):
            reason = _git_reason(args)
            if reason:
                asks.append((reason, cat if "not on the safe subcommand list" in reason else "unseen"))
        if name in ("break", "continue") and any(not a.isdigit() for a in args):
            asks.append((f"{name} takes only a loop count here (zsh evaluates its argument as arithmetic)", "unseen"))
        if name in ("cd", "pushd", "popd"):
            # Only a plain `cd <project root>` keeps the checks' folder known.
            # An absolute or ./ ../ path (a name, even `.claude`, can follow
            # CDPATH), read literally as the shell does (`..` is logical) and
            # equal to the resolved root, so no link lies on the way.
            arg = args[0] if len(args) == 1 and name == "cd" else ""
            root = os.path.realpath(os.environ.get("CLAUDE_PROJECT_DIR") or "/nonexistent")
            literal = os.path.normpath(os.path.join(here, arg))
            if re.fullmatch(r"(/|\./|\.\./)[\w./+@%,-]*|\.\.?", arg) and literal == root:
                here = root
                rooted.add(k)
            elif arg.startswith("/") and _own_worktree(arg, root):  # T1036: as at the root
                here = os.path.normpath(arg)
                rooted.add(k)
            else:
                moved = True

    if not names:
        return [], "block", "Could not parse command for security validation"
    still = lifted(asks, trusted)
    return names, ("ask" if still else "allow"), (still[0] if still else "")




# ============================================================================
# SPECIAL VALIDATORS (from Claude Forge security.py)
# ============================================================================

def validate_pkill_command(command_string: str, config: Dict[str, Any]) -> Tuple[bool, str]:
    """Validate pkill - only allow killing dev processes."""
    validators = config.get("specialValidators", {}).get("pkill", {})
    allowed_processes = set(validators.get("allowedProcesses", [
        "node", "npm", "npx", "pnpm", "vite", "next", "webpack", "jest", "vitest", "pytest"
    ]))

    try:
        tokens = shlex.split(command_string)
    except ValueError:
        return False, "Could not parse pkill command"

    if not tokens:
        return False, "Empty pkill command"

    args = [t for t in tokens[1:] if not t.startswith("-")]
    if not args:
        return False, "pkill requires a process name"

    target = args[-1]
    if " " in target:
        target = (target.split() or [""])[0]

    if target in allowed_processes:
        return True, ""
    return False, f"pkill only allowed for dev processes: {allowed_processes}"


def validate_chmod_command(command_string: str, config: Dict[str, Any]) -> Tuple[bool, str]:
    """Validate chmod - only allow +x modes."""
    validators = config.get("specialValidators", {}).get("chmod", {})
    allowed_modes = set(validators.get("allowedModes", ["+x", "u+x", "g+x", "a+x"]))

    try:
        tokens = shlex.split(command_string)
    except ValueError:
        return False, "Could not parse chmod command"

    if not tokens or tokens[0] != "chmod":
        return False, "Not a chmod command"

    mode = None
    for token in tokens[1:]:
        if token.startswith("-"):
            return False, "chmod flags are not allowed"
        elif mode is None:
            mode = token
        else:
            break

    if mode is None:
        return False, "chmod requires a mode"

    if mode in allowed_modes or re.match(r"^[ugoa]*\+x$", mode):
        return True, ""

    return False, f"chmod only allowed with +x mode, got: {mode}"


def validate_curl_command(command_string: str, config: Dict[str, Any]) -> Tuple[bool, str]:
    """Validate curl - block file:// and uploads."""
    validators = config.get("specialValidators", {}).get("curl", {})
    blocked_protocols = validators.get("blockedProtocols", ["file://"])
    blocked_flags = validators.get("blockedFlags", ["--upload-file", "-T"])

    try:
        tokens = shlex.split(command_string)
    except ValueError:
        return False, "Could not parse curl command"

    command_str = " ".join(tokens)

    for protocol in blocked_protocols:
        if protocol in command_str.lower():
            return False, f"curl: {protocol} protocol not allowed"

    for flag in blocked_flags:
        if flag in tokens:
            return False, f"curl: {flag} not allowed"

    # T1049: an upload or a local-file read in curl's own arguments
    # (another program's `lsof -iTCP:3300` beside curl is not read).
    # T1049: an unquoted shell glob in curl's words can expand to an option
    # (`?-data`, `[-]T`), an `@file` value (`[@]f`, `d/a?f`) or a file: scheme
    # (`fil?:/x`); only past the host of an http(s) URL (`https://x/?a=1`) is
    # it a path. curl is found in the parsed words (`\\curl`, `"curl"`).
    for seg in _scan(command_string):
        try:
            argv, _ = _argv(seg)
        except ValueError:
            argv = tokens
        if argv and os.path.basename(argv[0]) == "curl":  # the program, not `echo curl *.txt`
            for word in sorted(_globbed_words(seg)):
                if not re.match(r"https?://[^/*?\[]*/", word, re.IGNORECASE):
                    return False, f"curl: an unquoted glob in {word} can expand to an option or a file; quote it"
    for words in _curl_words(command_string, tokens):
        reason = _curl_local_file(words)
        if reason:
            return False, reason

    for option, value in _curl_values(tokens):
        if _curl_reads_file(option, value):
            return False, f"curl: {option} {value} sends a local file; uploads from a file are not allowed"

    return True, ""


# T1020/T988: options whose value curl reads from a file. Data and header
# values: `@file`. URL-encoded values and --variable: `@file` or `name@file`.
# Form fields:
# `name=@file` or `name=<file`. --data-raw and --form-string never read one.
_CURL_AT = {"-d", "--data", "--data-ascii", "--data-binary", "--json", "-H", "--header"}
_CURL_ENCODED = {"--data-urlencode", "--url-query", "--variable"}
_CURL_FORM = {"-F", "--form"}
# T1049: curl's short options that take a value (`curl --help all`). A short
# bundle reaching T before any of them uploads (`-sT f`, `-fsSLT f`, `-Tf`);
# after one (`-XTRACE`) the T is that value.
_CURL_VALUE_LETTERS = "AbcCdDeEFhHKmoPQrtTuUwxXyYz"
_CURL_SHORT_T = re.compile(rf"-[^-{_CURL_VALUE_LETTERS}]*T.*", re.DOTALL)
# A shell expansion that may be empty (`$1`, `${X}`, `$@`): a word is also
# checked without them, so `${1}-sT f` and `$X""file:/x` are read as curl reads them.
_EMPTY_EXPANSION = re.compile(r"\$(?:\{[^}]*\}|[0-9]|[A-Za-z_]\w*|[@*#?$!-])")  # `$1file` is $1, then file


def _curl_set(word: str, i: int):
    """(index after the set, its alternatives) for a curl `{a,b}` at `i`, a
    backslash escaping the next character (`{fi\\le:…}` is `file:`); None
    when it never closes."""
    alts, cur, k = [], [], i + 1
    while k < len(word):
        ch = word[k]
        if ch == "\\" and k + 1 < len(word):
            cur.append(word[k + 1])
            k += 2
            continue
        if ch in ",}":
            alts.append("".join(cur)[:5])
            cur = []
            if ch == "}":
                return k + 1, alts
        else:
            cur.append(ch)
        k += 1
    return None


def _spells_file_url(word: str) -> bool:
    """Some expansion of the word's curl globs (`{a,b}` sets, `[a-z]` ranges)
    starts with `file:` (any case): `file:/x`, `{file:/x,http://y}`,
    `[f-f]ile:/x`. A JSON body (`{a:1}` once quotes are gone) spells none.
    A state is (position, prefix so far); a prefix is kept only while it
    starts `file:`, so there are at most six per position and no recursion."""
    stack, seen = [(0, "")], set()
    while stack:
        i, pre = stack.pop()
        if len(pre) >= 5 or not "file:".startswith(pre.lower()):
            if pre[:5].lower() == "file:":
                return True
            continue
        if (i, pre) in seen or i >= len(word):
            continue
        seen.add((i, pre))
        c = word[i]
        j = word.find("]", i) if c == "[" else -1
        span = re.fullmatch(r"(.)-(.)(?::\d+)?", word[i + 1:j]) if j > 0 else None
        alts = _curl_set(word, i) if c == "{" else None
        if c == "\\" and i + 1 < len(word):
            stack.append((i + 2, pre + word[i + 1]))  # curl: a backslash makes the next one literal
        elif alts:
            end, options = alts
            stack += [(end, pre + alt[:5]) for alt in options]
        elif span:
            stack += [(j + 1, pre + chr(k)) for k in range(ord(span[1]), min(ord(span[2]), ord(span[1]) + 256) + 1)]
        else:
            stack.append((i + 1, pre + c))
    return False


def _curl_local_file(words: List[str]) -> str:
    """The refusal for curl arguments that upload or read a local file, or "".
    Every word, read as written and with empty-able expansions removed: -T in
    a short bundle, an --upload-file prefix (refused defensively: curl 8.7
    takes no prefix and no `--opt=value`, others may), --proto-default other
    than http(s), each also as `--expand-…` (curl 8.3+); a word whose globs
    can spell a file: URL; a `{{var}}` in an --expand-url value."""
    expand_next = False
    for i, raw in enumerate(words):
        # the option's name only: `--name` before `=`, or a short bundle up to its
        # first value-taking letter (`-d'{"ids":[1]}'` holds a value, not a name)
        head = raw.partition("=")[0] if raw.startswith("--") else \
            re.match(rf"-[^-{_CURL_VALUE_LETTERS}]*[{_CURL_VALUE_LETTERS}]?", raw).group(0) if raw.startswith("-") else ""
        if re.search(r"[$`*?\[]", head):
            return f"curl: an expansion or glob inside the option {raw} can spell an upload; not allowed"
        for token in {raw, _EMPTY_EXPANSION.sub("", raw)}:
            option = token.startswith("-") and token != "-"
            name = re.sub(r"^--expand-", "--", token.partition("=")[0]) if option else ""
            if option and (_CURL_SHORT_T.fullmatch(token) or (len(name) >= 4 and "--upload-file".startswith(name))):
                return f"curl: {raw} uploads a local file; uploads from a file are not allowed"
            if len(name) > len("--proto") and "--proto-default".startswith(name):
                proto = token.partition("=")[2] if "=" in token else (words[i + 1] if i + 1 < len(words) else "")
                if proto.lower() not in ("http", "https"):
                    return f"curl: --proto-default {proto} can read local files; not allowed"
            target = token.partition("=")[2] if name == "--url" else token
            if _spells_file_url(target):
                return "curl: a file: URL (or a glob that can spell one) reads a local file; not allowed"
        if re.search(r"\$\w*?file:", raw, re.IGNORECASE):  # `"$X"file:/x` reads here as `$Xfile:/x`
            return "curl: an expansion before file: can make a file: URL; not allowed"
        if (expand_next or raw.startswith("--expand-url=")) and "{{" in raw:
            return "curl: a {{variable}} in --expand-url can spell a file: URL; not allowed"
        expand_next = raw == "--expand-url"
    return ""


def _curl_words(command: str, tokens: List[str]) -> List[List[str]]:
    """curl's own arguments, after each word that is curl (quote-aware:
    a quoted `&` or `;` in a URL ends nothing, and `x#curl` is no curl). With
    none found (curl in `$(…)` or after xargs), every word, which errs closed."""
    found = []
    for seg in _scan(command):
        try:
            argv, _ = _argv(seg)
        except ValueError:
            return [tokens]
        # after every word that is curl, not only argv[0] (`nohup curl`, a wrapper)
        found += [argv[k + 1:] for k, w in enumerate(argv) if os.path.basename(w) == "curl"]
    return found or [tokens]


def _curl_values(tokens: List[str]) -> List[Tuple[str, str]]:
    """(option, value) for each file-reading option in every spelling: `-d x`,
    `-dx`, `-sSd x`, `-#d x`, `--data x`, `--data=x`, each also as `--expand-…`.
    Every word of a command that runs curl is read, another program's too, on
    purpose: an unrelated `grep -F "$X"` beside a curl is refused as well
    (errs closed; T1049's checks use _curl_words instead)."""
    found, options = [], _CURL_AT | _CURL_ENCODED | _CURL_FORM
    for i, raw in enumerate(tokens):
        nxt = tokens[i + 1] if i + 1 < len(tokens) else ""
        for token in dict.fromkeys((raw, _EMPTY_EXPANSION.sub("", raw))):  # `${1}-d @f`, `--da${1}ta @f`
            found += _curl_value(token, nxt, options)
    return found


def _curl_value(token: str, nxt: str, options: set) -> List[Tuple[str, str]]:
    """_curl_values for one reading of one word."""
    if token.startswith("--"):
        name, eq, value = token.partition("=")
        expanded = name.startswith("--expand-")
        name = re.sub(r"^--expand-", "--", name)  # curl 8.3+: `--expand-data @f` reads f too
        if name in options:
            value = value if eq else nxt
            # a {{var}} there may hold `@file` (`--variable f=@x`): read it as a `$`
            return [(name, "$" + value if expanded and "{{" in value else value)]
    elif m := re.fullmatch(r"-[^-dFH]*([dFH])(.*)", token, re.DOTALL):
        return [(f"-{m.group(1)}", m.group(2) or nxt)]
    return []


def _curl_reads_file(option: str, value: str) -> bool:
    """The value names a file curl reads, or may once a `$`/backtick expands."""
    if option in _CURL_ENCODED and re.match(r"[^=@]*@", value):
        return True
    starts = ("@", "<", "$", "`") if option in _CURL_FORM else ("@", "$", "`")
    heads = [value, value.split("=", 1)[1]] if option in _CURL_FORM and "=" in value else [value]
    return any(h.startswith(starts) for h in heads)


# ============================================================================
# PATH CHECKING
# ============================================================================

def is_glob_pattern(pattern: str) -> bool:
    """Check if pattern contains glob wildcards."""
    return '*' in pattern or '?' in pattern or '[' in pattern


def glob_to_regex(glob_pattern: str) -> str:
    """Convert a glob pattern to a regex pattern."""
    result = ""
    for char in glob_pattern:
        if char == '*':
            result += r'[^\s/]*'
        elif char == '?':
            result += r'[^\s/]'
        elif char in r'\.^$+{}[]|()':
            result += '\\' + char
        else:
            result += char
    return result


def check_path_patterns(command: str, path: str, patterns: List[Tuple[str, str]], path_type: str) -> Tuple[bool, str]:
    """Check command against patterns for a specific path."""
    if is_glob_pattern(path):
        glob_regex = glob_to_regex(path)
        for pattern_template, operation in patterns:
            try:
                cmd_prefix = pattern_template.replace("{path}", "")
                if cmd_prefix and re.search(cmd_prefix + glob_regex, command, re.IGNORECASE | re.DOTALL):
                    return True, f"Blocked: {operation} operation on {path_type} {path}"
            except re.error:
                continue
    else:
        expanded = os.path.expanduser(path)
        escaped_expanded = re.escape(expanded)
        escaped_original = re.escape(path)

        for pattern_template, operation in patterns:
            pattern_expanded = pattern_template.replace("{path}", escaped_expanded)
            pattern_original = pattern_template.replace("{path}", escaped_original)
            try:
                if re.search(pattern_expanded, command, re.DOTALL) or re.search(pattern_original, command, re.DOTALL):
                    return True, f"Blocked: {operation} operation on {path_type} {path}"
            except re.error:
                continue

    return False, ""


# ----------------------------------------------------------------------------
# Parsed path rules. The regex rules in check_command match raw text, so
# `~/./.zshrc`, `../.git/x`, `.e''nv`, `cd ~ && rm .zshrc` and redirect targets
# get past them. This pass splits each command the way the shell does,
# resolves every word (arguments, `--opt=value`, attached short-option values,
# redirect targets) to an absolute path, follows `cd`, and compares paths.
# ----------------------------------------------------------------------------

# Commands that only read their path arguments. Any other command naming a
# read-only path asks: its option may write there (`esbuild --outfile=.git/x`).
PATH_READERS = {"ls", "cat", "head", "tail", "wc", "grep", "rg", "find", "fd", "echo", "git", "sed", "sort"}
# Commands whose path arguments are written, moved or deleted: a glob, brace
# or variable in one asks, because the hook can't see what it expands to.
PATH_WRITERS = {"rm", "mv", "cp", "touch", "mkdir", "chmod", "git rm", "git mv"}


def _is_write_redirect(op: str) -> bool:
    """Every operator with `>` writes (`>`, `>>`, `>|`, `&>`, `>&file`, `<>`)."""
    return ">" in op


def _is_glob(path: str) -> bool:
    return any(c in path for c in "*?[")


# T1006: shlex's punctuation_chars loses quoting, so a quoted `'&'` read as a
# redirect hid the next word (`mv '&' .claude/settings.json x`). Quoted and
# escaped operator characters are swapped for private-use stand-ins before
# lexing and swapped back in each word.
_OPS = "<>&|;"
_STAND_IN = {c: chr(0xE000 + i) for i, c in enumerate(_OPS)}
_RESTORE = str.maketrans({v: k for k, v in _STAND_IN.items()})


def _shield_quoted_ops(segment: str) -> str:
    out, quote, i = [], None, 0
    while i < len(segment):
        ch = segment[i]
        if ch == "\\" and quote != "'" and i + 1 < len(segment):
            out.append(ch + _STAND_IN.get(segment[i + 1], segment[i + 1]))
            i += 2
            continue
        if quote:
            quote = None if ch == quote else quote
            out.append(_STAND_IN.get(ch, ch) if quote else ch)
        elif ch in "'\"":
            quote = ch
            out.append(ch)
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def _tokens(segment: str) -> Tuple[List[str], List[Tuple[str, str]]]:
    """(words, [(redirect operator, target)]). Quotes are removed, as bash does;
    a quoted or escaped operator character is a word, never a redirect."""
    lex = shlex.shlex(_shield_quoted_ops(segment), posix=True, punctuation_chars="<>&")
    lex.whitespace_split = True
    lex.commenters = ""  # bash starts a comment only at a word start; `x#y` is a word
    words: List[str] = []
    redirects: List[Tuple[str, str]] = []
    toks = list(lex)
    i = 0
    while i < len(toks):
        tok = toks[i]
        if tok and set(tok) <= set("<>&"):
            if words and words[-1].isdigit() and toks[i - 1] == words[-1]:
                words.pop()  # `2>&1`: the 2 is the descriptor, not a command (T1014)
            target = toks[i + 1] if i + 1 < len(toks) else ""
            target = target.translate(_RESTORE)
            if "<<" not in tok and not target.isdigit() and target != "-":
                redirects.append((tok, target))
            i += 2
            continue
        words.append(tok.translate(_RESTORE))
        i += 1
    while words and _ASSIGN.match(words[0]):
        words.pop(0)
    while words and words[0] in KEYWORDS_DROP:
        words.pop(0)
    words = _unwrap(words)
    # T1074: `uniq in out` writes out, as `> out` would. Its operands come from
    # _argv, which keeps `uniq 5 >x out`'s 5 and reads `! X=1 uniq` as uniq.
    argv = _argv(segment)[0]
    if argv and os.path.basename(argv[0]) == "uniq":
        # an output named like an option is a path: `./` keeps the path rules from reading `--a=x` as an option
        # (macOS uniq writes a file named `-` or `--` too)
        redirects += [(">", "./" + t if t.startswith("-") else t) for t in _uniq_outputs(argv[1:])]
    return words, redirects


def _uniq_outputs(args: List[str]) -> List[str]:
    """uniq's file operands after the first ([INPUT [OUTPUT]]): what it writes.
    Only a number after -f, -s or -w is a value; any other word counts, so a
    misread fails toward a write."""
    files, i = [], 0
    while i < len(args):
        a = args[i]
        if files:  # BSD uniq stops reading options at the first file: `uniq in -x` writes `-x`, `uniq in --` `--`
            files += args[i:]
            break
        if a == "--":
            files += args[i + 1:]
            break
        if (re.fullmatch(r"-[cdDiuz]*[fsw]", a) or a in ("--skip-fields", "--skip-chars", "--check-chars")) \
                and args[i + 1:i + 2] and args[i + 1].isdigit():
            i += 2
            continue
        if not (a.startswith("-") and a != "-"):
            files.append(a)
        i += 1
    return files[1:]


def _resolve(word: str, cwd: str, root: str = "") -> List[str]:
    """Absolute paths a word may name: itself, an `--opt=value` value, and the
    value attached to a short option (`-o.git/x`). Set variables are expanded
    and a glob adds what it matches now, as the shell would. Empty when the word
    names nothing (`""`, `--opt=`): a caller must ask, not take [0] (T1068)."""
    cands = [word]
    if word.startswith("--") and "=" in word:
        cands = [word.split("=", 1)[1]]
    elif word.startswith("-") and len(word) > 2:
        cands = [word, word[2:]]
    out = []
    for c in cands:
        if not c:
            continue
        path = os.path.normpath(os.path.join(cwd, os.path.expanduser(os.path.expandvars(c))))
        out.append(path)
        real = os.path.realpath(path)  # T990: a symlink (sshlink -> ~/.ssh) is checked where it leads
        if real != path:
            out.append(real)
        if _is_glob(path) and root and not _outside(path, root):
            # Only in-project globs are expanded (one outside asks; walking it is slow).
            # recursive=True: zsh (and bash with globstar) read `**/` as any depth.
            # Matches are resolved through symlinks; past GLOB_CAP, _unresolved asks.
            for m in itertools.islice(glob.iglob(path, recursive=True), GLOB_CAP):
                out.extend((m, os.path.realpath(m)))
    return out


GLOB_CAP = 1000
# A variable reference the shell would expand (`$X`, `${X}`), not `\$x` or a regex `$`.
_VAR_REF = re.compile(r"(?<!\\)\$\{?([A-Za-z_]\w*)")
# The hook's copy of these differs from the command's own shell (cd, last argument).
_SHELL_LOCAL = {"_", "PWD", "OLDPWD"}
_ASSIGNED = re.compile(r"(?:^|[\s;&|(])([A-Za-z_]\w*)\+?=")


# grep, rg and fd take a search pattern, and some options take a pattern or
# glob value; none of those are paths, so the reader check skips them
# (`rg -n "/api/v[0-9]+/" src` must not stall a run). Each tool's options are
# listed exactly: an option not listed (or a GNU abbreviation like `--fil`)
# makes the parse uncertain, and then every word is checked (fail closed).
#   flags: short options without a value; valued: short options whose value
#   is not a path; source: short options that take the pattern from an option
#   (`-e PAT`, `-f FILE` — the FILE is a read); long_*: the same for --long.
_SEARCH = {
    "rg": dict(
        flags="nilwuSsFvcHhoNLqIUP0", valued="ABCmMgtTjr", source="ef",
        long_flags={"--hidden", "--no-ignore", "--no-ignore-vcs", "--line-number", "--ignore-case",
                    "--smart-case", "--case-sensitive", "--files-with-matches", "--count",
                    "--fixed-strings", "--word-regexp", "--invert-match", "--no-heading", "--heading",
                    "--json", "--only-matching", "--follow", "--multiline", "--pcre2", "--vimgrep",
                    "--no-filename", "--with-filename", "--sort-files", "--files"},
        long_valued={"--glob", "--iglob", "--type", "--type-not", "--max-count", "--max-columns",
                     "--context", "--after-context", "--before-context", "--threads", "--max-depth",
                     "--sort", "--sortr", "--color", "--colors", "--replace", "--type-add"},
        long_paths=set()),
    "grep": dict(
        flags="nilLrRwvcHhoqsIEFGPxZ", valued="ABCmdD", source="ef",
        long_flags={"--line-number", "--ignore-case", "--files-with-matches", "--recursive",
                    "--word-regexp", "--invert-match", "--count", "--only-matching", "--quiet",
                    "--extended-regexp", "--fixed-strings", "--perl-regexp", "--no-messages",
                    "--with-filename", "--no-filename"},
        # --color/--colour take a value only as `--color=WHEN`, so they are flags here.
        long_flags_extra={"--color", "--colour"},
        long_valued={"--include", "--exclude", "--exclude-dir", "--max-count", "--context",
                     "--after-context", "--before-context"},
        long_paths=set()),
    "fd": dict(
        flags="HIuaLsil0pgF", valued="teEdjcS", source="",
        long_flags={"--hidden", "--no-ignore", "--unrestricted", "--absolute-path", "--follow",
                    "--case-sensitive", "--ignore-case", "--glob", "--fixed-strings", "--full-path",
                    "--list-details", "--print0"},
        long_valued={"--type", "--extension", "--exclude", "--max-depth", "--min-depth",
                     "--exact-depth", "--threads", "--color", "--size", "--changed-within",
                     "--changed-before", "--owner"},
        long_paths={"--search-path", "--base-directory"}),
}
# find has no pattern operand; these options' values are name/path patterns.
_FIND_PATTERN_OPTS = {"-name", "-iname", "-path", "-ipath", "-wholename", "-iwholename",
                      "-regex", "-iregex", "-lname", "-ilname"}


def _read_operands(name: str, args: List[str]) -> List[str]:
    """The arguments of a reader that can name a file it reads. For grep, rg
    and fd the search pattern and pattern/glob option values are dropped, only
    when every option is known; for find, the -name/-path family's values."""
    if name == "find":
        return [a for i, a in enumerate(args) if i == 0 or args[i - 1] not in _FIND_PATTERN_OPTS]
    if name == "sed":
        return _sed_parts(args)["files"]  # the script is not a path
    spec = _SEARCH.get(name)
    if spec is None:
        return args
    files, positionals, from_option = [], [], False
    i, done = 0, False
    while i < len(args):
        a = args[i]
        nxt = args[i + 1] if i + 1 < len(args) else None
        if done or a == "-" or not a.startswith("-"):
            positionals.append(a)
        elif a == "--":
            done = True
        elif a.startswith("--"):
            key, has_value = a.split("=", 1)[0], "=" in a
            value = a.split("=", 1)[1] if has_value else nxt
            if key in ("--regexp", "--file") and spec["source"]:
                from_option = True
                if key == "--file":
                    files.append(value)
                i += 0 if has_value else 1
            elif key == "--files" and name == "rg":
                from_option = True
            elif key in spec["long_flags"] or key in spec.get("long_flags_extra", ()):
                pass
            elif key in spec["long_valued"]:
                i += 0 if has_value else 1
            elif key in spec["long_paths"]:
                files.append(value)
                i += 0 if has_value else 1
            else:
                return args  # unknown long option: check every word
        else:
            for j, c in enumerate(a[1:], start=1):
                rest = a[j + 1:]
                if c in spec["source"]:
                    from_option = True
                    if c == "f":
                        files.append(rest or nxt)
                    i += 0 if rest else 1
                    break
                if c in spec["valued"]:
                    i += 0 if rest else 1
                    break
                if c not in spec["flags"]:
                    return args  # unknown short option: check every word
        i += 1
    if not from_option and positionals:
        positionals = positionals[1:]  # the search pattern
    return [f for f in files if f] + positionals


# T985/T991: a search given a folder reads what is under it. Past these many
# files the hook cannot tell, so it asks.
FOLDER_CAP = 20000


def _git_list(folder: str, *what: str) -> "List[str] | None":
    """`git ls-files` in `folder`, run so the folder's own config runs nothing
    (core.fsmonitor); None outside a repo or on any failure."""
    try:
        proc = subprocess.run(["git", "-c", "core.fsmonitor=false", "-c", "core.untrackedCache=false",
                               "-C", folder, "ls-files", "-z", *what], capture_output=True, text=True,
                              timeout=5, env={**os.environ, "GIT_CONFIG_NOSYSTEM": "1"})
    except (OSError, subprocess.SubprocessError):
        return None
    return [p for p in proc.stdout.split("\0") if p] if proc.returncode == 0 else None


def _grep_filters(args: List[str]) -> Dict[str, List[str]]:
    """grep's --include, --exclude and --exclude-dir globs."""
    out: Dict[str, List[str]] = {"--include": [], "--exclude": [], "--exclude-dir": []}
    # A pattern from -e/-f, or `--`, can make any later word a value: no narrowing.
    if any(a == "--" or re.match(r"-[^-]*[ef]|--(regexp|file)(=|$)", a) for a in args):
        return {k: [] for k in out}
    i = 0
    while i < len(args):
        a = args[i]
        key, eq, value = a.partition("=")
        if key in out:
            out[key].append(value if eq else (args[i + 1] if i + 1 < len(args) else ""))
            i += 1 if eq else 2
            continue
        # the value of a valued option (-A 3, --context 3) is not a filter
        i += 2 if re.fullmatch(r"-[^-]*[ABCmdD]", a) or a in ("--max-count", "--context", "--after-context",
                                                               "--before-context") else 1
    return out


def _files_under(name: str, args: List[str], folder: str, unsure: bool = False) -> Iterator[str]:
    """The untracked files `name` would read under `folder` (a file git
    tracks is in the repo already: a template, a test certificate). grep
    (Claude Code's is ugrep) reads everything its --include/--exclude allow;
    rg skips hidden entries unless --hidden/-uu and ignored files unless
    --no-ignore/-u, for which git's own list stands in (rg here is a shell
    function, so the hook cannot ask it)."""
    shorts = [a[1:] for a in args if re.fullmatch(r"-[^-].*", a)]
    hidden = name == "grep" or unsure or "--hidden" in args or "--unrestricted" in args or \
        any("." in s or s.count("u") >= 2 for s in shorts)
    no_ignore = name == "grep" or unsure or "--unrestricted" in args or \
        any(a.startswith("--no-ignore") for a in args) or any("u" in s for s in shorts)
    filters = _grep_filters(args) if name == "grep" else {}
    # Only plain filename globs narrow the check; anything else, check every file.
    if unsure or not filters or any(not re.fullmatch(r"[A-Za-z0-9._*-]+", g) for gs in filters.values() for g in gs) \
            or (filters["--include"] and filters["--exclude"]):
        filters = {"--include": [], "--exclude": [], "--exclude-dir": []}

    def shown(rel: str) -> bool:
        return hidden or not any(p.startswith(".") for p in rel.split("/"))

    tracked = _git_list(folder, "--cached") or []
    # A committed link still leads somewhere: only plain committed files are skipped.
    links = [os.path.join(folder, p) for p in tracked if os.path.islink(os.path.join(folder, p))]
    # A nested repo or submodule is one entry in git's lists: its files are not.
    nested = any(os.path.isdir(os.path.join(folder, p)) for p in tracked)
    if not no_ignore and not nested:
        others = _git_list(folder, "--others", "--exclude-standard")
        if others is not None and not any(p.endswith("/") for p in others):
            yield from links
            yield from (os.path.join(folder, p) for p in others if shown(p))
            return
    skip = {os.path.join(folder, p) for p in tracked} - set(links)
    for top, dirs, names in os.walk(folder):
        dirs[:] = [d for d in dirs if d != ".git" and shown(d)
                   and not any(fnmatch.fnmatch(d, g) for g in filters["--exclude-dir"])]
        yield from (os.path.join(top, d) for d in dirs)
        for n in names:
            path = os.path.join(top, n)
            if path in skip or not shown(n) or any(fnmatch.fnmatch(n, g) for g in filters["--exclude"]):
                continue
            if filters["--include"] and not any(fnmatch.fnmatch(n, g) for g in filters["--include"]):
                continue
            yield path


def _folder_read(name: str, args: List[str], operands: List[str], cwd: str, root: str,
                 zero: List[str]) -> str:
    """Why a recursive search reads a zero-access path, or "" (T985/T991)."""
    if name in ("grep", "rg") and not all(_resolve(o, cwd) for o in operands):
        return f"{name}: an empty name or option value, so the hook cannot tell what it reads"  # T1068
    if name == "grep":
        folders = [o for o in operands if os.path.isdir(_resolve(o, cwd)[0])]
        if not operands and (_short_has(args, "rR") or _long_is(args, "--recursive")):
            folders = ["."]
    elif name == "rg":
        folders = [o for o in operands if os.path.isdir(_resolve(o, cwd)[0])]
        # No operand, or an unsure parse (the operands are every word) with no
        # existing path among them: rg searches `.`.
        if not operands or (operands == args and not any(os.path.exists(_resolve(o, cwd)[0]) for o in operands)):
            folders = ["."]
    else:
        return ""
    unsure = operands == args  # an option the parse does not know may widen what is read
    absolute = [os.path.realpath(os.path.expanduser(r.rstrip("/"))) for r in zero if r.startswith(("~", "/"))]
    for d in folders:
        for n, full in enumerate(_files_under(name, args, os.path.realpath(_resolve(d, cwd)[0]), unsure)):
            if n >= FOLDER_CAP:
                return f"{name} {d}: too many files under it to check for zero-access paths"
            real = os.path.realpath(full)  # a link under it is read where it leads
            for p in {full, real}:
                for rule in zero:
                    if _protects(p, rule, root):
                        return f"{name} {d} reads {rule} under it"
            if real != full and any(a.startswith(real + "/") for a in absolute):
                return f"{name} {d}: the link {os.path.relpath(full, cwd)} leads above a zero-access path"
    return ""


def _globbed_words(segment: str) -> set:
    """The segment's words (as the command sees them, quotes removed) that hold
    a glob character outside quotes — the ones the shell expands. `.e'n'*` and
    `".e"*` count; `'.e*'` does not. Unbalanced quotes → every word with a glob char."""
    words, word, quote, escaped, globbed = [], "", "", False, False
    for ch in segment + " ":
        if escaped:
            escaped = False
        elif ch == "\\" and quote != "'":
            escaped = True
        elif quote:
            quote = "" if ch == quote else quote
        elif ch in "'\"":
            quote = ch
        elif ch.isspace():
            if word and globbed:
                words.append(word)
            word, globbed = "", False
            continue
        elif ch in "*?[":
            globbed = True
        word += ch
    if quote or escaped:
        return {w for w in segment.split() if _is_glob(w)}
    out = set()
    for w in words:
        try:
            out.update(shlex.split(w))
        except ValueError:
            out.add(w)
    return out


def _git_path_args(args: List[str]) -> Tuple[List[str], List[str], str]:
    """(paths, diffed, chdir): git's arguments that name a directory or file it reads
    — the values of -C/--git-dir/--work-tree, and every operand of `git diff`
    (a path outside the work tree makes it an implied --no-index, which prints
    the file). Operands after `-C` are relative to that folder, as git chdirs
    first (`git -C src diff ../../.ssh/id_rsa`); `diffed` are those operands
    and `chdir` the folder git runs in, relative to the current one."""
    out: List[str] = []
    chdir = ""  # the -C folders so far, joined: git applies each relative to the last
    i = 0
    while i < len(args) and args[i].startswith("-"):  # global options, as _path_verdict skips them
        a = args[i]
        if a in GIT_VALUED_GLOBALS and i + 1 < len(args):
            if a == "-C":
                chdir = os.path.join(chdir, args[i + 1])
                out.append(chdir)
            elif a in ("--git-dir", "--work-tree"):
                out.append(os.path.join(chdir, args[i + 1]))
            i += 2
            continue
        if a.startswith(("--git-dir=", "--work-tree=")):
            out.append(os.path.join(chdir, a.split("=", 1)[1]))
        i += 1
    sub, rest = (args[i], args[i + 1:]) if i < len(args) else (None, [])
    diffed: List[str] = []
    if sub == "diff" or "--no-index" in args:
        # `~/x` is expanded by the shell before git sees it, so it is absolute.
        diffed = [a if a.startswith("~") else os.path.join(chdir, a)
                  for a in rest if not a.startswith("-")]
    return out + diffed, diffed, chdir


def _work_tree(folder: str) -> str:
    """The git work tree `folder` is in, or "" when it is in none (then git
    diffs any two paths file by file) or git cannot say."""
    try:
        top = subprocess.run(["git", "-C", folder, "rev-parse", "--show-toplevel"],
                             capture_output=True, text=True, timeout=2)
    except (OSError, subprocess.SubprocessError):
        return ""
    return os.path.realpath(top.stdout.strip()) if top.returncode == 0 and top.stdout.strip() else ""


def _outside(path: str, root: str) -> bool:
    rel = os.path.relpath(path, root)
    return rel == ".." or rel.startswith("../")


def _unresolved(word: str, cwd: str, root: str, assigned: set) -> str:
    """Why a file operand can't be checked, or "": a variable that is not set
    here, is set by the command itself, or is shell-local (`.$X` can spell
    `.env`, so any position counts; search patterns never get here, see
    _read_operands); `~user` (the rules name only this user's home); a glob
    outside the project, or one with more matches than the hook checks."""
    stale = [r for r in _VAR_REF.findall(word) if r in assigned or r in _SHELL_LOCAL or r not in os.environ]
    if stale:
        return f"${stale[0]} cannot be resolved here"
    # `${X:-y}`, `${X%/}`, `${~X}` survive expandvars; `$X:h` is a zsh modifier.
    if "$" in os.path.expandvars(word) or re.search(r"\$\{?\w+\}?:", word):
        return "a shell expansion the hook cannot evaluate"
    if re.match(r"~[^/]", word):
        return "~user or ~+/~- expansion"
    if _is_glob(word):
        path = (_resolve(word, cwd) or ["/"])[0]
        if _outside(path, root):
            return "a glob outside the project"
        if sum(1 for _ in itertools.islice(glob.iglob(path, recursive=True), GLOB_CAP + 1)) > GLOB_CAP:
            return f"a glob with more than {GLOB_CAP} matches"
    return ""


def _protects(abs_path: str, rule: str, root: str) -> bool:
    """True when abs_path is `rule` or inside it. A relative rule (`.git/`,
    `docs/tasks/`) matches as a run of path components anywhere under the
    project (anywhere at all for a path outside it); a glob matches one
    component; `~` and absolute rules match by prefix."""
    # Lowercased: macOS filesystems ignore case (`claude.md` is CLAUDE.md).
    raw = os.path.expanduser(rule).rstrip("/")
    r = raw.lower()
    abs_path, root = abs_path.lower(), root.lower()
    rel = os.path.relpath(abs_path, root)
    base = abs_path if rel == ".." or rel.startswith("../") else rel
    if _is_glob(r):
        return any(fnmatch.fnmatch(c, r) for c in base.split("/"))
    if os.path.isabs(r):
        # Both spellings: a path resolved through a symlinked HOME (/var ->
        # /private/var) must still match `~/.ssh/` expanded as written.
        return any(abs_path == x or abs_path.startswith(x + "/") for x in {r, os.path.realpath(raw).lower()})
    return ("/" + r + "/") in ("/" + base + "/")


def _hit(words: List[str], rules: List[str], cwd: str, root: str, expand: bool = False) -> str:
    """The first rule a word names. `expand` globs the word against the disk:
    only for real file operands, never for pattern values the shell leaves alone."""
    for w in words:
        for path in _resolve(w, cwd, root if expand else ""):
            for rule in rules:
                if _protects(path, rule, root):
                    return rule
    return ""


def _unquoted_brace(segment: str) -> bool:
    """True when an unquoted `{` is followed later by an unquoted `}` with a `,`
    or `..` anywhere between them (bash brace expansion: `.e{n,x}v` is `.env`).
    Quoted text is masked, not removed, so nesting and `{a,'b'}` still count;
    over-asks on unquoted `{x}, {y}`, never under-asks."""
    return re.search(r"\{.*(,|\.\.).*\}", _mask_quotes(segment), re.S) is not None


def _mask_quotes(segment: str) -> str:
    """The segment with every quoted or escaped character replaced by `Q`."""
    out, quote, i = [], None, 0
    while i < len(segment):
        ch = segment[i]
        if ch == "\\" and quote != "'":
            out.append("QQ")
            i += 2
            continue
        if quote:
            quote = None if ch == quote else quote
            out.append("Q")
        elif ch in "'\"":
            quote = ch
            out.append("Q")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def _short_has(words: List[str], letters: str) -> bool:
    return any(w.startswith("-") and not w.startswith("--") and any(c in w[1:] for c in letters)
               for w in words)


def _long_is(words: List[str], name: str) -> bool:
    return any(w.startswith("--") and len(w.split("=")[0]) >= 4 and name.startswith(w.split("=")[0])
               for w in words)


def _own_worktree(target: str, root: str) -> bool:
    """`target` is a literal, canonical absolute path to the root of a
    worktree of the repo at `root` (`git worktree list`, run so the repo's
    config runs nothing), sharing its git folder (T1023)."""
    trimmed = target.rstrip("/") or "/"
    if not target.startswith("/") or os.path.normpath(trimmed) != trimmed:
        return False

    def git(where: str, *a: str) -> str:
        return subprocess.run(["git", "-c", "core.fsmonitor=false", "-C", where, *a], capture_output=True,
                              text=True, timeout=2, check=True, env={**os.environ, "GIT_CONFIG_NOSYSTEM": "1"}).stdout
    if os.path.realpath(trimmed) != trimmed:  # the literal path is its real path: no link in it
        return False
    try:
        listed = git(root, "worktree", "list", "--porcelain")
        roots = {os.path.realpath(line[9:]) for line in listed.splitlines() if line.startswith("worktree ")}
        if trimmed not in roots or not os.path.isdir(trimmed):
            return False
        common = [os.path.realpath(os.path.join(w, git(w, "rev-parse", "--git-common-dir").strip()))
                  for w in (root, trimmed)]
        return common[0] == common[1]
    except (OSError, subprocess.SubprocessError):
        return False


def _path_verdict(command: str, config: Dict[str, Any], trusted: frozenset = frozenset()) -> Tuple[str, str]:
    """("block" | "ask" | "", reason) from the parsed path rules. T1055: each
    ask is tagged with a category; `trusted` lifts the owner's ("read" for a
    cd into a protected folder that only reads, …), never "destructive" or "unseen"."""
    zero = config.get("zeroAccessPaths", [])
    read_only = config.get("readOnlyPaths", [])
    no_delete = config.get("noDeletePaths", [])
    protected = zero + read_only + no_delete
    # Build-output folders: tools write there by design (deletes still block).
    ro_named = [r for r in read_only if not r.endswith("/") or r.startswith(("~", "/", "."))]
    root = os.path.realpath(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
    cwd = os.path.realpath(os.getcwd())
    # An ask is remembered, never returned early: a later segment (or a later
    # check in the same one) that blocks must still block.
    noted: List[Tuple[str, str]] = []

    def note(reason: str, category: str = "unseen") -> None:
        noted.append((reason, category))
    # Names the command sets itself: the hook's own value of them is stale.
    loop = set(re.findall(r"\bfor\s+([A-Za-z_]\w*)\s+in\b", command))
    assigned = set(_ASSIGNED.findall(command)) | loop
    loop -= set(_ASSIGNED.findall(command))  # a loop variable set again is no longer the loop's
    # T1011: bash and zsh pair quotes inside ${…} differently (`"${HOME#'"'}"`),
    # so where a command ends depends on the shell; the scan below is one guess.
    # A plain quoted default (`${V:-"0.0.0"}`, `${N:-'x'}`) reads the same in both.
    plain = re.compile(r"""[A-Za-z_]\w*:?[-=+?](?:"[^"'`$\\]*"|'[^'"]*')""")
    if any(("'" in body or '"' in body) and not plain.fullmatch(body)
           for body in re.findall(r"\$\{([^}]*)\}", command)):
        note("a quote inside ${…}: bash and zsh split the command differently there")
    try:
        segments = _scan(command)
    except ValueError:
        return "block", "Could not parse command for path validation"
    try:
        cats = [command_category(_argv(seg)[0], cwd) for seg in segments]
    except ValueError:
        return "block", "Could not parse command for path validation"
    for k, seg in enumerate(segments):
        try:
            words, redirects = _tokens(seg)
        except ValueError:
            return "block", "Could not parse command for path validation"
        cat = cats[k]
        reads = [t for op, t in redirects if not _is_write_redirect(op)]
        writes = [t for op, t in redirects if _is_write_redirect(op)]
        if _unquoted_brace(seg):
            # T1055: a reader's plain `{a,b}` list, each word written out and checked as an operand
            # (not uniq's: a second word is the file it writes, T1074)
            spelled = _brace_words(seg) if cat == "read" and os.path.basename((_argv(seg)[0] or [""])[0]) != "uniq" \
                else None
            if spelled is not None:
                hit = _hit(spelled, zero, cwd, root, expand=True)
                if hit:
                    return "block", f"Blocked: zero-access path {hit}"
            note("brace expansion: the hook cannot see the paths it makes", "read" if spelled is not None else "unseen")
        # `~NAME` is another user's home or, in zsh, a named directory
        # (`~HOME/.zshrc` is the home folder's); `~+`/`~-` are $PWD/$OLDPWD.
        # The path rules resolve none of them, so any unquoted one asks (T1001).
        if re.search(r"(^|[\s<>&])Q*~[^/\s]", _mask_quotes(seg)):  # Q*: zsh's ""~HOME
            note("~NAME, ~user, ~+ or ~- expansion: the hook cannot see the path")
        # T1009: zsh turns an unquoted `=name` into the path of the program
        # `name` (`rm =gh`, `> =git` hit the installed binary).
        if re.search(r"(^|[\s<>&|;(])Q*=[A-Za-z_]", _mask_quotes(seg)):  # Q*: zsh's ""=gh
            note("zsh =name expansion: it names an installed program's path")
        if any("$" in w or _is_glob(w) for w in writes):
            note("a redirect target uses a variable or glob the hook cannot resolve")
        for target in reads:
            why = _unresolved(target, cwd, root, assigned)
            if why:
                note(f"input redirect {target}: {why}")
        # Glob every word against the disk, except for the search tools, whose
        # non-operand words are patterns (their file operands are globbed below).
        head = os.path.basename(words[0]) if words else ""
        globbed = head not in _SEARCH and head != "find"
        hit = _hit(words[1:] + reads + writes, zero, cwd, root, expand=globbed)
        if hit:
            return "block", f"Blocked: zero-access path {hit}"
        hit = _hit(writes, read_only + no_delete, cwd, root)
        if hit:
            return "block", f"Blocked: write to protected path {hit}"
        # T1055: a redirect that writes outside the project: the temp folder is
        # the owner's "write" category, anywhere else destructive (before, only
        # the newline rule stopped `cat > ~/x <<'EOF'`; `echo x > ~/x` passed).
        for t in writes:
            if t.startswith("/dev/") or re.fullmatch(r"\d+|-", t) or "$" in t or _is_glob(t):
                continue  # /dev/null, an fd (`>&2`), or already asked above
            resolved = _resolve(t, cwd)
            if not resolved:
                note(f"a redirect to {t or 'nothing'}: the hook cannot resolve it")
                continue
            given = os.path.abspath(resolved[0])
            if _outside(os.path.realpath(given), root) and not _in_temp(given):
                note(f"a redirect to {t}: writes outside the project", "destructive")  # the temp folder is scratch
        if not words:
            continue
        name, args = os.path.basename(words[0]), words[1:]
        if name in ("sed", "sort", "printf") and any(
                t != "/dev/null" and _outside(os.path.realpath((_resolve(t, cwd) or ["/"])[0]), root) for t in writes):
            note(f"{name} writes a file outside the project", "destructive")
        # echo reads no file; git's arguments are mostly messages and refs
        # (`-m 'use $HOME'`), so only its path-taking ones are checked.
        if name in PATH_READERS - {"echo", "git"}:
            operands = _read_operands(name, args)
            # A pattern word the shell will glob (unquoted) is a path after all:
            # `rg .e* src` runs as `rg .env .envrc src`.
            globbed = _globbed_words(seg)
            operands += [a for a in args if a not in operands and a in globbed]
        elif name == "git":
            operands, diffed, chdir = _git_path_args(args)
            # A folder outside git's work tree (not CLAUDE_PROJECT_DIR: `-C` can
            # leave it) is diffed file by file (~, ..), and so is any folder
            # under --no-index or outside every repo (`.` holds .env).
            folders = [a for a in diffed if os.path.isdir((_resolve(a, cwd) or ["/"])[0])]
            top = _work_tree((_resolve(chdir or ".", cwd) or ["/"])[0]) if folders else ""
            for a in folders:
                path = os.path.realpath((_resolve(a, cwd) or ["/"])[0])
                if "--no-index" in args or not top or _outside(path, top):
                    note(f"git diff {a}: diffing a folder prints every file in it")
        else:
            operands = []
            # T989: any other tool's file operands still get the glob and
            # variable check (`esbuild --loader=text ~/.ss?/id_rsa`).
            # echo, printf and test open no file; a bare `$` (a regex end) is no variable.
            if head not in _SEARCH and head not in {"find", "printf"} | _NO_WRITE:
                # A loop's values are checked in its own `for` segment.
                code = _inline_code(args) if head in ("node", "bun", "deno", "python", "python3") else None
                for a in (x for x in args if x is not code and not x.startswith("-") and (_is_glob(x) or (
                        _VAR_REF.search(x) and not set(_VAR_REF.findall(x)) <= loop))):
                    why = _unresolved(a, cwd, root, assigned)
                    if why:
                        note(f"{name} {a}: {why}, so the zero-access rules cannot see what it names")
                        break
        for a in operands:
            why = _unresolved(a, cwd, root, assigned)
            if why:
                note(f"{name} {a}: {why}, so the zero-access rules cannot see what it reads")
        hit = _hit(operands + reads, zero, cwd, root, expand=True)
        if hit:
            return "block", f"Blocked: zero-access path {hit}"
        if name in ("grep", "rg"):
            why = _folder_read(name, args, operands, cwd, root, zero)
            if why:
                note(why)
        if name == "cd":
            targets = [a for a in args if not a.startswith("-") or a == "-"]
            target = targets[0] if targets else "~"
            if target in ("-", "") or "$" in target or _is_glob(target):
                note(f"cd {target}: the hook cannot tell where that goes")
                continue
            dest = _resolve(target, cwd)[0]
            # T1023: a worktree of this repo is the project too (a --parallel
            # ticket's folder); the push gate allows the same cd.
            if _outside(dest, root) and not _own_worktree(target, root):
                note(f"cd {target} leaves the project, so later paths skip the path rules", "destructive")
            rel = os.path.relpath(dest, root)
            nested = [r.rstrip("/") for r in protected if "/" in r.rstrip("/") and not os.path.isabs(r)
                      and not r.startswith("~")]
            if _hit([target], protected, cwd, root) or any(n.startswith(rel + "/") for n in nested if rel != "."):
                # T1055: harmless when every later command only reads, or runs
                # the project's own tests and tools: their category decides
                later = set(cats[k + 1:]) - {"read", "git"}
                tag = "+".join(sorted(later | {"read"})) if later <= {"tests", "tools"} else "destructive"
                note(f"cd {target} enters or sits above a protected path", tag)
            cwd = dest
            continue
        sub, sub_args = name, args
        if name == "git":
            git_sub, git_rest = _git_sub(args)
            sub, sub_args = ("git " + git_sub, git_rest) if git_sub is not None else ("git", [])
        if sub in PATH_WRITERS and any("$" in a or _is_glob(a) for a in sub_args):
            note(f"{sub} with a variable or glob: the hook cannot see what it expands to")
        if sub in ("git rm", "git mv") and (any(a.startswith(":") for a in sub_args)
                                            or _long_is(sub_args, "--pathspec-from-file")
                                            or _long_is(sub_args, "--pathspec-file-nul")):
            note("git pathspec magic or --pathspec-from-file can name protected paths")
        if sub == "rm":
            if _short_has(sub_args, "rRf") or _long_is(sub_args, "--recursive") or _long_is(sub_args, "--force"):
                return "block", "Blocked: rm with recursive or force flags"
        # T1012: zsh evaluates printf's numeric arguments and test's -eq-style
        # operands as arithmetic, so `printf '%d' PATH=0` assigns PATH.
        fmt_i = 0
        while name == "printf" and fmt_i < len(args) and args[fmt_i].startswith("-"):
            if args[fmt_i] == "--":
                fmt_i += 1
                break
            fmt_i += 2 if args[fmt_i] == "-v" else 1  # -v VAR
        fmt = args[fmt_i] if fmt_i < len(args) else ""
        numeric = name != "printf" or "$" in fmt or bool(re.search(r"%[-+ #0-9.*]*[diouxXeEfFgGaAc]", fmt))
        if name in ("printf", "test", "[", "[[") and numeric and any(_ASSIGN.match(a) or re.match(
                r"[A-Za-z_]\w*(\[[^\]]*\])?\s*([-+*/%&|^]|<<|>>|\*\*)=", a) for a in args[1:]):
            note(f"{name} with an assignment-shaped operand: zsh evaluates it as arithmetic")
        # T1014: deleting a path outside the project asks (rm, rmdir, unlink,
        # shred, trash, and mv's sources: the move deletes them there). Temp folders are scratch space, unless
        # the project itself sits in one.
        if sub in _DELETERS:
            temps = _temp_roots()
            given_ops = [x for i, x in enumerate(sub_args) if not x.startswith("-")
                         and (i == 0 or sub_args[i - 1] not in ("-t", "--target-directory"))]
            moved_to = any(x in ("-t", "--target-directory") or x.startswith(("--target-directory=", "-t"))
                           and x != "-" for x in sub_args if x.startswith("-"))
            for a in (given_ops[:-1] if sub == "mv" and not moved_to else given_ops):
                if not _resolve(a, cwd):
                    note(f"{sub} {a or 'nothing'}: an empty name the hook cannot resolve", "destructive")
                    break
                given = _resolve(a, cwd)[0]  # rm removes a link, not what it names
                path = os.path.join(os.path.realpath(os.path.dirname(given)), os.path.basename(given))
                scratch = (path + "/").startswith(temps) and not (root + "/").startswith(temps)
                if _outside(path, root) and not scratch:
                    note(f"{sub} {a}: outside the project", "destructive")
                    break
        # T1010: a hard link to a protected file writes through to it.
        if sub == "cp" and (_short_has(sub_args, "l") or _long_is(sub_args, "--link")):
            hit = _hit([a for a in sub_args if not a.startswith("-")], protected, cwd, root)
            if hit:
                return "block", f"Blocked: cp --link of protected path {hit} (writes to the link change it)"
        if sub in ("rm", "mv", "git rm", "git mv"):
            hit = _hit(sub_args, no_delete + read_only, cwd, root)
            if hit:
                return "block", f"Blocked: {sub} on protected path {hit}"
        if sub == "cp":
            dests = [a for a in sub_args if not a.startswith("-")][-1:]
            hit = _hit(dests, no_delete + read_only, cwd, root)
            if hit:
                return "block", f"Blocked: cp over protected path {hit}"
        if sub == "git rm" and (_short_has(sub_args, "rf") or _long_is(sub_args, "--force")):
            note("git rm -r/-f removes more than one file", "destructive")
        if sub == "git reset" and _long_is(sub_args, "--hard"):
            return "block", "Blocked: git reset --hard (use --soft or stash)"
        if name not in PATH_READERS:
            hit = _hit(args, ro_named, cwd, root)
            if hit:
                note(f"{name} names the read-only path {hit}", "destructive")
        # T1055: a write outside the project (cp, mv, touch, mkdir, ln, install): only the temp folder
        if sub in ("cp", "mv", "touch", "mkdir", "ln", "install"):
            ops = [x for x in sub_args if not x.startswith("-")]
            target_dir = next((sub_args[i + 1] for i, x in enumerate(sub_args[:-1]) if x in ("-t", "--target-directory")),
                              None)
            dests = [target_dir] if target_dir else (ops if sub in ("touch", "mkdir") else ops[-1:])
            for d in dests:
                resolved = _resolve(d, cwd) or [""]
                path = os.path.realpath(resolved[0] or "/")
                if not resolved[0] or (_outside(path, root) and not _in_temp(os.path.abspath(resolved[0]))):
                    note(f"{sub} {d}: writes outside the project", "destructive")
                    break
        # T1055: `git -C <folder>` runs git there, with that folder's own config
        # (core.fsmonitor, a pager, hooks): only the project and its worktrees.
        if name == "git":
            chdirs = [args[i + 1] for i, x in enumerate(args[:-1]) if x == "-C"]
            place = cwd
            for d in chdirs:
                place = os.path.normpath((_resolve(d, place) or ["/"])[0])
                if _outside(os.path.realpath(place), root) and not _own_worktree(place, root):
                    note(f"git -C {d}: a folder outside the project runs its own git config", "destructive")
                    break
        # T1055: a test or build tool given a config, plugin or project outside
        # the project runs that file: any path word outside it asks.
        tool_words = words[1:]
        if name in ("bunx", "npx") or (name == "bun" and args[:1] == ["x"]):
            tool_words = [x for x in (args[1:] if name == "bun" else args)]
            tool_name = os.path.basename(_package(tool_words))
            tool_words = tool_words[1:]
        elif name == "bun" and args[:1] == ["test"]:
            tool_name, tool_words = "bun test", args[1:]
        else:
            tool_name = name
        if tool_name in TEST_TOOLS | {"vite", "webpack", "esbuild", "rollup", "next", "playwright", "bun test"}:
            for w in tool_words:
                value = w.split("=", 1)[1] if w.startswith("-") and "=" in w else w
                if "/" in value or value.startswith(("~", ".")):
                    path = os.path.realpath((_resolve(value, cwd) or ["/"])[0])
                    if _outside(path, root):
                        note(f"{tool_name} {value}: a file outside the project would run as its config or code",
                             "unseen")
                        break
    still = lifted(noted, trusted)
    return ("ask", still[0]) if still else ("", "")


# ============================================================================
# EXACT SHAPES (T1007)
# ============================================================================

# `cat > $TMPDIR/pr.md <<'EOF'` … `EOF`: a quoted delimiter makes the body
# literal text (no expansion), so the command only writes that text to a .md or
# .txt file directly in the temp folder (a PR body, a note). Not `<<-`: it
# strips leading tabs, so a tab-indented delimiter in the body would end the
# heredoc early and run the lines after it.
_TEMP_HEREDOC = re.compile(
    r"cat\s*(?:>\s*(?P<t1>\S+)\s*<<\s*(?P<q1>['\"])(?P<d1>[\w-]+)(?P=q1)"
    r"|<<\s*(?P<q2>['\"])(?P<d2>[\w-]+)(?P=q2)\s*>\s*(?P<t2>\S+))[ \t]*\n")
# Three spellings, each with balanced quotes: "$TMPDIR/x.md", "$TMPDIR"/x.md,
# $TMPDIR/x.md (an unclosed quote would run into the body and make it code).
_TEMP_DIR = r"(?:\$TMPDIR|\$\{TMPDIR\}|/tmp)"
_TEMP_NAME = r"([\w-]+(?:\.[\w-]+)*\.(?:md|txt))"
_TEMP_TARGET = re.compile(rf'"{_TEMP_DIR}/{_TEMP_NAME}"|"{_TEMP_DIR}"/{_TEMP_NAME}|{_TEMP_DIR}/{_TEMP_NAME}')
_TEMP_ROOTS = ("/tmp/", "/private/tmp/", "/var/folders/", "/private/var/folders/")


def _temp_heredoc(command: str) -> bool:
    m = _TEMP_HEREDOC.match(command)
    if not m:
        return False
    target, delim = m.group("t1") or m.group("t2"), m.group("d1") or m.group("d2")
    rest = command[m.end():]
    lines = rest.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    # The delimiter line ends the command, and only there (no second command after it).
    if not lines or lines[-1] != delim or delim in lines[:-1]:
        return False
    t = _TEMP_TARGET.fullmatch(target)
    if not t:
        return False
    folder = "/tmp" if target.lstrip('"').startswith("/tmp") else os.environ.get("TMPDIR", "")
    if not folder:
        return False  # $TMPDIR unset: the shell would write to /<name>
    real_dir = os.path.realpath(folder) + "/"
    path = os.path.join(real_dir, next(g for g in t.groups() if g))
    # Outside the project (a $TMPDIR pointed at .claude/ is not a temp folder),
    # and a link planted at that name would aim the write elsewhere.
    root = os.path.realpath(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
    # A hard link (`cp -l .claude/settings.json /tmp/x.md`) would write through too.
    return real_dir.startswith(_TEMP_ROOTS) and _outside(real_dir, root) and not os.path.islink(path) and (
        not os.path.exists(path) or (os.path.isfile(path) and os.stat(path).st_nlink == 1))


# ============================================================================
# ASK LOG AND APPROVED SHAPES (T1008)
# ============================================================================

# Every ask is appended to <project>/.claude/damage-control/asks.jsonl as the
# command's shape (names, subcommands and option names; every value a
# placeholder, so no secret and no file content) and the reason. A person
# groups them with `forge damage-control review` and approves the routine ones
# in one go (`approve`, from their own terminal); approved shapes live in
# .claude/hooks/damage-control/approved.local.json, which a refresh keeps and
# the agent's tools cannot write (readOnlyPaths). An approved shape turns that
# ask into an allow. It never touches a block, and a command in a dangerous
# class (_danger) always asks, whatever was approved.
ASK_LOG = Path(".claude") / "damage-control" / "asks.jsonl"
APPROVED = Path(".claude") / "hooks" / "damage-control" / "approved.local.json"
ASK_LOG_MAX = 5_000_000  # bytes; past it the log rolls over to asks.jsonl.1
# Tools whose first words name what runs (`gh pr view`, `bun run lint`).
SUBCOMMAND_TOOLS = {"git", "gh", "bun", "npm", "pnpm", "yarn", "npx", "bunx", "supabase", "docker",
                    "docker-compose", "uv", "poetry", "pip", "pip3", "cargo", "go", "kubectl", "terraform"}
_SUBCOMMAND = re.compile(r"[a-z][a-z0-9:-]{0,29}")
_SHAPE_TOKEN = re.compile(r"\d*>>?&?\d*-?|&>>?|<<<?|\d*<|\|\||&&|\|&?|;|&|\(|\)|[^\s|&;<>()]+")
_SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "fish", "eval", "source", ".", "exec"}
_RUNS_INPUT = CODE_RUNNERS | _SHELLS | {"xargs", "env", "sudo", "su", "nohup", "nice", "parallel", "time"}
_DELETERS = {"rm", "rmdir", "unlink", "shred", "mv", "trash"}
# Commands whose path arguments are written: an outside one is as dangerous as
# a write redirect there.
_WRITERS = {"cp", "install", "ln", "rsync", "tee", "dd"}
_OUTPUT_OPT = re.compile(r"(?:-o|--output(?:-file)?|--out|of)=?(.*)")


def _placeholder(word: str) -> str:
    if word.isdigit():
        return "<n>"
    if "$" in word:
        return "<var>"
    if "Q" in word and set(word) <= {"Q"}:
        return "<str>"
    if "/" in word or "." in word or word.startswith("~"):
        return "<path>"
    return "<arg>"


def command_shape(command: str) -> str:
    """`gh pr view 12 --json body | tail -8` → `gh pr view <n> --json <arg> | tail -<n>`.
    Judged on the quote-masked text, so a quoted value is one `<str>`; a
    multi-line command keeps only its first line's shape."""
    first, _, rest = command.partition("\n")
    masked = _mask_quotes(first)
    out: List[str] = []
    word_no, name, subs = 0, "", 0
    for tok in _SHAPE_TOKEN.findall(masked):
        if tok in ("|", "||", "&&", ";", "&", "|&", "(", ")"):
            out.append(tok)
            word_no, name, subs = 0, "", 0
            continue
        if re.fullmatch(r"\d*>>?&?\d*-?|&>>?|<<<?|\d*<", tok):
            out.append(tok)
            continue
        if out and re.fullmatch(r"\d*>>?|&>>?|\d*<", out[-1]) and tok == "/dev/null":
            out.append(tok)
            continue
        if word_no == 0 and _ASSIGN.match(tok):
            out.append(tok.split("=", 1)[0] + "=<v>")
            continue
        if word_no == 0:
            # A program named by path stays as written (`./bun` is not `bun`).
            name = tok if re.fullmatch(r"[\w.+-]+", tok) and "Q" not in tok else "<cmd>"
            out.append(name)
            word_no = 1
            continue
        word_no += 1
        if word_no == 2 and name in ("python3", "python") and tok == FORGE_CLI[1]:
            out.append(tok)  # the framework's CLI: its subcommands name what runs
            name = tok
            continue
        if tok == "--":
            out.append(tok)
            subs = 3
            continue
        if tok.startswith("--"):
            key, eq, _ = tok.partition("=")
            key = key if re.fullmatch(r"--[a-z][a-z0-9-]*", key) else "--<opt>"
            out.append(key + ("=<v>" if eq else ""))
            subs = 3
        elif tok.startswith("-") and len(tok) > 1:
            out.append(tok if re.fullmatch(r"-[A-Za-z]{1,3}", tok) else
                       "-<n>" if tok[1:].isdigit() else "-<opt>")
            subs = 3
        elif name in SUBCOMMAND_TOOLS | {".claude/scripts/forge/forge.py"} and subs < 2 and _SUBCOMMAND.fullmatch(tok):
            out.append(tok)
            subs += 1
        else:
            out.append(_placeholder(tok))
            subs = 3
    shape = re.sub(r"(<\w+>)(?: \1)+", r"\1…", " ".join(out))
    return shape + (" <more lines>" if rest else "")


def _danger(command: str, cwd: str, root: str) -> str:
    """Why an ask in this command can never be approved away, or "". The
    owner's never-approvable classes: code the hook cannot see, a pipe into a
    shell or other runner, a delete outside the project, ~/.ssh, a .env file."""
    if any(h in command for h in HIDDEN_CODE) or "\n" in command or _GLOB_SUBST.search(command):
        return "it runs code the hook cannot see"
    if ".ssh" in command:
        return "it names ~/.ssh"
    if ".env" in command:
        return "it names a .env file"
    try:
        segments = _scan(command)
    except ValueError:
        return "it cannot be parsed"
    masked = _mask_quotes(command)
    # Any pipe: every later part must be a text filter (a pipe into anything
    # else can be a shell: `| 2>&1 bash`, `| (python3)`, `| uv run python -`).
    if re.search(r"(?<!\|)\|(?!\|)", masked):
        for seg in segments[1:]:
            try:
                argv, _env = _argv(seg)
            except ValueError:
                return "it cannot be parsed"
            if argv and os.path.basename(argv[0]) not in PIPE_FILTERS:
                return "it pipes into something other than a text filter (tail, head, wc, grep, rg)"
    for seg in segments:
        try:
            words = shlex.split(seg)
            _words, redirects = _tokens(seg)
        except ValueError:
            return "it cannot be parsed"
        if words and _ASSIGN.match(words[0]):
            return "it sets an environment variable (NODE_OPTIONS, PATH …), which the shape does not show"
        for op, target in redirects:
            if ">" in op and target != "/dev/null" and (
                    any(c in target for c in "$~*?[{") or _outside(os.path.realpath(os.path.join(cwd, target)), root)):
                return "it writes a file outside the project (or one the hook cannot resolve)"
        while words and (_ASSIGN.match(words[0]) or words[0] in KEYWORDS_DROP):
            words.pop(0)
        if not words:
            continue
        name = os.path.basename(words[0])
        if name in ("timeout", "gtimeout", "time", "env", "nice", "nohup", "command", "builtin", "exec", "sudo",
                    "doas", "su", "xargs", "watch", "script", "stdbuf", "setsid", "flock", "caffeinate", "unbuffer"):
            return "it wraps another command, which the shape cannot pin down"
        if "/" in words[0]:
            return "it runs a file by path, which the agent can rewrite"
        if name in _SHELLS:
            return "it runs a shell"
        # A shape cannot tell these apart, so none is approvable: code runners
        # (any script), a folder change (later paths resolve elsewhere), git
        # with an option before its subcommand (-C dir, -c core.pager=…), a
        # container's command, and merging, closing or deleting on GitHub.
        if name in CODE_RUNNERS or name in ("docker", "docker-compose", "kubectl"):
            return "it runs code or a program the shape cannot pin down"
        if name in ("cd", "pushd", "popd"):
            return "it changes folder, so its paths resolve where the shape cannot show"
        if name == "git" and words[1:2] and words[1].startswith("-"):
            return "a git option before the subcommand can run a program or work elsewhere"
        if name == "gh" and words[1:2] == ["api"]:
            return "a gh api call's method and path decide what it does, which the shape cannot show"
        if name == "curl" and _curl_sends_away(words[1:]):
            return "a curl that sends data: the shape cannot show where to"
        # A sed script is <str> in the shape: `/[.]/p` and `s/x/y/e` look alike.
        # A script that asks and holds any of e, w, r, W, R (sed's run, write
        # and read commands and flags) is never approvable, nor an option the
        # hook does not know (-f reads a script file).
        # ponytail: letter test, so an asking `s/error/warn/` is unapprovable too.
        if name == "sed":
            parts = _sed_parts(words[1:])
            if parts["why"] and not parts["why"].startswith("this sed script"):
                return "a sed option the hook does not know can read a script file or write"
            if any(not _sed_script_ok(sc) and set(sc) & set("ewrWR") for sc in parts["scripts"]):
                return "a sed script that can run, write or read a file (e, w, r)"
        if name == "find" and (FIND_RUNS - {"-delete"}).intersection(words[1:]):
            return "find runs a command or writes a file (-exec, -ok, -fprint, -fls)"
        if name == "gh" and any(w in ("merge", "close", "delete") for w in words[1:4]):
            return "merging, closing or deleting on GitHub stays a person's step"
        # An output option's value (`-o x`, `--output=x`, dd's `of=x`) is a write too.
        for k, w in enumerate(words[1:], 1):
            m = _OUTPUT_OPT.fullmatch(w)
            if not m:
                continue
            target = m.group(1) or (words[k + 1] if k + 1 < len(words) else "")
            if target and (any(c in target for c in "$~*?[{")
                           or _outside(os.path.realpath(os.path.join(cwd, target)), root)):
                return "it writes a file outside the project (or one the hook cannot resolve)"
        deletes = name in _DELETERS or name in _WRITERS or (name == "git" and any(w in ("rm", "clean") for w in words[1:3])) \
            or (name == "find" and "-delete" in words)
        if not deletes:
            continue
        for arg in words[1:]:
            if arg.startswith("-") or arg in ("rm", "clean"):
                continue
            if any(c in arg for c in "$~*?[{") or _outside(os.path.realpath(os.path.join(cwd, arg)), root):
                return "it deletes or moves a path outside the project (or one the hook cannot resolve)"
    return ""


def _redact(reason: str, command: str) -> str:
    """The reason without any word taken from the command but plain names
    and options (a reason can quote a path or argument)."""
    line = command.partition("\n")[0]
    try:
        words = shlex.split(line)
    except ValueError:
        words = []
    # Also split on operators: `>/Users/x/y` and `2>/x` hold a path in one word.
    words += [w for word in words + line.split() for w in re.split(r"[|&;<>()'\"]+", word)]
    for w in sorted({w for w in words if len(w) >= 3}, key=len, reverse=True):
        if not re.fullmatch(r"-{0,2}[a-z][a-z0-9-]*", w):
            reason = reason.replace(w, "<arg>")
    return reason


def _log_ask(command: str, reason: str, cwd: str, root: str) -> None:
    """Append the ask to the project's log; never fails the hook."""
    try:
        log = Path(root) / ASK_LOG
        log.parent.mkdir(parents=True, exist_ok=True)
        ignore = log.parent / ".gitignore"
        if not ignore.exists():
            ignore.write_text("# damage-control's ask log is local to this machine\n*\n")
        if log.exists() and log.stat().st_size > ASK_LOG_MAX:
            log.replace(log.with_name(log.name + ".1"))
        import datetime
        entry = {"ts": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
                 "shape": command_shape(command), "reason": _redact(reason, command),
                 "danger": _danger(command, cwd, root)}
        fd = os.open(log, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            os.write(fd, (json.dumps(entry) + "\n").encode())
        finally:
            os.close(fd)
    except Exception:
        pass


def _liftable(command: str, config: Dict[str, Any]) -> bool:
    """An approval lifts only the command checks' ask: not one from the path
    rules (a protected or unresolvable path) or an `ask: true` pattern."""
    if _path_verdict(command, config)[0]:
        return False
    # Nor a command that names any protected path (`sort -o <approvals file> x`
    # shares a shape with `sort -o sorted.txt x`).
    root = os.path.realpath(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
    protected = (config.get("zeroAccessPaths", []) + config.get("readOnlyPaths", [])
                 + config.get("noDeletePaths", []))
    try:
        for seg in _scan(command):
            words, redirects = _tokens(seg)
            if _hit(words[1:] + [t for _, t in redirects], protected, os.getcwd(), root):
                return False
    except ValueError:
        return False
    for item in config.get("bashToolPatterns", []):
        try:
            if item.get("ask") and re.search(item.get("pattern", ""), command, re.IGNORECASE | re.DOTALL):
                return False
        except re.error:
            return False
    return True


def _approved(command: str, reason: str, cwd: str, root: str) -> bool:
    """A person approved this shape for this very ask reason, and the command
    is in no dangerous class. A shape holds placeholders, so the reason is
    what pins down why it asked: one approval never lifts another kind of ask
    of the same shape. An approval without a reason lifts nothing."""
    try:
        data = json.loads((Path(root) / APPROVED).read_text(encoding="utf-8"))
        pairs = {(r["shape"], r["reason"]) for r in data.get("approved", [])
                 if isinstance(r, dict) and isinstance(r.get("shape"), str) and isinstance(r.get("reason"), str)}
    except (OSError, ValueError, AttributeError, TypeError):
        return False
    return (command_shape(command), _redact(reason, command)) in pairs and not _danger(command, cwd, root)


# ============================================================================
# MAIN COMMAND CHECKER
# ============================================================================

def _brace_words(segment: str) -> "List[str] | None":
    """T1055: the words a plain `{a,b}` list in the segment spells, or None
    when a brace is nested, holds a `$` or backtick, or a word has two."""
    try:
        words = shlex.split(segment)
    except ValueError:
        return None
    out: List[str] = []
    for w in words:
        m = re.fullmatch(r"([^{}]*)\{([^{}$`]*,[^{}$`]*)\}([^{}]*)", w)
        if "{" in w and not m:
            return None
        out += [m.group(1) + x + m.group(3) for x in m.group(2).split(",")] if m else []
    return out


_LOOP = re.compile(r"(?:^|[;&|\n(]|\bdo|\bthen)[ \t]*for[ \t]+([a-z][a-z0-9_]{0,15})[ \t]+in[ \t]+([^;\n`$()<>|&]*?)[ \t]*[;\n]"
                   r"[ \t\n]*do\b")


def _loop_variants(command: str) -> "List[str] | None":
    """T1055: `for f in a b; do cat -n $f; done`, judged once per value: the
    command with each `$f`/`${f}` written as that value. Only one loop, its
    name a short lowercase one that is set nowhere else (no `f=`, `read f`, a
    second loop), its values plain words (globs too: the readers glob them),
    at most 50. None when there is no such loop."""
    loops = list(_LOOP.finditer(command))
    if len(loops) != 1 or len(re.findall(r"\bfor\b", _mask_quotes(command))) != 1:
        return None
    name, values = loops[0].group(1), loops[0].group(2).split()
    try:
        from _shell_literals import _SHELL_NAMES as shell_names
    except Exception:  # noqa: BLE001
        return None
    if name in shell_names:  # zsh sets `match`, `reply`, … itself (`[[ =~ ]]`, `read`)
        return None
    if not values or len(values) > 50 or not _loop_var_ok(name) or any(
            not re.fullmatch(r"[\w./@%+,:*?\[\]-]+", v) for v in values):
        return None
    if not re.search(rf"\$\{{{name}\}}|\${name}(?![\w])", command):
        return None  # nothing to write in (a variant of its own, or a loop that never uses its name)
    rest = command[:loops[0].start(1)] + command[loops[0].end(1):]
    if re.search(rf"(?<![\w$.{{/-]){name}(?![\w])", re.sub(rf"\$\{{{name}\}}|\${name}(?![\w])", "", rest)):
        return None
    if re.search(rf"\$\{{{name}[^}}]|\${name}[:\[(]", command):
        return None  # a modifier, subscript or default changes the value
    mask = _literal_mask(command)
    if mask is None:
        return None
    uses = [m.span() for m in re.finditer(rf"\$\{{{name}\}}|\${name}(?![\w])", mask)]
    if not uses:
        return None

    def spelled(v: str) -> str:
        out, last = [], 0
        for a, b in uses:
            out += [command[last:a], v]
            last = b
        return "".join(out) + command[last:]
    return [spelled(v) for v in values]


def _literal_mask(command: str) -> "str | None":
    """T1055: the command, same length, with literal text blanked (`\\0`):
    single-quoted strings and quoted-delimiter heredoc bodies, where `$`,
    backticks and `$(` run nothing. None when a heredoc's delimiter is
    unquoted (its body expands), the `<<` may be a shift, or a quote or heredoc
    never closes."""
    out = list(command)
    quote, i, n = "", 0, len(command)
    pending: List[Tuple[str, bool]] = []
    marker = 0  # where the first pending `<<` is
    while i < n:
        ch = command[i]
        if quote == "'":
            if ch == "'":
                quote = ""
            else:
                out[i] = "\0"
            i += 1
            continue
        if ch == "\\":
            if i + 1 < n and command[i + 1] != "\n":
                out[i + 1] = "\0"  # an escaped character is literal (`\$(`, `\``)
            i += 2
            continue
        if quote == '"':
            quote = "" if ch == '"' else quote
            i += 1
            continue
        if ch == "'":
            quote = "'"
        elif ch == '"':
            quote = '"'
        elif command.startswith("<<<", i):  # a here-string, as in _scan
            if pending:
                return None  # beside a heredoc: asks, as below
            i += 3
            continue
        elif command.startswith("<<", i):
            found = _heredoc_at(command, i)
            if not found or not found[1] or _shift_not_heredoc("".join(out[:i])):
                return None  # an unquoted delimiter: the body expands
            marker = marker if pending else i
            pending.append((found[0], found[2]))
            i = found[3]
            continue
        elif ch == "\n" and pending:
            line = "".join(out[:i])
            if _shift_not_heredoc(line) or _shift_not_heredoc(line[marker:], after=True):
                return None  # the shell reads on past this newline: no body starts here
            i += 1
            for delim, tabs in pending:
                end = _body_end(command, i, delim, tabs)
                if end < 0:
                    return None
                body = command.rfind("\n", i, end - 1) if end - 1 > i else i  # the body, not its end line
                for k in range(i, max(i, body)):
                    out[k] = "\0"
                i = end
            pending = []
            continue
        i += 1
    return None if quote or pending else "".join(out)


def _backticks_as_subs(command: str) -> str:
    """Each plain backtick pair outside literal text (no quote, backslash or
    `$` inside it) written as `$(…)`; the command as given when any is not plain."""
    mask = _literal_mask(command)
    if mask is None or "`" not in mask:
        return command
    out, i = [], 0
    while True:
        j = mask.find("`", i)
        if j < 0:
            return "".join(out) + command[i:]
        k = mask.find("`", j + 1)
        if k < 0 or re.search(r"['\"\\$\0]", mask[j + 1:k]):
            return command
        out.append(command[i:j] + "$(" + command[j + 1:k] + ")")
        i = k + 1


def _substitutions(command: str) -> "List[Tuple[int, int]] | None":
    """T1055: the spans of each `$(…)` outside literal text, or None when one
    nests, never closes, holds a quote, backtick, `$`, comment or newline, or
    an unquoted-delimiter heredoc may expand one. [] when there is none."""
    mask = _literal_mask(command)
    if mask is None:
        return None if "$(" in command else []
    if "$(" not in mask:
        return []
    if "`" in mask or "$((" in mask:
        return None
    spans, i = [], 0
    while True:
        a = mask.find("$(", i)
        if a < 0:
            return spans
        j = a + 2
        while j < len(mask) and mask[j] not in "()'\"`\\#\n$\0":
            j += 1
        if j >= len(mask) or mask[j] != ")":
            return None
        spans.append((a, j + 1))
        i = j + 1


_SUB_WORD = "$__forge_substitution"  # an unresolved variable: no path rule can be met by it


def _worst(verdicts: List[Tuple[bool, bool, str]]) -> Tuple[bool, bool, str]:
    return next((v for v in verdicts if v[0]), None) or next((v for v in verdicts if v[1]), None) \
        or (False, False, "")


def check_command(command: str, config: Dict[str, Any], cwd: str = "", _depth: int = 0,
                  _read: bool = False) -> Tuple[bool, bool, str]:
    """T1055 front: literal `S=/path` variables are written in; a `for` loop
    over plain words is judged once per value; each `$(…)` the scan can read
    is judged on its own, and the command with an unresolvable word in its
    place (so a reader of its output still asks: `cat $(…)` may name a
    secret). The worst verdict wins."""
    if _depth == 0 and not _read:
        forms = readings(command)  # T1072: with a comment or backtick, the command as written too
        if len(forms) > 1:
            return _worst([check_command(f, config, cwd, 0, _read=True) for f in forms])
        command = forms[0]
    # Whatever blocked before still blocks: the readings below only turn asks into finer verdicts.
    plain = _check_one(command, config, cwd)
    if plain[0] or not plain[1]:
        return plain
    if _depth < 3:
        command = _backticks_as_subs(command)
        variants = _loop_variants(command)
        if variants:
            return _worst([check_command(v, config, cwd, _depth + 1) for v in variants])
        spans = _substitutions(command)
        if spans:
            inner = [check_command(command[a + 2:b - 1], config, cwd, _depth + 1) for a, b in spans]
            # an unknown program inside `$(…)` asks, as the substitution did before (not a block)
            inner = [(False, True, "'$(' can run code the hook cannot check")
                     if v[0] and "is not in the allowed commands list" in v[2] else v for v in inner]
            outer = command
            for a, b in reversed(spans):
                outer = outer[:a] + _SUB_WORD + outer[b:]
            verdict = _worst(inner + [_check_one(outer, config, cwd)])
            # the substitution itself asked before; it is now as visible as its inner command
            return verdict
    return _check_one(command, config, cwd)


def _check_one(command: str, config: Dict[str, Any], cwd: str = "") -> Tuple[bool, bool, str]:
    """
    Check if command should be blocked or requires confirmation.

    Returns: (blocked, ask, reason)
      - blocked=True, ask=False: Block the command
      - blocked=False, ask=True: Show confirmation dialog
      - blocked=False, ask=False: Allow the command
    """
    if _temp_heredoc(command):
        return False, False, ""
    allowed_commands = set(config.get("allowedCommands", []))
    patterns = config.get("bashToolPatterns", [])
    zero_access_paths = config.get("zeroAccessPaths", [])
    read_only_paths = config.get("readOnlyPaths", [])
    no_delete_paths = config.get("noDeletePaths", [])

    # 1. ALLOWLIST CHECK (deny by default) — every command that would run,
    # including substitutions, `sh -c`, `find -exec`; unvalidatable inline
    # code asks (S1).
    # T1008: approving rules is a person's step, in their own terminal; judged
    # on the shell's words, so quoting (`"app"rove`) cannot hide it.
    # Quotes and backslashes removed, so `"app"rove`, `appro\ve` and a nested
    # `sh -c "…"` read as written; `approved.local.json` is not the step.
    bare = re.sub(r"[\\'\"]", "", command)
    if re.search(r"damage-control\W+approve(?!d)", bare):
        return True, False, "Blocked: forge damage-control approve runs only in your own terminal"
    # T1055: choosing categories is the owner's step too (showing them is not)
    if re.search(r"damage-control\W+categories\b.*--[sr]", bare, re.S):
        return True, False, "Blocked: forge damage-control categories --set runs only in your own terminal"
    if _CLOBBER.search(_mask_quotes(command)):
        return True, False, "Blocked: a clobber redirect (>!, >|) — bash and zsh read it differently; use >"
    trusted = trusted_categories()
    commands, verdict, launch_reason = analyze_command(command, allowed_commands, cwd, trusted)
    if verdict == "block":
        return True, False, launch_reason
    path_verdict, path_reason = _path_verdict(command, config, trusted)
    if path_verdict == "block":
        return True, False, path_reason

    # 2. PATTERN BLOCKING (damage-control approach). An ask pattern is noted,
    # not returned: a later block (curl, zero-access path) must still block.
    pattern_ask = ""
    for item in patterns:
        pattern = item.get("pattern", "")
        reason = item.get("reason", "Blocked by pattern")
        should_ask = item.get("ask", False)

        try:
            # DOTALL: `.*` must cross a newline inside a quoted argument (T1007)
            if re.search(pattern, command, re.IGNORECASE | re.DOTALL):
                if should_ask:
                    pattern_ask = pattern_ask or reason
                    continue
                else:
                    return True, False, f"Blocked: {reason}"
        except re.error:
            continue

    # 3. SPECIAL VALIDATORS — T1055: each pkill and chmod in the chain, not
    # only the first (`chmod +x a; chmod 4755 b` passed); curl reads the whole command.
    if "curl" in commands:
        allowed, reason = validate_curl_command(command, config)
        if not allowed:
            return True, False, reason
    try:
        seg_argvs = [_argv(seg)[0] for seg in _scan(command)]
    except ValueError:
        return True, False, "Could not parse command for security validation"
    for argv in seg_argvs:
        name = os.path.basename(argv[0]) if argv else ""
        if name in ("pkill", "chmod"):
            check = validate_pkill_command if name == "pkill" else validate_chmod_command
            allowed, reason = check(" ".join(shlex.quote(w) for w in [name] + argv[1:]), config)
            if not allowed:
                return True, False, reason

    # 4. ZERO-ACCESS PATHS (block all operations including reads)
    for zero_path in zero_access_paths:
        if is_glob_pattern(zero_path):
            # Ending where a name ends (T998): `json.dumps` and `json.dump(`
            # are not `*.dump` files; `cat db.dump`, `'x.dump'`, curl's
            # `@id.pem,notes.txt` (a comma separates file names) and backup
            # copies (`x.key.bak`, `db.dump.gz`) are.
            glob_regex = glob_to_regex(zero_path) + r"(?![\w(])"
            try:
                if re.search(glob_regex, command, re.IGNORECASE):
                    return True, False, f"Blocked: zero-access pattern {zero_path}"
            except re.error:
                continue
        else:
            expanded = os.path.expanduser(zero_path)
            escaped_expanded = re.escape(expanded)
            escaped_original = re.escape(zero_path)
            if re.search(escaped_expanded, command) or re.search(escaped_original, command):
                return True, False, f"Blocked: zero-access path {zero_path}"

    # 5. READ-ONLY PATHS (block modifications)
    for readonly in read_only_paths:
        blocked, reason = check_path_patterns(command, readonly, READ_ONLY_BLOCKED, "read-only path")
        if blocked:
            return True, False, reason

    # 6. NO-DELETE PATHS (block deletions only)
    for no_delete in no_delete_paths:
        blocked, reason = check_path_patterns(command, no_delete, NO_DELETE_BLOCKED, "no-delete path")
        if blocked:
            return True, False, reason

    if pattern_ask:
        return False, True, pattern_ask
    if verdict == "ask":
        return False, True, launch_reason
    if path_verdict == "ask":
        return False, True, path_reason

    return False, False, ""


# ============================================================================
# MAIN
# ============================================================================

def main() -> None:
    config = load_config()

    input_data = json.load(sys.stdin)  # unreadable: the handler below blocks

    tool_name = input_data.get("tool_name", "")
    tool_input = input_data.get("tool_input", {})

    if tool_name != "Bash":
        sys.exit(0)

    command = tool_input.get("command", "")
    if not command:
        sys.exit(0)

    # The Bash call's own folder (the envelope's cwd), for the forge CLI check.
    cwd = str(input_data.get("cwd") or "")
    is_blocked, should_ask, reason = check_command(command, config, cwd)
    root = os.environ.get("CLAUDE_PROJECT_DIR", "")
    if should_ask and not is_blocked and root:
        # The path rules resolve against the hook's own folder: lift only when
        # the Bash call runs there too.
        same = os.path.realpath(cwd or os.getcwd()) == os.path.realpath(os.getcwd())
        if same and _approved(command, reason, cwd or os.getcwd(), os.path.realpath(root)) \
                and _liftable(command, config):
            sys.exit(0)  # a shape a person approved (T1008)
        _log_ask(command, reason, cwd or os.getcwd(), os.path.realpath(root))

    if is_blocked:
        print(f"SECURITY: {reason}", file=sys.stderr)
        print(f"Command: {command[:100]}{'...' if len(command) > 100 else ''}", file=sys.stderr)
        sys.exit(2)
    elif should_ask:
        output = {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "ask",
                "permissionDecisionReason": reason
            }
        }
        print(json.dumps(output))
        sys.exit(0)
    else:
        sys.exit(0)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # T1068: only exit 2 blocks, and a crash has judged nothing
        print(f"SECURITY: the damage-control hook crashed ({type(e).__name__}: {e}), so the command is blocked",
              file=sys.stderr)
        sys.exit(2)
