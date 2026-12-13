"""PreToolUse guard: a git command that skips the repo's hooks is blocked, not just discouraged."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
HOOK = ROOT / "hooks" / "forge" / "no-verify-guard.py"


def _run(command: str) -> subprocess.CompletedProcess:
    env = {"tool_name": "Bash", "tool_input": {"command": command}}
    return subprocess.run([sys.executable, str(HOOK)], input=json.dumps(env), capture_output=True, text=True, timeout=10)


@pytest.mark.parametrize("cmd", [
    'git commit --no-verify -m "red test"',
    'git commit -m "x" --no-verify',
    "git push --no-verify origin main",
    'git commit -n -m "x"',
    'git commit -anm "x"',
    'bun test && git commit -qn -m "x"',
    "git -c core.hooksPath=/dev/null commit -m x",
    'git commit --no-ver -m "x"',
    'git commit -m x;git push --no-verify',
    "bash -c 'git commit --no-verify -m x'",
    "GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=core.hooksPath GIT_CONFIG_VALUE_0=/x git commit -m x",
])
def test_bypasses_are_blocked(cmd):
    r = _run(cmd)
    assert r.returncode == 2 and "Blocked" in r.stderr


@pytest.mark.parametrize("cmd", [
    'git commit -m "fix -n flag parsing"',
    'git commit -am "x"',
    "git push -n origin main",
    "git status",
    "bun test",
])
def test_normal_commands_pass(cmd):
    assert _run(cmd).returncode == 0


def test_wired_as_pretooluse_bash():
    settings = json.loads((ROOT / "hooks" / "settings.json").read_text())
    pre = settings["hooks"]["PreToolUse"]
    assert any(m.get("matcher") == "Bash" and any("no-verify-guard.py" in h["command"] for h in m["hooks"]) for m in pre)


def _raw(stdin: str) -> int:
    return subprocess.run([sys.executable, str(HOOK)], input=stdin, capture_output=True, text=True, timeout=10).returncode


def test_unreadable_envelope_blocks():
    assert _raw("{not json") == 2
    assert _raw('{"tool_name": "Bash", "tool_input": {}}') == 2


def test_large_command_is_read_in_full():
    big = "echo " + "x" * 300_000 + " && git commit --no-verify -m x"
    assert _run(big).returncode == 2


def test_idle_pipe_returns_promptly_and_allows():
    import os
    import time
    r, w = os.pipe()
    try:
        start = time.monotonic()
        p = subprocess.run([sys.executable, str(HOOK)], stdin=r, capture_output=True, timeout=10)
        assert p.returncode == 0 and time.monotonic() - start < 5
    finally:
        os.close(r)
        os.close(w)


def test_partial_envelope_without_eof_blocks():
    import os
    r, w = os.pipe()
    try:
        os.write(w, b'{"tool_name": "Bash", "tool_input": {"command": "git com')
        p = subprocess.run([sys.executable, str(HOOK)], stdin=r, capture_output=True, timeout=10)
        assert p.returncode == 2
    finally:
        os.close(r)
        os.close(w)
