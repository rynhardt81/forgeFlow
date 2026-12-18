"""The shipped CI template fails a PR on any new clone (trial fix 5).

`--threshold` is a whole-repo percentage and cannot express "no clones in new
code"; the gate must compare against the base branch instead. It must also be
a plain `run:` step: preflight cannot mirror a gating `uses:` step and would
block /create-pr with exit 5.
"""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = ROOT / "templates" / "ci.yml"


def _steps():
    wf = yaml.safe_load(TEMPLATE.read_text(encoding="utf-8"))
    return wf, wf["jobs"]["ci"]


def _jscpd_runs(job):
    return [s["run"] for s in job["steps"] if s.get("name") == "Duplicate code"]


def test_runs_on_pull_requests_with_full_history():
    wf, job = _steps()
    assert "pull_request" in wf[True]  # YAML 1.1 reads the `on` key as True
    checkout = job["steps"][0]
    assert checkout["uses"].startswith("actions/checkout@")
    assert checkout["with"]["fetch-depth"] == 0


def test_fails_on_any_new_clone_against_the_base_branch():
    _, job = _steps()
    runs = _jscpd_runs(job)
    assert runs, "jscpd must run as a plain run: step"
    for cmd in runs:
        assert "--baseline-from-ref" in cmd and "--fail-on-new-clones" in cmd
        assert "--threshold" not in cmd
        assert '"$base"' in cmd  # quoted shell variable, never ${{ }} interpolation
        assert "${{" not in cmd  # preflight cannot evaluate expressions in run: blocks
        assert "--fail-on-new-clones 0 " in cmd  # explicit N, or jscpd reads the path as N
    assert not any("jscpd" in s.get("uses", "") for s in job["steps"])


def test_version_is_pinned_exactly_and_both_package_managers_covered():
    _, job = _steps()
    assert job["env"]["JSCPD_VERSION"].count(".") == 2
    runs = " ".join(_jscpd_runs(job))
    assert "bunx" in runs and "npx --yes" in runs


def test_new_project_installs_it():
    text = (ROOT / "skills" / "new-project" / "SKILL.md").read_text(encoding="utf-8")
    assert "templates/ci.yml" in text and "duplication-check.yml" not in text


# --- T1028: one workflow that spends few Actions minutes ---------------------------------

def test_one_job_on_prs_into_main_and_by_hand():
    wf, _ = _steps()
    assert list(wf["jobs"]) == ["ci"]
    on = wf[True]
    assert on["pull_request"] == {"branches": ["main"]} and "workflow_dispatch" in on
    assert "push" not in on  # no second run on main after the squash merge


def test_a_newer_push_cancels_the_run_it_replaces():
    wf, _ = _steps()
    assert wf["concurrency"]["cancel-in-progress"] is True
    assert "github.ref" in wf["concurrency"]["group"]


def test_the_checks_step_fails_until_it_is_filled_in():
    _, job = _steps()
    [checks] = [s for s in job["steps"] if s.get("name") == "Checks"]
    assert "exit 1" in checks["run"] and "uses" not in checks
    assert [s.get("name") for s in job["steps"]][-1] == "Duplicate code"


def test_it_is_the_only_workflow_template():
    assert not list((ROOT / "templates").glob("duplication-check.y*ml"))
