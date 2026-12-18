"""T973: preflight honours a workflow's on.pull_request paths filters.

GitHub skips a path-filtered workflow when no file the PR changes matches it,
so preflight must not block a push on a job CI would never run. Anything it
cannot work out (no filter, an unmodelled pattern, no origin ref) runs the job.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "preflight"))

from preflight import _changed_files, _filtered_out, exit_code_for, format_human, run_preflight  # noqa: E402
from workflow_parser import derive_gating_jobs, pull_request_paths  # noqa: E402


def job(paths=None, ignore=None):
    return SimpleNamespace(paths=paths, paths_ignore=ignore)


@pytest.mark.parametrize("paths, ignore, changed, filtered", [
    (["src/**"], None, ["docs/a.md"], True),
    (["src/**"], None, ["src/a/b.ts"], False),
    (["src/**"], None, ["docs/a.md", "src/x.ts"], False),          # one match runs it
    (["*.py"], None, ["pkg/a.py"], True),                           # * stays in a folder
    (["**.py"], None, ["pkg/a.py"], False),
    (["src/?.ts"], None, ["src/ab.ts"], True),
    (["src/**", "!src/docs/**"], None, ["src/docs/a.md"], True),    # last match wins
    (["src/**", "!src/docs/**", "src/docs/keep.md"], None, ["src/docs/keep.md"], False),
    (None, ["docs/**"], ["docs/a.md"], True),
    (None, ["docs/**"], ["docs/a.md", "src/a.ts"], False),
    (None, ["**.md"], ["a.md", "b/c.md"], True),
])
def test_github_path_filter_rules(paths, ignore, changed, filtered):
    assert _filtered_out(job(paths, ignore), changed) is filtered


@pytest.mark.parametrize("paths, ignore, changed", [
    (None, None, ["docs/a.md"]),                     # anti: no filter is never skipped
    (["src/[ab].ts"], None, ["docs/a.md"]),          # a pattern feature not modelled
    (["src/{a,b}/**"], None, ["docs/a.md"]),
    (["src/**"], None, []),                          # nothing changed: unknown, run
    (["src/**"], None, [f"docs/{i}.md" for i in range(300)]),  # past GitHub's diff limit
])
def test_anything_unsure_runs_the_job(paths, ignore, changed):
    assert _filtered_out(job(paths, ignore), changed) is False


@pytest.mark.parametrize("trigger, expected", [
    ({"pull_request": {"paths": ["src/**"]}}, (["src/**"], None)),
    ({"pull_request": {"paths-ignore": ["docs/**"]}}, (None, ["docs/**"])),
    ({"pull_request": None}, (None, None)),
    ({"pull_request": {"paths": "src/**"}}, (None, None)),          # not a list: unreadable
    ({"pull_request": {"paths": [1]}}, (None, None)),
    ({"push": {"paths": ["src/**"]}, "pull_request": {}}, (None, None)),  # push's filter is not the PR's
    ("pull_request", (None, None)),
])
def test_the_pull_request_filter_is_read(trigger, expected):
    assert pull_request_paths(trigger) == expected


def git(cwd: Path, *a: str) -> str:
    return subprocess.run(["git", "-c", "user.email=a@b", "-c", "user.name=a", *a], cwd=cwd,
                          check=True, capture_output=True, text=True).stdout


@pytest.fixture
def repo(tmp_path):
    origin = tmp_path / "origin.git"
    git(tmp_path, "init", "-q", "--bare", str(origin))
    r = tmp_path / "r"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    wf = r / ".github" / "workflows"
    wf.mkdir(parents=True)
    (wf / "app.yml").write_text(
        "name: app\non:\n  pull_request:\n    branches: [main]\n    paths: ['src/**']\n"
        "jobs:\n  app-tests:\n    runs-on: ubuntu-latest\n    steps:\n      - run: exit 1\n")
    (r / "README.md").write_text("x\n")
    git(r, "add", ".")
    git(r, "commit", "-q", "-m", "base")
    git(r, "remote", "add", "origin", str(origin))
    git(r, "push", "-q", "origin", "main")
    git(r, "switch", "-q", "-c", "feature/x")
    return r


def commit(r: Path, path: str) -> None:
    (r / path).parent.mkdir(parents=True, exist_ok=True)
    (r / path).write_text("y\n")
    git(r, "add", path)
    git(r, "commit", "-q", "-m", path)


def test_changed_files_are_the_prs_and_unknown_without_origin(repo, tmp_path):
    commit(repo, "docs/a.md")
    assert _changed_files(repo, "main") == ["docs/a.md"]
    assert _changed_files(repo, "trunk") is None          # no origin/trunk: unknown


def test_a_push_outside_the_filter_does_not_run_or_block(repo):
    commit(repo, "docs/a.md")
    report = run_preflight(repo, out_dir=repo / ".forge" / "preflight")
    assert report.jobs_filtered == ["app-tests"] and not report.jobs_run
    assert exit_code_for(report) == 0
    assert "app-tests — not run: its workflow's paths filter matches no file" in format_human(report)


def test_a_push_inside_the_filter_runs_and_gates(repo):
    commit(repo, "src/a.ts")
    report = run_preflight(repo, out_dir=repo / ".forge" / "preflight")
    assert not report.jobs_filtered and [j.name for j in report.jobs_run] == ["app-tests"]
    assert exit_code_for(report) == 3                      # the job's `exit 1` blocks the push


def test_jobs_carry_their_workflows_filter(repo):
    [j] = derive_gating_jobs(repo / ".github" / "workflows", "main")
    assert (j.paths, j.paths_ignore) == (["src/**"], None)
