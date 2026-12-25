"""T1083: a reading command that shares a line with git is not git's business.

The push gate judged a whole line at once, so `git status; tail -5 push.log`
asked for the word push in a file name, and `git log -1; echo $i` for a `$`
git never sees. A plain reader (cat, tail, echo ...) is now left out of those
two checks, but only on a line where the gate knows every command: two reviews
of the first version, which kept what it did not know, got real pushes past it
(the last block of STILL_STOPS).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time

import pytest

import test_unattended_round_4 as r4

guard = r4.guard

QUIET = [
    "git status; tail -5 /tmp/push115.log",
    'git add src && git commit -q -m "fix: x"\ncat $(fd T123 docs/epics)',
    "git log --oneline -1; for i in 1 2; do echo $i; done",
    'git status --short; echo "$HOME"',
    "git status -s; cat ${F} | head -5",
    "cat push.log | tail -8; git status -sb",
    "sed -n '1,40p' tests/test_push_gate.py; git diff --stat",
    "git log -1 && rg -n foo push.log 2>/dev/null | head -5",
    "git status; ls $D/*.md 2>&1 | wc -l",
    'git status; rg "a$" push.log', "if true; then cat push; fi; git status", "if true; then :; else cat push; fi; git status",
    "git status; cat push |& head", "git status || cat push", "git status; rg -n 'T\\d{3}' push.log",
    "sed -n '/^# T1/,$p' docs/push*/t.md; git status", "set -e\ngit status\nS=x\ncat push.log",
    "git status; fd -t f push docs | sort -u | uniq -c", "git status; echo $?; echo pushed", "cd /tmp && git status; echo $x",
    "gh pr view 5 --json body -q .body; git fetch -q; echo $x", r"git status; sed -n '/R15\./,/^#/p' docs/push.md",
    "git status; rg push ~/notes",
    # pinned as asking until T1083 (tests/wiring/test_unattended_round_3.py)
    "git status; echo $HOME", "git status; echo ${HOME}", "git status; echo 'a$x'", "git status; rg 'x$' f | sort",
    "git status; rg 'x$' src/*.ts", "git status; 'rg' 'x$'",
    'echo . ./evil; git log | rg "x$"',  # and in test_unattended_round_4.py
]

STILL_STOPS = [
    # git itself holds the `$` or the push
    "git $X origin main", "git pu$Y origin main", "git status; $X push origin main", "git status; g$X push",
    "git log; for i in push; do git $i origin main; done", 'X=push; git status; eval "git $X origin main"',
    "cat f; git push origin main", "cat $F; git push --force origin main", "git $(echo push) origin main",
    'git "$(cat push.txt)" origin main', "echo $X; git $X", "echo hi; git commit -m \"$(cat push)\"",
    # the reader's text reaches something that can run it
    "git status; echo push | xargs git", "git status; echo $X | xargs git", "git status; echo $X | sh",
    "git status; echo push origin main | xargs -n3 git", "for i in 1; do echo push; done | xargs git",
    "{ echo push; } | xargs git", "(echo push) | xargs git", "if true; then echo push; fi | xargs git",
    "xargs -a <(echo push) git", "git status; echo $X > run.sh", "git status; echo push > run.sh",
    "echo push > f; git $(cat f)", "for i in 1; do echo push; done > f; xargs git < f",
    "git status; cat push.log | tee run.sh", "git status; cat <<EOF\n$X\nEOF",
    "git status; echo push | while read x; do git $x origin main; done", "echo push |& xargs git",
    "echo push | uniq - run.sh; git status", "echo push | sort -o run.sh; git status",
    # not a reader, or not the reader it looks like
    "git status; $X foo", "git status; X=$(id); cat $X", "A=git; B=pu; $A ${B}sh; echo push",
    "cat() { command git push; }; git status; cat x", "alias cat=git; git status; cat push",
    "functions[cat]=git; git status; cat push", "PATH=/tmp/x:$PATH; git status; cat $Y",
    '. ";"; git status; cat push', "hash -p /tmp/x cat; git status; cat push",
    "git status; rg --pre=sh x push.sh", "git status; rg '--pre' sh x push.sh", 'git status; rg --p""re sh x push.sh',
    "git status; fd a -x sh push.sh", "git status; sed -n '1e git push' f", "git status; sed -n '1w push' f",
    "git status; sed 's/a/git push/e' f", "git status; sort --compress-program=push f",
    "GIT_EXTERNAL_DIFF=/tmp/push; git diff; cat $X", "export GIT_SSH=/tmp/x; git fetch; echo push",
    "git status; rg \\\n--pre=sh x push.sh", "git status; sed -n 1p \\\n-i push", "echo push >&2x; git status",
    "echo push >/dev/nullx; git status", "echo push \\>&1 >f; git status", "git status; cat\rx push",
    # an expansion that is not a plain name or a plain reader
    "git status; echo $(id)", "git status; cat $(git config core.x; id)", "git status; echo `id`",
    "git status; echo ${X:-$(id)}", "git status; echo $((a[1]))", "git status; echo ${a[x]}",
    "git status; echo $a[1]", "git status; echo $'push'", "git status # it's\necho $X",
    "git status; cat $(rg --pre=sh x f)", "git status; cat $(fd x -x sh)", "git status; echo git $X",
    # found by review: an expansion, glob or brace that turns into an option
    "git status; fd main $(echo -x gi)t push origin {/}", "set -- -x git; fd main $1 $2 push origin {/}",
    "git status; X='-x git'; fd main $X push origin", "git status; for o in -x; do fd README $o ./run push; done",
    "git status; fd README {-x,/usr/bin/gi?,push,origin,main}", "git status; cat $(fd README {-x,/usr/bin/gi?,push})",
    "git status; echo --pre=git; rg $_ main push", "git status; for o in -i; do sed -n 1p $o push; done",
    "git status; echo push | sort {-o,run.sh}", "git status; sort push $(echo -o out)", "git status; rg * push",
    "git status; fd a -?un push", 'git status; grep "$(echo --filter=md:gi)t push origin main" x R.md',
    "git status; grep --filter=md:sh push R.md", "git status; rg --hostname-bin=./x push", "git status; rg a$X push",
    "git status; fd a -X ./run push", "git status; fd a -Hx ./run push", "git status; fd a -0x ./run push",
    "git status; fd a --exec ./run push", "git status; sed -i 1p push", "git status; sed -n '1p;w push' f",
    "git status; sed -n 1p -i push", "git status; uniq push out", "git status; sed; cat push; sh x",
    # ... a command the gate does not know, or one that can use the reader's text
    "echo push; $(echo gi)t $_ origin main; git status", "echo --push; gh repo create x --source=. $_",
    "git status; echo push; git log $_", "git status; echo push; git log ${_}",
    "git status; { :; echo a } always { $(echo gi)t push origin main }", "git status; printf -v 'commands[cat]' g; cat push",
    "git status; zmodload zsh/parameter; set -A commands cat x; cat push", "git status; path=.; cat push",
    "git status; for path in .; do cat push; done", "git status; read PATH; cat push", "git status; PATH=.; cat push",
    "trap x EXIT; git status; cat push", "coproc x; git status; cat push", "functions[cat]+=x; git status; cat push",
    "git status; export RIPGREP_CONFIG_PATH=x; rg push", "git status; RIPGREP_CONFIG_PATH=x; rg push .",
    "gh repo create x; echo gh push", "git status; echo --web; gh pr view $x; cat push", "git status; gh pr merge 5; cat $x", "git status; ls GIT push", "git status; python3 x.py; cat push",
    "cat() { python3 .claude/scripts/forge/forge.py \"$@\"; }; git status; cat push",
    # ... characters Python and the shells split at differently, and what the scan does not model
    "git status; echo push >&2\u3000x", "git status; rg \x0b--pre=sh push", "git status; cat push\x00",
    "git status; cat push\xa0x", "git status; echo push x>/dev/null", "git status; echo \\' push > f \\'",
    'git status; echo $"push"', "git status; echo push (x", "git status; echo push )", "git status; cat < push",
    "git status; cat push # x", "git status; echo $1[x]", "git status; cat 'push",
    # second review: a pipe into a compound command, and one line per guard nothing else pinned
    "echo push origin main | if echo; then git -c 'alias.x=!xargs git' x; fi", "echo push |& if cat; then git apply; fi",
    "git status; echo $X | if pwd; then git -c alias.x='!sh' x; fi", "cat push | git status", "cat push |& git status",
    "git status; echo gh push", "gh pr view $x; cat push; git status", "git status; gh pr checkout 5; cat push",
    "git status; gh api x; cat push", "git status; x=1 sh run; cat push", "git status; cat $(rg * push)",
    "echo push; python3 .claude/scripts/forge/forge.py $_; git status",
    "echo push; python3 .claude/scripts/forge/forge.py ${_}; git status", "git status; echo {a,push}",
]
STILL_STOPS += [line.format(name) for name in ("path", "fpath", "cdpath", "module_path", "histchars", "commands") for line in (
    "git status; {}=x; cat push", "git status; for {} in x; do cat push; done")]


@pytest.fixture(scope="module")
def work(tmp_path_factory):
    return r4.sandbox(tmp_path_factory.mktemp("readers"), ["feature/T001-x"])[0]


@pytest.mark.parametrize("command", QUIET)
def test_a_reader_beside_git_gets_no_decision(work, command):
    assert guard.decide(command, str(work), str(work)) is None, guard._WHY[0]


@pytest.mark.parametrize("command", STILL_STOPS)
def test_what_could_reach_git_still_stops(work, command):
    assert guard.decide(command, str(work), str(work)) in ("ask", "deny")


@pytest.mark.skipif(not shutil.which("zsh"), reason="zsh not installed")
def test_every_lowercase_name_zsh_owns_is_refused():
    listed = subprocess.run(["zsh", "-fc", 'zmodload zsh/parameter; typeset +m "[a-z]*"'], capture_output=True, text=True)
    names = {line.split()[-1] for line in listed.stdout.splitlines()} - {k for k in os.environ}
    assert "path" in names and names <= guard._SHELL_NAMES, names - guard._SHELL_NAMES


@pytest.mark.parametrize("line", [
    "git push --force origin main; git commit -m '" + "a b " * 150_000 + "'",
    "git push origin main; " + "echo push $X $(cat f) 'a' | head; " * 6000,
    "git status; " + "echo push $X $(cat f) 'a' | head; " * 550,
])
def test_a_huge_line_stays_fast(line):
    started = time.monotonic()
    guard._without_readers(line)
    assert time.monotonic() - started < 1
