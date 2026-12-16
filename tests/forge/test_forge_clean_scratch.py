"""T1018: `forge clean --scratch <path>...` deletes throwaway files the agent
wrote (`rm` asks), and nothing else: only untracked, not gitignored regular
files inside the project root, outside dot-folders, node_modules, docs/tasks
and security. Any refusal deletes nothing."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

FORGE = Path(__file__).resolve().parents[2] / "scripts" / "forge" / "forge.py"


def scratch(root: Path, *paths: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(root)}
    return subprocess.run([sys.executable, str(FORGE), "clean", "--scratch", *paths], cwd=root,
                          capture_output=True, text=True, env=env)


def git(root: Path, *a: str) -> None:
    subprocess.run(["git", "-c", "user.email=a@b", "-c", "user.name=a", *a], cwd=root, check=True,
                   capture_output=True)


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "p"
    for d in ("src", "tests", ".claude/skills", "docs/tasks", "node_modules/x", "security", ".github"):
        (root / d).mkdir(parents=True)
    (root / ".gitignore").write_text(".env*\nignored/\n")
    (root / "src/app.ts").write_text("tracked")
    git(root, "init", "-q")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "base")
    # Untracked, not ignored: the agent's probes, and files in protected places.
    for f in ("tests/envprobe.test.ts", "src/lint-probe.ts", ".claude/skills/probe.md", "docs/tasks/probe.json",
              "node_modules/x/probe.js", "security/probe.md", ".github/probe.yml"):
        (root / f).write_text("probe")
    (root / ".env.local").write_text("SECRET=1")
    (root / "ignored").mkdir()
    (root / "ignored/probe.ts").write_text("x")
    return root


def test_an_untracked_probe_is_removed(project):
    proc = scratch(project, "tests/envprobe.test.ts", "./src/lint-probe.ts")
    assert proc.returncode == 0, proc.stderr
    assert not (project / "tests/envprobe.test.ts").exists() and not (project / "src/lint-probe.ts").exists()
    assert "removed tests/envprobe.test.ts" in proc.stdout
    assert (project / "src/app.ts").exists()


@pytest.mark.parametrize("bad", [
    "src/app.ts",                      # tracked
    ".env.local", "ignored/probe.ts",  # gitignored
    "src", "tests",                    # folders
    ".claude/skills/probe.md", ".CLAUDE/skills/probe.md", "docs/tasks/probe.json", "DOCS/tasks/probe.json",
    "node_modules/x/probe.js", "security/probe.md", ".github/probe.yml", ".git/HEAD", ".git/config",
    "../outside.ts", "/etc/hosts", "missing.ts", ".", "",
])
def test_refused_paths_delete_nothing(project, bad):
    """Every argument is checked first: one refusal and the probe stays too."""
    if not (project / ".CLAUDE").exists() and bad.startswith((".CLAUDE", "DOCS")):
        pytest.skip("case-sensitive file system: the folder is simply missing")
    (project.parent / "outside.ts").write_text("x")
    proc = scratch(project, "tests/envprobe.test.ts", bad)
    assert proc.returncode == 1 and "deleted nothing" in proc.stderr, (bad, proc.stdout, proc.stderr)
    assert (project / "tests/envprobe.test.ts").exists()
    for f in ("src/app.ts", ".env.local", ".claude/skills/probe.md", "docs/tasks/probe.json",
              "node_modules/x/probe.js", "security/probe.md", ".github/probe.yml"):
        assert (project / f).exists(), f
    assert (project.parent / "outside.ts").exists()


def test_symlinks_are_refused(project):
    (project / "tests/link.ts").symlink_to(project / "src/app.ts")         # a link to a tracked file
    (project / "tests/claude").symlink_to(project / ".claude/skills")      # a folder leading into .claude
    (project.parent / "secret.ts").write_text("x")
    (project / "tests/out.ts").symlink_to(project.parent / "secret.ts")    # a link out of the root
    for path in ("tests/link.ts", "tests/claude/probe.md", "tests/out.ts"):
        proc = scratch(project, path)
        assert proc.returncode == 1 and "deleted nothing" in proc.stderr, (path, proc.stderr)
    assert (project / "src/app.ts").exists() and (project / ".claude/skills/probe.md").exists()
    assert (project.parent / "secret.ts").exists() and (project / "tests/link.ts").is_symlink()


def test_no_path_and_project_root_are_refused(project):
    assert scratch(project).returncode == 1
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(project)}
    proc = subprocess.run([sys.executable, str(FORGE), "--project-root", str(project), "clean", "--scratch",
                           "tests/envprobe.test.ts"], cwd=project, capture_output=True, text=True, env=env)
    assert proc.returncode == 1 and (project / "tests/envprobe.test.ts").exists()


def test_outside_a_git_repo_nothing_is_scratch(tmp_path):
    (tmp_path / "probe.ts").write_text("x")
    proc = scratch(tmp_path, "probe.ts")
    assert proc.returncode == 1 and (tmp_path / "probe.ts").exists()
