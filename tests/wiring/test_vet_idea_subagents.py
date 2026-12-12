"""Finding 7: vet-idea's advisors are independent subagents, not one model playing five roles."""

from pathlib import Path

SKILL = (Path(__file__).resolve().parents[2] / "skills" / "vet-idea" / "SKILL.md").read_text(encoding="utf-8")


def test_roles_dispatch_as_separate_subagents_in_one_message():
    assert "one subagent each" in SKILL and "in one message" in SKILL
    assert "no `Task`/subagent fan-out" not in SKILL
    assert "Task" in SKILL.split("---")[1]  # allowed-tools permits dispatch


def test_chairman_writes_no_take_and_dissent_survives():
    assert "it did not write any take" in SKILL
    assert "**Minority report:**" in SKILL
    for verdict in ("GO", "NO-GO", "RECONSIDER"):
        assert verdict in SKILL
    assert "**A NO-GO halts the run**" in SKILL
