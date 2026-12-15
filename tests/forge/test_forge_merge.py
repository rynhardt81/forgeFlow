"""T1005: `forge merge <PR>` merges a tier 1 or 2 PR in an unattended run.

`gh pr merge` always asks (shipped ask rule), so the merge tier never took
effect: every tier 1 and 2 PR waited for the owner like tier 3. The forge
command decides instead, and trusts nothing it is told: it recomputes the
tier from the PR's own diff, needs every check on the head green, the head
to be the reviewed commit, and for tier 2 the second review recorded.

`gh` is a fake on PATH that answers from a JSON file and logs its calls.
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

FORGE = Path(__file__).resolve().parents[2] / "scripts" / "forge" / "forge.py"

FAKE_GH = r'''#!/usr/bin/env python3
import json, os, sys
spec = json.load(open(os.environ["FAKE_GH_SPEC"]))
with open(os.environ["FAKE_GH_LOG"], "a") as log:
    log.write(json.dumps(sys.argv[1:]) + "\n")
args = sys.argv[1:]
key = " ".join(args[:2])
reply = spec.get(key)
if reply is None:
    print(f"fake gh: no reply for {key}", file=sys.stderr)
    sys.exit(4)
sys.stdout.write(reply.get("stdout", ""))
sys.stderr.write(reply.get("stderr", ""))
sys.exit(reply.get("code", 0))
'''


def git(repo: Path, *a: str) -> str:
    return subprocess.run(["git", "-c", "user.email=a@b", "-c", "user.name=a", *a], cwd=repo,
                          check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    (r / "README.md").write_text("x\n")
    (r / "docs" / "tasks").mkdir(parents=True)
    (r / "docs" / "tasks" / "registry.json").write_text(json.dumps({"epics": [], "tasks": [
        {"id": "T101", "epic": "E01", "name": "Write the guide", "status": "pr_pending", "category": ""}]}))
    git(r, "add", ".")
    git(r, "commit", "-q", "-m", "base")
    git(r, "switch", "-q", "-c", "feature/T101-x")
    return r


def change(repo: Path, path: str, text: str = "hello\n") -> str:
    f = repo / path
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text)
    git(repo, "add", path)
    git(repo, "commit", "-q", "-m", f"change {path}")
    return git(repo, "rev-parse", "HEAD")


def body(head: str, second: bool = False, extra: str = "") -> str:
    lines = ["## Summary", "A change.", "", "## Merge Danger", "**Merge tier:** 1", "",
             "## Pre-flight notes", f"- Review: clean at {head[:7]}"]
    if second:
        lines.append(f"- Second review: clean at {head[:7]}")
    return "\n".join(lines + [extra]) + "\n"


def run_merge(tmp_path, repo, *, head, pr_body, checks=None, checks_code=0, state="OPEN", draft=False,
              base="main", merge_code=0, view_code=0, extra_args=(), pr="12", branch="feature/T101-x",
              title="T101: write the guide", files=(), changed=None):
    checks = [{"name": "test", "state": "SUCCESS", "bucket": "pass"}] if checks is None else checks
    view = {"number": 12, "state": state, "isDraft": draft, "baseRefName": base, "headRefOid": head,
          "headRefName": branch, "title": title, "body": pr_body, "files": [{"path": f} for f in files],
            "changedFiles": len(files) if changed is None else changed}
    spec = {
        "pr view": {"stdout": json.dumps(view), "code": view_code},
        "pr checks": {"stdout": json.dumps(checks), "code": checks_code},
        "pr merge": {"stdout": "merged\n", "code": merge_code},
    }
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    gh = bin_dir / "gh"
    gh.write_text(FAKE_GH)
    gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
    (tmp_path / "spec.json").write_text(json.dumps(spec))
    log = tmp_path / "gh.log"
    log.write_text("")
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "CLAUDE_PROJECT_DIR": str(repo),
           "FAKE_GH_SPEC": str(tmp_path / "spec.json"), "FAKE_GH_LOG": str(log)}
    proc = subprocess.run([sys.executable, str(FORGE), "merge", pr, "--task", "T101", "--base", "main",
                           *extra_args], cwd=repo, capture_output=True, text=True, env=env)
    calls = [json.loads(line) for line in log.read_text().splitlines()]
    return proc, calls


def merged(calls) -> list:
    return [c for c in calls if c[:2] == ["pr", "merge"]]


def test_tier_1_merges_with_squash_title_and_head_pin(tmp_path, repo):
    head = change(repo, "docs/guide.md")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head))
    assert proc.returncode == 0, proc.stderr
    [m] = merged(calls)
    assert m[:3] == ["pr", "merge", "12"]
    assert "--squash" in m and "--delete-branch" in m
    assert m[m.index("--match-head-commit") + 1] == head
    assert m[m.index("--subject") + 1] == "T101: write the guide"
    assert not {"--admin", "--auto", "--merge", "--rebase"} & set(m)


def test_tier_3_is_refused(tmp_path, repo):
    head = change(repo, "db/migrations/001.sql", "create table t (id int);\n")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head, second=True))
    assert proc.returncode != 0 and "tier 3" in proc.stderr and "person" in proc.stderr
    assert not merged(calls)


def test_a_tier_passed_on_the_command_line_is_not_used(tmp_path, repo):
    head = change(repo, "db/migrations/001.sql", "create table t (id int);\n")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head, second=True), extra_args=("--tier", "1"))
    assert proc.returncode != 0 and not merged(calls)


def test_a_tier_claimed_in_the_pr_body_is_not_used(tmp_path, repo):
    """The body says tier 1 (see body()); the diff is a migration."""
    head = change(repo, "db/migrations/001.sql", "create table t (id int);\n")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head))
    assert proc.returncode != 0 and "tier 3" in proc.stderr and not merged(calls)


@pytest.mark.parametrize("checks,code", [
    ([{"name": "test", "state": "FAILURE", "bucket": "fail"}], 1),
    ([{"name": "test", "state": "PENDING", "bucket": "pending"}], 8),
    ([{"name": "lint", "state": "SUCCESS", "bucket": "pass"}, {"name": "test", "state": "IN_PROGRESS",
                                                               "bucket": "pending"}], 8),
    ([{"name": "test", "state": "CANCELLED", "bucket": "cancel"}], 1),
    ([], 0),
    ([{"name": "x", "state": "SKIPPED", "bucket": "skipping"}], 0),
])
def test_a_red_pending_or_missing_check_is_refused(tmp_path, repo, checks, code):
    head = change(repo, "docs/guide.md")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head), checks=checks, checks_code=code)
    assert proc.returncode != 0 and not merged(calls), proc.stderr


def test_a_skipped_check_beside_a_green_one_is_fine(tmp_path, repo):
    head = change(repo, "docs/guide.md")
    checks = [{"name": "test", "state": "SUCCESS", "bucket": "pass"}, {"name": "x", "state": "SKIPPED",
                                                                       "bucket": "skipping"}]
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head), checks=checks)
    assert proc.returncode == 0 and merged(calls), proc.stderr


def test_a_commit_after_the_review_is_refused(tmp_path, repo):
    reviewed = change(repo, "docs/guide.md")
    head = change(repo, "docs/guide.md", "changed after the review\n")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(reviewed))
    assert proc.returncode != 0 and "review" in proc.stderr and not merged(calls)


def test_no_review_line_is_refused(tmp_path, repo):
    head = change(repo, "docs/guide.md")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body="## Summary\nA change.\n")
    assert proc.returncode != 0 and not merged(calls)


def test_tier_2_needs_the_second_review_at_the_head(tmp_path, repo):
    first = change(repo, "src/app.py", "x = 1\n")
    head = change(repo, "src/app.py", "x = 2\n")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head))
    assert proc.returncode != 0 and "second review" in proc.stderr.lower() and not merged(calls)
    stale = body(head) + f"- Second review: clean at {first[:7]}\n"
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=stale)
    assert proc.returncode != 0 and not merged(calls)
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head, second=True))
    assert proc.returncode == 0 and merged(calls), proc.stderr


def test_a_proceed_anyway_override_is_refused(tmp_path, repo):
    head = change(repo, "docs/guide.md")
    pr_body = body(head, extra="**Override:** MUST-FIX bypassed via `--proceed-anyway`. Reason: x.")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=pr_body)
    assert proc.returncode != 0 and not merged(calls)


@pytest.mark.parametrize("kw", [dict(state="MERGED"), dict(state="CLOSED"), dict(draft=True), dict(base="develop")])
def test_a_pr_that_is_not_open_ready_and_on_the_base_is_refused(tmp_path, repo, kw):
    head = change(repo, "docs/guide.md")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head), **kw)
    assert proc.returncode != 0 and not merged(calls)


def test_a_head_missing_locally_is_refused(tmp_path, repo):
    change(repo, "docs/guide.md")
    ghost = "0123456789abcdef0123456789abcdef01234567"
    proc, calls = run_merge(tmp_path, repo, head=ghost, pr_body=body(ghost))
    assert proc.returncode != 0 and not merged(calls)


def test_gh_errors_fail_closed(tmp_path, repo):
    head = change(repo, "docs/guide.md")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head), view_code=1)
    assert proc.returncode != 0 and not merged(calls) and "Traceback" not in proc.stderr
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head), merge_code=1)
    assert proc.returncode != 0 and merged(calls) and "Traceback" not in proc.stderr


def test_a_bad_base_is_refused(tmp_path, repo):
    head = change(repo, "docs/guide.md")
    bin_proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head), base="--output=x")
    assert bin_proc.returncode != 0 and not merged(calls)


def test_an_unknown_task_is_a_clean_refusal(tmp_path, repo):
    head = change(repo, "docs/guide.md")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head), extra_args=())
    assert proc.returncode == 0  # control: T101 exists
    reg = repo / "docs" / "tasks" / "registry.json"
    reg.write_text(reg.read_text().replace('"T101"', '"T102"'))
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head))
    assert proc.returncode != 0 and not merged(calls) and "Traceback" not in proc.stderr


@pytest.mark.parametrize("pr", ["12abc", "-1", "0", "https://github.com/o/r/pull/12", "--repo=o/r"])
def test_the_pr_must_be_a_number(tmp_path, repo, pr):
    head = change(repo, "docs/guide.md")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head), pr=pr)
    assert proc.returncode != 0 and not calls


@pytest.mark.parametrize("branch,title", [("feature/T102-x", "T102: other"), ("feature/T1011-x", "T1011: other")])
def test_the_task_must_be_the_prs_own(tmp_path, repo, branch, title):
    """A harmless ticket named by the caller must not lower a risky PR's tier."""
    head = change(repo, "docs/guide.md")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head), branch=branch, title=title)
    assert proc.returncode != 0 and "T101" in proc.stderr and not merged(calls)


