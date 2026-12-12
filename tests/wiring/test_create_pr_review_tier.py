"""/create-pr reviews on two axes, adding security only where the stakes justify it.

T970 scaled review by door and blast radius into three tiers (up to nine
reviewers, usually run twice). A head-to-head trial showed that depth did not
change the result, so the tiers became: Spec + Standards always, a security
reviewer for one-way or security-sensitive changes, one pass by default. The
hard floors survive: hard-floor domains are always one-way, and a one-way change
still gets a second full pass over the whole diff after fixes.
"""

from __future__ import annotations

from pathlib import Path

SKILLS = Path(__file__).resolve().parents[2] / "skills"
SKILL_DIR = SKILLS / "create-pr"
GATES = (SKILL_DIR / "GATES.md").read_text(encoding="utf-8")
SKILL = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
TWO_AXIS = (SKILL_DIR / "TWO-AXIS.md").read_text(encoding="utf-8")
ORCH = (SKILLS / "_shared" / "orchestrated-development.md").read_text(encoding="utf-8")
REVIEW_SET = GATES[GATES.index("**Review set**"):GATES.index("**Reuse the task review.**")]
STEP_37 = SKILL[SKILL.index("## Step 3.7"):SKILL.index("## Step 3.8")]


def test_no_specialist_fan_out_or_tiers_remain():
    for gone in ("pr-review-toolkit", "Agent selection", "| **3**", "Select specialists"):
        assert gone not in GATES and gone not in STEP_37, gone


def test_two_axes_always_and_security_only_when_needed():
    assert "**Spec** + **Standards** axes" in REVIEW_SET
    assert "`security-boss`" in REVIEW_SET
    for trigger in ("auth", "permissions", "money movement", "personal data"):
        assert trigger in REVIEW_SET, trigger
    assert "one-way" in STEP_37 and "`security-boss`" in STEP_37


def test_hard_floors_are_always_one_way():
    assert "schema, auth, money paths, security" in REVIEW_SET
    assert "always one-way" in REVIEW_SET
    assert "a release gate" in REVIEW_SET


def test_one_way_keeps_the_second_full_pass_as_a_hard_floor():
    assert "second full pass over the whole diff" in REVIEW_SET
    assert "never dropped" in REVIEW_SET
    assert "full pass over BASE..HEAD by every reviewer" in ORCH


def test_one_pass_by_default_second_only_after_must_fix_changes():
    assert "only if MUST-FIX fixes changed code" in REVIEW_SET
    assert "a second pass only when MUST-FIX fixes changed code" in STEP_37


def test_review_set_is_recorded_and_ties_go_up():
    assert "Pre-flight notes" in REVIEW_SET
    assert "take the larger set" in REVIEW_SET


def test_standards_axis_checks_dry_across_the_whole_tree():
    assert "## DRY across the whole source tree" in TWO_AXIS
    standards = TWO_AXIS[TWO_AXIS.index('description: "Standards axis review"'):]
    assert "read the whole repository" in standards
    assert "search src/ with rg" in standards
    assert "| Standards: (b) duplicates an existing helper/type/validator, or a copied block | `MUST-FIX` |" in TWO_AXIS


def test_spec_axis_never_skipped_without_a_spec():
    assert "Never skip it" in TWO_AXIS
    assert "skip the Spec dispatch" not in TWO_AXIS


def test_task_review_is_the_two_axis_review_and_create_pr_reuses_it():
    assert "create-pr/TWO-AXIS.md" in ORCH
    assert "review clean at <head7>" in ORCH
    assert "**Reuse the task review.**" in GATES
    assert ":!docs/tasks/" in GATES  # ledger/task-state commits must not defeat reuse
    assert "reuse the orchestrated task review" in STEP_37
