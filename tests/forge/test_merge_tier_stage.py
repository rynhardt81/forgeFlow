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
