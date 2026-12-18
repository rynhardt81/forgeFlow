"""T1023: damage-control and the push gate agree on the two shapes T1022 allowed.

`cd <a worktree of this repo> && <allowed push>` and `git config forge.<key>
<value>` pass the push gate. In a project that also wires damage-control
(opt-in) they used to ask there. One difference is deliberate: a
forge.check.* value is a command the Stop hook runs at every turn end, so
damage-control still asks to set one.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
from pathlib import Path

import pytest
import yaml

import test_unattended_round_4 as r4

DC = Path(__file__).resolve().parents[2] / "skills" / "damage-control"
_spec = importlib.util.spec_from_file_location("bash_dc_agree", DC / "hooks" / "damage-control-python" / "bash-tool-damage-control.py")
dc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dc)
CONFIG = yaml.safe_load((DC / "patterns.yaml").read_text(encoding="utf-8"))
BRANCH = "feature/T001-staff-sign-in-scaffold-and-ci"


@pytest.fixture
def repo(tmp_path, monkeypatch):
    work, scratch = r4.sandbox(tmp_path, [BRANCH])
    wt = scratch / "t1"
    subprocess.run(["git", "worktree", "add", "-q", str(wt), BRANCH], cwd=work, check=True, capture_output=True)
    monkeypatch.chdir(work)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(work))
    return work, Path(os.path.realpath(wt))


def both(cmd: str, work: Path) -> tuple[str | None, str]:
    gate = r4.guard.decide(cmd, cwd=str(work), root=str(work))
    blocked, ask, _ = dc.check_command(cmd, CONFIG)
    return gate, "block" if blocked else "ask" if ask else "allow"


def test_cd_to_the_repos_own_worktree_then_push_passes_both(repo):
    work, wt = repo
    gate, verdict = both(f"cd {wt} && git push -u origin {BRANCH}", work)
    assert gate in (None, "allow") and verdict == "allow", (gate, verdict)


@pytest.mark.parametrize("cmd", ["git config --get forge.check.test", "git config forge.mergeMethod"])
def test_reading_a_forge_setting_passes_both(repo, cmd):
    work, _ = repo
    gate, verdict = both(cmd, work)
    assert gate in (None, "allow") and verdict == "allow", (cmd, gate, verdict)


@pytest.mark.parametrize("cmd", ["git config forge.check.test 'bun test'", "git config forge.mergeMethod merge"])
def test_setting_one_is_the_documented_difference(repo, cmd):
    """The push gate allows these; damage-control asks: a check value runs at
    every Stop, and other keys steer the gates (T1003: reads only here)."""
    work, _ = repo
    assert both(cmd, work) == (None, "ask"), cmd


@pytest.mark.parametrize("cmd", [
    "cd /tmp && git push",                                  # anywhere but this repo's worktree
    "git config user.email x",                              # not a forge setting
    "git config forge.mergeMethod '$(id)'",                 # not a plain value
])
def test_anti_criteria_never_pass_damage_control(repo, cmd):
    work, _ = repo
    assert both(cmd, work)[1] != "allow", cmd


def test_a_path_to_the_worktree_spelled_with_dots_asks(repo):
    work, wt = repo
    assert both(f"cd {wt}/../{wt.name} && git status", work)[1] == "ask"


def test_another_repos_root_is_not_a_worktree_of_this_one(repo, tmp_path):
    work, _ = repo
    other = tmp_path / "other"
    subprocess.run(["git", "init", "-q", str(other)], check=True)
    assert both(f"cd {os.path.realpath(other)} && git status", work)[1] == "ask"



def test_a_link_to_the_worktree_is_not_taken_on_trust(repo, tmp_path):
    work, wt = repo
    link = tmp_path / "wt-link"
    link.symlink_to(wt)
    assert both(f"cd {os.path.realpath(tmp_path)}/wt-link && git status", work)[1] == "ask"
