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

# Every command that runs must be checked, not just argv[0] of each `;` part:
# a newline, a command substitution, `sh -c`, `find -exec` or `git -c alias.x=!…`
# each start a command of their own (S1). The scanner below is quote-, escape-
# and heredoc-aware so the forms Claude Code uses daily (the heredoc commit
# message, pipes, redirects) still parse.

MAX_DEPTH = 5
SUBST = "__SUBST__"
SHELL_LAUNCHERS = {"sh", "bash", "zsh", "dash"}
# Interpreters whose inline code cannot be validated: flag -> ask.
INLINE_CODE_FLAGS = {
    "python": {"-c"}, "python3": {"-c"},
    "node": {"-e", "--eval", "-p", "--print"},
    "bun": {"-e", "--eval", "-p", "--print"},
    "tsx": {"-e", "--eval", "-p", "--print"},
    "ts-node": {"-e", "--eval", "-p", "--print"},
}
PACKAGE_RUNNERS = {"npx", "bunx"}
FIND_EXEC = {"-exec", "-execdir", "-ok", "-okdir"}
# git -c keys that cannot run a program. Anything else (alias.*, core.pager,
# core.sshCommand, *.helper, ...) can, so it asks.
SAFE_GIT_CONFIG = ("user.", "color.", "advice.", "commit.gpgsign", "tag.gpgsign",
                   "core.quotepath", "core.autocrlf", "init.defaultbranch",
                   "pull.rebase", "push.default", "log.", "format.pretty")
KEYWORDS_DROP = {"if", "then", "else", "elif", "fi", "while", "until", "do",
                 "done", "!", "{", "}", "time", "esac"}
KEYWORDS_NO_COMMAND = {"for", "case", "select", "in"}
_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\[[^\]]*\])?\+?=")
_REDIRECT_OP = re.compile(r"^\d*(>>?|<<?-?|<<<|&>>?|>&|<&|>\|)$")
_REDIRECT_ATTACHED = re.compile(r"^\d*(>>?|<<?|&>>?|>&|<&)\S")


class ParseError(ValueError):
    pass


def _match_backtick(s: str, i: int) -> int:
    j = i + 1
    while j < len(s) and s[j] != "`":
        j += 2 if s[j] == "\\" else 1
    if j >= len(s):
        raise ParseError("unterminated backtick")
    return j


def _match_arith(s: str, i: int) -> int:
    depth = 0
    j = i
    while j < len(s):
        if s[j] == "(":
            depth += 1
        elif s[j] == ")":
            if depth == 0 and s[j + 1:j + 2] == ")":
                return j + 2
            depth -= 1
        j += 1
    raise ParseError("unterminated arithmetic")


_ARITH_CHARS = re.compile(r"[\w\s+\-*/%()<>=!&|^~?:,.\[\]$#]*")
_ADJACENT_OPERANDS = re.compile(r"[\w\])]\s+[\w\[(]")


def _is_arith(body: str) -> bool:
    """True only for plainly arithmetic `$((…))` content; anything else fails closed."""
    return (bool(_ARITH_CHARS.fullmatch(body)) and "$(" not in body
            and not _ADJACENT_OPERANDS.search(body))


