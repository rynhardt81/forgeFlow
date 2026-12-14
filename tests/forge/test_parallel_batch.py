"""T979: `forge task batch` — what `/run-epic --parallel` may dispatch together.

The serial loop releases a dependency when its PR is OPENED (`DONE_FOR_DEPS`
holds `pr_pending`). A worktree agent starts from the default branch, so in
parallel mode that would build B on code A has not merged yet. In parallel
mode a task starts only when every dependency is `completed`, and tasks that
touch the shared migrations folder go one at a time (two parallel migrations
collide on name or order).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import registry_ops as ops
from conftest import base_registry, make_repo

FORGE = Path(__file__).resolve().parents[2] / "scripts" / "forge" / "forge.py"


def _task(tid, status="ready", deps=(), dirs=(), files=(), priority=1, category=""):
    return {"id": tid, "status": status, "epic": "E1", "priority": priority,
            "dependencies": list(deps), "lock": None, "category": category,
            "scope": {"directories": list(dirs), "files": list(files)},
            "createdAt": "2026-01-01T00:00:00Z"}


def _registry(*tasks):
    return {"epics": [{"id": "E1", "status": "in_progress", "priority": 1,
                       "tasks": [t["id"] for t in tasks]}],
            "tasks": list(tasks)}


def _batch(*tasks, max_agents=3):
    return ops.parallel_batch(_registry(*tasks), "E1", max_agents=max_agents)


def test_dependent_waits_until_its_dependency_is_merged():
    a = _task("T1", status="pr_pending", dirs=["src/a"])
    b = _task("T2", deps=["T1"], dirs=["src/b"])
    out = _batch(a, b)
    assert out["primary"] is None and out["parallel"] == []
    assert out["held"] == [{"id": "T2", "reason": "dependency T1 is pr_pending, not merged"}]
    a["status"] = "completed"
    assert _batch(a, b)["primary"] == "T2"


def test_two_migration_tasks_are_never_dispatched_together():
    out = _batch(_task("T1", dirs=["db/migrations"]),
                 _task("T2", dirs=["prisma/migrations/0002_x"]),
                 _task("T3", files=["src/x.ts"]))
    assert out["primary"] == "T1"
    assert out["parallel"] == ["T3"]
    assert {"id": "T2", "reason": "a migration task is already in this batch"} in out["held"]


def test_batch_is_scope_disjoint_capped_and_skips_unscoped_and_decisions():
    out = _batch(_task("T1", dirs=["src"]),
                 _task("T2", files=["src/api/x.ts"]),        # inside the primary's dir
                 _task("T3", dirs=["docs"]),
                 _task("T4"),                                 # no scope: main loop only
                 _task("T5", dirs=["web"], category="decision:product"),
                 _task("T6", dirs=["cli"]),
                 _task("T7", dirs=["infra"]),
                 max_agents=2)
    assert out["primary"] == "T1"
    assert out["parallel"] == ["T3", "T6"]
    reasons = {h["id"]: h["reason"] for h in out["held"]}
    assert reasons["T2"] == "scope overlaps T1"
    assert reasons["T4"] == "no declared scope: main loop only"
    assert reasons["T7"] == "batch is full (--max-agents 2)"
    assert "T5" not in reasons  # decision tickets are never candidates


def test_unscoped_primary_runs_alone():
    """No declared scope conflicts with everything, so nothing runs beside it."""
    out = _batch(_task("T1"), _task("T2", dirs=["web"]))
    assert out["primary"] == "T1" and out["parallel"] == []
    assert out["held"] == [{"id": "T2", "reason": "primary T1 has no declared scope: it runs alone"}]


def test_migration_folders_of_common_tools_count():
    for path in ("drizzle", "flyway/sql", "db/migrate", "alembic/versions", "supabase/migrations"):
        out = _batch(_task("T1", dirs=["db/migrations"]), _task("T2", dirs=[path]))
        assert out["parallel"] == [], path


def test_cli_call_site(tmp_path):
    reg = base_registry(
        epics=[{"id": "E1", "name": "Core", "status": "in_progress", "priority": 1,
                "tasks": ["T1", "T2"]}],
        tasks=[_task("T1", status="pr_pending", dirs=["src/a"]),
               _task("T2", deps=["T1"], dirs=["src/b"])],
    )
    make_repo(tmp_path, reg)
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(tmp_path)}
    proc = subprocess.run([sys.executable, str(FORGE), "task", "batch", "--epic", "E1", "--json"],
                          cwd=tmp_path, capture_output=True, text=True, env=env)
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)
    assert out["primary"] is None and out["held"][0]["id"] == "T2"
