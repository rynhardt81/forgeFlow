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
key = " ".join(args[:2]) + (" state" if args[-2:] == ["--json", "state"] else "")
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
    # T1024: forge merge runs forge restack, which reads origin
    git(tmp_path, "init", "-q", "--bare", "origin.git")
    git(r, "remote", "add", "origin", str(tmp_path / "origin.git"))
    git(r, "push", "-q", "origin", "main")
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


def run_merge(tmp_path, repo, *, head, pr_body, checks=None, state="OPEN", draft=False,
              base="main", merge_code=0, view_code=0, extra_args=(), pr="12", branch="feature/T101-x",
              title="T101: write the guide", files=None, changed=None, base_oid=None, after_state=None,
              pre_args=(), cross=False, task="T101"):
    checks = [{"__typename": "CheckRun", "name": "test", "status": "COMPLETED", "conclusion": "SUCCESS"}] \
        if checks is None else checks
    if files is None:  # what GitHub would list: the PR's own diff
        files = git(repo, "diff", "--name-only", "--no-renames", "main...HEAD").split() if head != "HEAD" else []
    view = {"number": 12, "state": state, "isDraft": draft, "baseRefName": base,
            "baseRefOid": base_oid or git(repo, "rev-parse", "main"), "headRefOid": head,
            "headRefName": branch, "title": title, "body": pr_body, "files": [{"path": f} for f in files],
            "changedFiles": len(files) if changed is None else changed, "statusCheckRollup": checks,
            "isCrossRepository": cross}
    spec = {
        "pr view": {"stdout": json.dumps(view), "code": view_code},
        # what GitHub reports after the merge call: by default, merged unless it failed
        "pr view state": {"stdout": "not json" if after_state == "<unreadable>" else
                          json.dumps({"state": after_state or ("OPEN" if merge_code else "MERGED")})},
        "pr merge": {"stdout": "merged\n", "stderr": "" if not merge_code else "merge failed\n",
                     "code": merge_code},
        "pr list": {"stdout": "[]"},  # T1024: no PR stacked on it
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
    which = ["--task", task] if task else ["--closing"]
    proc = subprocess.run([sys.executable, str(FORGE), *pre_args, "merge", pr, *which, "--base", "main",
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
    # T1024: no --delete-branch: deleting first closes stacked PRs; restack deletes it after
    assert "--squash" in m and "--delete-branch" not in m
    assert "completed T101" in proc.stdout, proc.stdout
    assert m[m.index("--match-head-commit") + 1] == head
    assert m[m.index("--subject") + 1] == "T101: write the guide"
    assert not {"--admin", "--auto", "--merge", "--rebase"} & set(m)


@pytest.mark.parametrize("method", ["squash", "merge", "rebase"])
def test_the_project_merge_method_reaches_gh(tmp_path, repo, method):
    """T1030: a project that merges with merge commits (or rebases) says so in git config."""
    git(repo, "config", "forge.mergeMethod", method)
    head = change(repo, "docs/guide.md")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head))
    assert proc.returncode == 0, proc.stderr
    [m] = merged(calls)
    assert {"--squash", "--merge", "--rebase"} & set(m) == {f"--{method}"}
    assert m[m.index("--match-head-commit") + 1] == head
    assert ("--subject" in m) == (method == "squash")  # the title is a squash commit's subject only


@pytest.mark.parametrize("value", ["Merge", "squash-merge", "", "fast-forward"])
def test_an_unknown_merge_method_is_refused_not_squashed(tmp_path, repo, value):
    git(repo, "config", "forge.mergeMethod", value)
    head = change(repo, "docs/guide.md")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head))
    assert proc.returncode != 0 and "forge.mergeMethod" in proc.stderr, proc.stderr
    assert not merged(calls)


def test_the_owner_command_uses_the_project_merge_method(tmp_path, repo):
    git(repo, "config", "forge.mergeMethod", "merge")
    head = change(repo, "db/migrations/001.sql", "create table t (id int);\n")
    proc, _ = run_merge(tmp_path, repo, head=head, pr_body=body(head, second=True))
    [line] = [x for x in proc.stdout.splitlines() if "waits for you" in x]
    assert line.endswith(f"gh pr checks 12 --watch && gh pr merge 12 --merge --match-head-commit {head}")


def test_tier_3_is_refused(tmp_path, repo):
    head = change(repo, "db/migrations/001.sql", "create table t (id int);\n")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head, second=True))
    assert proc.returncode != 0 and "tier 3" in proc.stderr and "person" in proc.stderr
    assert not merged(calls)


