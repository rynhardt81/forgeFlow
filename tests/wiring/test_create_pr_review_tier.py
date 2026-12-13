"""/create-pr reviews on two axes, adding security only where the stakes justify it.

T970 scaled review by door and blast radius into three tiers (up to nine
reviewers, usually run twice). A head-to-head trial showed that depth did not
change the result, so the tiers became: Spec + Standards always, a security
reviewer only for auth, permissions, personal data or real payments (not ledger
arithmetic), one review pass, one fix pass, at most one re-review. A one-way
change still gets a second full pass over the whole diff after fixes.
"""

from __future__ import annotations

from pathlib import Path

SKILLS = Path(__file__).resolve().parents[2] / "skills"
SKILL_DIR = SKILLS / "create-pr"
GATES = (SKILL_DIR / "GATES.md").read_text(encoding="utf-8")
SKILL = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
TWO_AXIS = (SKILL_DIR / "TWO-AXIS.md").read_text(encoding="utf-8")
ORCH = (SKILLS / "_shared" / "orchestrated-development.md").read_text(encoding="utf-8")
REVIEW_SET = GATES[GATES.index("**Review set**"):GATES.index("**Reuse a review already run.**")]
STEP_37 = SKILL[SKILL.index("## Step 3.7"):SKILL.index("## Step 3.8")]


def test_no_specialist_fan_out_or_tiers_remain():
    for gone in ("pr-review-toolkit", "Agent selection", "| **3**", "Select specialists"):
        assert gone not in GATES and gone not in STEP_37, gone


def test_two_axes_always_and_security_only_when_needed():
    assert "**Spec** + **Standards** axes" in REVIEW_SET
    assert "`security-boss`" in REVIEW_SET
    for trigger in ("**auth**", "**permissions**", "**personal data**", "**real payments**"):
        assert trigger in REVIEW_SET, trigger
    assert "`security-boss`" in STEP_37 and "not ledger arithmetic" in STEP_37


def test_ledger_maths_does_not_fire_the_security_reviewer():
    """Trial: security-boss fired on journals and lock dates as 'money' and found nothing new."""
    assert "ledger postings, journals, totals, VAT" in REVIEW_SET
    assert "is not security-sensitive" in REVIEW_SET
    one_way_row = next(l for l in REVIEW_SET.splitlines() if l.startswith("| **One-way**"))
    assert "security-boss" not in one_way_row  # one-way alone is two reviewers, not three


def test_hard_floors_are_always_one_way():
    assert "auth, permissions, real payments, security, and schema once a database is deployed" in REVIEW_SET
    assert "always one-way" in REVIEW_SET
    assert "Schema before first deployment is two-way." in REVIEW_SET
    assert "When unsure, treat it as deployed." in REVIEW_SET
    assert "a schema migration" in REVIEW_SET and "a release gate" in REVIEW_SET


def test_one_way_keeps_the_second_full_pass_as_a_hard_floor():
    assert "second full pass over the whole diff" in REVIEW_SET
    assert "never dropped" in REVIEW_SET


def test_one_pass_one_fix_at_most_one_re_review():
    assert "only when the fix changed code" in REVIEW_SET
    assert "One review pass, one fix pass, at most one re-review." in REVIEW_SET
    assert "at most one re-review of the fix diff" in STEP_37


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


def test_ledgered_review_is_reused_and_orchestrated_mode_uses_the_same_axes():
    assert "`/create-pr` Step 3.7" in ORCH  # orchestrated mode reviews once, through create-pr
    assert "**Reuse a review already run.**" in GATES
    assert ":!docs/tasks/" in GATES  # ledger/task-state commits must not defeat reuse
    assert "reuse a clean review already run in this conversation" in STEP_37