def _scan(s: str, i: int = 0, in_sub: bool = False):
    """Split a shell string into the command segments that will run.

    Returns (segments, end). Segments include those inside command and
    process substitutions, backticks, and unquoted heredoc bodies.
    """
    segs: List[str] = []
    buf: List[str] = []
    quote = None
    heredocs: List[Tuple[str, bool, bool]] = []
    n = len(s)

    def flush() -> None:
        seg = "".join(buf).strip()
        if seg:
            segs.append(seg)
        buf.clear()

    while i < n:
        ch = s[i]
        if quote == "$'":  # ANSI-C quoting: \' escapes, unlike '...'
            if ch == "\\" and i + 1 < n:
                buf.append(s[i:i + 2])
                i += 2
                continue
            buf.append(ch)
            if ch == "'":
                quote = None
            i += 1
            continue
        if quote == "'":
            buf.append(ch)
            if ch == "'":
                quote = None
            i += 1
            continue
        if ch == "\\" and i + 1 < n:
            buf.append(s[i:i + 2])
            i += 2
            continue
        if quote == '"' and ch == '"':
            buf.append(ch)
            quote = None
            i += 1
            continue
        if quote is None and s.startswith("$'", i):
            quote = "$'"
            buf.append("$'")
            i += 2
            continue
        if quote is None and ch in "'\"":
            quote = ch
            buf.append(ch)
            i += 1
            continue
        if s.startswith("$((", i):
            try:
                j = _match_arith(s, i + 3)
            except ParseError:
                j = -1
            if j != -1 and _is_arith(s[i + 3:j - 2]):
                buf.append("0")
                i = j
                continue
            # Not plainly arithmetic: bash may run it as $( (…) ) — fail closed
            # by scanning it as a command substitution.
        if s.startswith("$(", i) or (quote is None and s[i:i + 2] in ("<(", ">(")):
            inner, i = _scan(s, i + 2, in_sub=True)
            segs.extend(inner)
            buf.append(SUBST)
            continue
        if ch == "`":
            j = _match_backtick(s, i)
            segs.extend(_scan(s[i + 1:j])[0])
            buf.append(SUBST)
            i = j + 1
            continue
        if quote == '"':
            buf.append(ch)
            i += 1
            continue
        # Unquoted from here on.
        if s.startswith("<<", i) and not s.startswith("<<<", i):
            k = i + 2
            strip = s[k:k + 1] == "-"
            k += 1 if strip else 0
            while k < n and s[k] in " \t":
                k += 1
            if k < n and s[k] in "'\"":
                end = s.find(s[k], k + 1)
                if end == -1:
                    raise ParseError("unterminated heredoc delimiter")
                delim, quoted, k = s[k + 1:end], True, end + 1
            else:
                m = re.match(r"[^\s;&|()<>]+", s[k:])
                if not m:
                    raise ParseError("missing heredoc delimiter")
                raw = m.group(0)
                delim, quoted, k = raw.replace("\\", ""), "\\" in raw, k + len(raw)
            heredocs.append((delim, quoted, strip))
            buf.append(s[i:k])
            i = k
            continue
        if ch == "\n":
            flush()
            i += 1
            for delim, quoted, strip in heredocs:
                body: List[str] = []
                while True:
                    if i >= n:
                        raise ParseError("unterminated heredoc")
                    e = s.find("\n", i)
                    line = s[i:] if e == -1 else s[i:e]
                    i = n if e == -1 else e + 1
                    if (line.lstrip("\t") if strip else line) == delim:
                        break
                    body.append(line)
                if not quoted:  # an unquoted heredoc expands $(...) and `...`
                    text = "\n".join(body).replace("\\", "\\\\").replace('"', '\\"')
                    segs.extend(_scan('"' + text + '"')[0][:-1])
            heredocs = []
            continue
        if ch == "(":
            flush()
            inner, i = _scan(s, i + 1, in_sub=True)  # a subshell
            segs.extend(inner)
            continue
        if ch == ")":
            flush()
            if in_sub:
                return segs, i + 1
            raise ParseError("unbalanced parenthesis")
        if ch in ";|":
            flush()
            i += 1
            continue
        if ch == "&":
            before = "".join(buf).rstrip()
            if before.endswith(">") or s[i + 1:i + 2] == ">":
                buf.append(ch)  # a redirect (>&, &>), not a separator
            else:
                flush()
            i += 1
            continue
        buf.append(ch)
        i += 1

    if quote or in_sub:
        raise ParseError("unterminated quote or substitution")
    if heredocs:
        raise ParseError("unterminated heredoc")
    flush()
    return segs, i


def _argv(segment: str) -> Tuple[List[str], List[str], bool]:
    """(argv, env assignments, stdin redirected) for one segment.

    argv has assignments, redirects and keywords removed.
    """
    tokens = shlex.split(segment)
    out: List[str] = []
    env: List[str] = []
    stdin = False
    skip_next = False
    for tok in tokens:
        if skip_next:
            skip_next = False
            continue
        if _REDIRECT_OP.match(tok):
            stdin = stdin or "<" in tok
            skip_next = True
            continue
        if _REDIRECT_ATTACHED.match(tok):
            stdin = stdin or tok.lstrip("0123456789").startswith("<")
            continue
        if not out:
            if _ASSIGN.match(tok):
                env.append(tok.split("=", 1)[0].rstrip("+"))
                continue
            if tok in KEYWORDS_DROP:
                continue
            if tok in KEYWORDS_NO_COMMAND:
                return [], env, stdin
        out.append(tok)
    return out, env, stdin