def test_the_task_in_the_title_alone_is_enough(tmp_path, repo):
    head = change(repo, "docs/guide.md")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head), branch="docs-guide")
    assert proc.returncode == 0 and merged(calls), proc.stderr


def test_githubs_file_list_counts_too(tmp_path, repo):
    """A path GitHub reports for the PR raises the tier even if the local diff lacks it."""
    head = change(repo, "docs/guide.md")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head),
                            files=["docs/guide.md", "db/migrations/002.sql"])
    assert proc.returncode != 0 and "tier 3" in proc.stderr and not merged(calls)


@pytest.mark.parametrize("wrap", ["<!-- {} -->", "```\n{}\n```"])
def test_review_lines_in_comments_or_code_do_not_count(tmp_path, repo, wrap):
    head = change(repo, "docs/guide.md")
    pr_body = "## Pre-flight notes\n" + wrap.format(f"Review: clean at {head[:7]}") + "\n"
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=pr_body)
    assert proc.returncode != 0 and not merged(calls)


def test_a_file_list_github_cut_short_is_refused(tmp_path, repo):
    head = change(repo, "docs/guide.md")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head), files=["docs/guide.md"], changed=300)
    assert proc.returncode != 0 and "incomplete" in proc.stderr and not merged(calls)


@pytest.mark.parametrize("bad_head", ["HEAD", "abc1234", "--output=x"])
def test_a_head_that_is_not_a_commit_id_is_refused(tmp_path, repo, bad_head):
    change(repo, "docs/guide.md")
    proc, calls = run_merge(tmp_path, repo, head=bad_head, pr_body=body("0" * 40))
    assert proc.returncode != 0 and not merged(calls)


