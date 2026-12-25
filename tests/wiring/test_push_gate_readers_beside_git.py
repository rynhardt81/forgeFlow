"""T1083: a reading command that shares a line with git is not git's business.

The push gate judged a whole line at once, so `git status; tail -5 push.log`
asked for the word push in a file name, and `git log -1; echo $i` for a `$`
git never sees. A plain reader (cat, tail, echo ...) at the top level, whose
output reaches only readers, is now left out of those two checks. Anything
that could carry its text or its `$` to git still asks.
"""

from __future__ import annotations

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
    "git status; fd . -x sh push.sh", "git status; sed -n '1e git push' f", "git status; sed -n '1w push' f",
    "git status; sed 's/a/git push/e' f", "git status; sort --compress-program=push f",
    "GIT_EXTERNAL_DIFF=/tmp/push; git diff; cat $X", "export GIT_SSH=/tmp/x; git fetch; echo push",
    "git status; rg \\\n--pre=sh x push.sh", "git status; sed -n 1p \\\n-i push", "echo push >&2x; git status",
    "echo push >/dev/nullx; git status", "echo push \\>&1 >f; git status", "git status; cat\rx push",
    # an expansion that is not a plain name or a plain reader
    "git status; echo $(id)", "git status; cat $(git config core.x; id)", "git status; echo `id`",
    "git status; echo ${X:-$(id)}", "git status; echo $((a[1]))", "git status; echo ${a[x]}",
    "git status; echo $a[1]", "git status; echo $'push'", "git status # it's\necho $X",
    "git status; cat $(rg --pre=sh x f)", "git status; cat $(fd x -x sh)", "git status; echo git $X",
]


@pytest.fixture(scope="module")
def work(tmp_path_factory):
    return r4.sandbox(tmp_path_factory.mktemp("readers"), ["feature/T001-x"])[0]


@pytest.mark.parametrize("command", QUIET)
def test_a_reader_beside_git_gets_no_decision(work, command):
    assert guard.decide(command, str(work), str(work)) is None, guard._WHY[0]


@pytest.mark.parametrize("command", STILL_STOPS)
def test_what_could_reach_git_still_stops(work, command):
    assert guard.decide(command, str(work), str(work)) in ("ask", "deny")


def test_a_huge_line_stays_fast(work):
    line = "git status; " + "echo push $X $(cat f) 'a' | head; " * 6000
    started = time.monotonic()
    guard._without_readers(line)
    assert time.monotonic() - started < 2