def test_a_pr_a_person_merges_is_announced_with_its_merge_command(tmp_path, repo):
    """T1018: the line /run-epic repeats until the owner merges it."""
    head = change(repo, "db/migrations/001.sql", "create table t (id int);\n")
    proc, _ = run_merge(tmp_path, repo, head=head, pr_body=body(head, second=True))
    [line] = [x for x in proc.stdout.splitlines() if "waits for you" in x]
    assert line.startswith("PR #12 waits for you to merge: tier 3 (")
    # T1027: one command for the owner, filled in with GitHub's full head: wait for CI, then merge that head
    assert line.endswith("a person merges. Merge command (in Claude Code type ! before it; in a terminal run it as "
                         f"is): gh pr checks 12 --watch && gh pr merge 12 --squash --match-head-commit {head}")


def test_a_refusal_the_loop_fixes_itself_is_not_announced(tmp_path, repo):
    head = change(repo, "docs/guide.md")
    proc, _ = run_merge(tmp_path, repo, head=head, pr_body="no review line\n")
    assert proc.returncode != 0 and "waits for you" not in proc.stdout + proc.stderr


def test_a_tier_passed_on_the_command_line_is_not_used(tmp_path, repo):
    head = change(repo, "db/migrations/001.sql", "create table t (id int);\n")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head, second=True), extra_args=("--tier", "1"))
    assert proc.returncode != 0 and not merged(calls)


def test_a_tier_claimed_in_the_pr_body_is_not_used(tmp_path, repo):
    """The body says tier 1 (see body()); the diff is a migration."""
    head = change(repo, "db/migrations/001.sql", "create table t (id int);\n")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head))
    assert proc.returncode != 0 and "tier 3" in proc.stderr and not merged(calls)


def run(name, status="COMPLETED", conclusion=""):
    return {"__typename": "CheckRun", "name": name, "status": status, "conclusion": conclusion}


@pytest.mark.parametrize("checks", [
    [run("test", conclusion="FAILURE")],
    [run("test", "IN_PROGRESS")],
    [run("lint", conclusion="SUCCESS"), run("test", "QUEUED")],
    [run("test", conclusion="CANCELLED")],
    [run("lint", conclusion="SUCCESS"), {"__typename": "StatusContext", "context": "ci/x", "state": "PENDING"}],
    [run("lint", conclusion="SUCCESS"), {"__typename": "StatusContext", "context": "ci/x", "state": "ERROR"}],
    [],
    [run("x", conclusion="SKIPPED")],
    [run("lint", conclusion="SUCCESS"), "not a check"],
])
def test_a_red_pending_or_missing_check_is_refused(tmp_path, repo, checks):
    head = change(repo, "docs/guide.md")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head), checks=checks)
    assert proc.returncode != 0 and not merged(calls), proc.stderr


def test_a_skipped_check_beside_a_green_one_is_fine(tmp_path, repo):
    head = change(repo, "docs/guide.md")
    checks = [run("test", conclusion="SUCCESS"), run("x", conclusion="SKIPPED"),
              {"__typename": "StatusContext", "context": "ci/y", "state": "SUCCESS"}]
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


def test_a_moved_local_base_does_not_lower_the_tier(tmp_path, repo):
    """`git branch -f main HEAD` empties a local diff; the base GitHub reports does not move."""
    base = git(repo, "rev-parse", "main")
    head = change(repo, "db/migrations/002.sql")
    git(repo, "branch", "-f", "main", "HEAD")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head), base_oid=base, files=["docs/x.md"])
    assert proc.returncode != 0 and "tier 3" in proc.stderr and not merged(calls)


@pytest.mark.parametrize("call", ["**Door:** one-way", "**Merge tier:** 3 — waits for the owner"])
def test_a_body_that_raises_the_tier_is_obeyed(tmp_path, repo, call):
    head = change(repo, "src/routes.py")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head, second=True, extra=call))
    assert proc.returncode != 0 and "a person merges" in proc.stderr and not merged(calls)


def test_another_project_root_is_refused(tmp_path, repo):
    head = change(repo, "docs/guide.md")
    decoy = tmp_path / "decoy"
    decoy.mkdir()
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head),
                            pre_args=("--project-root", str(decoy)))
    assert proc.returncode != 0 and not merged(calls)


