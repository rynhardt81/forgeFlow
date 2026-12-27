"""T1070: a local edit of the task registry never lowers the merge tier.

The ticket's name and category raise the tier (a ticket about auth waits for a
person). They were read from the working tree alone, so an uncommitted rename
took a tier 3 PR to tier 2. The committed copies, at the base and the PR's
head, now count beside the local one, and any of them can raise it.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest
from test_forge_merge import FORGE, body, change, git, merged, repo, run_merge  # noqa: F401

REGISTRY = "docs/tasks/registry.json"


def text(name="Tidy the page", category="", task="T101") -> str:
    return json.dumps({"epics": [], "tasks": [
        {"id": task, "epic": "E01", "name": name, "status": "pr_pending", "category": category}]})


def on_base(repo, content):  # noqa: F811
    """Commit the registry on main, then go back to a ticket branch on top of it."""
    git(repo, "switch", "-q", "main")
    change(repo, REGISTRY, content)
    git(repo, "push", "-q", "origin", "main")
    git(repo, "switch", "-q", "-C", "feature/T101-x")


def tier(repo) -> dict:  # noqa: F811
    proc = subprocess.run([sys.executable, str(FORGE), "merge-tier", "--base", "main", "--task", "T101", "--json"],
                          cwd=repo, capture_output=True, text=True,
                          env={**os.environ, "CLAUDE_PROJECT_DIR": str(repo)})
    return json.loads(proc.stdout)


@pytest.mark.parametrize("risky", [{"name": "Change the login"}, {"category": "security"}], ids=["name", "category"])
def test_a_local_rename_does_not_lower_the_tier(tmp_path, repo, risky):  # noqa: F811
    on_base(repo, text(**risky))
    head = change(repo, "src/page.py")
    (repo / REGISTRY).write_text(text())
    assert tier(repo)["tier"] == 3
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head, second=True))
    assert proc.returncode == 1 and "tier 3" in proc.stderr
    assert not merged(calls)


def test_nor_for_a_closing_pr_that_names_the_ticket(tmp_path, repo):  # noqa: F811
    on_base(repo, text("Change the login"))
    head = change(repo, "docs/guide.md")
    (repo / REGISTRY).write_text(text())
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head), task=None, branch="chore/run-close",
                            title="chore: close the run (T101)")
    assert proc.returncode == 1 and "tier 3" in proc.stderr
    assert not merged(calls)


def test_nor_one_committed_on_the_branch(repo):  # noqa: F811
    on_base(repo, text("Change the login"))
    change(repo, REGISTRY, text())
    change(repo, "src/page.py")
    assert tier(repo)["tier"] == 3


def test_a_ticket_filed_on_the_branch_counts_as_committed_there(repo):  # noqa: F811
    on_base(repo, text(task="T900"))
    change(repo, REGISTRY, text("Change the login"))
    change(repo, "src/page.py")
    (repo / REGISTRY).write_text(text())
    assert tier(repo)["tier"] == 3


def test_a_local_name_still_raises_it(repo):  # noqa: F811
    on_base(repo, text())
    change(repo, "src/page.py")
    assert tier(repo)["tier"] == 2
    (repo / REGISTRY).write_text(text("Change the login"))
    assert tier(repo)["tier"] == 3


def test_a_registry_git_does_not_track_is_read_locally(repo):  # noqa: F811
    git(repo, "switch", "-q", "main")
    git(repo, "rm", "-q", "--cached", REGISTRY)
    git(repo, "commit", "-q", "-m", "untrack")
    git(repo, "switch", "-q", "-C", "feature/T101-x")
    change(repo, "src/page.py")
    (repo / REGISTRY).write_text(text())
    assert tier(repo)["tier"] == 2
    (repo / REGISTRY).write_text(text("Change the login"))
    assert tier(repo)["tier"] == 3


@pytest.mark.parametrize("broken", ["{", "[]", '{"tasks": 5}', '{"tasks": [5]}'])
def test_a_committed_registry_that_cannot_be_read_is_tier_3(tmp_path, repo, broken):  # noqa: F811
    on_base(repo, broken)
    head = change(repo, "src/page.py")
    (repo / REGISTRY).write_text(text())
    assert tier(repo)["tier"] == 3
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head, second=True))
    assert proc.returncode == 1 and "a person merges" in proc.stderr
    assert not merged(calls)


@pytest.mark.parametrize("link", ["docs", "docs/tasks", REGISTRY])
def test_a_registry_committed_behind_a_symlink_is_tier_3(repo, link):  # noqa: F811
    """git does not look through a link, so it holds no readable registry there."""
    git(repo, "switch", "-q", "main")
    (repo / link).rename(repo / "planning")
    (repo / link).symlink_to("../" * link.count("/") + "planning")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "link")
    git(repo, "switch", "-q", "-C", "feature/T101-x")
    change(repo, "src/page.py")
    (repo / REGISTRY).write_text(text())
    out = tier(repo)
    assert out["tier"] == 3 and "symlink" in out["reason"]


def test_other_files_and_links_in_docs_are_not_the_registry(repo):  # noqa: F811
    on_base(repo, text())
    (repo / "docs" / "tasks" / "notes.md").write_text("notes\n")
    (repo / "docs" / "link.md").symlink_to("../README.md")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "docs")
    change(repo, "src/page.py")
    assert tier(repo)["tier"] == 2


def test_a_project_in_a_subfolder_reads_its_own_registry(repo):  # noqa: F811
    on_base(repo, text())
    git(repo, "switch", "-q", "main")
    change(repo, f"app/{REGISTRY}", text("Change the login"))
    git(repo, "switch", "-q", "-C", "feature/T101-x")
    change(repo, "app/src/page.py")
    (repo / "app" / REGISTRY).write_text(text())
    assert tier(repo / "app")["tier"] == 3


def test_a_commit_git_cannot_list_is_never_read_as_not_committed(repo):  # noqa: F811
    sys.path.insert(0, str(FORGE.parent))
    import forge
    with pytest.raises(ValueError, match="could not be read"):
        forge._ticket_words(repo, ("0" * 40,), "T101")


def test_a_file_name_that_is_not_utf_8_does_not_matter(repo):  # noqa: F811
    blob = git(repo, "rev-parse", "HEAD:README.md")
    subprocess.run(["git", "update-index", "-z", "--index-info"], cwd=repo, check=True,
                   input=f"100644 {blob}\t".encode() + b"docs/caf\xe9.md\0")  # macOS cannot hold it on disk
    git(repo, "commit", "-q", "-m", "latin-1 name")
    git(repo, "branch", "-f", "main", "HEAD")
    (repo / "src").mkdir()
    (repo / "src" / "page.py").write_text("x\n")
    git(repo, "add", "src")
    git(repo, "commit", "-q", "-m", "page")
    assert tier(repo)["tier"] == 2


@pytest.mark.parametrize("folder", ["docs", "docs/tasks"])
def test_a_registry_in_a_submodule_is_tier_3(repo, folder):  # noqa: F811
    git(repo, "rm", "-q", "-r", "--cached", folder)
    git(repo, "update-index", "--add", "--cacheinfo", f"160000,{git(repo, 'rev-parse', 'HEAD')},{folder}")
    git(repo, "commit", "-q", "-m", "submodule")
    git(repo, "branch", "-f", "main", "HEAD")
    change(repo, "src/page.py")
    out = tier(repo)
    assert out["tier"] == 3 and "submodule" in out["reason"]
