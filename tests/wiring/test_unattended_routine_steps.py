"""T1017: the shipped settings keep an unattended build from asking the owner
on routine steps, and keep the agent away from what only the owner decides."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SETTINGS = json.loads((ROOT / "hooks" / "settings.json").read_text(encoding="utf-8"))
PERMS = SETTINGS["permissions"]


def test_the_agent_cannot_edit_the_stage_file():
    """Edit rules cover every built-in file-editing tool (Write has no rule of
    its own: it errors in the CLI); `/` anchors at the project root."""
    assert "Edit(/.claude/project-stage)" in PERMS["deny"]
    assert not any(r.startswith(("Edit(.claude/**", "Edit(/.claude/**")) for r in PERMS["allow"])


def test_rm_still_asks():
    assert "Bash(rm *)" in PERMS["ask"]
