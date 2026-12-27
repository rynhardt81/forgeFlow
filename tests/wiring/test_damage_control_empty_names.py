"""T1068: a word that names nothing (`""`, `--opt=`) gets a verdict, not a crash.

Resolving one gives an empty list, and callers took its first item. A crash is
not exit 2, so without `onFailure: block` the whole command line ran unasked,
a read of a protected path after the empty name included.
"""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from test_damage_control_uniq_output import DC, repo, verdict  # noqa: F401  (repo is a fixture)

HOOK = DC / "hooks" / "damage-control-python" / "bash-tool-damage-control.py"


@pytest.mark.parametrize("cmd", [
    "rg --pre=", "rg --pre= foo .", 'rg foo ""', "rg --hidden foo ''", "rg foo --*=",
    'grep -r foo ""', "grep -r --label= foo", "grep --bogus= foo .",
    'sed -n 1p in.txt > ""', "sed -n 1p in.txt > --x=", 'git diff --no-index "" src', "git -C --x= diff /tmp",
    'rm ""', 'rm "" in.txt', 'mv "" src',
])
def test_an_empty_name_asks(repo, cmd):  # noqa: F811
    assert verdict(cmd) == "ask"


@pytest.mark.parametrize("cmd", ['pkill " "', 'pkill -f " "', 'rmdir ""', 'rm ""; cat ~/.ssh/id_rsa', 'rg foo "" && cat .env'])
def test_what_blocks_beside_an_empty_name_still_blocks(repo, cmd):  # noqa: F811
    assert verdict(cmd) == "block"


@pytest.mark.parametrize("cmd", ["rg foo src", "grep -r foo src", 'grep "" in.txt', 'rg "" src', "git diff --stat= src",
                                 "sed -n 1p in.txt > src/a.txt"])
def test_routine_commands_still_run_unasked(repo, cmd):  # noqa: F811
    assert verdict(cmd) == "allow"


@pytest.mark.parametrize("cmd", ['rm ""', 'rm "" in.txt', 'mv "" src'])
def test_an_empty_name_asks_when_the_project_root_is_the_disk(repo, monkeypatch, cmd):  # noqa: F811
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", "/")
    assert verdict(cmd) == "ask"


@pytest.mark.parametrize("envelope", [json.dumps({"tool_name": "Bash", "tool_input": None}), "{", "", "[]"])
def test_a_crash_blocks_the_command(repo, envelope):  # noqa: F811
    proc = subprocess.run([sys.executable, str(HOOK)], input=envelope, capture_output=True, text=True, cwd=repo)
    assert proc.returncode == 2
    assert "crashed" in proc.stderr
