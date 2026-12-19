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
        "new-feature/SKILL.md",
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


def test_mutants_run_in_the_foreground_with_a_hard_timeout():
    """Re-run: a looping mutant hung a background test run for 21 minutes."""
    assert "in the foreground, one mutant at a time, only the one test file" in RULES
    assert "hard timeout" in RULES
    assert "times out counts as **caught**" in RULES


def test_background_jobs_get_a_deadline():
    section = RULES[RULES.index("## 6. Every background job has a deadline"):]
    assert "kill it and report it as a failure" in section


def test_long_background_jobs_check_in_unasked():
    """T1032: 25 owner messages in one pilot were 'status?' / 'is it stuck?'."""
    section = RULES[RULES.index("## 6. Every background job"):RULES.index("## 7.")]
    for phrase in ("more than about 5 minutes", "Monitor", "ScheduleWakeup",
                   "one line for the owner, unasked", "two check-ins in a row"):
        assert phrase in section, phrase
    create_pr = _read("create-pr/SKILL.md")
    assert "check-ins: `_shared/implementer-rules.md` §6" in create_pr  # review agents (3.7)
    assert "No polling loop" not in create_pr
    assert "implementer-rules.md` §6 for what it waits on" in _read("run-epic/LOOP.md")  # --orchestrate
