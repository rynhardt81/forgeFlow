"""The Stop hook blocks a turn only when a configured check fails (definition of done)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

HOOK = Path(__file__).resolve().parents[2] / "hooks" / "session" / "stop-check.py"


def _repo(tmp_path: Path, **checks: str) -> Path:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    for name, cmd in checks.items():
        subprocess.run(["git", "-C", str(tmp_path), "config", f"forge.check.{name}", cmd], check=True)
    return tmp_path


def _run(cwd: Path, envelope: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(HOOK)], cwd=cwd, input=json.dumps(envelope or {}),
                          capture_output=True, text=True, timeout=30)


def test_nothing_configured_allows_the_stop(tmp_path):
    assert _run(_repo(tmp_path)).returncode == 0


def test_failing_check_blocks_with_exit_2_and_a_reason(tmp_path):
    r = _run(_repo(tmp_path, lint="echo 'lint: bad import' && exit 1"))
    assert r.returncode == 2
    assert "lint: bad import" in r.stderr and r.stdout.strip()  # stdout non-blank, see hook


def test_stop_hook_active_never_blocks_again(tmp_path):
    repo = _repo(tmp_path, lint="exit 1")
    assert _run(repo, {"stop_hook_active": True}).returncode == 0


def test_passing_checks_allow_the_stop(tmp_path):
    assert _run(_repo(tmp_path, typecheck="true", lint="true")).returncode == 0


def test_timeout_blocks(tmp_path):
    repo = _repo(tmp_path, typecheck="sleep 5")
    subprocess.run(["git", "-C", str(repo), "config", "forge.check.timeout", "1"], check=True)
    r = _run(repo)
    assert r.returncode == 2 and "timed out" in r.stderr


def test_test_command_runs_only_on_touched_test_files(tmp_path):
    repo = _repo(tmp_path, test="echo ran {files}; exit 1")
    assert _run(repo).returncode == 0          # no test file touched: skipped
    (repo / "tests").mkdir()
    (repo / "tests" / "test_x.py").write_text("")
    r = _run(repo)
    assert r.returncode == 2 and "ran tests/test_x.py" in r.stderr


def test_runs_from_a_subdirectory(tmp_path):
    repo = _repo(tmp_path, test="echo ran {files}; exit 1")
    (repo / "tests").mkdir()
    (repo / "tests" / "test_x.py").write_text("")
    (repo / "src" / "deep").mkdir(parents=True)
    r = _run(repo / "src" / "deep")
    assert r.returncode == 2 and "ran tests/test_x.py" in r.stderr