def _package_name(spec: str) -> str:
    """`@scope/pkg@1.2` -> `pkg`; `jscpd@5` -> `jscpd`."""
    if spec.startswith("@"):
        spec = spec.split("/", 1)[-1]
    return spec.split("@", 1)[0]


def _looks_like_file(arg: str) -> bool:
    return "/" in arg or arg.endswith((".py", ".sh", ".js", ".mjs", ".cjs", ".ts"))


def _launcher(name: str, args: List[str], allowed: set, depth: int):
    """sh/bash/zsh: only `-c STRING` (validated) or a script path pass. (names, verdict, reason)"""
    for idx, arg in enumerate(args):
        if re.fullmatch(r"-[elxuvc]+", arg):
            if "c" in arg:
                if idx + 1 >= len(args):
                    return [], "block", f"{name} -c without a command"
                return analyze_command(args[idx + 1], allowed, depth + 1)
            continue
        if arg.startswith(("-", "+")):
            return [], "ask", f"{name} option {arg} is not validated"
        return [], "allow", ""  # a script path: runs, its contents out of reach
    return [], "ask", f"{name} with no script reads commands from stdin"


def _wrapped(runner: str, rest: List[str], allowed: set, depth: int, package: bool):
    """A command run through a runner (uv run, poetry run, pnpm exec, npx…)."""
    if not rest:
        return [], "ask", f"{runner} with no command"
    target = _package_name(rest[0]) if package else os.path.basename(rest[0])
    if not package and _looks_like_file(rest[0]):
        return [], "allow", ""
    if target not in allowed:
        return [], "ask", f"{runner} runs '{rest[0]}', which is not in the allowed commands list"
    return analyze_command(shlex.join([target] + rest[1:]), allowed, depth + 1)


def _after_options(args: List[str], valued: set) -> List[str]:
    """Drop leading options (and the values of `valued` ones); return the rest."""
    idx = 0
    while idx < len(args) and args[idx].startswith("-"):
        if args[idx] == "--":
            return args[idx + 1:]
        idx += 2 if args[idx] in valued else 1
    return args[idx:]


UV_VALUED = {"--with", "--with-requirements", "--with-editable", "--python", "-p",
             "--project", "--directory", "--env-file", "--extra", "--group",
             "--only-group", "--no-group", "--package", "--index", "--default-index",
             "--index-url", "--extra-index-url", "-w"}
GIT_VALUED = {"-C", "--git-dir", "--work-tree", "--namespace", "--super-prefix"}
DANGEROUS_ENV = re.compile(
    r"^(GIT_\w+|PAGER|\w+_PAGER|EDITOR|VISUAL|BASH_ENV|ENV|SHELLOPTS|BASHOPTS|PS4|"
    r"PROMPT_COMMAND|IFS|PATH|LD_\w+|DYLD_\w+|PYTHONSTARTUP|PYTHONPATH|PYTHONHOME|"
    r"NODE_OPTIONS|NODE_PATH|PERL5OPT|PERL5LIB|RUBYOPT|RUBYLIB|npm_config_\w+|NPM_CONFIG_\w+)$")
INFO_ONLY = {"--version", "-V", "--help", "-h", "-v"}


def _inline_code(name: str, args: List[str]) -> str:
    flags = INLINE_CODE_FLAGS[name]
    letters = "c" if name.startswith("python") else "ep"
    for arg in args:
        if not arg.startswith("-"):
            break  # the script: later flags are its own
        if (arg in flags or arg == "-" or arg.split("=", 1)[0] in flags
                or re.fullmatch(rf"-[A-Za-z]*[{letters}][A-Za-z]*", arg)):
            return f"{name} inline code cannot be validated"
    if name != "bun" and not any(not a.startswith("-") for a in args):
        if args and all(a in INFO_ONLY for a in args):
            return ""
        return f"{name} with no script reads code from stdin"
    return ""


