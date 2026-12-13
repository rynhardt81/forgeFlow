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
import fnmatch
from pathlib import Path
from typing import Tuple, List, Dict, Any

import yaml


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
            "reflog", "range-diff", "notes", "revert", "clean"}
# docker is root on the host; uv and poetry build packages and run interpreters.
SAFE_SUBCOMMANDS = {"bun": BUN_SAFE, "npm": NPM_SAFE, "pnpm": NPM_SAFE,
                    "pip": PIP_SAFE, "pip3": PIP_SAFE,
                    "docker": {"ps", "images", "logs", "inspect", "version", "info"},
                    "docker-compose": {"ps", "logs", "images", "version"},
                    "uv": {"version"}, "poetry": {"version", "show", "check", "about"}}
SAFE_OPTIONS = {"npm": NPM_OPTIONS, "pnpm": NPM_OPTIONS, "pip": PIP_OPTIONS, "pip3": PIP_OPTIONS}
# Shell syntax that runs code inside another command. A newline asks too:
# comments and heredoc delimiters can make the scanner and bash disagree on
# where a line ends, and the scanner does not try to model either.
HIDDEN_CODE = ("$(", "`", "$'", "<(", ">(", "\n")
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
              "--libcurl", "--stderr", "--etag-save", "--hsts", "--alt-svc"}, "oOKDc"),
    # -t puts the destination first, past the path rules' "last argument" match.
    "cp": ({"--target-directory"}, "t"),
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


def _scan(s: str) -> List[str]:
    """Split a shell string into command segments (quote-, escape- and
    heredoc-aware). `(` and `)` are separators; no substitution is modelled —
    any is caught by HIDDEN_CODE before this verdict can allow."""
    segs: List[str] = []
    buf: List[str] = []
    quote = None
    heredocs: List[str] = []
    i, n = 0, len(s)

    def flush() -> None:
        seg = "".join(buf).strip()
        if seg:
            segs.append(seg)
        buf.clear()

    while i < n:
        ch = s[i]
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
        if s.startswith("<<", i) and not s.startswith("<<<", i):
            m = re.match(r"<<-?\s*(['\"]?)([^\s;&|()<>'\"]+)\1", s[i:])
            if not m:
                raise ParseError("bad heredoc")
            heredocs.append(m.group(2).replace("\\", ""))
            buf.append(m.group(0))
            i += len(m.group(0))
            continue
        if ch == "\n":
            flush()
            i += 1
            for delim in heredocs:  # skip each body up to its delimiter line
                while True:
                    if i >= n:
                        raise ParseError("unterminated heredoc")
                    e = s.find("\n", i)
                    line = s[i:] if e == -1 else s[i:e]
                    i = n if e == -1 else e + 1
                    if line.strip() == delim:
                        break
            heredocs = []
            continue
        if ch == "&" and ("".join(buf).rstrip().endswith(">") or s[i + 1:i + 2] == ">"):
            buf.append(ch)  # a redirect (>&, &>), not a separator
            i += 1
            continue
        if ch in ";|&()":
            flush()
            i += 1
            continue
        buf.append(ch)
        i += 1
    if quote or heredocs:
        raise ParseError("unterminated quote or heredoc")
    flush()
    return segs


def _argv(segment: str) -> Tuple[List[str], List[str]]:
    """(argv, env assignments) with redirects and keywords removed."""
    out: List[str] = []
    env: List[str] = []
    skip_next = False
    for tok in shlex.split(segment):
        if skip_next:
            skip_next = False
            continue
        if _REDIRECT_OP.match(tok):
            skip_next = True
            continue
        if _REDIRECT_ATTACHED.match(tok):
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
    return out, env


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
    i = 0
    while i < len(args) and args[i].startswith("-"):
        if args[i] in GIT_VALUED_GLOBALS:
            i += 1
        i += 1
    globals_, sub, rest = args[:i], (args[i] if i < len(args) else None), args[i + 1:]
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


def analyze_command(command: str, allowed: set) -> Tuple[List[str], str, str]:
    """Returns (names, verdict, reason); verdict is "allow", "ask" or "block".

    "allow" only when every command is allowlisted and simple.
    """
    try:
        parsed = [_argv(seg) for seg in _scan(command)]
    except ValueError as exc:
        return [], "block", f"Could not parse command for security validation ({exc})"

    names: List[str] = []
    asks: List[str] = [f"{h!r} can run code the hook cannot check" for h in HIDDEN_CODE if h in command]
    for argv, env in parsed:
        asks += [f"setting {v} is not on the safe environment list" for v in env if not SAFE_ENV.match(v)]
        if not argv:
            continue
        name = os.path.basename(argv[0])
        names.append(name)
        if name not in allowed:
            return names, "block", f"Command '{name}' is not in the allowed commands list"
        args = argv[1:]
        runner_sub = RUNNER_SUBCOMMANDS.get(name, set()).intersection(args)
        if "/" in argv[0]:
            asks.append(f"{argv[0]} runs a file by path, not the allowlisted command")
        elif name in CODE_RUNNERS:
            asks.append(f"{name} runs code the hook cannot check")
        elif runner_sub:
            asks.append(f"{name} {sorted(runner_sub)[0]} runs code the hook cannot check")
        elif name in SAFE_SUBCOMMANDS:
            reason = _safe_sub_reason(name, args)
            if reason:
                asks.append(reason)
        if name == "find" and FIND_RUNS.intersection(args):
            asks.append("find -exec/-delete runs or deletes beyond the allowlist")
        if name in TOOL_RUNS and _runs(args, *TOOL_RUNS[name]):
            asks.append(f"this {name} option runs a program")
        if name == "git":
            reason = _git_reason(args)
            if reason:
                asks.append(reason)

    if not names:
        return [], "block", "Could not parse command for security validation"
    return names, ("ask" if asks else "allow"), (asks[0] if asks else "")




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
        target = target.split()[0]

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

    if "-F" in tokens or "--form" in tokens:
        for token in tokens:
            if token.startswith("@"):
                return False, "curl: file uploads with @ not allowed"

    return True, ""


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
                if cmd_prefix and re.search(cmd_prefix + glob_regex, command, re.IGNORECASE):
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
                if re.search(pattern_expanded, command) or re.search(pattern_original, command):
                    return True, f"Blocked: {operation} operation on {path_type} {path}"
            except re.error:
                continue

    return False, ""


