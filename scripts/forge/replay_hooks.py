#!/usr/bin/env python3
"""Replay a Claude Code transcript's Bash commands through the hooks and permission rules (T1022).

    python3 .claude/scripts/forge/replay_hooks.py <transcript.jsonl>... [--settings F]... [--cwd DIR] [--counts]

Reads every Bash tool call in the transcripts (`~/.claude/projects/<project>/<session>.jsonl`)
and, for each, finds what would make Claude Code stop and ask (or refuse): every PreToolUse
hook the settings wire for Bash, sent the call as Claude Code sends it, and every
`permissions.ask` / `permissions.deny` rule for Bash, matched as Claude Code matches it (any
subcommand of a chain, inside `$( )` and subshells too, after `timeout`/`nice`/`nohup`-style
wrappers and leading `VAR=value` assignments). It lists each ask or deny with what caused it.
Count an unattended run's prompts with it: a prompt the owner approved within seconds leaves
no other trace. `--counts` prints only the totals by cause, never a command.

Limits: it replays against the repo as it is now (branches, worktrees, origin), not as it
was when the command ran, so a verdict that depends on branch state can differ; run it with
`--cwd` on a sandbox repo when the original folder is gone or must not be touched. Allow
rules and auto mode's own check are not replayed. Settings default to the project's
.claude/settings.json and settings.local.json, else the framework's hooks/settings.json.
It never runs a command of the transcript, only the hooks.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

FRAMEWORK = Path(__file__).resolve().parents[2]  # .claude/ when installed, the repo in the source tree


def bash_calls(transcript: Path):
    """(timestamp, cwd, command) for every Bash tool call, in order."""
    for line in transcript.read_text(encoding="utf-8").splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if not isinstance(entry, dict) or entry.get("type") != "assistant":
            continue
        for block in (entry.get("message") or {}).get("content") or []:
            if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("name") == "Bash":
                command = (block.get("input") or {}).get("command")
                if isinstance(command, str):
                    yield entry.get("timestamp", ""), entry.get("cwd", ""), command


# --- permission rules, matched the way Claude Code documents it -------------------------

def subcommands(command: str) -> list[str]:
    """The simple commands Claude Code checks ask/deny rules against: split on `&&`, `||`,
    `;`, `|`, `|&`, `&` and newlines outside quotes, with the insides of `$( )`, backticks
    and `( )` as commands of their own, and heredoc bodies left out (they are data)."""
    out: list[str] = []
    cur: list[str] = []
    levels = [["", ""]]  # per nesting level: [closer, quote]
    pending: list[tuple[str, bool]] = []  # heredoc delimiters waiting for the next newline
    i = 0

    def cut() -> None:
        text = "".join(cur).strip()
        cur.clear()
        if text:
            out.append(text)

    while i < len(command):
        closer, quote = levels[-1]
        ch, two = command[i], command[i:i + 2]
        if quote == "'":
            cur.append(ch)
            if ch == "'":
                levels[-1][1] = ""
            i += 1
            continue
        if ch == "\\":
            cur.append(command[i:i + 2])
            i += 2
            continue
        if two == "$(" or (ch == "`" and closer != "`"):
            cut()
            levels.append([")" if two == "$(" else "`", ""])
            i += 2 if two == "$(" else 1
            continue
        if ch == closer and len(levels) > 1 and (quote == "" or closer == "`"):
            cut()
            levels.pop()
            i += 1
            continue
        if quote == '"':
            cur.append(ch)
            if ch == '"':
                levels[-1][1] = ""
            i += 1
            continue
        if ch in "'\"":
            levels[-1][1] = ch
            cur.append(ch)
            i += 1
            continue
        if ch == "(":
            cut()
            levels.append([")", ""])
            i += 1
            continue
        if two == "<<" and command[i + 2:i + 3] != "<":
            m = re.match(r"<<(-?)[ \t]*(['\"]?)([A-Za-z0-9_.-]+)\2(?=[\s;&|<>()]|$)", command[i:])
            if m:  # (`<<'EOF'X` is not matched: bash's delimiter is EOFX, so nothing is skipped)
                pending.append((m.group(3), m.group(1) == "-", bool(m.group(2))))
                cur.append(m.group(0))
                i += m.end()
                continue
        if two in ("&&", "||", "|&"):
            cut()
            i += 2
            continue
        if ch == "&" and (command[i - 1:i] in "<>" and i > 0 or command[i + 1:i + 2] == ">"):
            cur.append(ch)  # 2>&1, >&2, &>file: a redirection
            i += 1
            continue
        if ch in ";|&\n":
            cut()
            i += 1
            if ch == "\n":
                while pending:  # skip each heredoc body up to its delimiter line
                    delim, tabs, quoted = pending.pop(0)
                    body = []
                    while i < len(command):
                        end = command.find("\n", i)
                        line = command[i:] if end < 0 else command[i:end]
                        i = len(command) if end < 0 else end + 1
                        if (line.lstrip("\t") if tabs else line) == delim:
                            break
                        body.append(line)
                    if not quoted:  # an unquoted body expands: its $( ) and backticks run
                        for inner in re.findall(r"\$\(([^()]*)\)|`([^`]*)`", "\n".join(body)):
                            out.extend(subcommands(inner[0] or inner[1]))
            continue
        cur.append(ch)
        i += 1
    cut()
    return out


_KEYWORDS = {"!", "{", "}", "if", "then", "else", "elif", "fi", "do", "done", "while", "until"}
_WRAPPERS = re.compile(
    r"(?:timeout(?:\s+(?:-[sk]\s+\S+|--(?:signal|kill-after)\s+\S+|-\S+))*\s+\S+"
    r"|time(?:\s+-p)?|nice(?:\s+(?:-n\s+\S+|--adjustment\s+\S+|-\S+))*|nohup"
    r"|stdbuf(?:\s+(?:-[ioe]\s+\S+|-\S+))*|command(?:\s+-p)*(?!\s+-[vV])|builtin|noglob|xargs(?!\s+-))\s+")
_ASSIGN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=(?:\"[^\"]*\"|'[^']*'|[^\s'\"])*\s+")


def _bare(sub: str) -> str:
    """The command as ask/deny rules see it: control words, assignments and wrappers gone."""
    prev = None
    while prev != sub:
        prev = sub
        first, _, rest = sub.partition(" ")
        if first in _KEYWORDS:
            sub = rest.strip()
        sub = _ASSIGN.sub("", sub, count=1) if _ASSIGN.match(sub) else sub
        m = _WRAPPERS.match(sub)
        sub = sub[m.end():] if m else sub
    return sub


def rule_matches(rule: str, sub: str) -> bool:
    """One `Bash(...)` rule against one subcommand: `*` stands for any text; a trailing ` *`
    (the only `*`) also matches the bare command; `:*` at the end means ` *`."""
    m = re.fullmatch(r"Bash(?:\((.*)\))?", rule.strip(), re.DOTALL)
    if not m:
        return False
    pattern = m.group(1)
    if pattern in (None, "", "*"):
        return True
    if pattern.endswith(":*"):
        pattern = pattern[:-2] + " *"
    regex = ".*".join(re.escape(part) for part in pattern.split("*"))
    if re.fullmatch(regex, sub, re.DOTALL):
        return True
    return pattern.endswith(" *") and pattern.count("*") == 1 and sub == pattern[:-2]


def rule_verdicts(command: str, rules: dict[str, list[str]]) -> list[tuple[str, str]]:
    """(decision, "rule <rule>") for each ask or deny rule some subcommand matches."""
    subs = [_bare(s) for s in subcommands(command)]
    return [(kind, f"rule {rule}") for kind in ("deny", "ask") for rule in rules.get(kind, [])
            if any(rule_matches(rule, s) for s in subs)]


# --- hooks ------------------------------------------------------------------------------

def load(settings: list[Path]) -> tuple[list[dict], dict[str, list[str]]]:
    """The PreToolUse hooks whose matcher covers Bash, and the Bash ask/deny rules."""
    hooks: list[dict] = []
    rules: dict[str, list[str]] = {"ask": [], "deny": []}
    for path in settings:
        data = json.loads(path.read_text(encoding="utf-8"))
        for group in data.get("hooks", {}).get("PreToolUse", []):
            matcher = group.get("matcher") or "*"
            if matcher == "*" or re.fullmatch(matcher, "Bash"):
                hooks += [h for h in group.get("hooks", []) if h.get("type") == "command"]
        for kind in rules:
            rules[kind] += [r for r in (data.get("permissions") or {}).get(kind, []) if r.startswith("Bash")]
    return hooks, rules


def run_hook(hook: dict, command: str, cwd: str, project: str) -> tuple[str, str] | None:
    """(decision, reason), or None when the hook leaves the call to the permission rules."""
    script = hook["command"].replace("$CLAUDE_PROJECT_DIR/.claude/", f"{FRAMEWORK}/")
    envelope = {"session_id": "replay", "hook_event_name": "PreToolUse", "tool_name": "Bash",
                "tool_input": {"command": command}, "cwd": cwd}
    try:
        done = subprocess.run(["bash", "-c", script], input=json.dumps(envelope), capture_output=True,
                              text=True, cwd=cwd if os.path.isdir(cwd) else project,
                              env={**os.environ, "CLAUDE_PROJECT_DIR": project},
                              timeout=hook.get("timeout", 60))
    except subprocess.TimeoutExpired:
        return "error", "hook timed out"
    if done.returncode == 2:
        return "deny", done.stderr.strip()
    if done.returncode != 0:
        return "error", f"exit {done.returncode}: {done.stderr.strip()[:200]}"
    try:
        out = json.loads(done.stdout).get("hookSpecificOutput") or {}
    except ValueError:
        return None
    decision = out.get("permissionDecision")
    return (decision, out.get("permissionDecisionReason", "")) if decision in ("ask", "deny") else None


def judge(command: str, cwd: str, project: str, hooks: list[dict], rules: dict) -> list[dict]:
    """Every ask or deny for one command: {"decision", "cause", "reason"}."""
    found = [{"decision": d, "cause": c, "reason": ""} for d, c in rule_verdicts(command, rules)]
    for hook in hooks:
        verdict = run_hook(hook, command, cwd, project)
        if verdict:
            name = re.search(r"[\w.-]+\.py", hook["command"])
            found.append({"decision": verdict[0], "cause": f"hook {name.group(0) if name else hook['command']}",
                          "reason": verdict[1]})
    return found


def replay(transcripts: list[Path], settings: list[Path], cwd: str | None = None,
           project: str | None = None, workers: int = 8) -> tuple[int, list[dict]]:
    """(commands replayed, one record per command that asked or was denied)."""
    hooks, rules = load(settings)
    calls = [c for t in transcripts for c in bash_calls(t)]

    def one(item):
        n, (stamp, here, command) = item
        here = cwd or here or os.getcwd()
        verdicts = judge(command, here, project or here, hooks, rules)
        return {"n": n, "timestamp": stamp, "command": command, "verdicts": verdicts} if verdicts else None

    with ThreadPoolExecutor(workers) as pool:
        records = [r for r in pool.map(one, enumerate(calls, 1)) if r]
    return len(calls), records


def cause_label(v: dict) -> str:
    """The cause without anything taken from the command (`--counts` must not quote it)."""
    reason = re.sub(r"\s*\([^)]*\)", "", v["reason"]).strip()
    return f"{v['decision']}: {v['cause']}" + (f": {reason[:120]}" if reason and v["cause"].startswith("hook") else "")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("transcripts", type=Path, nargs="+")
    parser.add_argument("--settings", type=Path, action="append", help="settings file (repeatable)")
    parser.add_argument("--cwd", help="run every command's hooks from this folder (default: the transcript's cwd)")
    parser.add_argument("--project-dir", help="CLAUDE_PROJECT_DIR for the hooks (default: --cwd, else here)")
    parser.add_argument("--counts", action="store_true", help="print only totals by cause, never a command")
    args = parser.parse_args()
    project = Path(args.project_dir or args.cwd or Path.cwd())
    settings = args.settings or [p for p in (project / ".claude/settings.json", project / ".claude/settings.local.json")
                                 if p.is_file()] or [FRAMEWORK / "hooks/settings.json"]
    total, records = replay(args.transcripts, settings, args.cwd, str(project))
    if not args.counts:
        for r in records:
            first = r["command"].splitlines()[0] if r["command"] else ""
            print(f"#{r['n']:<5} {r['timestamp'][11:19]}  {first[:120]}")
            for v in r["verdicts"]:
                print(f"       {v['decision'].upper():5} {v['cause']}" + (f": {v['reason'][:200]}" if v["reason"] else ""))
    by_cause = Counter(cause_label(v) for r in records for v in r["verdicts"])
    denied = sum(any(v["decision"] == "deny" for v in r["verdicts"]) for r in records)
    print(f"\n{total} Bash commands replayed; {len(records)} would stop ({denied} denied, "
          f"{len(records) - denied} ask). Settings: {', '.join(str(s) for s in settings)}")
    for cause, n in by_cause.most_common():
        print(f"{n:6}  {cause}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
