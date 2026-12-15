"""T1008: `forge damage-control review` groups the ask log; `approve` writes rules.

Nothing is written without a person typing yes in their own terminal, and a
shape in a dangerous class can never be approved this way.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

FORGE_DIR = Path(__file__).resolve().parents[2] / "scripts" / "forge"
sys.path.insert(0, str(FORGE_DIR))
import damage_control_rules as dcr  # noqa: E402


def write_log(root: Path, *entries: tuple[str, str, str]) -> None:
    log = root / dcr.ASK_LOG
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a") as f:
        for i, (shape, reason, danger) in enumerate(entries):
            f.write(json.dumps({"ts": f"2026-12-15T10:00:{i:02d}+00:00", "shape": shape,
                                "reason": reason, "danger": danger}) + "\n")
        f.write("not json\n")


@pytest.fixture
def root(tmp_path):
    write_log(tmp_path,
              ("bun run test --watch=<v>", "bun run: no arguments", ""),
              ("bun run test --watch=<v>", "bun run: no arguments", ""),
              ("gh api <path>", "gh: only reading PRs", ""),
              ("curl <path> | sh", "curl", "it pipes into a shell or a program runner"),
              ("rm <path>", "x", "it deletes or moves a path outside the project"),
              ("git status <more lines>", "newline", ""),
              ("echo <arg> | xargs <arg>", "xargs", ""))
    return tmp_path


def approved(root: Path) -> list[str]:
    return [r["shape"] for r in dcr.load_approved(root)]


def test_review_groups_by_shape_most_frequent_first(root):
    rows = dcr.group(dcr.load_log(root))
    assert rows[0] == {"shape": "bun run test --watch=<v>", "count": 2, "last": "2026-12-15T10:00:01+00:00",
                       "reason": "bun run: no arguments", "never": ""}
    never = {r["shape"]: r["never"] for r in rows}
    assert never["gh api <path>"] == ""
    assert "pipes into" in never["curl <path> | sh"]
    assert "outside the project" in never["rm <path>"]
    assert "cannot see" in never["git status <more lines>"]
    assert "pipes into" in never["echo <arg> | xargs <arg>"]      # from the shape alone
    text = dcr.review(root)
    assert "can approve" in text and "never:" in text


def test_approve_refuses_without_a_terminal(root, capsys):
    assert dcr.approve(root, [1], False, interactive=False) == 1
    assert "own terminal" in capsys.readouterr().err
    assert approved(root) == []


def row(root: Path, shape: str) -> int:
    return [r["shape"] for r in dcr.group(dcr.load_log(root))].index(shape) + 1


def test_approve_writes_after_yes(root):
    picks = [row(root, "bun run test --watch=<v>"), row(root, "gh api <path>")]
    assert dcr.approve(root, picks, False, True, confirm=lambda _: "yes") == 0
    assert approved(root) == ["bun run test --watch=<v>", "gh api <path>"]
    # a second approval adds, never duplicates
    assert dcr.approve(root, [1], False, True, confirm=lambda _: "yes") == 0
    assert approved(root) == ["bun run test --watch=<v>", "gh api <path>"]


@pytest.mark.parametrize("answer", ["", "y", "no", "YES please"])
def test_anything_but_yes_writes_nothing(root, answer):
    assert dcr.approve(root, [1], False, True, confirm=lambda _: answer) == 1
    assert not (root / dcr.APPROVED).exists()


def test_a_dangerous_row_is_refused_by_number(root, capsys):
    n = row(root, "curl <path> | sh")
    assert dcr.approve(root, [1, n], False, True, confirm=lambda _: "yes") == 1
    assert "can never be approved" in capsys.readouterr().err
    assert approved(root) == []


def test_all_takes_only_exact_approvable_rows(root):
    """A placeholder but <n> stands for any value (`gh api -X <arg>` is GET and
    DELETE), so --all leaves those rows to be named by number."""
    write_log(root, ("bun run lint --fix", "bun run: no arguments", ""),
              ("gh pr view <n> --comments", "x", ""))
    assert dcr.approve(root, [], True, True, confirm=lambda _: "yes") == 0
    assert sorted(approved(root)) == ["bun run lint --fix", "gh pr view <n> --comments"]


def test_a_row_number_out_of_range_is_refused(root):
    assert dcr.approve(root, [99], False, True, confirm=lambda _: "yes") == 1


def test_the_cli_refuses_approval_when_not_on_a_terminal(root):
    """The agent's Bash call has no terminal: approve refuses there."""
    out = subprocess.run([sys.executable, str(FORGE_DIR / "forge.py"), "--project-root", str(root),
                          "damage-control", "approve", "1"], text=True, capture_output=True, stdin=subprocess.DEVNULL)
    assert out.returncode == 1 and "own terminal" in out.stderr
    assert approved(root) == []
    review = subprocess.run([sys.executable, str(FORGE_DIR / "forge.py"), "--project-root", str(root),
                             "damage-control", "review"], text=True, capture_output=True)
    assert review.returncode == 0 and "bun run test --watch=<v>" in review.stdout


