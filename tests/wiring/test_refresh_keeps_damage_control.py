"""T995: a framework refresh keeps /damage-control's hooks wired.

The settings merge treated every hook under `.claude/hooks/` as framework
territory: it stripped them and re-added only what the framework template
ships. /damage-control installs into `.claude/hooks/damage-control/` and wires
itself into `.claude/settings.json`, so every refresh silently disarmed it.
A hook is framework-owned only in a `.claude/hooks/` folder the template wires.

Runs the real merge block from install.sh, and the real installer end to end.
"""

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
INSTALL = ROOT / "scripts" / "install" / "install.sh"
FRAMEWORK = json.loads((ROOT / "hooks" / "settings.json").read_text(encoding="utf-8"))
DC_HOOKS = ROOT / "skills" / "damage-control" / "hooks" / "damage-control-python"
DC_TEMPLATE = json.loads((DC_HOOKS / "settings-template.json").read_text(encoding="utf-8"))
DC_COMMANDS = {h["command"] for m in DC_TEMPLATE["hooks"]["PreToolUse"] for h in m["hooks"]}


def merge_block() -> str:
    m = re.search(r"<<'MERGE_EOF'\n(.*?)\nMERGE_EOF", INSTALL.read_text(encoding="utf-8"), re.DOTALL)
    assert m, "merge heredoc not found in install.sh"
    return m.group(1)


def install_damage_control(settings: dict) -> dict:
    """What cookbook/install_damage_control.md does: append its PreToolUse entries."""
    out = json.loads(json.dumps(settings))
    out.setdefault("hooks", {}).setdefault("PreToolUse", []).extend(DC_TEMPLATE["hooks"]["PreToolUse"])
    return out


def commands(settings: dict, event: str = "PreToolUse") -> list[str]:
    return [h.get("command") for m in settings.get("hooks", {}).get(event, []) for h in m.get("hooks", [])]


def run_merge(tmp_path: Path, project: dict) -> dict:
    consumer = tmp_path / "consumer"
    dc = consumer / ".claude" / "hooks" / "damage-control"
    dc.mkdir(parents=True, exist_ok=True)
    for f in ("bash-tool-damage-control.py", "edit-tool-damage-control.py", "write-tool-damage-control.py"):
        (dc / f).write_text("#\n")  # on disk, so the dead-wiring prune keeps them
    fw = tmp_path / "framework.json"
    pr = consumer / ".claude" / "settings.json"
    fw.write_text(json.dumps(FRAMEWORK), encoding="utf-8")
    pr.write_text(json.dumps(project), encoding="utf-8")
    script = tmp_path / "merge.py"
    script.write_text(merge_block(), encoding="utf-8")
    proc = subprocess.run([sys.executable, str(script), str(fw), str(pr)], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    return json.loads(pr.read_text(encoding="utf-8"))


def test_the_merge_keeps_damage_control_entries(tmp_path):
    merged = run_merge(tmp_path, install_damage_control(FRAMEWORK))
    cmds = commands(merged)
    for c in DC_COMMANDS:
        assert cmds.count(c) == 1, (c, cmds)


def test_the_merge_stays_idempotent_with_damage_control(tmp_path):
    once = run_merge(tmp_path, install_damage_control(FRAMEWORK))
    twice = run_merge(tmp_path / "again", once)
    assert once == twice


def test_a_stale_framework_hook_is_still_replaced(tmp_path):
    """The template still wins in its own folders (a consumer cannot pin a stale copy)."""
    fw_cmd = commands(FRAMEWORK)[0]
    project = install_damage_control({"hooks": {"PreToolUse": [
        {"matcher": "*", "hooks": [{"type": "command", "command": fw_cmd, "timeout": 999}]}]}})
    merged = run_merge(tmp_path, project)
    assert all(h.get("timeout") != 999 for m in merged["hooks"]["PreToolUse"] for h in m["hooks"])


def _run(args, cwd):
    env = {**os.environ, "WIZARD_NO_OPEN": "1"}
    return subprocess.run(["bash", str(INSTALL), *args], cwd=cwd, env=env, text=True, capture_output=True,
                          timeout=300)


@pytest.mark.skipif(shutil.which("rsync") is None, reason="installer needs rsync")
def test_install_damage_control_refresh_still_wired(tmp_path):
    proj = tmp_path / "proj"
    proj.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=proj, check=True)
    first = _run(["--mode", "full", "--yes", str(proj)], ROOT)
    assert first.returncode == 0, first.stdout[-2000:] + first.stderr[-2000:]

    # /damage-control install (project): copy the hooks and patterns, wire settings.json
    dc = proj / ".claude" / "hooks" / "damage-control"
    dc.mkdir(parents=True)
    for f in DC_HOOKS.glob("*.py"):
        shutil.copy(f, dc / f.name)
    shutil.copy(ROOT / "skills" / "damage-control" / "patterns.yaml", dc / "patterns.yaml")
    (dc / "approved.local.json").write_text('{"approved": [{"shape": "gh api <path>"}]}\n')
    settings = proj / ".claude" / "settings.json"
    settings.write_text(json.dumps(install_damage_control(json.loads(settings.read_text())), indent=2))

    refresh = _run(["--mode", "refresh", "--yes", "--no-backup", str(proj)], ROOT)
    assert refresh.returncode == 0, refresh.stdout[-2000:] + refresh.stderr[-2000:]

    after = json.loads(settings.read_text())
    cmds = commands(after)
    for c in DC_COMMANDS:
        assert cmds.count(c) == 1, (c, cmds)
    for c in commands(FRAMEWORK):          # the framework's own still ship, once
        assert cmds.count(c) == 1, c
    assert (dc / "bash-tool-damage-control.py").exists() and (dc / "patterns.yaml").exists()
    assert json.loads((dc / "approved.local.json").read_text())["approved"][0]["shape"] == "gh api <path>"
