"""T979: parallel mode's written contract — rebase and re-run, batch via the
CLI, and no down-routing of build tickets by default (PARALLEL.md and
model-routing.md must agree; the CLI rules themselves are pinned in
tests/forge/test_parallel_batch.py)."""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PARALLEL = (REPO_ROOT / "skills/run-epic/PARALLEL.md").read_text(encoding="utf-8")
ROUTING = (REPO_ROOT / "skills/_shared/model-routing.md").read_text(encoding="utf-8")


def test_merge_conflict_means_rebase_and_full_rerun():
    section = PARALLEL[PARALLEL.index("## Merge conflict: rebase and re-run"):]
    assert "re-run the full suite on the rebased head" in section
    assert "A green run from before the rebase never counts" in section


def test_batch_comes_from_the_cli():
    assert "forge.py task batch --epic" in PARALLEL
    loop = (REPO_ROOT / "skills/run-epic/LOOP.md").read_text(encoding="utf-8")
    pick = loop[loop.index("## Pick"):loop.index("## Lock")]
    assert "With `--parallel`, the primary comes from `forge task batch" in pick
    assert "waiting-on-merge" in pick and "waiting-on-merge" in PARALLEL


def test_routing_docs_agree_on_no_down_routing():
    assert "## Parallel build tickets" in ROUTING
    assert "no down-routing by default" in ROUTING
    assert "No down-routing to worker-e1/worker-e2 by" in PARALLEL
    spawn = PARALLEL[PARALLEL.index("4. **Spawn each**"):PARALLEL.index("## Checkpoint Discipline")]
    assert '"worker-e1" (haiku' not in spawn and '"worker-e2" (sonnet' not in spawn
