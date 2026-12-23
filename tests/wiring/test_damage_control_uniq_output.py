"""T1074: `uniq in out` writes out; damage-control judges it as `> out`.

T1055 put uniq on the allowlist as a text filter, but its second file
operand is the file it overwrites, so `uniq in.txt .claude/settings.json`
ran unasked. That operand now gets the verdict a redirect to it gets, with
or without the owner's categories. A glob, variable or brace in a uniq
command asks: one word can become two operands.

The other commands T1055 allowed write nothing: cut, nl and tr have no
output operand or option; basename, dirname and wait open no file; date's
-f/-r read a file (the zero-access check sees it) and -s/--set or a BSD date
operand set the clock, which needs root.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest
import yaml

import test_unattended_round_4 as r4

DC = Path(__file__).resolve().parents[2] / "skills" / "damage-control"
_spec = importlib.util.spec_from_file_location("bash_dc_t1074", DC / "hooks" / "damage-control-python" / "bash-tool-damage-control.py")
dc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dc)
CONFIG = yaml.safe_load((DC / "patterns.yaml").read_text(encoding="utf-8"))
RECOMMENDED = {"read": "allow", "write": "allow", "tests": "allow", "tools": "allow", "git": "allow", "network": "ask"}


@pytest.fixture(params=[False, True], ids=["no-categories", "recommended"])
def repo(tmp_path, monkeypatch, request):
    work, _ = r4.sandbox(tmp_path, ["feature/T001-x"])
    (work / "in.txt").write_text("a\n")
    (work / "src").mkdir(exist_ok=True)
    if request.param:
        cats = work / ".claude" / "hooks" / "damage-control" / "categories.json"
        cats.parent.mkdir(parents=True, exist_ok=True)
        cats.write_text(json.dumps(RECOMMENDED))
    monkeypatch.chdir(work)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(work))
    return work


def verdict(cmd: str) -> str:
    blocked, ask, _ = dc.check_command(cmd, CONFIG)
    return "block" if blocked else "ask" if ask else "allow"


@pytest.mark.parametrize("target", ["src/a.ts", ".claude/settings.json", "../outside.txt", "/etc/hosts", ".env"])
def test_uniqs_output_file_gets_a_redirects_verdict(repo, target):
    assert verdict(f"uniq in.txt {target}") == verdict(f"cat in.txt > {target}")


@pytest.mark.parametrize("cmd", ["uniq in.txt .claude/settings.json", "uniq -c -- in.txt .claude/settings.json",
                                 "uniq -f 1 in.txt .claude/settings.json", "uniq - .claude/settings.json",
                                 "! LC_ALL=C uniq in.txt .claude/settings.json", "time uniq in.txt .claude/settings.json",
                                 "uniq 5 >/dev/null .claude/settings.json", "uniq 1 2>/dev/null .claude/settings.json",
                                 "if true; then uniq in.txt .claude/settings.json; fi"])
def test_a_protected_output_file_blocks(repo, cmd):
    assert verdict(cmd) == "block"


def test_a_digit_before_a_redirect_is_an_operand(repo):
    assert verdict("uniq 1 >/dev/null ../outside.txt") == verdict("cat in.txt > ../outside.txt") != "allow"


@pytest.mark.parametrize("cmd", ["uniq in.txt", "uniq -c in.txt", "uniq -f 1 in.txt", "uniq -s 2 -w 3 in.txt",
                                 "sort in.txt | uniq -c"])
def test_uniq_as_a_filter_still_runs_unasked(repo, cmd):
    assert verdict(cmd) == "allow"


@pytest.mark.parametrize("cmd", ["uniq '1'>/dev/null ../outside.txt", "uniq \\1>/dev/null ../outside.txt",
                                 "uniq 10>/dev/null ../outside.txt", "uniq<src/a.ts - ../outside.txt",
                                 "uniq>src/a.ts in.txt .claude/settings.json", "uniq 1&>/dev/null ../outside.txt",
                                 "uniq 2&>/dev/null ../outside.txt", "uniq 1&>>/dev/null .claude/settings.json",
                                 "uniq \r&>/dev/null ../outside.txt", "uniq \r2>/dev/null ../outside.txt"])
def test_a_redirect_touching_a_word_asks(repo, cmd):
    assert verdict(cmd) != "allow"


def test_plain_redirects_beside_uniq_still_run(repo):
    assert verdict("sort in.txt | uniq -c > src/counts.txt") == "allow"
    assert verdict("uniq -c in.txt 2>&1") == "allow"


@pytest.mark.parametrize("cmd", ["uniq in* .claude/settings.json", "uniq in*", "uniq $X", "uniq {in.txt,src/a.ts}"])
def test_a_word_that_can_become_two_operands_asks(repo, cmd):
    assert verdict(cmd) != "allow"


def test_the_output_operand_is_read_as_uniq_reads_it():
    assert dc._uniq_outputs(["-f", "1", "in.txt", "out"]) == ["out"]
    assert dc._uniq_outputs(["-f", "x", "in.txt"]) == ["in.txt"]  # not a number: a file, so a write
    assert dc._uniq_outputs(["--", "-c", "out"]) == ["out"]
    assert dc._uniq_outputs(["-cf", "2", "in.txt"]) == []
    assert dc._uniq_outputs(["in.txt", "-c"]) == ["-c"]  # BSD: options end at the first file


def test_an_output_named_like_an_option_is_checked(repo):
    (repo / "-").mkdir()
    assert verdict("uniq in.txt -/../.claude/settings.json") == "block"
    assert verdict("uniq in.txt -/../../outside.txt") != "allow"
    (repo / "--a").mkdir()
    assert verdict("uniq in.txt --a/../../out=x") != "allow"
    assert verdict("uniq in.txt --a/../.claude/settings.json=x") != "allow"


@pytest.mark.parametrize("out", ["-", "--"])
def test_an_output_named_dash_is_a_file_too(repo, out):
    """macOS uniq writes a file named `-` or `--` when it is the second operand."""
    assert verdict(f"cd .claude && uniq ../in.txt {out}") == verdict(f"cd .claude && cat ../in.txt > ./{out}")


def test_an_escaped_blank_before_2_is_not_a_descriptor(repo):
    """`x\\ 2>` is the word `x 2` and a redirect: the hook must not read one path back into the project."""
    assert verdict(f"uniq in.txt ../x\\ 2>./../{repo.name}/foo") != "allow"