def test_a_second_review_line_alone_is_not_the_review(tmp_path, repo):
    head = change(repo, "docs/guide.md")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=f"## Pre-flight notes\nSecond review: clean at {head[:7]}\n")
    assert proc.returncode != 0 and not merged(calls)


@pytest.mark.parametrize("wrap", ["    {}", "~~~\n{}\n~~~", "<!--\n{}", "```\n{}"])
def test_review_lines_in_code_or_open_comments_do_not_count(tmp_path, repo, wrap):
    head = change(repo, "docs/guide.md")
    pr_body = "## Pre-flight notes\n" + wrap.format(f"Review: clean at {head[:7]}") + "\n"
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=pr_body)
    assert proc.returncode != 0 and not merged(calls)


def test_every_ticket_the_pr_names_counts(tmp_path, repo):
    """The title also names a security ticket: its words make the PR tier 3."""
    reg = repo / "docs" / "tasks" / "registry.json"
    data = json.loads(reg.read_text())
    data["tasks"].append({"id": "T102", "epic": "E01", "name": "Rotate the auth token", "status": "pr_pending",
                          "category": "security"})
    reg.write_text(json.dumps(data))
    git(repo, "commit", "-qam", "registry")
    git(repo, "switch", "-q", "main")
    git(repo, "merge", "-q", "--ff-only", "feature/T101-x")
    git(repo, "switch", "-q", "feature/T101-x")
    head = change(repo, "docs/guide.md")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head), title="T101 + T102: guide and token")
    assert proc.returncode != 0 and "tier 3" in proc.stderr and not merged(calls)


def test_a_short_head_id_is_refused_even_when_the_body_cites_it(tmp_path, repo):
    head = change(repo, "docs/guide.md")
    proc, calls = run_merge(tmp_path, repo, head=head[:7], pr_body=body(head))
    assert proc.returncode != 0 and not merged(calls)
