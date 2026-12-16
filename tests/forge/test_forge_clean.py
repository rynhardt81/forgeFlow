"""T1017: `forge clean` deletes build output an unattended build clears
(`rm` asks), and nothing else: only the fixed folder names, directly inside
the project root or a folder in it, never through a symlink or out of the
root. Any refusal deletes nothing."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

FORGE = Path(__file__).resolve().parents[2] / "scripts" / "forge" / "forge.py"
LISTED = (".next", "coverage", "test-results", "playwright-report")


def clean(root: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(root)}
    return subprocess.run([sys.executable, str(FORGE), "clean", *args], cwd=root,
                          capture_output=True, text=True, env=env)


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "p"
    for d in (".next/cache", "coverage", "test-results/a", "playwright-report", "apps/web/.next", "src", "dist"):
        (root / d).mkdir(parents=True)
    (root / ".next/cache/x").write_text("x")
    (root / "src/keep.ts").write_text("x")
    return root


def test_no_folder_removes_each_listed_folder_at_the_root(project):
    proc = clean(project)
    assert proc.returncode == 0, proc.stderr
    assert not any((project / d).exists() for d in LISTED)
    assert (project / "src/keep.ts").exists() and (project / "dist").exists()
    assert (project / "apps/web/.next").exists()


def test_a_folder_given_has_its_listed_folders_removed(project):
    proc = clean(project, "apps/web", "./src")
    assert proc.returncode == 0, proc.stderr
    assert not (project / "apps/web/.next").exists()
    assert (project / ".next").exists() and (project / "src/keep.ts").exists()


def test_a_missing_folder_is_not_an_error(tmp_path):
    (tmp_path / "p").mkdir()
    proc = clean(tmp_path / "p")
    assert proc.returncode == 0 and "nothing to remove" in proc.stdout


@pytest.mark.parametrize("path", ["..", "../p", "apps/../..", "/tmp", ".next", "apps/web/.next", "coverage",
                                  ".claude", ".git", "apps/.venv", "node_modules/x", "docs/tasks", "security"])
def test_a_way_out_or_a_listed_name_is_refused_and_nothing_is_deleted(project, path):
    proc = clean(project, ".", path)
    assert proc.returncode == 1 and "deleted nothing" in proc.stderr
    assert all((project / d).exists() for d in LISTED)


def test_a_protected_folder_reached_by_a_link_or_another_case_is_refused(project):
    (project / ".claude" / "coverage").mkdir(parents=True)
    (project / "docs" / "coverage").mkdir(parents=True)
    (project / "tools").symlink_to(project / ".claude")
    for path in ("tools", "DOCS", "Security"):
        assert clean(project, path).returncode == 1, path
    assert (project / ".claude" / "coverage").exists() and (project / "docs" / "coverage").exists()


def test_an_absolute_path_inside_the_root_is_refused(project):
    assert clean(project, str(project)).returncode == 1
    assert (project / ".next").exists()


def test_a_symlink_out_of_the_root_is_refused(project, tmp_path):
    outside = tmp_path / "outside"
    (outside / "web/.next").mkdir(parents=True)
    (outside / "web/.next/precious").write_text("x")
    (project / "linked").symlink_to(outside)
    assert clean(project, "linked/web").returncode == 1        # a folder that leads out
    (project / "coverage").rmdir()
    (project / "coverage").symlink_to(outside / "web/.next")
    assert clean(project).returncode == 1                       # a listed name that is a link
    assert (outside / "web/.next/precious").exists() and (project / ".next").exists()


def test_a_listed_name_linked_inside_the_root_is_refused_before_anything_is_deleted(project):
    (project / "coverage").rmdir()
    (project / "coverage").symlink_to(project / "src")
    proc = clean(project)
    assert proc.returncode == 1 and "symlink" in proc.stderr
    assert (project / ".next").exists() and (project / "src/keep.ts").exists()


def test_a_folder_git_tracks_is_refused(project):
    """Review of T1017: `src/coverage/` can be source code, never build output."""
    (project / "src/coverage").mkdir()
    (project / "src/coverage/policy.ts").write_text("x")
    subprocess.run(["git", "init", "-q"], cwd=project, check=True)
    subprocess.run(["git", "add", "src/coverage/policy.ts"], cwd=project, check=True)
    proc = clean(project, "src")
    assert proc.returncode == 1 and "git tracks" in proc.stderr
    assert (project / "src/coverage/policy.ts").exists()
    assert clean(project).returncode == 0          # untracked build output still goes
    assert not (project / ".next").exists()


def test_a_listed_name_that_is_a_file_is_refused(project):
    (project / "coverage").rmdir()
    (project / "coverage").write_text("not a folder")
    assert clean(project).returncode == 1 and (project / "coverage").exists()


def test_project_root_override_is_refused(project, tmp_path):
    other = tmp_path / "other"
    (other / ".next").mkdir(parents=True)
    proc = subprocess.run([sys.executable, str(FORGE), "--project-root", str(other), "clean"],
                          cwd=project, capture_output=True, text=True)
    assert proc.returncode == 1 and (other / ".next").exists()


def test_links_inside_a_cleaned_folder_are_not_followed(project, tmp_path):
    keep = tmp_path / "keep.txt"
    keep.write_text("x")
    (project / ".next/link").symlink_to(keep)
    assert clean(project).returncode == 0
    assert keep.exists()
