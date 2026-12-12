"""Finding 3/4/5-adjacent: TDD is invocable before a test file is open, docs agree on rule loading, mock drift is named."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_tdd_is_an_invocable_credited_skill():
    skill = (ROOT / "skills" / "tdd" / "SKILL.md").read_text(encoding="utf-8")
    assert "name: tdd" in skill and "author: Matt Pocock" in skill
    assert "/tdd" in (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    assert "`tdd` from v1.3.2" in (ROOT / "THIRD-PARTY-NOTICES.md").read_text(encoding="utf-8")


def test_mock_drift_is_named_where_tests_are_written():
    for rel in ("skills/tdd/SKILL.md", "rules/testing.md"):
        assert "**Mock drift**" in (ROOT / rel).read_text(encoding="utf-8"), rel


def test_rule_headers_agree_with_claude_md_on_loading():
    claude = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    assert "Write" in claude and "single-file Bash read" in claude
    for rule in (ROOT / "rules").glob("*.md"):
        text = rule.read_text(encoding="utf-8")
        assert "with the Read tool only" not in text, rule.name


def test_glossary_format_bolds_other_terms():
    fmt = (ROOT / "skills" / "domain-modeling" / "GLOSSARY-FORMAT.md").read_text(encoding="utf-8")
    assert "**Bold other glossary terms inside a definition.**" in fmt
    assert "places an **Order**" in fmt