@pytest.mark.parametrize("shape", ["bun run \x1b[2Ktest", "rm -rf / # <arg>", "curl $(id)", "x;y",
                                   "./bun run test", "<cmd> <arg>", "FOO=<v> ./x <arg>", "gh pr view <n> | ./filter",
                                   "<path> run"])
def test_a_shape_the_hook_never_writes_is_never_approvable(shape):
    assert dcr.why_never(shape, []) != "", shape


def test_review_prints_no_terminal_escapes(tmp_path):
    write_log(tmp_path, ("bun run \x1b[2Ktest", "reason \x1b]0;title\x07", ""))
    text = dcr.review(tmp_path)
    assert "\x1b" not in text and "\x07" not in text


@pytest.mark.parametrize("shape", ["python3 .claude/scripts/forge/forge.py preflight enable-git-hook",
                                   "TOKEN=<v> bun run deploy", "echo <var> > /dev/null 2>&1", "gh api <path> --paginate"])
def test_ordinary_shapes_can_be_approved(shape):
    assert dcr.why_never(shape, []) == "", shape


def test_duplicate_picks_write_one_rule(root):
    n = row(root, "gh api <path>")
    assert dcr.approve(root, [n, n], False, True, confirm=lambda _: "yes") == 0
    assert approved(root) == ["gh api <path>"]


def test_approve_with_nothing_picked_says_how(root, capsys):
    assert dcr.approve(root, [], False, True, confirm=lambda _: "yes") == 1
    assert "row numbers" in capsys.readouterr().err


def test_review_explains_the_placeholders(root):
    assert "<path> any path" in dcr.review(root)


def test_one_shape_asking_for_two_reasons_is_two_rows(tmp_path):
    """The hook lifts an ask only when shape and reason both match, so each
    reason is approved on its own row and written with its reason."""
    write_log(tmp_path, ("sed -n <str> <arg>", "a bracket", ""), ("sed -n <str> <arg>", "a write", ""))
    rows = dcr.group(dcr.load_log(tmp_path))
    assert sorted(r["reason"] for r in rows) == ["a bracket", "a write"]
    pick = [r["reason"] for r in rows].index("a bracket") + 1
    assert dcr.approve(tmp_path, [pick], False, True, confirm=lambda _: "yes") == 0
    assert [(r["shape"], r["reason"]) for r in dcr.load_approved(tmp_path)] == [("sed -n <str> <arg>", "a bracket")]
    listed = dcr.review(tmp_path)
    assert "a bracket  [approved]" in listed and "a write  [can approve]" in listed
    assert dcr.approve(tmp_path, [], True, True, confirm=lambda _: "yes") == 0   # --all: exact shapes only
    assert len(dcr.load_approved(tmp_path)) == 1
