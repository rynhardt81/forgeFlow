"""/run-epic ends the run (not each epic) with a simplify pass and an adversarial check."""

from pathlib import Path

RE = Path(__file__).resolve().parents[2] / "skills" / "run-epic"
SKILL = (RE / "SKILL.md").read_text(encoding="utf-8")
CLOSE = (RE / "CLOSE.md").read_text(encoding="utf-8")


def test_close_runs_after_the_loop_only_on_epic_empty():
    assert SKILL.index("## Step 3.5: Run close (once per run, not per epic)") < SKILL.index("## Step 4")
    assert "`epic-empty`" in CLOSE and "never on `--max-iter`" in CLOSE
    assert "--close" in SKILL


def test_simplify_runs_before_the_adversary():
    assert CLOSE.index("## 1. Simplify") < CLOSE.index("## 2. Adversarial check")
    assert "`/simplify`" in CLOSE and "<base>...<ref>" in CLOSE
    assert "no other non-backlog epic has open work" in CLOSE and "closed: <ref sha>" in CLOSE
    assert "epic-base:" in SKILL and "epic body file" in SKILL  # durable, written once
    assert "unless `--close`" in SKILL  # Step 1 must not refuse a close-only run


def test_adversary_sees_only_brief_standards_and_a_clean_clone():
    assert "git clone --no-local" in CLOSE
    assert "Never task bodies, ISAs, diffs or implementer reports" in CLOSE
    assert "public API only" in CLOSE


def test_findings_become_tasks_and_close_does_not_loop():
    assert "becomes a task in this epic" in CLOSE and "never deferred to E99" in CLOSE
    assert "close does not run a second time" in CLOSE


def test_no_single_ref_is_reported_not_faked():
    assert "do not fake it" in CLOSE