def test_a_lowercase_ticket_in_the_branch_still_counts(tmp_path, repo):
    reg = repo / "docs" / "tasks" / "registry.json"
    data = json.loads(reg.read_text())
    data["tasks"].append({"id": "T102", "epic": "E01", "name": "Rotate the auth token", "status": "pr_pending",
                          "category": "security"})
    reg.write_text(json.dumps(data))
    head = change(repo, "docs/guide.md")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head), branch="feature/t102-tokens")
    assert proc.returncode != 0 and not merged(calls)


def test_a_merge_gh_reports_failed_but_github_did_is_reported_merged(tmp_path, repo):
    """gh merges on GitHub, then its local checkout can fail on a dirty registry."""
    head = change(repo, "docs/guide.md")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head), merge_code=1, after_state="MERGED")
    assert proc.returncode == 0 and "Merged PR 12" in proc.stdout and "after GitHub merged it" in proc.stdout


def test_a_merge_that_failed_on_github_is_reported_unmerged(tmp_path, repo):
    head = change(repo, "docs/guide.md")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head), merge_code=1)
    assert proc.returncode == 1 and "was not merged" in proc.stderr


def test_a_queued_merge_is_not_reported_merged_or_restacked(tmp_path, repo):
    """T1031: with a merge queue, gh pr merge exits 0 having only queued the PR."""
    head = change(repo, "docs/guide.md")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head), after_state="OPEN")
    assert proc.returncode == 1 and merged(calls)
    assert "Merged PR" not in proc.stdout and "completed T101" not in proc.stdout
    assert "PR #12 waits for you: gh pr merge took it but GitHub reports it OPEN" in proc.stdout
    assert not [c for c in calls if c[:2] == ["pr", "list"]]  # no restack


def test_an_unreadable_state_after_the_merge_call_is_not_called_a_queue(tmp_path, repo):
    head = change(repo, "docs/guide.md")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head), after_state="<unreadable>")
    assert proc.returncode == 1 and merged(calls) and "Merged PR" not in proc.stdout
    assert "its state could not be read" in proc.stdout and "merge queue" not in proc.stdout


def test_the_body_create_pr_writes_is_accepted(tmp_path, repo):
    """TEMPLATES.md's Pre-flight evidence lines, as the loop fills them, pass the command."""
    tmpl = (Path(__file__).resolve().parents[2] / "skills" / "create-pr" / "TEMPLATES.md").read_text()
    lines = [ln for ln in tmpl.splitlines() if ln.startswith(("Review: clean at", "Second review: clean at"))]
    assert lines, "TEMPLATES.md lost its evidence lines"
    head = change(repo, "docs/guide.md")
    pr_body = "## Pre-flight notes\n" + "\n".join(ln.replace("<sha7>", head[:7]) for ln in lines) + "\n"
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=pr_body, title="docs: write the guide (T101)",
                            branch="feature/write-guide")
    assert proc.returncode == 0 and merged(calls), proc.stderr


def test_a_lowercase_ticket_in_the_title_is_the_task(tmp_path, repo):
    head = change(repo, "docs/guide.md")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head), title="docs: guide (t101)",
                            branch="feature/guide")
    assert proc.returncode == 0 and merged(calls), proc.stderr


def test_an_empty_github_file_list_is_refused(tmp_path, repo):
    head = change(repo, "docs/guide.md")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head), files=[])
    assert proc.returncode != 0 and "incomplete" in proc.stderr and not merged(calls)


def test_any_project_root_flag_is_refused_even_the_repo_itself(tmp_path, repo):
    head = change(repo, "docs/guide.md")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head), pre_args=("--project-root", str(repo)))
    assert proc.returncode == 1 and "without --project-root" in proc.stderr and not merged(calls)


def test_a_check_that_is_not_an_object_is_a_clean_refusal(tmp_path, repo):
    head = change(repo, "docs/guide.md")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head),
                            checks=[run("lint", conclusion="SUCCESS"), "not a check"])
    assert proc.returncode == 1 and "no readable checks" in proc.stderr and not merged(calls)


# T1017: a greenfield project merges its migration and auth PRs at tier 2.
@pytest.fixture
def greenfield(repo):
    git(repo, "switch", "-q", "main")
    (repo / ".claude").mkdir()
    (repo / ".claude" / "project-stage").write_text("greenfield\n")
    git(repo, "add", ".claude/project-stage")
    git(repo, "commit", "-q", "-m", "owner: greenfield")
    git(repo, "switch", "-q", "-C", "feature/T101-x", "main")
    return repo


