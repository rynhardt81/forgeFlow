"""Plugin-eval cases stay loadable and free: each has a parseable prompt and
graders, and no grader calls a judge model (owner's rule: fixed, cheap runs)."""

import re
from pathlib import Path

import yaml

EVALS = Path(__file__).resolve().parents[2] / "tests" / "plugin-evals"
CASES = sorted(p for p in EVALS.iterdir() if (p / "prompt.md").is_file())
FREE = {"regex", "tool_used", "tool_order", "file_exists"}


def _fm(path: Path) -> dict:
    m = re.match(r"^---\n(.*?)\n---\n", path.read_text(encoding="utf-8"), re.S)
    return yaml.safe_load(m.group(1)) if m else {}


def test_every_case_has_frontmatter_and_free_graders():
    assert len(CASES) >= 5
    for case in CASES:
        assert _fm(case / "prompt.md").get("description"), case.name
        graders = sorted((case / "graders").glob("*.md"))
        assert graders, case.name
        for g in graders:
            assert _fm(g).get("type") in FREE, f"{case.name}/{g.name}"


def test_core_cases_guard_the_kept_rules():
    core = {c.name for c in CASES if "core" in (_fm(c / "prompt.md").get("tags") or [])}
    assert {"fix-bug-reproduces-first", "new-feature-builds-inline", "grilling-recommends-answers"} <= core


def test_readme_states_the_run_rule():
    readme = (EVALS / "README.md").read_text(encoding="utf-8")
    assert "started by hand" in readme and "fixed number of runs" in readme and "--max-cost-usd" in readme
