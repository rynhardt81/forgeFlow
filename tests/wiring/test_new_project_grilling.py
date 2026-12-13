"""/new-project grills before the spec, with a stateful-policy checklist (trial fix 3).

In a head-to-head trial, the stricter policies (lock date forward-only,
posting accounts frozen once used) came from an upfront grilling; the run
without one chose those silently, and two became holes.
"""

from pathlib import Path

NP = Path(__file__).resolve().parents[2] / "skills" / "new-project"
SKILL = (NP / "SKILL.md").read_text(encoding="utf-8")
DOCS = (NP / "DOCS.md").read_text(encoding="utf-8")
PHASE2 = SKILL[SKILL.index("## Phase 2"):SKILL.index("## Phase 3")]


def test_phase_2_runs_grilling_with_recommended_answers_before_the_spec():
    assert "`/grilling`" in PHASE2
    assert "recommended answer" in PHASE2
    assert SKILL.index("## Phase 2") < SKILL.index("## Phase 3 — Spec")


def test_one_planning_entry_with_short_tickets_and_named_checks():
    assert "--change" in SKILL and "The one planning entry point" in SKILL
    assert "No file paths or code" in SKILL and "**checks**" in SKILL
    task = (NP.parents[1] / "templates" / "task.md").read_text(encoding="utf-8")
    for section in ("## What to build", "## Acceptance criteria", "## Checks", "## Anti-criteria"):
        assert section in task, section
    assert "forge.check.typecheck" in SKILL  # Stop-hook checks seeded at setup


def test_only_what_is_used_is_seeded():
    assert "Do not populate the `reference/` templates up front" in SKILL
    assert "--isa" not in SKILL


def test_policy_checklist_is_mandatory_and_complete():
    assert "stateful-policy checklist" in PHASE2
    assert "Never settle these silently" in PHASE2
    checklist = DOCS[DOCS.index("## Stateful-policy checklist"):]
    for item in ("Undo / reopen", "Change after first use",
                 "Delete / deactivate / reactivate", "Allowed where"):
        assert item in checklist, item


def test_no_question_count_cap_remains():
    assert "4-8 questions" not in SKILL
    assert "privacy" in PHASE2.lower()


def test_grilling_confirmation_is_folded_into_confirm_one():
    stops = SKILL[SKILL.index("## Confirmation Points (exactly two)"):SKILL.index("## Phase 1")]
    assert "closing \"shared understanding\" confirmation" in stops and "one stop, not two" in stops
    assert "its confirmation happens at CONFIRM #1" in PHASE2


def test_grilling_recommends_fewest_rules_and_no_extra_storage():
    grilling = (NP.parent / "grilling" / "SKILL.md").read_text(encoding="utf-8")
    assert "the one that adds the fewest rules" in grilling
    assert "no extra ban either" in grilling
    assert "no history, audit trail, versioning or log table the brief doesn't ask for" in grilling
