"""T1018: `forge clean --scratch <path>...` deletes throwaway files the agent
wrote (`rm` asks), and nothing else: only untracked, not gitignored regular
source or test files inside the project root, outside dot-folders,
node_modules, docs/tasks and security. Any refusal deletes nothing."""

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
    # Code files throughout, so each refusal below is for its place, not its type.
    for f in ("tests/envprobe.test.ts", "src/lint-probe.ts", ".claude/skills/probe.ts", "docs/tasks/probe.ts",
              "node_modules/x/probe.js", "security/probe.ts", ".github/probe.ts",
              "server.key", "dump.sql", "creds.json", "notes.md", "Dockerfile", "infra.tfstate"):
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
    ".claude/skills/probe.ts", ".CLAUDE/skills/probe.ts", "docs/tasks/probe.ts", "DOCS/tasks/probe.ts",
    "node_modules/x/probe.js", "security/probe.ts", ".github/probe.ts", ".git/HEAD", ".git/config",
    "server.key", "dump.sql", "creds.json", "notes.md", "Dockerfile", "infra.tfstate",  # untracked, not code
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
    for f in ("src/app.ts", ".env.local", ".claude/skills/probe.ts", "docs/tasks/probe.ts", "ignored/probe.ts",
              "node_modules/x/probe.js", "security/probe.ts", ".github/probe.ts", "server.key", "dump.sql"):
        assert (project / f).exists(), f
    assert (project.parent / "outside.ts").exists()


def test_a_non_code_probe_is_pointed_at_the_scratchpad(project):
    proc = scratch(project, "dump.sql")
    assert proc.returncode == 1 and "scratchpad" in proc.stderr and (project / "dump.sql").exists()


def test_symlinks_are_refused(project):
    (project / "tests/link.ts").symlink_to(project / "src/app.ts")         # a link to a tracked file
    (project / "tests/claude").symlink_to(project / ".claude/skills")      # a folder leading into .claude
    (project / "tests/probe-link.ts").symlink_to(project / "tests/envprobe.test.ts")  # a link to a probe
    (project.parent / "ext").mkdir()
    (project.parent / "ext/secret.ts").write_text("x")
    (project / "tests/ext").symlink_to(project.parent / "ext")             # a folder leading out
    (project.parent / "secret.ts").write_text("x")
    (project / "tests/out.ts").symlink_to(project.parent / "secret.ts")    # a link out of the root
    for path in ("tests/link.ts", "tests/claude/probe.ts", "tests/out.ts", "tests/probe-link.ts", "tests/ext/secret.ts"):
        proc = scratch(project, path)
        assert proc.returncode == 1 and "deleted nothing" in proc.stderr, (path, proc.stderr)
    assert (project / "src/app.ts").exists() and (project / ".claude/skills/probe.ts").exists()
    assert (project / "tests/envprobe.test.ts").exists() and (project.parent / "ext/secret.ts").exists()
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


def test_one_file_named_twice_is_removed_once(project):
    proc = scratch(project, "tests/envprobe.test.ts", "./tests/envprobe.test.ts")
    assert proc.returncode == 0, proc.stderr
    assert not (project / "tests/envprobe.test.ts").exists()


# --- T1027: the AGENTS.md a tool writes into the project root (Next 16 on dev start) ------

def test_an_untracked_root_agents_md_is_scratch(project):
    (project / "AGENTS.md").write_text("generated")
    proc = scratch(project, "AGENTS.md")
    assert proc.returncode == 0 and not (project / "AGENTS.md").exists(), proc.stderr


@pytest.mark.parametrize("setup, path", [
    ("tracked", "AGENTS.md"),          # the owner's, committed
    ("ignored", "AGENTS.md"),          # gitignored
    ("nested", "docs/AGENTS.md"),      # not the root's
    ("other", "CLAUDE.md"),            # only AGENTS.md
])
def test_any_other_agents_md_or_markdown_is_not(project, setup, path):
    (project / "docs").mkdir(exist_ok=True)
    (project / path).write_text("hand-written")
    if setup == "tracked":
        git(project, "add", path)
        git(project, "commit", "-q", "-m", "agents")
    if setup == "ignored":
        (project / ".gitignore").write_text(".env*\nignored/\nAGENTS.md\n")
    proc = scratch(project, path)
    assert proc.returncode == 1 and (project / path).exists(), (setup, proc.stdout)