# Commands that only read their path arguments. Any other command naming a
# read-only path asks: its option may write there (`esbuild --outfile=.git/x`,
# `eslint -o`), which the operator patterns above don't see.
PATH_READERS = {"ls", "cat", "head", "tail", "wc", "grep", "rg", "find", "fd", "echo", "git"}


def _names_path(token: str, path: str) -> bool:
    """True when a word names `path` (or something inside it), including the
    `--opt=path` and `./path` forms."""
    word = token.split("=", 1)[1] if token.startswith("-") and "=" in token else token
    word = os.path.expanduser(word)
    if is_glob_pattern(path):
        return fnmatch.fnmatch(os.path.basename(word.rstrip("/")), path)
    target = os.path.expanduser(path).rstrip("/")
    for w in (word, word[2:] if word.startswith("./") else word):
        if w == target or w.startswith(target + "/"):
            return True
    return False


def _path_reason(command: str, config: Dict[str, Any]) -> str:
    """Ask when `cd` enters a protected path (later relative names escape the
    patterns) or a non-reader names a read-only path. Build-output folders
    (`dist/`, `build/`, `node_modules/` …) are skipped: tools write there by
    design, and the patterns still block deleting them."""
    protected = config.get("readOnlyPaths", []) + config.get("noDeletePaths", [])
    read_only = [p for p in config.get("readOnlyPaths", [])
                 if not p.endswith("/") or p.startswith(("~", "/", "."))]
    for argv, _ in (_argv(seg) for seg in _scan(command)):
        if not argv:
            continue
        name, args = os.path.basename(argv[0]), argv[1:]
        if name == "cd":
            target = next((a for a in args if a != "--"), "~")
            if is_glob_pattern(target) or "$" in target or any(_names_path(target, p) for p in protected):
                return f"cd into {target} lets later relative paths skip the path rules"
        elif name not in PATH_READERS:
            hit = next((p for p in read_only for a in args if _names_path(a, p)), None)
            if hit:
                return f"{name} names the read-only path {hit}"
    return ""


# ============================================================================
# MAIN COMMAND CHECKER
# ============================================================================

def check_command(command: str, config: Dict[str, Any]) -> Tuple[bool, bool, str]:
    """
    Check if command should be blocked or requires confirmation.

    Returns: (blocked, ask, reason)
      - blocked=True, ask=False: Block the command
      - blocked=False, ask=True: Show confirmation dialog
      - blocked=False, ask=False: Allow the command
    """
    allowed_commands = set(config.get("allowedCommands", []))
    patterns = config.get("bashToolPatterns", [])
    zero_access_paths = config.get("zeroAccessPaths", [])
    read_only_paths = config.get("readOnlyPaths", [])
    no_delete_paths = config.get("noDeletePaths", [])

    # 1. ALLOWLIST CHECK (deny by default) — every command that would run,
    # including substitutions, `sh -c`, `find -exec`; unvalidatable inline
    # code asks (S1).
    commands, verdict, launch_reason = analyze_command(command, allowed_commands)
    if verdict == "block":
        return True, False, launch_reason

    # 2. PATTERN BLOCKING (damage-control approach)
    for item in patterns:
        pattern = item.get("pattern", "")
        reason = item.get("reason", "Blocked by pattern")
        should_ask = item.get("ask", False)

        try:
            if re.search(pattern, command, re.IGNORECASE):
                if should_ask:
                    return False, True, reason
                else:
                    return True, False, f"Blocked: {reason}"
        except re.error:
            continue

    # 3. SPECIAL VALIDATORS
    for cmd in commands:
        if cmd == "pkill":
            allowed, reason = validate_pkill_command(command, config)
            if not allowed:
                return True, False, reason
        elif cmd == "chmod":
            allowed, reason = validate_chmod_command(command, config)
            if not allowed:
                return True, False, reason
        elif cmd == "curl":
            allowed, reason = validate_curl_command(command, config)
            if not allowed:
                return True, False, reason

    # 4. ZERO-ACCESS PATHS (block all operations including reads)
    for zero_path in zero_access_paths:
        if is_glob_pattern(zero_path):
            glob_regex = glob_to_regex(zero_path)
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

    if verdict == "ask":
        return False, True, launch_reason
    path_reason = _path_reason(command, config)
    if path_reason:
        return False, True, path_reason
    return False, False, ""


# ============================================================================
# MAIN
# ============================================================================

def main() -> None:
    config = load_config()

    try:
        input_data = json.load(sys.stdin)
    except json.JSONDecodeError as e:
        print(f"Error: Invalid JSON input: {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"Error reading input: {e}", file=sys.stderr)
        sys.exit(1)

    tool_name = input_data.get("tool_name", "")
    tool_input = input_data.get("tool_input", {})

    if tool_name != "Bash":
        sys.exit(0)

    command = tool_input.get("command", "")
    if not command:
        sys.exit(0)

    is_blocked, should_ask, reason = check_command(command, config)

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
    main()
