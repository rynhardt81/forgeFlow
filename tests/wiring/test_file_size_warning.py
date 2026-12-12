"""The 400-line service limit warns instead of forcing a split (trial fix 8).

A trial's main duplication came from splitting a service at the limit and
copying a totals loop into the new file. The limit now warns, and the rule
forbids splitting by copying.
"""

from pathlib import Path

RULE = (Path(__file__).resolve().parents[2] / "rules" / "coding-style.md").read_text(encoding="utf-8")


def test_service_limit_is_a_warning():
    assert "| Service | 400 | **Warning only**" in RULE
    assert "warning, not a blocker" in RULE


def test_splitting_by_copying_is_forbidden():
    assert "Never split by copying shared logic" in RULE
