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
TEMPLATE = ROOT / "templates" / "duplication-check.yml"


def _steps():
    wf = yaml.safe_load(TEMPLATE.read_text(encoding="utf-8"))
    return wf, wf["jobs"]["jscpd"]


def test_runs_on_pull_requests_with_full_history():
    wf, job = _steps()
    assert "pull_request" in wf[True]  # YAML 1.1 reads the `on` key as True
    checkout = job["steps"][0]
    assert checkout["uses"].startswith("actions/checkout@")
    assert checkout["with"]["fetch-depth"] == 0


def test_fails_on_any_new_clone_against_the_base_branch():
    _, job = _steps()
    runs = [s["run"] for s in job["steps"] if "run" in s]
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
    runs = " ".join(s["run"] for s in job["steps"] if "run" in s)
    assert "bunx" in runs and "npx --yes" in runs


def test_new_project_installs_it():
    text = (ROOT / "skills" / "new-project" / "SKILL.md").read_text(encoding="utf-8")
    assert "duplication-check.yml" in text
