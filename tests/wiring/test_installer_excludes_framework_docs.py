"""The framework's own ISA.md, CHEATSHEET.md, plans/ and memories/ never ship to consumers."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SH = (ROOT / "scripts" / "install" / "install.sh").read_text(encoding="utf-8")
PS1 = (ROOT / "scripts" / "install" / "install.ps1").read_text(encoding="utf-8")
DOCS = ("ISA.md", "CHEATSHEET.md", "plans", "memories")


def test_every_install_sh_copy_site_excludes_framework_docs():
    sites = SH.count('"$FRAMEWORK_DIR/" "$PROJECT_DIR/.claude/"')
    assert sites >= 3
    for d in DOCS:
        assert SH.count(f"--exclude='/{d}'") >= sites, d


def test_install_ps1_excludes_framework_docs():
    assert PS1.count('"ISA.md", "CHEATSHEET.md", "plans", "memories"') >= 2
    assert "'ISA.md', 'CHEATSHEET.md', 'plans'" in PS1 and "'memories'," in PS1


def test_old_copies_are_removed_from_consumers():
    """Not cut-paths: these files legitimately exist in the framework repo, so a
    cut-paths entry would make `forge doctor` report them as orphans there."""
    sites = SH.count('"$FRAMEWORK_DIR/" "$PROJECT_DIR/.claude/"')
    for d in ("ISA.md", "CHEATSHEET.md"):
        assert SH.count(f'"$PROJECT_DIR/.claude/{d}"') >= sites, d
        assert f'".claude\\{d}"' in PS1, d
    # plans/: only the framework's own file names, never the whole directory
    assert SH.count('rm -f "$PROJECT_DIR/.claude/plans/$(basename "$_plan")"') >= sites
    assert '"$PROJECT_DIR/.claude/plans" \\' not in SH
    assert 'Join-Path $FrameworkDir "plans"' in PS1
