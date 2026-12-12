"""Every implementing path reads the implementer rules (trial fixes 4 and 6).

The rules close defect classes that survived review in a head-to-head trial:
duplicated helpers, tests never seen failing, and rule tests never proven to
catch a broken rule. They only work if every path that writes code reads them.
"""

from __future__ import annotations

from pathlib import Path

SKILLS = Path(__file__).resolve().parents[2] / "skills"
RULES = (SKILLS / "_shared" / "implementer-rules.md").read_text(encoding="utf-8")


def _read(rel: str) -> str:
    return (SKILLS / rel).read_text(encoding="utf-8")


def test_rules_cover_look_first_red_first_mutation_proof_and_tables():
    assert "search the source tree for one that already does it" in RULES
    assert "run it to watch it fail" in RULES
    assert "break the code **once on purpose**" in RULES
    for domain in ("money", "security", "data-integrity"):
        assert domain in RULES
    assert "table-driven" in RULES and "exhaustive" in RULES


def test_every_implementing_path_points_at_the_rules():
    for rel in (
        "_shared/orchestrated-development.md",  # orchestrated implementer dispatch
        "run-epic/LOOP.md",                     # inline path
        "run-epic/PARALLEL.md",                 # worktree agents
        "new-feature/PHASES.md",
        "fix-bug/SKILL.md",
        "refactor/SKILL.md",
    ):
        assert "implementer-rules.md" in _read(rel), rel


def test_implementer_reports_the_mutation_proof():
    orch = _read("_shared/orchestrated-development.md")
    assert "rule → mutation → failing test" in orch


def test_database_integrity_habits_are_kept():
    for habit in ("foreign keys on", "`CHECK` constraints", "triggers for immutability"):
        assert habit in RULES, habit
