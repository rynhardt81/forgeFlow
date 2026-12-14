"""T977: hooks/forge/ticket-branch-guard.py — the push gate for unattended runs.

Permission rules are prefix globs, and git accepts abbreviated long options,
so `Bash(git push origin feature/*)` also matched `... feature/x --mirr`
(= --mirror, which pushes main). The hook tokenizes instead: it approves only
`git push [-u|--set-upstream] origin <feature|fix>/<name>` and
`git checkout -b | git switch -c <feature|fix>/<name>` as the whole command,
asks for every other git push, and says nothing otherwise. Settings ask/deny
rules still apply over its allow (https://code.claude.com/docs/en/hooks).
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[2] / "hooks" / "forge" / "ticket-branch-guard.py"


def decide(cmd: str) -> str:
    proc = subprocess.run(
        [sys.executable, str(HOOK)],
        input=json.dumps({"tool_name": "Bash", "tool_input": {"command": cmd}}),
        text=True, capture_output=True, timeout=10,
    )
    assert proc.returncode == 0, proc.stderr
    if not proc.stdout.strip():
        return "none"
    return json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"]


@pytest.mark.parametrize("cmd", [
    "git push -u origin feature/T101-login",
    "git push --set-upstream origin fix/T102-null-total",
    "git push origin feature/T101-login",
    "git checkout -b feature/T101-login",
    "git switch -c fix/T7.2_x",
])
def test_ticket_branch_steps_are_allowed(cmd):
    assert decide(cmd) == "allow", cmd


@pytest.mark.parametrize("cmd", [
    "git push",
    "git push origin main",
    "git push origin HEAD",
    "git push -u origin feature/x main",
    "git push -u origin feature/x:main",
    "git push -u origin +feature/x",
    "git push origin feature/x --mirr",
    "git push origin feature/x --forc",
    "git push origin feature/x --al",
    "git push origin feature/x -f",
    "git push origin feature/x --delete",
    "git push origin feature/../main",
    "git push origin feature/x\ngit push origin main",
    "git -C . push origin feature/x",
    "git -c push.default=current push",
    "git push upstream feature/x",
    "git push origin release/x",
    'git commit -m x && git push origin feature/x',
    "git push origin feature/$(echo main)",
    "git push origin 'feature/x' ; true",
])
def test_every_other_push_asks(cmd):
    assert decide(cmd) == "ask", cmd


@pytest.mark.parametrize("cmd", [
    "git checkout -b feature/x main",        # start point: no decision, rules apply
    "git checkout -b release/x",
    "git status",
    "ls -la",
    "echo git push",
])
def test_anything_else_gets_no_decision(cmd):
    assert decide(cmd) == "none", cmd


def test_garbage_input_gets_no_decision():
    proc = subprocess.run([sys.executable, str(HOOK)], input="not json", text=True,
                          capture_output=True, timeout=10)
    assert proc.returncode == 0 and proc.stdout == ""
