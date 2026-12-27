"""T1044, T1048, T1059: a word in front of a denied step does not hide it.

The gate judged a command by its first word, so `if true; then gh pr merge 5;
fi`, `A=1 rm AGENTS.md` and `nohup rm AGENTS.md` got no decision. One walk now
finds the command behind a reserved word, a prefix, an assignment, options, or
a shell's -c string, and the step gets the verdict it has alone.
"""

from __future__ import annotations

import shlex
import time

import pytest

import test_unattended_round_4 as r4

guard = r4.guard
MERGE, RM = "gh pr merge 5", "rm AGENTS.md"
STEPS = [MERGE, RM, "git rebase --onto main a b", "gh pr create --title x", "git push --force origin fix/x"]
FRONTS = [
    "! {}", "{{ {}; }}", "if true; then {}; fi", "if {}; then :; fi", "if a; then b; elif {}; then c; else d; fi",
    "if a; then b; else {}; fi", "while {}; do :; done", "until {}; do :; done", "for i in 1; do {}; done", "f() {{ {}; }}; f",
    "git status&!{}", "{{fd}}>/dev/null {}", "noglob {}", "- {}", "nocorrect {}", "repeat 1 {}", "{{{};}}",
    "A=1 {}", "A=1 B='x y' {}", "a[1]+=2 {}", "nohup {}", "env {}", "env -u X {}", "env A=1 {}", "timeout 5 {}", "timeout -s KILL 5s {}",
    "command {}", "sudo -u root {}", "nice -n 5 {}", "time {}", "if true; then A=1 nohup {}; fi",
    "env -u git {}", "env -u rm -u gh {}", "env -u echo {}", "sudo -u grep {}", "bash " + "-e " * 60 + "-c '{}'", "timeout $T {}", 'timeout "$T" {}', "function f {{ {}; }}; f", "coproc {}", "A='x\ny' {}",
    "stdbuf -oL {}", "setsid {}", "caffeinate -i {}", "gtimeout 5 {}", "{{ {} }}",
    "bash -Eec '{}'", "bash -c -- '{}'", "bash -o pipefail -c '{}'", "bash --rcfile x -c '{}'", "bash -c 'sh -c \"{}\"'",
    "bash -c '{}'", "env bash -lc '{}'", "if true; then sh -c 'nohup {}'; fi",
]


@pytest.mark.parametrize("front", FRONTS)
@pytest.mark.parametrize("step", STEPS)
def test_a_step_behind_other_words_is_denied_as_alone(step, front):
    assert guard.decide(step) == "deny"
    assert guard.decide(front.format(step)) == "deny"


@pytest.mark.parametrize("cmd", ["sudo /bin/rm -f AGENTS.md", "/bin/rm ./AGENTS.md", "env RM AGENTS.md"])
def test_rm_by_path_or_case_is_rm(cmd):
    assert guard.decide(cmd) == "deny"


@pytest.mark.parametrize("cmd", ["echo `gh pr merge 1`", 'echo "`rm AGENTS.md`"', "bash -c 'echo `rm AGENTS.md`'",
                                 # owner, 21 Dec 2026: these ask inside a double-quoted $(…)
                                 'echo "$(gh pr create --title x)"', "bash -c 'echo \"$(gh pr create --title x)\"'",
                                 "nohup bash -c 'echo \"$(git rebase --onto main a b)\"'"])
def test_a_step_in_backticks_or_a_quoted_substitution_asks(cmd):
    assert guard.decide(cmd) == "ask"


@pytest.mark.parametrize("cmd", [
    "echo then gh pr merge 5", "echo rm AGENTS.md", "rg 'gh pr merge' docs", "env A=1 bun test rm AGENTS.md", "if true; then echo rm AGENTS.md; fi",
    "nohup rm out.md", "A=1 rm docs/AGENTS.md", "for i in 1; do gh pr view 5; done", "timeout 5 gh pr checks 5", "env git rebase main",
    # a script's own -c, a dry run, a lookup
    "bash scripts/run.sh -c 'rm AGENTS.md'", "zsh -f script.zsh -c 'rm AGENTS.md'", "bash check.sh -c 'git rebase --onto main a b'",
    "xargs -0 echo rm AGENTS.md", "ls | xargs -n1 echo git rebase --onto main a", "env -i echo rm AGENTS.md",
    "xargs -0 grep -l rm AGENTS.md", "command -v rm AGENTS.md", "$DRY rm AGENTS.md",
])
def test_a_mention_or_another_command_gets_no_decision(cmd):
    assert guard.decide(cmd) is None


@pytest.mark.parametrize("cmd", ["PATH=/opt/x:/usr/bin git push -u origin fix/x", "nohup git push origin fix/x", "env git push --force origin main"])
def test_a_push_the_owner_may_want_still_asks(cmd):
    assert guard.decide(cmd) == "ask"


@pytest.mark.parametrize("cmd", [
    "git push origin fix/x && A=1 git push origin main", "git push -u origin fix/x; env git push origin main",
    "git push origin fix/x || bash -c 'git push origin main'",
])
def test_a_push_behind_a_word_does_not_soften_a_chained_one(cmd):
    assert guard.decide(cmd) == "deny"


def _nested(n: int) -> str:
    inner = "rm x"
    for _ in range(3):
        inner = "env " + "- bash " * n + "-c " + shlex.quote(inner)
    return inner


@pytest.mark.parametrize("cmd", ["xargs " + "- rm " * 20000 + "- gh pr merge 5", _nested(60) + "; rm AGENTS.md",
                                 "env " + "- bash " * 4000 + "; rm AGENTS.md", "env " + "bash -o " * 4000 + "x; rm AGENTS.md",
                                 "env " + "bash -o " * 15 + "x -c 'rm AGENTS.md'"],
                         ids=["rm", "nested", "bash", "bash -o", "bash -o -c"])
def test_a_huge_line_is_still_judged_in_time(cmd):
    start = time.monotonic()
    assert guard.decide(cmd) == "deny"
    assert time.monotonic() - start < 3  # the hook's timeout is 5 s
