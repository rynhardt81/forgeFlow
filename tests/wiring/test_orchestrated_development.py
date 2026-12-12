"""Inline is the default; subagents only where the three questions say so.

A head-to-head trial measured a fresh implementer subagent per task at about
2x the time and 3x the tokens of building inline, for the same result.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKILLS = ROOT / "skills"
DOC = (SKILLS / "_shared" / "orchestrated-development.md").read_text(encoding="utf-8")


def _read(rel: str) -> str:
    return (SKILLS / rel).read_text(encoding="utf-8")


def test_the_three_questions_are_written_once_and_cited_in_claude_md():
    for q in ("flood the main session's context", "different tools, permissions or a cheaper model",
              "run in parallel with other work"):
        assert q in DOC, q
    assert "All three no → do it inline" in DOC
    claude = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    assert "_shared/orchestrated-development.md" in claude and "three questions" in claude


def test_implementing_is_inline_and_reviewers_stay_subagents():
    assert "| Implementing a task | no, no, no | **inline**" in DOC
    assert "The two reviewers (Spec, Standards)" in DOC


def test_run_epic_builds_inline_and_orchestration_is_opt_in():
    step1 = _read("run-epic/SKILL.md").split("## Step 1")[1].split("## Step 2")[0]
    assert "Tasks are built inline" in step1 and "default yes" not in step1
    assert "`--orchestrate`" in _read("run-epic/SKILL.md")
    execute = _read("run-epic/LOOP.md").split("## Execute")[1].split("## Review")[0]
    assert execute.index("Inline (the default)") < execute.index("Orchestrated (only with")


def test_no_pr_runs_still_get_the_two_axis_review():
    review = _read("run-epic/LOOP.md").split("## Review")[1].split("## Verify")[0]
    assert "Under `--no-pr` run the same review set here" in review
    assert "No further rounds" in review


def test_orchestrated_mode_keeps_one_fix_pass_and_suite_run():
    assert "once. One re-review of the fix diff" in DOC
    assert "Run the full suite yourself once" in DOC
    assert "_shared/model-routing.md" in DOC and "session model" in DOC


def test_resume_restores_the_answer():
    assert "orchestrated: yes|no" in _read("reflect/flows/resume.md")
