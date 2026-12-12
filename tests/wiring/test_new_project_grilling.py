"""/new-project grills before the PRD, with a stateful-policy checklist (trial fix 3).

In a head-to-head trial, the stricter policies (lock date forward-only,
posting accounts frozen once used) came from an upfront grilling; the run
without one chose those silently, and two became holes.
"""

from pathlib import Path

NP = Path(__file__).resolve().parents[2] / "skills" / "new-project"
SKILL = (NP / "SKILL.md").read_text(encoding="utf-8")
DOCS = (NP / "DOCS.md").read_text(encoding="utf-8")
PHASE2 = SKILL[SKILL.index("## Phase 2"):SKILL.index("## Phase 3")]


def test_phase_2_runs_grilling_with_recommended_answers_before_the_prd():
    assert "`/grilling`" in PHASE2
    assert "recommended answer" in PHASE2
    assert SKILL.index("## Phase 2") < SKILL.index("## Phase 3 — PRD")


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