def test_greenfield_tier_2_migration_merges_unprompted(tmp_path, greenfield):
    change(greenfield, "src/auth/login.ts")
    head = change(greenfield, "db/migrations/001.sql", "create table t (id int);\n")
    door = "**Door:** two-way · **Merge tier:** 2"
    proc, calls = run_merge(tmp_path, greenfield, head=head, pr_body=body(head, second=True, extra=door))
    assert proc.returncode == 0, proc.stderr
    assert "greenfield" in proc.stdout and len(merged(calls)) == 1


def test_greenfield_one_way_door_still_waits(tmp_path, greenfield):
    """A one-way line in a greenfield PR is some other door (a release): a person merges."""
    head = change(greenfield, "src/auth/login.ts")
    proc, calls = run_merge(tmp_path, greenfield, head=head,
                            pr_body=body(head, second=True, extra="**Door:** one-way"))
    assert proc.returncode == 1 and "one-way" in proc.stderr and not merged(calls)


def test_greenfield_still_needs_the_second_review(tmp_path, greenfield):
    head = change(greenfield, "db/migrations/001.sql", "create table t (id int);\n")
    proc, calls = run_merge(tmp_path, greenfield, head=head, pr_body=body(head))
    assert proc.returncode == 1 and "Second review" in proc.stderr and not merged(calls)


def test_greenfield_explicit_tier_3_still_waits(tmp_path, greenfield):
    head = change(greenfield, "src/auth/login.ts")
    proc, calls = run_merge(tmp_path, greenfield, head=head,
                            pr_body=body(head, second=True, extra="**Merge tier:** 3"))
    assert proc.returncode == 1 and not merged(calls)


def test_live_one_way_door_still_waits(tmp_path, repo):
    head = change(repo, "src/app/page.tsx")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head, second=True, extra="**Door:** one-way"))
    assert proc.returncode == 1 and "one-way" in proc.stderr and not merged(calls)


def test_greenfield_stage_change_is_tier_3(tmp_path, greenfield):
    (greenfield / ".claude" / "project-stage").write_text("live\n")
    git(greenfield, "add", ".claude/project-stage")
    git(greenfield, "commit", "-q", "-m", "stage")
    head = git(greenfield, "rev-parse", "HEAD")
    proc, calls = run_merge(tmp_path, greenfield, head=head, pr_body=body(head, second=True))
    assert proc.returncode == 1 and "tier 3" in proc.stderr and not merged(calls)


def test_a_greenfield_branch_on_a_live_base_stays_tier_3(tmp_path, repo):
    """The agent's own PR (or tree) saying greenfield never counts: the base is read."""
    change(repo, ".claude/project-stage", "greenfield\n")
    head = change(repo, "db/migrations/001.sql", "create table t (id int);\n")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head, second=True))
    assert proc.returncode == 1 and "tier 3" in proc.stderr and not merged(calls)


def test_a_pr_from_another_repository_is_refused(tmp_path, repo):
    """T1024: forge merge then restacks and deletes the head branch, which is
    only ever this repo's own."""
    head = change(repo, "docs/guide.md")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head), cross=True)
    assert proc.returncode != 0 and "another repository" in proc.stderr
    assert not merged(calls)


# T1064: a run's closing PR names no ticket; forge merge --closing takes it, with
# the same tier, review and check rules, and only from its branch, only records.
CLOSE = "chore/run-close"


def test_a_closing_pr_merges_with_the_same_checks(tmp_path, repo):
    change(repo, "docs/epics/E01-x/summary.md")
    head = change(repo, "docs/tasks/registry.json", '{"epics": [], "tasks": []}\n')
    # the registry is no doc: tier 2, so the second review is needed, as for a ticket
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head), task=None, branch=CLOSE,
                            title="chore: close the run")
    assert proc.returncode == 1 and "Second review" in proc.stderr and not merged(calls)
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head, second=True), task=None, branch=CLOSE,
                            title="chore: close the run")
    assert proc.returncode == 0, proc.stderr
    [m] = merged(calls)
    assert m[m.index("--match-head-commit") + 1] == head


def test_a_closing_pr_with_agent_instructions_is_tier_3_on_a_live_project(tmp_path, repo):
    head = change(repo, "CLAUDE.md")  # tier 3 on a live project: a person merges
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head, second=True), task=None, branch=CLOSE,
                            title="chore: close the run")
    assert proc.returncode == 1 and not merged(calls)
    assert "tier 3" in proc.stderr


