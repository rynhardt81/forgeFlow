"""T1034: completing a task removes the Docker things tagged for it, nothing else.

A fake `docker` on PATH records every call and answers the listings from a
JSON state file, so no daemon is needed. One real-daemon probe ran by hand
(PR body).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import docker_clean
from conftest import base_registry, make_repo

FORGE = Path(__file__).resolve().parents[2] / "scripts" / "forge" / "forge.py"

FAKE = r'''#!{py}
import json, os, sys
a = sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write(json.dumps(a) + "\n")
state = json.load(open(os.environ["FAKE_STATE"]))
if a[:2] == ["system", "df"]:
    print("TYPE SIZE"); sys.exit(state.get("df_rc", 0))
if "-q" in a:
    kind = a[0]
    sel = a[a.index("--filter") + 1].removeprefix("label=")
    print("\n".join(state.get(kind, {{}}).get(sel, [])))
    sys.exit(0)
sys.stderr.write("in use\n" if state.get("rm_rc") else "")
sys.exit(state.get("rm_rc", 0))
'''


def _git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def project(tmp_path):
    repo = make_repo(tmp_path / "proj", base_registry(
        epics=[{"id": "E1", "status": "in_progress", "tasks": ["T7"]}],
        tasks=[{"id": "T7", "status": "in_progress", "dependencies": [], "lock": None, "epic": "E1"}],
    ), task_files={"E1/T7": {"id": "T7", "status": "in_progress"}})
    _git(repo, "init", "-q")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "docker").write_text(FAKE.format(py=sys.executable))
    (bin_dir / "docker").chmod(0o755)
    log, state = tmp_path / "log", tmp_path / "state.json"
    log.write_text("")
    state.write_text("{}")
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
           "FAKE_LOG": str(log), "FAKE_STATE": str(state),
           "PYTHONDONTWRITEBYTECODE": "1", "CLAUDE_PROJECT_DIR": str(repo)}
    return repo, env, log, state


def _forge(env, repo, *args):
    return subprocess.run([sys.executable, str(FORGE), *args], cwd=repo, env=env,
                          capture_output=True, text=True)


def _calls(log):
    return [json.loads(x) for x in log.read_text().splitlines()]


def _tagged(state, tag, ids):
    """Fake daemon holding `ids` under the tag, plus another project's things."""
    state.write_text(json.dumps({
        "ps": {f"forge.task={tag}": ids["ps"], "forge.task=forge-other-abc123-t7": ["c-other"]},
        "volume": {f"com.docker.compose.project={tag}": ids["volume"]},
        "network": {}, "image": {f"forge.task={tag}": ids["image"]},
    }))


def test_tag_is_shared_by_worktrees_and_differs_across_projects(tmp_path, project):
    repo = project[0]
    _git(repo, "-c", "user.email=a@b", "-c", "user.name=a", "commit", "-q", "--allow-empty", "-m", "x")
    _git(repo, "worktree", "add", "-q", str(tmp_path / "wt"))
    assert docker_clean.tag(tmp_path / "wt", "T7") == docker_clean.tag(repo, "T7")
    other = tmp_path / "elsewhere" / "proj"
    other.mkdir(parents=True)
    _git(other, "init", "-q")
    assert docker_clean.tag(other, "T7") != docker_clean.tag(repo, "T7")


@pytest.mark.parametrize("bad", ["", "T", "t7", "T7;x", "../T7"])
def test_bad_task_id_refuses_and_calls_nothing(project, bad):
    repo, env, log, _ = project
    assert _forge(env, repo, "docker", "clean", bad).returncode == 1
    assert _calls(log) == []


def test_complete_without_label_never_calls_docker(project):
    repo, env, log, _ = project
    assert _forge(env, repo, "task", "complete", "T7").returncode == 0
    assert _calls(log) == []


def test_complete_removes_only_the_tasks_things(project):
    repo, env, log, state = project
    tag = _forge(env, repo, "docker", "label", "T7").stdout.split()[0]
    _tagged(state, tag, {"ps": ["c1"], "volume": ["v1"], "image": ["i1"]})
    out = _forge(env, repo, "task", "complete", "T7", "--json")
    assert out.returncode == 0
    json.loads(out.stdout)  # the report goes to stderr: --json still parses
    removals = [c for c in _calls(log) if "-q" not in c and c[:2] != ["system", "df"]]
    assert removals == [["rm", "-f", "-v", "c1"], ["volume", "rm", "v1"], ["rmi", "i1"]]
    for call in _calls(log):
        assert "prune" not in call, "never prune: it reaches things without the tag"
        if "--filter" in call:
            assert call[call.index("--filter") + 1].endswith("=" + tag)
    assert all("c-other" not in c for c in removals)
    assert "disk use before" in out.stderr and "build cache: not removed" in out.stderr
    assert not (repo / ".git" / "forge-docker" / "T7").exists()


def test_failed_removal_keeps_the_marker_and_is_not_reported_removed(project):
    repo, env, log, state = project
    tag = _forge(env, repo, "docker", "label", "T7").stdout.split()[0]
    _tagged(state, tag, {"ps": ["c1"], "volume": [], "image": []})
    data = json.loads(state.read_text())
    state.write_text(json.dumps({**data, "rm_rc": 1}))
    out = _forge(env, repo, "docker", "clean", "T7")
    assert out.returncode == 1
    assert "not all removed" in out.stdout and "containers removed" not in out.stdout
    assert (repo / ".git" / "forge-docker" / "T7").is_file()


def test_unreachable_daemon_removes_nothing(project):
    repo, env, log, state = project
    _forge(env, repo, "docker", "label", "T7")
    state.write_text(json.dumps({"df_rc": 1, "ps": {"x": ["c1"]}}))
    out = _forge(env, repo, "docker", "clean", "T7")
    assert out.returncode == 1 and "removed nothing" in out.stdout
    assert _calls(log) == [["system", "df"]]
