"""T1072: an assignment inside a `#` comment is not read as real.

The push gate (and damage-control, which shares the reader) writes a
once-set variable's value into later words. The shell never runs a
`NAME=value` that sits in a comment, so writing it in made the hook judge a
different command from the one that runs. A command holding an unquoted
comment or backtick is now judged both ways, as written and with the values
written in, and the strictest verdict wins (so a deny the values earn stays).
A `#` inside a word or in quotes changes nothing.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest
import yaml

import test_unattended_round_4 as r4

HOOKS = Path(__file__).resolve().parents[2] / "hooks"
sys.path.insert(0, str(HOOKS))
_spec = importlib.util.spec_from_file_location("shell_literals_t1072", HOOKS / "_shell_literals.py")
lit = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lit)
DC = Path(__file__).resolve().parents[2] / "skills" / "damage-control"
_dspec = importlib.util.spec_from_file_location("bash_dc_t1072", DC / "hooks" / "damage-control-python" / "bash-tool-damage-control.py")
dc = importlib.util.module_from_spec(_dspec)
_dspec.loader.exec_module(dc)
CONFIG = yaml.safe_load((DC / "patterns.yaml").read_text(encoding="utf-8"))


@pytest.fixture
def repo(tmp_path, monkeypatch):
    work, _ = r4.sandbox(tmp_path, ["feature/T001-x"])
    monkeypatch.chdir(work)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(work))
    return work


def gate(cmd: str, work: Path) -> "str | None":
    return r4.guard.decide(cmd, cwd=str(work), root=str(work))


def dc_verdict(cmd: str) -> str:
    blocked, ask, _ = dc.check_command(cmd, CONFIG)
    return "block" if blocked else "ask" if ask else "allow"


@pytest.mark.parametrize("cmd", [
    "# ;e=x\ngit pu${e}sh origin main",           # a whole-line comment
    "ls # ;e=x\ngit pu${e}sh origin main",        # a comment after a command
    "ls;# e=x\ngit pu${e}sh origin main",         # right after an operator
])
def test_a_variable_set_only_in_a_comment_is_not_written_in(repo, cmd):
    assert cmd in lit.readings(cmd)
    assert gate(cmd, repo) == "ask"
    assert dc_verdict(cmd) != "allow"


def test_a_comment_that_resets_a_real_variable_is_not_read(repo):
    cmd = "S=gh\n# x;S=echo\n$S pr merge 5 --merge"
    assert lit.readings(cmd) == [cmd]
    assert gate(cmd, repo) in ("ask", "deny")
    assert dc_verdict(cmd) != "allow"


def test_a_backtick_comment_does_not_hide_an_assignment(repo):
    cmd = "`# ;e=x\n`\n${e}gh pr merge 5"
    assert gate(cmd, repo) == "ask"
    assert dc_verdict(cmd) != "allow"


@pytest.mark.parametrize("cmd", ["S=merge\ngh pr $S 5", "S=AGENTS.md\nrm $S"])
def test_a_trailing_comment_keeps_the_verdict_the_values_earn(repo, cmd):
    plain = gate(cmd, repo)
    assert plain == "deny"
    assert gate(cmd + " # x", repo) == plain


@pytest.mark.parametrize("cmd", [
    'S=/tmp/x\necho "a #b" $S',
    "S=/tmp/x\necho '#' $S",
    "S=/tmp/x\necho a#b $S",
    "S=/tmp/x\necho \\#b $S",
])
def test_a_hash_in_a_word_or_in_quotes_still_substitutes(cmd):
    assert lit.literal_vars(cmd).endswith(" /tmp/x")


def test_the_routine_multi_line_form_still_passes(repo):
    cmd = "S=/tmp/scratch-t1072\ngit -C /tmp/scratch-t1072 status > $S/st.txt\ntail -1 $S/st.txt"
    assert gate(cmd, repo) is None


@pytest.mark.parametrize("cmd", [
    'echo "$(true)"; gh pr merge 5',          # the walk stops at a $( in double quotes
    "cat <<EOF\nx\nEOF\ngh pr merge 5",       # ...and at an unquoted heredoc delimiter
    'S=/tmp/x\necho "`true`" $S; gh pr merge 5',
])
def test_every_way_the_walk_stops_still_judges_the_command(repo, cmd):
    assert lit.literal_vars(cmd) == cmd and lit.readings(cmd) == [cmd]
    assert gate(cmd, repo) in ("ask", "deny")
    assert dc_verdict(cmd) != "allow"


@pytest.mark.parametrize("blank", ["\r", "\f", "\v", "\x1c", "\x85", "\u00a0", "\u2003"])
def test_a_character_the_shell_reads_as_part_of_a_word_stops_substitution(repo, blank):
    cmd = f"{blank}e=x\ngit pu${{e}}sh origin main"
    assert cmd in lit.readings(cmd)
    assert gate(cmd, repo) == "ask"
    assert dc_verdict(f"{blank}e=x\ngit reset --hard${{e}} HEAD~3") != "allow"


def test_other_non_ascii_text_still_substitutes():
    assert lit.literal_vars("S=/tmp/x\ngit commit -m 'fix — done' > $S/log").endswith("/tmp/x/log")


@pytest.mark.parametrize("cmd", ["a=x\ngit reset --hard$a\u00e9 HEAD~3", "a=x\ngit push$a\u00e9 origin main"])
def test_a_name_that_runs_on_into_non_ascii_is_judged_as_written_too(cmd):
    assert cmd in lit.readings(cmd)


@pytest.mark.parametrize("cmd", ["a=x\ngit reset --hard$a\\\nb HEAD~3", 'a=x\ngit pu$a\\\nb"sh" origin main',
                                 'a=x\ngit "pu$a\\\nb"sh origin main'])
def test_a_line_joined_onto_a_name_is_judged_as_written_too(repo, cmd):
    assert cmd in lit.readings(cmd)
    assert gate(cmd, repo) == "ask"
    assert dc_verdict(cmd) != "allow"


def test_a_backslash_escape_after_a_name_still_substitutes():
    assert lit.literal_vars('S=/tmp/x\nprintf "$S\\n" > $S/out').endswith("/tmp/x/out")


def test_an_older_hook_that_reads_one_form_gets_the_command_as_written():
    for cmd in ["# ;e=x\ngit pu${e}sh origin main", "`# ;e=x\n`\n${e}gh pr merge 5"]:
        assert lit.literal_vars(cmd) == cmd
    assert lit.literal_vars("S=/tmp/x\necho $S") == "S=/tmp/x\necho /tmp/x"


@pytest.mark.parametrize("cmd, gate_at_least, dc_at_least", [
    ("T=--force; git push $T origin main; echo '\f'", "ask", "block"),
    ("T=reset; git $T --hard HEAD~3; echo '\f'", "ask", "block"),
    ("B=feature/T001-x; git push -f origin $B; echo '\f'", "deny", "block"),
    ("B=feature/T001-x; git push -f origin $B # \f", "deny", "block"),
    ("B=feature/T001-x; git push -f origin $B\\\n ", "deny", "block"),
    ("T=--force; git push $T\\\n origin main", "ask", "block"),
])
def test_a_misread_risk_keeps_the_verdict_the_values_earn(repo, cmd, gate_at_least, dc_at_least):
    """Re-review: refusing to write values in dropped a deny or block only the values earn."""
    rank = {None: 0, "allow": 0, "ask": 1, "deny": 2, "block": 2}
    assert rank[gate(cmd, repo)] >= rank[gate_at_least]
    assert rank[dc_verdict(cmd)] >= rank[dc_at_least]


@pytest.mark.parametrize("cmd", ["S=merge\n# ;e=x\ngh pr $S${e} 5", "S=pu\n# ;e=x\ngit $S${e}sh origin main"])
def test_a_real_assignment_beside_a_comment_only_decoy_still_counts(repo, cmd):
    assert gate(cmd, repo) == "ask"   # (a `$` beside push or gh pr asks; T1078 covers a resolved deny)
    assert dc_verdict(cmd) != "allow"


@pytest.mark.parametrize("cmd", ["a=x\ngit reset --hard$a\\\n\\\nb HEAD~3", 'a=x\ngit "pu$a\\\n\\\nb"sh origin main'])
def test_repeated_line_joins_after_a_name_are_judged_as_written_too(repo, cmd):
    assert cmd in lit.readings(cmd)
    assert gate(cmd, repo) == "ask" and dc_verdict(cmd) != "allow"


def test_a_line_join_inside_an_assignment_name_is_judged_as_written_too(repo):
    cmd = "ab=x\na\\\nb=pu\ngit ${ab}sh origin main"
    assert cmd in lit.readings(cmd)
    assert gate(cmd, repo) == "ask"