@pytest.mark.parametrize("path", ["src/app.ts", "supabase/migrations/0001_x.sql", "package.json",
                                  ".github/workflows/ci.yml", "tests/helpers.ts", "tests/test_settings.py"])
def test_a_closing_pr_that_holds_source_or_config_is_refused(tmp_path, repo, path):
    change(repo, "docs/tasks/registry.json", '{"epics": [], "tasks": []}\n')
    head = change(repo, path)
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head, second=True), task=None, branch=CLOSE,
                            title="chore: close the run")
    assert proc.returncode == 1 and not merged(calls), proc.stderr
    assert "a closing PR holds only" in proc.stderr


def test_a_ticket_shipped_from_a_run_close_branch_with_task_is_completed(tmp_path, repo):
    head = change(repo, "docs/guide.md")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head), branch="chore/run-close-docs",
                            title="docs: run close (T101)")
    assert proc.returncode == 0 and merged(calls), proc.stderr
    assert "completed T101" in proc.stdout


def test_a_suffixed_run_close_branch_is_accepted(tmp_path, repo):
    head = change(repo, "docs/guide.md")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head), task=None,
                            branch="chore/run-close-docs", title="docs: close the run")
    assert proc.returncode == 0 and merged(calls), proc.stderr


def test_agent_instructions_merge_at_tier_2_in_a_greenfield_project(tmp_path, repo):
    git(repo, "switch", "-q", "main")
    change(repo, ".claude/project-stage", "greenfield\n")
    git(repo, "push", "-q", "origin", "main")
    git(repo, "switch", "-q", "-c", CLOSE)
    head = change(repo, "CLAUDE.md")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head), task=None, branch=CLOSE)
    assert proc.returncode == 1 and "Second review" in proc.stderr and not merged(calls)
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head, second=True), task=None, branch=CLOSE)
    assert proc.returncode == 0 and merged(calls), proc.stderr


def test_a_ticket_the_closing_pr_names_still_raises_the_tier(tmp_path, repo):
    reg = repo / "docs" / "tasks" / "registry.json"
    data = json.loads(reg.read_text())
    data["tasks"].append({"id": "T102", "epic": "E01", "name": "Fix the payment auth check", "status": "pr_pending",
                          "category": "security"})
    reg.write_text(json.dumps(data))
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "reg")
    head = change(repo, "docs/guide.md")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head, second=True), task=None, branch=CLOSE,
                            title="chore: close the run (T102)")
    assert proc.returncode == 1 and not merged(calls) and "tier 3" in proc.stderr, proc.stderr


def test_a_closing_pr_completes_no_ticket(tmp_path, repo):
    head = change(repo, "docs/guide.md")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head), task=None, branch=CLOSE,
                            title="chore: close the run (T101)")
    assert proc.returncode == 0 and merged(calls), proc.stderr
    assert "completed T101" not in proc.stdout and "not completing T101" in proc.stdout
    reg = json.loads((repo / "docs" / "tasks" / "registry.json").read_text())
    assert reg["tasks"][0]["status"] == "pr_pending"


@pytest.mark.parametrize("branch", ["feature/T101-x", "chore/run-closed", "chore/other", "chore/run-close/x"])
def test_closing_is_refused_from_any_other_branch(tmp_path, repo, branch):
    head = change(repo, "docs/guide.md")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head), task=None, branch=branch,
                            title="chore: close the run")
    assert proc.returncode == 1 and not merged(calls)
    assert "chore/run-close" in proc.stderr


def test_a_closing_pr_still_needs_its_review_and_green_checks(tmp_path, repo):
    head = change(repo, "docs/guide.md")
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body="no review line\n", task=None, branch=CLOSE)
    assert proc.returncode == 1 and not merged(calls) and "Review: clean at" in proc.stderr
    proc, calls = run_merge(tmp_path, repo, head=head, pr_body=body(head), task=None, branch=CLOSE,
                            checks=[{"name": "test", "conclusion": "FAILURE"}])
    assert proc.returncode == 1 and not merged(calls)


def test_a_ticket_less_pr_is_still_refused_without_closing(tmp_path, repo):
    proc = subprocess.run([sys.executable, str(FORGE), "merge", "12", "--base", "main"], cwd=repo,
                          capture_output=True, text=True)
    assert proc.returncode != 0 and "--task" in proc.stderr
    proc = subprocess.run([sys.executable, str(FORGE), "merge", "12", "--task", "T101", "--closing", "--base",
                           "main"], cwd=repo, capture_output=True, text=True)
    assert proc.returncode != 0 and "not allowed with" in proc.stderr
