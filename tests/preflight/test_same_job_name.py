"""T1085: jobs that share a name each keep their own script and report line.

The script file was named after the job alone, so the last workflow's `test`
overwrote the first one's and ran twice: a failing job read as green.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "preflight"))

from preflight import exit_code_for, format_human, run_preflight  # noqa: E402
from script_generator import script_file_name  # noqa: E402
from workflow_parser import derive_gating_jobs  # noqa: E402


def project(root: Path, workflows: dict, on="pull_request") -> Path:
    folder = root / ".github" / "workflows"
    folder.mkdir(parents=True, exist_ok=True)
    for file, jobs in workflows.items():
        trigger = on[file] if isinstance(on, dict) else on
        body = {name: {"runs-on": "x", "steps": [{"run": run}]} for name, run in jobs.items()}
        (folder / file).write_text(yaml.safe_dump({"on": trigger, "jobs": body}))
    return root


FAILS_FIRST = {"a.yml": {"test": "echo ran-A; false"}, "b.yml": {"test": "echo ran-B"}}


@pytest.mark.parametrize("workflows", [
    FAILS_FIRST,
    {"a.yml": {"test": "echo ran-B"}, "b.yml": {"test": "echo ran-A; false"}},
    {"a.yml": {"test": "echo ran-A; false"}, "a.yaml": {"test": "echo ran-B"}},
    {"a.yml": {"Test": "echo ran-A; false"}, "b.yml": {"test": "echo ran-B"}},
    {"a.yml": {"Test": "echo ran-A; false", "test": "echo ran-B"}},
], ids=["first fails", "last fails", "yml and yaml", "case, two files", "case, one file"])
def test_each_job_runs_once_and_the_failure_shows(tmp_path, workflows):
    report = run_preflight(project(tmp_path, workflows), fail_fast=False)
    assert sorted(j.stdout_tail.split("ran-")[1][0] for j in report.jobs_run) == ["A", "B"]
    assert exit_code_for(report) == 3
    assert len({j.name for j in report.jobs_run}) == 2


def test_the_report_names_the_workflow_of_each(tmp_path):
    text = format_human(run_preflight(project(tmp_path, FAILS_FIRST), fail_fast=False))
    assert "❌ test (a.yml)" in text and "✅ test (b.yml)" in text


def test_only_runs_every_job_of_that_name(tmp_path):
    report = run_preflight(project(tmp_path, {**FAILS_FIRST, "c.yml": {"lint": "true"}}),
                           only=["test"], fail_fast=False)
    assert [j.name for j in report.jobs_run] == ["test (a.yml)", "test (b.yml)"]


def test_a_name_used_once_keeps_its_plain_file(tmp_path):
    report = run_preflight(project(tmp_path, {"a.yml": {"test": "true"}, "b.yml": {"lint": "true"}}))
    assert [j.name for j in report.jobs_run] == ["test", "lint"]
    assert {p.name for p in (tmp_path / ".forge/preflight").glob("*.sh")} == {
        "test.sh", "lint.sh", "_local_shims.sh"}


def test_another_target_branch_does_not_reuse_the_other_workflows_script(tmp_path):
    """The file name can't depend on which jobs gate this run: the scripts stay
    on disk for the next one, which may target another branch."""
    on = {"a.yml": {"pull_request": {"branches": ["main"]}},
          "b.yml": {"pull_request": {"branches": ["dev"]}}}
    root = project(tmp_path, {"a.yml": {"test": "echo ran-A"}, "b.yml": {"test": "echo ran-B; false"}}, on)
    assert exit_code_for(run_preflight(root)) == 0
    assert exit_code_for(run_preflight(root, default_branch="dev")) == 3


def test_scripts_from_the_old_naming_are_rebuilt(tmp_path):
    import json
    root = project(tmp_path, FAILS_FIRST)
    run_preflight(root)
    lock = root / ".forge/preflight/drift.lock"
    lock.write_text(json.dumps({**json.loads(lock.read_text()), "generator_contract": 9}))
    for job in derive_gating_jobs(root / ".github/workflows"):
        (root / ".forge/preflight" / script_file_name(job.label)).write_text("true\n")
    assert exit_code_for(run_preflight(root)) == 3


def test_a_job_cannot_be_named_after_a_shared_jobs_file(tmp_path):
    taken = Path(script_file_name("test (a.yml)")).stem
    report = run_preflight(project(tmp_path, {**FAILS_FIRST, "c.yml": {taken: "echo ran-C"}}), fail_fast=False)
    assert sorted(j.stdout_tail.split("ran-")[1][0] for j in report.jobs_run) == ["A", "B", "C"]


def test_a_malformed_workflow_that_does_not_gate_is_still_ignored(tmp_path):
    root = project(tmp_path, {"a.yml": {"test": "true"}})
    (root / ".github/workflows/z.yml").write_text("on: push\njobs: [test]\n")
    (root / ".github/workflows/y.yml").write_text("a: [\n")
    assert [j.name for j in run_preflight(root).jobs_run] == ["test"]


def test_only_takes_the_name_the_report_prints(tmp_path):
    root = project(tmp_path, FAILS_FIRST)
    report = run_preflight(root, only=["test (a.yml)"])
    assert [j.name for j in report.jobs_run] == ["test (a.yml)"]
    assert exit_code_for(report) == 3


@pytest.mark.parametrize("only", [["tets"], ["lint", "tets"]], ids=["no match", "one of two"])
def test_only_with_an_unknown_name_is_not_green(tmp_path, only):
    report = run_preflight(project(tmp_path, {"a.yml": {"lint": "true"}}), only=only)
    assert exit_code_for(report) == 4
    assert not report.jobs_run and "tets" in format_human(report)


def test_a_rebuild_removes_unused_generated_scripts_and_nothing_else(tmp_path):
    root = project(tmp_path, {"b.yml": {"test": "true"}})
    out = root / ".forge/preflight"
    run_preflight(root)
    (out / "mine.sh").write_text("#!/bin/sh\n")
    (out / "_local_shims.sh").write_text("# my shims\n")
    project(root, {"a.yml": {"test": "false"}})
    run_preflight(root, regenerate=True)
    assert not (out / "test.sh").exists()
    assert (out / "mine.sh").exists()
    assert (out / "_local_shims.sh").read_text() == "# my shims\n"


def test_a_rebuild_keeps_a_shim_started_from_a_generated_script(tmp_path):
    root = project(tmp_path, {"a.yml": {"test": "true"}})
    run_preflight(root)
    shim = root / ".forge/preflight/_local_shims.sh"
    shim.write_text("#!/bin/bash\n# Generated by /preflight-ci, then edited\nmyshim() { :; }\n")
    run_preflight(root, regenerate=True)
    assert "myshim" in shim.read_text()


def test_a_rebuild_passes_over_entries_it_cannot_read(tmp_path):
    root = project(tmp_path, {"a.yml": {"test": "true"}})
    out = root / ".forge/preflight"
    (out / "lib.sh").mkdir(parents=True)
    (out / "gone.sh").symlink_to(out / "nowhere")
    locked = out / "locked.sh"
    locked.write_text("true\n")
    locked.chmod(0)
    assert exit_code_for(run_preflight(root, regenerate=True)) == 0
    assert (out / "lib.sh").is_dir() and locked.exists()


def test_a_leftover_script_never_stands_in_for_a_job_of_another_branch(tmp_path):
    """b.yml's job gates dev only, so a rebuild for main does not rewrite it."""
    def write(run):
        project(tmp_path, {"a.yml": {"lint": "true"}, "b.yml": {"deploy": run}},
                {"a.yml": {"pull_request": {"branches": ["main"]}},
                 "b.yml": {"pull_request": {"branches": ["dev"]}}})
    write("true")
    assert exit_code_for(run_preflight(tmp_path, default_branch="dev")) == 0
    write("false")
    run_preflight(tmp_path, regenerate=True)
    assert exit_code_for(run_preflight(tmp_path, default_branch="dev")) == 3
