"""S1: the bash damage-control allowlist must check every command that runs.

Only argv[0] of each extracted command used to be checked, so an allowed
launcher (`sh -c`, `python -c`, `node -e`), a command substitution, a newline,
`find -exec`/`-delete` or `git -c alias.x=!…` ran anything. The allow paths
Claude Code uses every day must keep working: the heredoc commit form, pipes,
`git -c user.name=…`, scripts run by file.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

DC = Path(__file__).resolve().parents[2] / "skills" / "damage-control"
HOOK = DC / "hooks" / "damage-control-python" / "bash-tool-damage-control.py"
CONFIG = yaml.safe_load((DC / "patterns.yaml").read_text(encoding="utf-8"))

_spec = importlib.util.spec_from_file_location("bash_dc", HOOK)
bash_dc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bash_dc)


def verdict(cmd: str) -> str:
    blocked, ask, _ = bash_dc.check_command(cmd, CONFIG)
    return "block" if blocked else "ask" if ask else "allow"


ALLOWED = [
    "ls -la",
    "git status",
    "git log --oneline | head -5",
    "git -c user.name=bot -c user.email=b@x commit -m fix",
    "git commit -m \"$(cat <<'EOF'\nfeat: thing\n\nbody\nEOF\n)\"",
    "python3 script.py --flag",
    "bash scripts/build.sh",
    "npm test && npm run lint",
    "pytest -q tests/",
    "(cd src && ls)",
    "cat > notes.txt <<'EOF'\nhello; shred this is just text\nEOF",
    "ls 2>&1 | head -3",
    "echo $((1 + 2))",
    "for f in *.py; do echo $f; done",
    "pytest -q > /dev/null 2>&1 && echo ok",
    "find . -name '*.py'",
    "find . -name '*.pyc' -exec ls {} \;",
    "npx vitest run",
    "echo 'literal $(not run) and `nor this`'",
]

BLOCKED = [
    "ls\nshred secrets.txt",                       # newline-separated second command
    "ls > $(shred x)",                             # command substitution
    "echo `shred x`",                              # backticks
    "bash -c 'shred x'",                           # sh -c launcher
    "sh -c \"ls; shred x\"",
    "find . -exec shred {} \;",                   # find -exec an unlisted command
    "git commit -m \"$(shred x)\"",
    "cat <<EOF\n$(shred x)\nEOF",                  # unquoted heredoc expands
    "(cd src; shred x)",                            # subshell
    "bash -c 'bash -c \"shred x\"'",               # nested launcher
]

ASK = [
    "find . -name '*.log' -delete",
    "git -c alias.x='!shred y' x",
    "git -c core.pager='shred z' log",
    "python3 -c 'import shutil; shutil.rmtree(\"x\")'",
    "python -c 'print(1)'",
    "node -e \"require('fs').rmSync('x',{recursive:true})\"",
    "npx some-unknown-package",
]


@pytest.mark.parametrize("cmd", ALLOWED)
def test_normal_commands_stay_allowed(cmd):
    assert verdict(cmd) == "allow", cmd


@pytest.mark.parametrize("cmd", BLOCKED)
def test_hidden_commands_are_checked_and_blocked(cmd):
    assert verdict(cmd) == "block", cmd


@pytest.mark.parametrize("cmd", ASK)
def test_unvalidatable_code_asks(cmd):
    assert verdict(cmd) == "ask", cmd


def test_existing_pattern_blocks_still_fire():
    assert verdict("rm -rf build") == "block"
    assert verdict("git push --force origin main") == "block"
    assert verdict("bash -c 'rm -rf /'") == "block"


def test_call_site_exit_codes():
    """The hook binary, not just the function: 2 blocks, 0 allows."""
    def run(cmd):
        return subprocess.run(
            [sys.executable, str(HOOK)],
            input=json.dumps({"tool_name": "Bash", "tool_input": {"command": cmd}}),
            text=True, capture_output=True,
            env={"PATH": "/usr/bin:/bin", "CLAUDE_PROJECT_DIR": "/nonexistent"},
        )
    assert run("ls\nshred x").returncode == 2
    assert run("git status").returncode == 0
    asked = run("python3 -c 'print(1)'")
    assert asked.returncode == 0 and '"ask"' in asked.stdout
