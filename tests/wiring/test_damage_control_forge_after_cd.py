"""T1036: damage-control lets the forge CLI run after `cd <project root>` or
`cd <a worktree of the project>`, as the push gate does (T1024, T1035).

The forge CLI is trusted only where its `.claude/scripts/` is tracked and
unchanged; in a worktree that tree must also be the root's committed one (a
branch may carry an edited forge CLI). Any other cd, a write before it, or a
differing forge CLI still asks.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

import test_damage_control_push_gate_agree as agree
import test_unattended_round_4 as r4

dc, CONFIG = agree.dc, agree.CONFIG
FORGE = "python3 .claude/scripts/forge/forge.py task ls --json"


@pytest.fixture
def repo(tmp_path, monkeypatch):
    work, scratch = r4.sandbox(tmp_path, [agree.BRANCH])
    forge = work / ".claude" / "scripts" / "forge" / "forge.py"
    forge.parent.mkdir(parents=True)
    forge.write_text("print('forge')\n")
    r4.git(work, "add", "-A")
    r4.git(work, "commit", "-q", "-m", "forge")
    wt = scratch / "t1"
    subprocess.run(["git", "worktree", "add", "-q", "--detach", str(wt), "main"], cwd=work, check=True,
                   capture_output=True)
    monkeypatch.chdir(work)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(work))
    return work, Path(os.path.realpath(wt))


def verdict(cmd: str, cwd: Path | None = None) -> str:
    if cwd:
        os.chdir(cwd)
    blocked, ask, _ = dc.check_command(cmd, CONFIG)
    return "block" if blocked else "ask" if ask else "allow"


def test_forge_after_cd_to_the_root_or_a_worktree_passes_both_hooks(repo):
    work, wt = repo
    for cmd in (f"cd {work} && {FORGE}", f"cd {wt} && {FORGE}", f"cd {wt}/ ; {FORGE}",
                f"cd {wt} && git status && {FORGE}"):
        assert verdict(cmd) == "allow", cmd
        assert r4.guard.decide(cmd, cwd=str(work), root=str(work)) is None, cmd


def test_forge_with_the_shell_already_in_a_worktree(repo):
    _, wt = repo
    assert verdict(FORGE, cwd=wt) == "allow"


@pytest.mark.parametrize("cmd", [
    "cd {other} && {forge}",                   # not a worktree of this repo
    "cd {wt} && cd {other} && {forge}",        # a second cd away
    "cd {wt}/. && {forge}",                    # not the literal path
    "cd {wt} && echo x > f && {forge}",        # a write before it
    "cd {wt} && bun run test",                 # other routine steps are unchanged
])
def test_other_shapes_still_ask(repo, tmp_path, cmd):
    _, wt = repo
    other = tmp_path / "elsewhere"
    other.mkdir()
    assert verdict(cmd.format(wt=wt, other=os.path.realpath(other), forge=FORGE)) == "ask", cmd


@pytest.mark.parametrize("change", ["edited", "committed", "untracked", "skip-worktree", "assume-unchanged"])
def test_a_worktree_whose_forge_cli_differs_from_the_roots_asks(repo, change):
    _, wt = repo
    forge = wt / ".claude" / "scripts" / "forge" / "forge.py"
    if change == "untracked":
        (forge.parent / "sitecustomize.py").write_text("x = 1\n")
    else:
        if change in ("skip-worktree", "assume-unchanged"):
            r4.git(wt, "update-index", f"--{change}", ".claude/scripts/forge/forge.py")
        forge.write_text("print('other')\n")
        if change == "committed":
            r4.git(wt, "commit", "-q", "-am", "other forge")
    assert verdict(f"cd {wt} && {FORGE}") == "ask", change
    assert verdict(FORGE, cwd=wt) == "ask", change


def test_a_skip_worktree_edit_at_the_root_asks_too(repo):
    work, _ = repo
    r4.git(work, "update-index", "--skip-worktree", ".claude/scripts/forge/forge.py")
    (work / ".claude" / "scripts" / "forge" / "forge.py").write_text("print('other')\n")
    assert verdict(FORGE) == "ask"


def test_a_removed_worktree_asks(repo):
    _, wt = repo
    shutil.rmtree(wt)
    wt.mkdir()
    assert verdict(f"cd {wt} && {FORGE}") == "ask"


def test_forge_docker_label_and_clean_pass(repo):
    # T1034: the CLAUDE.md rule asks for `forge docker label` before any
    # test container; an unattended run must not stop on it.
    for sub in ("docker label T7", "docker clean T7"):
        assert verdict(f"python3 .claude/scripts/forge/forge.py {sub}") == "allow", sub
