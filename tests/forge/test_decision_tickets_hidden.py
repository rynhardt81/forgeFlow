"""T971: decision tickets (category `decision:*`) are questions, not work.

Every "next ready" view reads `forge task ls` (the status band, /reflect
status, /run-epic's pick) or the session-start line, so a decision ticket
must not show there unless asked for with --all.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import registry_ops as ops
from conftest import base_registry, make_repo

ROOT = Path(__file__).resolve().parents[2]
FORGE = ROOT / "scripts" / "forge" / "forge.py"
HOOK = ROOT / "hooks" / "session" / "session-context.py"


def _repo(tmp_path):
    return make_repo(tmp_path, base_registry(
        epics=[{"id": "E1", "status": "in_progress", "tasks": ["T1", "T2"]},
               {"id": "E99", "status": "backlog", "tasks": ["T9"]}],
        tasks=[
            # The decision ticket sorts first (priority 0) so a view that
            # forgot the exclusion would offer it as next.
            {"id": "T1", "status": "ready", "priority": 0, "category": "decision:product",
             "dependencies": [], "lock": None, "epic": "E1"},
            {"id": "T2", "status": "ready", "priority": 1, "category": "A",
             "dependencies": [], "lock": None, "epic": "E1"},
            {"id": "T9", "status": "ready", "priority": 1, "category": "decision:x",
             "dependencies": [], "lock": None, "epic": "E99"},
        ],
    ))


def _reg(repo):
    return repo / "docs" / "tasks" / "registry.json"


def _ids(tasks):
    return [t["id"] for t in tasks]


def test_list_hides_decisions_by_default(tmp_path):
    assert _ids(ops.list_tasks(_reg(_repo(tmp_path)), status_filter="ready")) == ["T2"]


def test_list_hides_decisions_even_in_a_named_epic(tmp_path):
    assert _ids(ops.list_tasks(_reg(_repo(tmp_path)), epic_filter="E1")) == ["T2"]


def test_all_shows_decisions(tmp_path):
    got = ops.list_tasks(_reg(_repo(tmp_path)), status_filter="ready", include_backlog=True)
    assert _ids(got) == ["T1", "T2", "T9"]


def _ls(repo, *args):
    return subprocess.run(
        [sys.executable, str(FORGE), "task", "ls", *args], capture_output=True, text=True,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "CLAUDE_PROJECT_DIR": str(repo)},
        cwd=repo, check=True,
    ).stdout


def test_cli_footer_counts_hidden_decisions(tmp_path):
    out = _ls(_repo(tmp_path), "--ready")
    assert "T1" not in out.split("—")[0]
    # T9 is in the backlog: the deferred line covers it, not this one.
    assert "— 1 decision ticket hidden" in out


def test_cli_all_and_json_have_no_decision_footer(tmp_path):
    repo = _repo(tmp_path)
    assert "decision ticket" not in _ls(repo, "--ready", "--all")
    assert "decision ticket" not in _ls(repo, "--ready", "--json")


def test_parallel_batch_still_skips_decisions(tmp_path):
    out = ops.parallel_batch(ops.load_registry(_reg(_repo(tmp_path))), "E1", max_agents=2)
    assert out["primary"] == "T2"


def test_session_start_next_skips_decisions(tmp_path):
    repo = _repo(tmp_path)
    out = subprocess.run(
        [sys.executable, str(HOOK)], input="{}", text=True, capture_output=True, cwd=repo,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "CLAUDE_PROJECT_DIR": str(repo),
             "CLAUDE_ENV_FILE": str(tmp_path / "env.sh")},
    ).stdout
    assert "|next:T2" in out
    assert "|R1|" in out
