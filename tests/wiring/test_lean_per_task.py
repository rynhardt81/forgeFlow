"""Round 2: duplicate per-task steps cut, hard floors kept; epic close runs after auto-merge."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKILLS = ROOT / "skills"


def _read(rel: str) -> str:
    return (SKILLS / rel).read_text(encoding="utf-8")


def _section(text: str, start: str, end: str) -> str:
    return text[text.index(start):text.index(end, text.index(start))]


CREATE_PR = _read("create-pr/SKILL.md")


def test_local_review_bot_is_opt_in():
    step = _section(CREATE_PR, "## Step 3.8", "## Step 3.9")
    assert "only with `--local-review`" in step and "`/run-epic` path" in step
    assert "`--local-review` (adds Step 3.8)" in CREATE_PR


def test_docs_refresh_runs_once_per_epic_not_per_pr():
    step = _section(CREATE_PR, "## Step 3.9", "## Step 4")
    assert "Skipped under `/run-epic`" in step
    assert "## 3. Docs, once" in _read("run-epic/CLOSE.md")


def test_new_feature_has_one_review_and_one_security_review():
    nf = _read("new-feature/SKILL.md")
    assert "subagent_type" not in nf
    assert "/create-pr" in nf
    gates = _read("create-pr/GATES.md")
    assert "business-logic flaws" in gates and "the one security review per change" in gates


def test_suite_runs_once_and_is_reused():
    assert "Run the full suite yourself once" in _read("_shared/orchestrated-development.md")
    assert "the full suite once, at the end of the task" in _read("run-epic/LOOP.md")
    assert "printed in this conversation at the current `HEAD`" in CREATE_PR


def test_hard_floors_survive_the_cut():
    gates = _read("create-pr/GATES.md")
    assert "second full pass over the whole diff" in gates and "never dropped" in gates
    # E97 T978: the merge rule lives once, in GATES.md → Merge tier; LOOP applies it.
    tier = gates[gates.index("## Merge tier"):gates.index("## Step 3.8")]
    assert "one-way or hard-floor, whatever the paths say" in tier
    assert "never self-merged" in tier
    # The tier is worked out before the push and stated in the PR body.
    step37 = _read("create-pr/SKILL.md").split("## Step 3.7")[1].split("## Step 3.8")[0]
    assert "forge merge-tier" in step37 and "tier 2–3" in step37
    assert _read("create-pr/TEMPLATES.md").count("**Merge tier:**") == 2
    loop = _read("run-epic/LOOP.md")
    assert "**Tier 3 is merged only on the owner's go-ahead.**" in loop  # T1027: theirs, never the build's
    assert "create-pr/GATES.md` → Merge tier" in loop


def test_auto_merge_merges_on_green_then_completes():
    merge = _section(_read("run-epic/LOOP.md"), "## Merge (on `--auto-merge`, or the owner's go-ahead)", "## Complete")
    # T1005: the merge itself is `forge merge`, which applies the tier; the
    # loop never runs gh pr merge (an ask rule it would stall on).
    # T1024: forge merge runs forge restack, which completes the merged ticket
    order = ["gh pr checks", "forge.py merge", "git pull --ff-only"]
    assert [merge.index(x) for x in order] == sorted(merge.index(x) for x in order)
    assert "completes the merged ticket (no separate `task complete`)" in merge
    fenced = merge.split("```bash", 1)[1].split("```", 1)[0]
    assert "gh pr merge" not in fenced


def test_close_gate_on_real_cli_runs_after_the_last_merge(tmp_path):
    """The exact CLOSE.md command: pending while a PR is open, [] after the merge completes it."""
    close = _read("run-epic/CLOSE.md")
    line = next(l for l in close.splitlines() if "task ls --status ready" in l)
    argv = line.split("forge.py ", 1)[1].split()
    (tmp_path / "docs" / "tasks").mkdir(parents=True)
    (tmp_path / "docs" / "tasks" / "registry.json").write_text(
        '{"project":"t","version":"1","settings":{},"stats":{},"tasks":[],"epics":[]}')
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(tmp_path)}
    forge = [sys.executable, "-B", str(ROOT / "scripts" / "forge" / "forge.py")]

    def run(*a):
        return subprocess.run(forge + list(a), env=env, check=True, capture_output=True, text=True).stdout

    run("epic", "add", "E1", "--name", "m")
    run("epic", "add", "E99", "--name", "backlog")
    run("epic", "status", "E99", "backlog")
    run("task", "add", "T1", "--epic", "E1", "--name", "a")
    run("task", "add", "T9", "--epic", "E99", "--name", "parked")  # backlog never blocks the close
    run("task", "lock", "T1", "--session", "s1")
    run("task", "pr", "T1")
    assert [t["id"] for t in json.loads(run(*argv))] == ["T1"]   # PR open: close pending
    run("task", "complete", "T1")                                 # auto-merge completed it
    assert json.loads(run(*argv)) == []                           # close runs now
