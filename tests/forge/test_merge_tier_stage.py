"""T1017: the merge tier follows the project stage the owner sets.

In a `greenfield` project (never deployed, no real data) the migration, auth,
money, outbound-message and deletion reasons, and CLAUDE.md / AGENTS.md, are
tier 2; in a `live` or unset one they stay tier 3. `.claude/`, hooks, CI and
the stage file itself are tier 3 in every stage. The stage is read from the
base commit, so the agent's own working tree or branch cannot change it.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "forge"))
from merge_tier import STAGE_FILE, merge_tier, stage_of  # noqa: E402

FORGE = Path(__file__).resolve().parents[2] / "scripts" / "forge" / "forge.py"
MIGRATION_AND_AUTH = ["db/migrations/001_users.sql", "src/auth/session.ts"]


@pytest.mark.parametrize("stage", ["live", "", "Greenfield", "greenfield # set by owner", "green field"])
def test_live_or_unset_keeps_tier3(stage):
    assert merge_tier(MIGRATION_AND_AUTH, stage=stage_of(stage))[0] == 3
    assert merge_tier(MIGRATION_AND_AUTH)[0] == 3


@pytest.mark.parametrize("paths", [
    MIGRATION_AND_AUTH, ["src/billing/invoice.ts"], ["src/mail/send.ts"], ["src/jobs/purge.ts"],
    ["CLAUDE.md"], ["AGENTS.md"], ["apps/web/CLAUDE.md"], ["docs/CLAUDE.md"]])
def test_greenfield_lowers_the_listed_reasons_to_tier2(paths):
    tier, reason = merge_tier(paths, stage="greenfield")
    assert tier == 2 and "greenfield" in reason, reason
    assert merge_tier(paths, stage="live")[0] == 3


def test_greenfield_ticket_words_are_tier2():
    assert merge_tier(["src/app/page.tsx"], name="Add login page", stage="greenfield")[0] == 2
    assert merge_tier(["src/app/page.tsx"], name="Add login page")[0] == 3


@pytest.mark.parametrize("path", [
    STAGE_FILE, ".claude/settings.json", ".claude/CLAUDE.md", ".github/workflows/ci.yml",
    "hooks/pre-push", ".husky/pre-commit", "package.json", "scripts/CLAUDE.md"])
def test_control_plane_and_the_stage_file_stay_tier3_in_every_stage(path):
    for stage in ("greenfield", "live"):
        assert merge_tier([path, "src/auth/x.ts"], stage=stage)[0] == 3, (path, stage)
        assert merge_tier([path], stage=stage)[0] == 3, (path, stage)


def test_greenfield_never_lowers_below_tier2():
    assert merge_tier(["db/migrations/001.sql", "docs/a.md"], stage="greenfield")[0] == 2
    assert merge_tier(["tests/test_auth.py"], stage="greenfield")[0] == 2


def g(repo: Path, *a: str) -> str:
    return subprocess.run(["git", "-c", "user.email=a@b", "-c", "user.name=a", *a], cwd=repo,
                          check=True, capture_output=True, text=True).stdout.strip()


def tier_cli(repo: Path) -> dict:
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(repo)}
    proc = subprocess.run([sys.executable, str(FORGE), "merge-tier", "--base", "main", "--json"],
                          cwd=repo, capture_output=True, text=True, env=env)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def make_repo(tmp_path: Path, stage: "str | None", *, link: bool = False) -> Path:
    repo = tmp_path / "r"
    repo.mkdir()
    g(repo, "init", "-q", "-b", "main")
    (repo / ".claude").mkdir()
    if stage is not None:
        if link:  # git stores a link's target text, so this blob reads "greenfield"
            (repo / ".claude" / stage).write_text(stage)
            (repo / STAGE_FILE).symlink_to(stage)
        else:
            (repo / STAGE_FILE).write_text(stage + "\n")
    (repo / "README.md").write_text("x\n")
    g(repo, "add", ".")
    g(repo, "commit", "-q", "-m", "base")
    g(repo, "switch", "-q", "-c", "feature/x")
    for p in MIGRATION_AND_AUTH:
        (repo / p).parent.mkdir(parents=True, exist_ok=True)
        (repo / p).write_text("x\n")
    g(repo, "add", ".")
    g(repo, "commit", "-q", "-m", "change")
    return repo


def test_cli_reads_greenfield_from_the_base(tmp_path):
    assert tier_cli(make_repo(tmp_path, "greenfield"))["tier"] == 2


def test_cli_without_a_stage_file_is_live(tmp_path):
    assert tier_cli(make_repo(tmp_path, None))["tier"] == 3


def test_cli_a_symlinked_stage_file_is_live(tmp_path):
    assert tier_cli(make_repo(tmp_path, "greenfield", link=True))["tier"] == 3


def test_cli_ignores_the_working_tree_and_the_branch(tmp_path):
    """The agent writes greenfield on its branch and in the tree: the base still says live."""
    repo = make_repo(tmp_path, "live")
    (repo / STAGE_FILE).write_text("greenfield\n")
    assert tier_cli(repo)["tier"] == 3            # uncommitted
    g(repo, "add", STAGE_FILE)
    g(repo, "commit", "-q", "-m", "stage")
    out = tier_cli(repo)                          # committed on the branch: tier 3 for the stage file itself
    assert out["tier"] == 3 and STAGE_FILE in out["reason"]


# --- T1033: the review set comes from the same signal ------------------------------------

from merge_tier import REVIEW, review_set  # noqa: E402

HARD_FLOORS = [["db/migrations/001_users.sql"], ["src/auth/session.ts"], ["src/billing/invoice.ts"],
               ["src/notify/email.ts"], ["src/jobs/purge_old.ts"], ["CLAUDE.md"]]


@pytest.mark.parametrize("paths", HARD_FLOORS)
@pytest.mark.parametrize("stage", ["live", "greenfield"])
def test_a_hard_floor_gets_the_full_review_set_in_every_stage(paths, stage):
    tier, reason = merge_tier(paths, stage=stage)
    assert review_set(tier, reason) == REVIEW[3], (paths, stage, tier, reason)


def test_docs_and_tests_get_the_light_set_and_source_the_standard_one():
    assert review_set(*merge_tier(["docs/guide.md", "tests/test_x.py"])) == REVIEW[1]
    assert review_set(*merge_tier(["src/ui/button.tsx"])) == REVIEW[2]
    assert review_set(*merge_tier(["src/ui/button.tsx"], stage="greenfield")) == REVIEW[2]
    assert review_set(*merge_tier([".github/workflows/ci.yml"], stage="greenfield")) == REVIEW[3]


@pytest.mark.parametrize("tier", [0, 3, 4, None])
def test_an_unknown_tier_fails_closed_to_full(tier):
    assert review_set(tier, "") == REVIEW[3]


def test_merge_tier_prints_the_review_set(tmp_path):
    def git(*a):
        subprocess.run(["git", "-c", "user.email=a@b", "-c", "user.name=a", *a], cwd=tmp_path, check=True,
                       capture_output=True)
    git("init", "-q", "-b", "main")
    git("commit", "-q", "--allow-empty", "-m", "x")
    git("checkout", "-q", "-b", "feature/T1-x")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "a.md").write_text("a\n")
    git("add", "-A")
    git("commit", "-q", "-m", "doc")
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "CLAUDE_PROJECT_DIR": str(tmp_path)}
    out = subprocess.run([sys.executable, str(FORGE), "merge-tier", "--base", "main", "--json"], cwd=tmp_path,
                         capture_output=True, text=True, env=env)
    assert json.loads(out.stdout)["review"] == REVIEW[1], out.stdout + out.stderr
    text = subprocess.run([sys.executable, str(FORGE), "merge-tier", "--base", "main"], cwd=tmp_path,
                          capture_output=True, text=True, env=env).stdout
    assert f"Review set: {REVIEW[1]}" in text
    bad = subprocess.run([sys.executable, str(FORGE), "merge-tier", "--base", "nope", "--json"], cwd=tmp_path,
                         capture_output=True, text=True, env=env)
    assert json.loads(bad.stdout)["review"] == REVIEW[3]
