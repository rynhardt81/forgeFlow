"""`forge doctor --status` runs the task-status audit through the real CLI (was /audit-task-status)."""

import json
import os
import subprocess
import sys
from pathlib import Path

FORGE = Path(__file__).resolve().parents[2] / "scripts" / "forge" / "forge.py"


def _forge(root: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(root)}
    return subprocess.run([sys.executable, "-B", str(FORGE), *args], env=env,
                          capture_output=True, text=True, timeout=60)


def test_status_reports_and_exits_by_the_audit(tmp_path):
    (tmp_path / "docs" / "tasks").mkdir(parents=True)
    (tmp_path / "docs" / "tasks" / "registry.json").write_text(
        '{"project":"t","version":"1","settings":{},"stats":{},"tasks":[],"epics":[]}')
    assert _forge(tmp_path, "epic", "add", "E1", "--name", "m").returncode == 0
    assert _forge(tmp_path, "task", "add", "T1", "--epic", "E1", "--name", "a").returncode == 0

    clean = _forge(tmp_path, "doctor", "--status", "--json")
    assert clean.returncode == 0, clean.stderr
    assert json.loads(clean.stdout)  # machine-readable report

    task_file = next((tmp_path / "docs" / "epics").rglob("T1-*.md"))
    task_file.write_text(task_file.read_text().replace("status: ready", "status: completed"))
    drift = _forge(tmp_path, "doctor", "--status")
    assert drift.returncode == 1 and "T1" in drift.stdout
