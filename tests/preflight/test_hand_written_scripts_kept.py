"""T1091: rebuilding the preflight scripts never replaces one the project wrote itself."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "preflight"))

import preflight  # noqa: E402
import script_generator  # noqa: E402

WORKFLOW = """name: ci
on: {pull_request: {branches: [main]}}
jobs:
  lint: {runs-on: ubuntu-latest, steps: [{run: "echo lint"}]}
  live: {runs-on: ubuntu-latest, steps: [{run: "echo shared-database"}]}
"""
MINE = "#!/usr/bin/env bash\n# HAND-WRITTEN: starts its own throwaway database\necho mine\n"


@pytest.fixture
def project(tmp_path):
    flows = tmp_path / ".github" / "workflows"
    flows.mkdir(parents=True)
    (flows / "ci.yml").write_text(WORKFLOW)
    out = tmp_path / ".forge" / "preflight"
    preflight.run_preflight(tmp_path)  # first run: both scripts generated
    assert "shared-database" in (out / "live.sh").read_text()
    (out / "live.sh").write_text(MINE)
    (out / "live.sh").chmod(0o755)
    (out / "lint.sh").write_text((out / "lint.sh").read_text() + "# stale\n")
    return tmp_path


def _older_contract(project: Path) -> None:
    lock = project / ".forge" / "preflight" / "drift.lock"
    data = json.loads(lock.read_text())
    lock.write_text(json.dumps({**data, "generator_contract": data["generator_contract"] - 1}))


@pytest.mark.parametrize("how", ["contract", "regenerate"])
def test_a_rebuild_keeps_and_runs_a_hand_written_script(project, capfd, how):
    if how == "contract":
        _older_contract(project)
    report = preflight.run_preflight(project, regenerate=how == "regenerate")
    out = project / ".forge" / "preflight"
    assert (out / "live.sh").read_text() == MINE
    assert "# stale" not in (out / "lint.sh").read_text()  # a generated one is still rebuilt
    assert "live.sh" in (err := capfd.readouterr().err) and "lint.sh" not in err
    assert {j.name: "mine" in j.stdout_tail for j in report.jobs_run} == {"lint": False, "live": True}
    assert not script_generator.compute_drift(project / ".github" / "workflows", out / "drift.lock").contract_stale


def test_a_hand_written_script_whose_job_is_gone_is_kept_and_named(project, capfd):
    flow = project / ".github" / "workflows" / "ci.yml"
    flow.write_text(WORKFLOW.replace("live:", "livetest:"))
    preflight.run_preflight(project, regenerate=True)
    assert (project / ".forge" / "preflight" / "live.sh").read_text() == MINE
    assert "live.sh belongs to no current job" in capfd.readouterr().err


def test_an_empty_script_is_not_hand_written(project):
    script = project / ".forge" / "preflight" / "live.sh"
    script.write_text("")
    preflight.run_preflight(project, regenerate=True)
    assert "shared-database" in script.read_text()


def test_a_deleted_hand_written_script_is_generated_again(project):
    script = project / ".forge" / "preflight" / "live.sh"
    script.unlink()
    preflight.run_preflight(project)
    assert "shared-database" in script.read_text()
