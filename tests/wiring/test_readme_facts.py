"""Finding 2: README facts must match the repo (version, agent count)."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
README = (ROOT / "README.md").read_text(encoding="utf-8")


def test_no_hard_coded_version_that_disagrees_with_VERSION():
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    for m in re.finditer(r"\*\*Current[^*]*\*\*:?\s*v?(\d+\.\d+\.\d+)", README):
        assert m.group(1) == version, m.group(0)


def test_every_agent_count_matches_the_agents_directory():
    count = len([p for p in (ROOT / "agents").glob("*.md") if p.name != "README.md"])
    for m in re.finditer(r"(\d+) framework agents", README):
        assert int(m.group(1)) == count, m.group(0)


def test_readme_says_validators_advise_and_lock_conflicts_exist():
    assert "skill validators advise; they never block" in README
    ops = (ROOT / "scripts" / "forge" / "registry_ops.py").read_text(encoding="utf-8")
    assert "class ScopeConflict" in ops and "file-scope conflict detection at lock time" in README
