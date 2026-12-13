"""T974: a refresh that cuts a framework directory keeps the project's own
`*.local*` files inside it (they held project rules) and warns about each.

Runs the real installer (the call site), not a copy of the helper.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
INSTALL = ROOT / "scripts" / "install" / "install.sh"


def _run(args, cwd):
    env = {**os.environ, "WIZARD_NO_OPEN": "1"}
    return subprocess.run(["bash", str(INSTALL), *args], cwd=cwd, env=env,
                          text=True, capture_output=True, timeout=300)


@pytest.mark.skipif(shutil.which("rsync") is None, reason="installer needs rsync")
def test_refresh_keeps_project_owned_files_in_a_cut_skill(tmp_path):
    proj = tmp_path / "proj"
    proj.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=proj, check=True)
    first = _run(["--mode", "full", "--yes", str(proj)], ROOT)
    assert first.returncode == 0, first.stdout[-2000:] + first.stderr[-2000:]

    cut = proj / ".claude" / "skills" / "reconcile-memory"   # listed in cut-paths.txt
    (cut / "cookbook").mkdir(parents=True)
    (cut / "SKILL.md").write_text("framework copy\n")
    (cut / "cookbook" / "steps.md").write_text("framework copy\n")
    (cut / "SKILL.local.md").write_text("project rule: never drop gates\n")
    (cut / "notes.local").mkdir()
    (cut / "notes.local" / "a.md").write_text("project notes\n")

    refresh = _run(["--mode", "refresh", "--yes", "--no-backup", str(proj)], ROOT)
    assert refresh.returncode == 0, refresh.stdout[-2000:] + refresh.stderr[-2000:]

    assert (cut / "SKILL.local.md").read_text() == "project rule: never drop gates\n"
    assert (cut / "notes.local" / "a.md").read_text() == "project notes\n"
    assert not (cut / "SKILL.md").exists()
    assert not (cut / "cookbook").exists()
    out = refresh.stdout + refresh.stderr
    assert "kept project-owned .claude/skills/reconcile-memory/SKILL.local.md" in out


@pytest.mark.skipif(shutil.which("rsync") is None, reason="installer needs rsync")
def test_refresh_still_removes_a_cut_skill_with_no_project_files(tmp_path):
    proj = tmp_path / "proj"
    proj.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=proj, check=True)
    assert _run(["--mode", "full", "--yes", str(proj)], ROOT).returncode == 0
    cut = proj / ".claude" / "skills" / "vet-idea"
    cut.mkdir(parents=True)
    (cut / "SKILL.md").write_text("framework copy\n")
    assert _run(["--mode", "refresh", "--yes", "--no-backup", str(proj)], ROOT).returncode == 0
    assert not cut.exists()


def test_install_ps1_mirrors_the_keep_rule():
    ps1 = (ROOT / "scripts" / "install" / "install.ps1").read_text(encoding="utf-8")
    assert "install.sh:cut_dir_keep_local" in ps1
    assert "'*.local.*'" in ps1 and "kept project-owned" in ps1
    # never -Recurse through links: the walk is by hand and checks ReparsePoint
    body = ps1[ps1.index("function Remove-CutDirKeepLocal"):]
    body = body[:body.index("\n}\n")]
    assert "ReparsePoint" in body and "-Recurse" not in body
