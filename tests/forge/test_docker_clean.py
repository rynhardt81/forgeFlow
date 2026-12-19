"""T1034: completing a task removes the Docker things named for it, nothing else.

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
if "--format" in a:
    print("\n".join(state.get(a[0], [])))
    sys.exit(0)
sys.stderr.write("in use\n" if state.get("rm_rc") else "")
sys.exit(state.get("rm_rc", 0))
'''


def _git(cwd, *args):
    subprocess.run(["git", "-c", "user.email=a@b", "-c", "user.name=a", *args],
                   cwd=cwd, check=True, capture_output=True)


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


def _removals(log):
    return [c for c in _calls(log) if "--format" not in c and c[:2] != ["system", "df"]]


def _daemon(state, t, **extra):
    """Ours, plus look-alikes that must survive: task T70 of the same
    project, another project's T7, a pinned compose volume, a bare name."""
    state.write_text(json.dumps({
        "ps": [f"aaa111 {t}-db", "bbb222 forge-other-abc123-t7-db", f"ccc333 {t}0-db", "ddd444 myproj-api-1", f"ggg777 copy-{t}-db"],
        "volume": [f"{t}_pgdata", "myproj_pgdata", f"{t}0_pgdata"],
        "network": [f"eee555 {t}_default", "fff666 bridge"],
        "image": [f"{t}-api:latest", f"{t}-api:v2", f"{t}0-api:latest", "myproj-api:latest", "<none>:<none>"],
        **extra,
    }))


def _label(env, repo):
    return _forge(env, repo, "docker", "label", "T7").stdout.split()[0]


def test_tag_shared_by_worktrees_and_unique_per_repository(tmp_path, project):
    repo = project[0]
    _git(repo, "commit", "-q", "--allow-empty", "-m", "x")
    _git(repo, "worktree", "add", "-q", str(tmp_path / "wt"))
    assert docker_clean.tag(tmp_path / "wt", "T7") == docker_clean.tag(repo, "T7")
    # Same folder name elsewhere, and two bare repos side by side.
    other = tmp_path / "elsewhere" / "proj"
    other.mkdir(parents=True)
    _git(other, "init", "-q")
    tags = {docker_clean.tag(repo, "T7"), docker_clean.tag(other, "T7")}
    # x_y and x-y give the same slug: only the hash tells them apart.
    for name in ("a.git", "b.git", "x_y.git", "x-y.git"):
        _git(tmp_path, "init", "-q", "--bare", f"repos/{name}")
        _git(tmp_path / "repos" / name, "worktree", "add", "-q", "--orphan", str(tmp_path / f"wt-{name}"))
        tags.add(docker_clean.tag(tmp_path / f"wt-{name}", "T7"))
    assert len(tags) == 6


@pytest.mark.parametrize("bad", ["", "T", "t7", "T7;x", "../T7"])
def test_bad_task_id_refuses_and_calls_nothing(project, bad):
    repo, env, log, _ = project
    assert _forge(env, repo, "docker", "clean", bad).returncode == 1
    assert _calls(log) == []


def test_complete_without_label_never_calls_docker(project):
    repo, env, log, _ = project
    assert _forge(env, repo, "task", "complete", "T7").returncode == 0
    assert _calls(log) == []


def test_complete_removes_only_what_is_named_for_the_task(project):
    repo, env, log, state = project
    t = _label(env, repo)
    _daemon(state, t)
    out = _forge(env, repo, "task", "complete", "T7", "--json")
    assert out.returncode == 0
    json.loads(out.stdout)  # the report goes to stderr: --json still parses
    assert _removals(log) == [
        ["rm", "-f", "-v", "aaa111"], ["volume", "rm", f"{t}_pgdata"],
        ["network", "rm", "eee555"], ["rmi", f"{t}-api:latest", f"{t}-api:v2"],
    ]
    assert all("prune" not in c for c in _calls(log)), "never prune: it reaches things not named for the task"
    assert "disk use before" in out.stderr and "build cache: not removed" in out.stderr
    assert not (repo / ".git" / "forge-docker" / "T7").exists()


def test_the_prefix_stored_by_label_is_the_one_removed(project):
    # A moved checkout hashes differently: the stored prefix still wins.
    repo, env, log, state = project
    _label(env, repo)
    stored = "forge-moved-abcdef-t7"
    (repo / ".git" / "forge-docker" / "T7").write_text(stored + "\n")
    _daemon(state, stored)
    assert _forge(env, repo, "docker", "clean", "T7").returncode == 0
    assert ["rm", "-f", "-v", "aaa111"] in _removals(log)


def test_relabelling_an_armed_task_keeps_its_prefix(project):
    repo, env, _, _ = project
    _label(env, repo)
    (repo / ".git" / "forge-docker" / "T7").write_text("forge-moved-abcdef-t7\n")
    assert _label(env, repo) == "forge-moved-abcdef-t7"


def test_failed_removal_keeps_the_marker_and_is_not_reported_removed(project):
    repo, env, log, state = project
    _daemon(state, _label(env, repo), rm_rc=1)
    out = _forge(env, repo, "docker", "clean", "T7")
    assert out.returncode == 1
    assert "not all removed" in out.stdout and "s removed:" not in out.stdout
    assert "disk use before" not in out.stdout and "again" in out.stdout
    assert (repo / ".git" / "forge-docker" / "T7").is_file()


def test_unreachable_daemon_removes_nothing(project):
    repo, env, log, state = project
    _label(env, repo)
    state.write_text(json.dumps({"df_rc": 1}))
    out = _forge(env, repo, "docker", "clean", "T7")
    assert out.returncode == 1 and "removed nothing" in out.stdout
    assert _calls(log) == [["system", "df"]]


def test_docker_missing_after_label_is_not_success(project, monkeypatch, capsys):
    # Faked in-process: on CI runners git and docker share /usr/bin, so a
    # trimmed PATH cannot hide one without the other.
    repo, env, _, _ = project
    _label(env, repo)
    monkeypatch.setattr(docker_clean.shutil, "which", lambda _: None)
    assert docker_clean.clean(repo, "T7") == 1
    assert "not on PATH" in capsys.readouterr().out


def test_a_timeout_midway_says_partial_and_keeps_the_marker(project, monkeypatch, capsys):
    repo, env, _, _ = project
    _label(env, repo)
    monkeypatch.setattr(docker_clean.shutil, "which", lambda _: "/x/docker")
    calls = []

    def fake(*args):
        calls.append(args)
        if args[:2] == ("system", "df"):
            return subprocess.CompletedProcess(args, 0, "df", "")
        raise subprocess.TimeoutExpired(["docker", *args], 120)

    monkeypatch.setattr(docker_clean, "_docker", fake)
    assert docker_clean.clean(repo, "T7") == 1
    assert "may be partial" in capsys.readouterr().out
    assert (repo / ".git" / "forge-docker" / "T7").is_file()


def test_completion_survives_git_missing(project, monkeypatch):
    repo = project[0]

    def boom(*a, **k):
        raise FileNotFoundError("git")

    monkeypatch.setattr(docker_clean.subprocess, "run", boom)
    docker_clean.on_complete(repo, "T7")  # must not raise