def analyze_command(command: str, allowed: set, depth: int = 0) -> Tuple[List[str], str, str]:
    """Check every command that would run. Returns (names, verdict, reason).

    verdict is "allow", "ask" or "block". Where the scanner cannot be sure it
    fails closed: ask or block, never allow.
    """
    if depth > MAX_DEPTH:
        return [], "block", "Command nesting too deep to validate"
    try:
        segments, _ = _scan(command)
        parsed = [_argv(seg) for seg in segments]
    except ValueError as exc:
        return [], "block", f"Could not parse command for security validation ({exc})"

    names: List[str] = []
    asks: List[str] = []
    if "$'" in command:
        asks.append("ANSI-C $'…' quoting is not validated")

    def sub(result) -> bool:
        inner_names, verdict, reason = result
        names.extend(inner_names)
        if verdict == "ask":
            asks.append(reason)
        return verdict == "block"

    for argv, env, _stdin in parsed:
        for var in env:
            if DANGEROUS_ENV.match(var):
                asks.append(f"setting {var} can change what a command runs")
        if not argv:
            continue
        name = os.path.basename(argv[0])
        names.append(name)
        if name not in allowed:
            return names, "block", f"Command '{name}' is not in the allowed commands list"
        args = argv[1:]
        result = None

        if name in SHELL_LAUNCHERS:
            result = _launcher(name, args, allowed, depth)
        elif name in INLINE_CODE_FLAGS and _inline_code(name, args):
            asks.append(_inline_code(name, args))
        if name in PACKAGE_RUNNERS:
            result = _wrapped(name, _after_options(args, set()), allowed, depth, package=True)
        elif name == "npm" and args[:1] in (["exec"], ["x"]):
            if any(a in ("-c", "--call") or a.startswith("--call=") for a in args):
                asks.append("npm exec -c runs a shell command")
            else:
                result = _wrapped("npm exec", _after_options(args[1:], set()), allowed, depth, package=True)
        elif name == "pnpm" and args[:1] == ["dlx"]:
            result = _wrapped("pnpm dlx", _after_options(args[1:], set()), allowed, depth, package=True)
        elif name == "pnpm" and args[:1] == ["exec"]:
            result = _wrapped("pnpm exec", _after_options(args[1:], set()), allowed, depth, package=False)
        elif name == "bun" and args[:1] == ["x"]:
            result = _wrapped("bun x", _after_options(args[1:], set()), allowed, depth, package=True)
        elif name == "uv" and args[:1] == ["run"]:
            result = _wrapped("uv run", _after_options(args[1:], UV_VALUED), allowed, depth, package=False)
        elif name == "uv" and args[:2] == ["tool", "run"]:
            result = _wrapped("uv tool run", _after_options(args[2:], UV_VALUED), allowed, depth, package=True)
        elif name == "poetry" and args[:1] == ["run"]:
            result = _wrapped("poetry run", _after_options(args[1:], set()), allowed, depth, package=False)

        if name == "find":
            if "-delete" in args:
                asks.append("find -delete removes files")
            for idx, arg in enumerate(args):
                if arg in FIND_EXEC:
                    rest = args[idx + 1:]
                    end = next((k for k, a in enumerate(rest) if a in (";", "+")), len(rest))
                    inner = [a for a in rest[:end] if a != "{}"]
                    if not inner:
                        return names, "block", f"find {arg} without a command"
                    if sub(analyze_command(shlex.join(inner), allowed, depth + 1)):
                        return names, "block", "find -exec runs a blocked command"

        if name == "git":
            idx = 0
            while idx < len(args):
                arg = args[idx]
                if arg.startswith("--exec-path") or arg.startswith("--config-env"):
                    asks.append(f"git {arg.split('=', 1)[0]} can run a program")
                if arg == "-c" and idx + 1 < len(args):
                    key = args[idx + 1].split("=", 1)[0].lower()
                    if not key.startswith(SAFE_GIT_CONFIG):
                        asks.append(f"git -c {key} can run a program")
                    idx += 2
                    continue
                if arg in GIT_VALUED or arg == "--config-env":
                    idx += 2
                    continue
                if not arg.startswith("-"):
                    break  # the subcommand: later -c is the subcommand's flag
                idx += 1

        if result is not None and sub(result):
            return names, "block", result[2]

    if not names:
        return [], "block", "Could not parse command for security validation"
    return names, ("ask" if asks else "allow"), (asks[0] if asks else "")


def extract_commands(command_string: str) -> List[str]:
    """Names of every command that would run (kept for callers of the old API)."""
    return analyze_command(command_string, _ALL)[0]


class _AllowAll(set):
    def __contains__(self, item: object) -> bool:
        return True


_ALL = _AllowAll()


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
