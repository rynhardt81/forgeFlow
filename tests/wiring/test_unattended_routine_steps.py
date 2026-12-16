"""T1017: the shipped settings keep an unattended build from asking the owner
on routine steps, and keep the agent away from what only the owner decides."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SETTINGS = json.loads((ROOT / "hooks" / "settings.json").read_text(encoding="utf-8"))
PERMS = SETTINGS["permissions"]


def test_the_agent_cannot_edit_the_stage_file():
    """Edit rules cover every built-in file-editing tool (Write has no rule of
    its own: it errors in the CLI); `/` anchors at the project root."""
    assert "Edit(/.claude/project-stage)" in PERMS["deny"]
    assert not any(r.startswith(("Edit(.claude/**", "Edit(/.claude/**")) for r in PERMS["allow"])


def test_the_review_set_writes_greenfield_hard_floors_as_two_way():
    """forge merge refuses `**Door:** one-way` in every stage, so the docs that
    tell /create-pr which door to write must carve greenfield out, or a
    greenfield migration PR still waits for the owner."""
    gates = (ROOT / "skills" / "create-pr" / "GATES.md").read_text(encoding="utf-8")
    templates = (ROOT / "skills" / "create-pr" / "TEMPLATES.md").read_text(encoding="utf-8")
    assert "A greenfield project is two-way for the hard floors." in gates
    assert "greenfield project: tier 2" in gates and "greenfield project: tier 2" in templates
    assert "write two-way for them" in templates


def test_rm_still_asks():
    assert "Bash(rm *)" in PERMS["ask"]


# --- the installers carry all four parts into a consumer -------------------

INSTALL = ROOT / "scripts" / "install" / "install.sh"
NEW_FILES = ["hooks/forge/script-edit-guard.py", "hooks/forge/ticket-branch-guard.py",
             "scripts/forge/forge.py", "scripts/forge/merge_tier.py",
             # T1018: the push gate's chain and --head forms, damage-control's --head,
             # the announce and Read-tool docs
             "skills/damage-control/hooks/damage-control-python/bash-tool-damage-control.py",
             "skills/create-pr/SKILL.md", "skills/run-epic/LOOP.md", "skills/run-epic/GUARDRAILS.md",
             "skills/run-epic/AUTONOMY.md", "rules/coding-style.md", "CLAUDE.md",
             # T1022: the replay tool and the plan riding the first ticket's PR
             "scripts/forge/replay_hooks.py", "skills/new-project/SKILL.md"]


def _install(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(INSTALL), *args], cwd=ROOT, text=True, capture_output=True,
                          timeout=300, env={**os.environ, "WIZARD_NO_OPEN": "1"})


@pytest.mark.skipif(shutil.which("rsync") is None, reason="installer needs rsync")
def test_refresh_carries_all_four_into_an_existing_consumer(tmp_path):
    proj = tmp_path / "proj"
    proj.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=proj, check=True)
    first = _install("--mode", "full", "--yes", str(proj))
    assert first.returncode == 0, first.stdout[-2000:] + first.stderr[-2000:]
    # An existing consumer: wiring from before T1017, its own rules, the owner's stage.
    settings_path = proj / ".claude" / "settings.json"
    old = json.loads(settings_path.read_text())
    for m in old["hooks"]["PreToolUse"]:
        m["hooks"] = [h for h in m["hooks"] if "script-edit-guard" not in h["command"]]
    old["permissions"]["deny"].remove("Edit(/.claude/project-stage)")
    old["permissions"]["allow"].append("Bash(bun test *)")
    settings_path.write_text(json.dumps(old, indent=2))
    (proj / ".claude" / "project-stage").write_text("greenfield\n")

    refresh = _install("--mode", "refresh", "--yes", "--no-backup", str(proj))
    assert refresh.returncode == 0, refresh.stdout[-2000:] + refresh.stderr[-2000:]

    after = json.loads(settings_path.read_text())
    cmds = [h["command"] for m in after["hooks"]["PreToolUse"] for h in m["hooks"]]
    assert sum("script-edit-guard.py" in c for c in cmds) == 1
    assert "Edit(/.claude/project-stage)" in after["permissions"]["deny"]
    assert "Bash(rm *)" in after["permissions"]["ask"]
    assert "Bash(bun test *)" in after["permissions"]["allow"]          # the consumer's own rule
    assert (proj / ".claude" / "project-stage").read_text() == "greenfield\n"  # the owner's stage
    for f in NEW_FILES:
        assert (proj / ".claude" / f).read_bytes() == (ROOT / f).read_bytes(), f
    (proj / ".next").mkdir()
    clean = subprocess.run([sys.executable, ".claude/scripts/forge/forge.py", "clean"], cwd=proj,
                           capture_output=True, text=True, env={**os.environ, "CLAUDE_PROJECT_DIR": str(proj)})
    assert clean.returncode == 0 and not (proj / ".next").exists(), clean.stderr
    # T1018: the installed CLI deletes an untracked probe and refuses a tracked file.
    (proj / "probe.test.ts").write_text("x")
    run = [sys.executable, ".claude/scripts/forge/forge.py", "clean", "--scratch"]
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(proj)}
    probe = subprocess.run([*run, "probe.test.ts"], cwd=proj, capture_output=True, text=True, env=env)
    assert probe.returncode == 0 and not (proj / "probe.test.ts").exists(), probe.stderr
    (proj / "app.ts").write_text("x")  # a code file at the root, so only git can refuse it
    subprocess.run(["git", "add", "app.ts"], cwd=proj, check=True)
    kept = subprocess.run([*run, "app.ts"], cwd=proj, capture_output=True, text=True, env=env)
    assert kept.returncode == 1 and "tracked" in kept.stderr and (proj / "app.ts").exists()


def test_install_ps1_copies_every_new_file():
    """install.ps1 copies every framework file outside $excludePaths; none of
    T1017's files may fall under one (its settings merge is pinned equal to
    install.sh's by test_install_ps1_merge_mirror.py)."""
    text = (ROOT / "scripts" / "install" / "install.ps1").read_text(encoding="utf-8")
    block = re.search(r"\$excludePaths = @\((.*?)\n    \)", text, re.DOTALL).group(1)
    excludes = [e.replace("\\", "/") for e in re.findall(r"'([^']+)'", block)]
    for f in NEW_FILES:
        parts = f.split("/")
        assert not any(e in parts or f == e or f.startswith(e + "/") for e in excludes), (f, excludes)
