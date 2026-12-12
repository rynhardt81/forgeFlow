"""S2: session values written to CLAUDE_ENV_FILE must be inert when sourced.

session-context.py wrote `export NAME="<value>"` with values read from the
session markdown (e.g. the Active Skill table). A value holding `$(…)` or a
closing quote ran a command when Claude Code sourced the env file.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

HOOK = Path(__file__).resolve().parents[2] / "hooks" / "session" / "session-context.py"

PAYLOADS = ['$(touch PWNED1)', 'x"; touch PWNED2; echo "', "it's $HOME"]


def test_session_values_cannot_run_commands_when_sourced(tmp_path: Path):
    active = tmp_path / ".claude" / "memories" / "sessions" / "active"
    active.mkdir(parents=True)
    rows = "\n".join([
        "## Active Skill", "", "| Field | Value |", "|---|---|",
        f"| **Skill** | {PAYLOADS[0]} |", f"| **Phase** | {PAYLOADS[1]} |", "",
        "## Active Agent", "", "| Field | Value |", "|---|---|",
        f"| **Agent** | {PAYLOADS[2]} |", "",
    ])
    (active / "session-20261212-000000.md").write_text(rows, encoding="utf-8")
    env_file = tmp_path / "env.sh"
    subprocess.run(
        [sys.executable, str(HOOK)], input="{}", text=True, capture_output=True,
        cwd=tmp_path,
        env={**os.environ, "CLAUDE_PROJECT_DIR": str(tmp_path), "CLAUDE_ENV_FILE": str(env_file)},
    )
    assert "FORGE_ACTIVE_SKILL" in env_file.read_text(encoding="utf-8")

    out = subprocess.run(
        ["bash", "-c", f'. "{env_file}"; printf "%s\\n" "$FORGE_ACTIVE_SKILL" "$FORGE_SKILL_PHASE" "$FORGE_ACTIVE_AGENT"'],
        cwd=tmp_path, text=True, capture_output=True,
    )
    assert not list(tmp_path.glob("PWNED*")), "a session value ran a command"
    assert out.stdout.splitlines() == PAYLOADS  # values survive verbatim
