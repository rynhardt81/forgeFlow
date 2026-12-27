"""T1055: the push gate reads a build's multi-line forms without asking.

A real build asked the owner on nearly every multi-line command: it set a
folder once (`S=/tmp/…`) and used `$S` beside git, and any `$` beside git
asked (it may spell a hidden push). A name set once to plain text, by an
assignment that always runs, is now written in before the gate judges the
command; so are three exact readings: a `$` in an interpreter's single-quoted
inline code, `$\\` in a double-quoted rg pattern, and a `.push(` method call.
`gh pr create` asks only where a command could run it. Each hostile twin
below must still ask: these narrowings add no decision but "no decision".
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

import test_unattended_round_4 as r4

guard = r4.guard
HOOKS = Path(__file__).resolve().parents[2] / "hooks"
sys.path.insert(0, str(HOOKS))
_spec = importlib.util.spec_from_file_location("shell_literals_t1055", HOOKS / "_shell_literals.py")
lit = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lit)

S = "S=/tmp/scratch-t1055\n"


@pytest.fixture
def repo(tmp_path):
    work, _ = r4.sandbox(tmp_path, ["feature/T001-x"])
    return work


def decide(cmd: str, work: Path) -> "str | None":
    return guard.decide(cmd, cwd=str(work), root=str(work))


@pytest.mark.parametrize("cmd", [
    S + "git -C $S/review-t4 checkout -q --detach feature/T001-x",
    S + "git worktree remove $S/review-t3; git worktree list",
    "S=/tmp/x; git -C ${S}/wt rev-parse --short=7 HEAD",
    S + "f=$S/pr-body.md\ngh pr edit 3 --body-file $f >/dev/null && gh pr view 3 --json body --jq .body",
    S + "bun run lint 2>&1 | tail -1\ngit add src && git commit -q -m \"fix: a\" -m \"Task: T4\"; git log --oneline -1",
    S + "if bun run test > $S/t9.log 2>&1; then\n  git add -A && git commit -q -m x\nfi\ngit status --short",
    "git diff -U1 -- tests | rg \"^[-+@d]\" | cut -c1-170\n" + S + "(time bun run test) > $S/tidy.log 2>&1; echo \"exit $?\"",
    # an interpreter's inline code: `$` is JavaScript there, `.push(` a method call
    # (T1073: beside a git command the `.push(` counts again; see test_push_gate_inline_push)
    "bun -e 'const a=[];a.push(1);console.log(`${a}`)'\nrg -n x src",
    "python3 -c 'print(\"$HOME\")' 2>&1\ngit log --oneline -1",
    # `$\\` in a double-quoted rg pattern is a literal dollar
    "rg -n \"toLocale|\\bR\\$|R\\\\$\\{\" src --glob '*.ts'; git status --short",
    # a path or message that says create-pr is no gh pr create
    "rg -n restack .claude/skills/create-pr/*.md | head -20; gh pr view 2 --json state",
])
def test_build_forms_get_no_decision(repo, cmd):
    assert decide(cmd, repo) is None, cmd


@pytest.mark.parametrize("cmd", [
    # the value spells a push: written in, it is judged as one
    "X=pu\nY=sh\ngit $X$Y origin main",
    "S=push; git $S origin main",
    "S=push; git $S --force origin feature/T001-x",
    # set twice, set by a builtin, or set where it may not run
    "S=status; S=push; git $S",
    "S=status\nread S\ngit $S",
    # a quoted or escaped name is the same name to the shell
    "ab=status\nprintf -v a''b %ssh pu\ngit $ab origin HEAD:main",
    "ab=status\nprintf -v a''b %ssh pu\ngit $ab --force origin HEAD:main",
    "ab=status\nread a\\b\ngit $ab origin HEAD:main",
    "ab=status\nprintf -v $'a\\x62' %ssh pu\ngit $ab origin HEAD:main", "ab=status\nn=ab\nprintf -v \"$n\" push\ngit $ab origin main", "ab=status\nexport \"ab\"=push\ngit $ab origin main",
    "S=status\neval \"S=pu\"\"sh\"\ngit $S",
    "S=status\nsource ./vars\ngit $S",
    "false && S=status; git $S",
    "true &&\nS=status\ngit $S",
    "if true; then S=status; fi; git $S",
    "(S=status); git $S",
    "for S in a b; do git $S; done",
    "S=status | true; git $S",
    # names and values it does not resolve
    "PATH=/tmp/evil; git status $PATH",
    "path=/tmp/evil; git $path",
    "S='status'; git $S",
    "S=~/x; git -C $S status",
    "S=a:b; git $S",
    "S=*; git $S",
    "S=$(printf push); git $S",
    "S=$HOME; git $S",
    # uses it does not write in
    "S=a/push; git $S:t",
    "S=pushx; git $S[1,4]",
    "S=x; git ${S:-push}",
    "S=x; git ${S/x/push}",
    "S=x; git '$S'",
    "S=x\nIFS=x\ngit $S",
    "S=x\nexport S\ngit $S",
    "S=x; git $S <<EOF\n$S\nEOF",
    # interpreter code that pushes, or whose `$` reaches the shell
    "bun -e 'Bun.spawnSync([\"git\",\"push\",\"origin\",\"main\"])'",
    "node -e 'x' $HOME; git status",
    "bun -e '${x}' > run.sh; git status",
    "bun -e 'a.push(1)'; git push origin main",
    # `$\\` before a newline joins the lines: `$HOME` expands
    "git log -1; rg \"x$\\\nHOME\" src",
    # gh pr create however it is written
    "env gh pr create --fill",
    "S=create; gh pr $S --fill",
    "gh pr view 1 # create",
    "eval 'gh pr create --fill'", "sh -c 'gh pr create'", "gh alias set c 'pr create'\ngh c",
])
def test_hostile_twins_still_stop(repo, cmd):
    assert decide(cmd, repo) in ("ask", "deny"), cmd


def test_unresolved_commands_come_back_unchanged():
    for cmd in ["S=x; git ${S:-y}", "S=x\nread S\ngit $S", "S=x; git $S <<EOF\nEOF", "true && S=x; git $S"]:
        assert lit.literal_vars(cmd) == cmd, cmd
    # T1055 re-review: any heredoc leaves the command as written (its body hid an operator)
    for cmd in ["S=/tmp/x\ncat > $S/a <<'EOF'\n$S\nEOF\ngit -C $S status",
                "false <<'E' &&\nE\nS=stash\ngit $S push origin main", "S=status\n\\source ./s.sh\ngit $S origin main",
                "S=status\n\"source\" ./s.sh\ngit $S origin main", "S=status\n. ./s.sh\ngit $S origin main"]:
        assert lit.literal_vars(cmd) == cmd, cmd
    assert lit.literal_vars("S=/tmp/x\nf=$S/a.md\ngit -C \"$S\" add $f") == "S=/tmp/x\nf=$S/a.md\ngit -C \"/tmp/x\" add /tmp/x/a.md"


@pytest.mark.parametrize("cmd", ["S=/tmp\necho ${S::=.en}\ncat ${S}v", "S=/tmp\necho ${S:=x}\ncat $S",
                                 "S=/tmp\nprintf -vS %s /etc\ncat $S/passwd", "S=/tmp\nsetopt globsubst\ncat $S",
                                 "S=a/b; git $S:h status", "S=ab; git $S[1] status", "S=ab; git $S(:) status",
                                 "Z=/tmp/x; git -C $Z status", "S=a\nS=b\ngit $S"])
def test_these_uses_and_names_are_not_written_in(cmd, monkeypatch):
    monkeypatch.setenv("Z", "set-by-the-environment")  # an exported name: programs see the new value
    assert lit.literal_vars(cmd) == cmd, cmd


# T1092: `S=x &&` always succeeds, so what follows sees S, as after `S=x;`
@pytest.mark.parametrize("cmd", [
    "S=/tmp/x && cd /repo && git archive HEAD src | tar -x -C $S",
    "S=/tmp/x&&git -C $S status", "S=/tmp/x && T=/tmp/y && git -C $S status; git -C $T status",
    "S=/tmp/x &&\n  git -C $S status\ngit -C $S diff", "S=/tmp/x && git -C $S status 2>&1 | tail -3 || echo $S",
])
def test_a_variable_set_with_and_is_read_as_with_a_semicolon(repo, cmd):
    assert decide(cmd, repo) is None
    assert "$" not in lit.literal_vars(cmd)


@pytest.mark.parametrize("cmd", [
    # sent to the background: S is not set in what follows
    "S=status && true & git $S", "S=status && T=x && true & git $S", "S=status && (true; true) & git $S", "S=status &&\ntrue & git $S",
    "S=status && true | cat & git $S",
    # …however the chain is laid out
    "S=status && a=b; true & git $S", "S=status &&\n \ntrue & git $S", "S=status &&\n\t\ntrue & git $S", "S=status && echo \\>& git $S", "S=status && echo \\<& git $S",
    "S=status && for fi in a; do for if in b; do true; done; done & git $S", "S=status && case a in a) true; [[ a ]];; esac & git $S",
    "S=status && f()\n{ true; } & git $S",
    # no assignment at all, or one that may not run
    ">S=status && git $S", ">S=status; git $S", "false &&\n \nS=status; git $S",
    # the assignment may not run, or not last
    "false && S=status && git $S", "true && S=status && git $S", "S=status && false || S=push && git $S",
    "(S=status && true); git $S", "! S=status && git $S", "S=status & git $S", "S=status || git $S", "S=status && S=push && git $S",
    "S=status && true && T=push; git $T", "S=status && unset S; git $S",
])
def test_a_variable_that_may_not_be_set_still_asks(repo, cmd):
    assert decide(cmd, repo) == "ask"


def test_a_push_through_such_a_variable_is_still_seen(repo):
    assert decide("S=push && git $S origin main", repo) == decide("git push origin main", repo) == "ask"
