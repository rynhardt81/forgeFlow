"""T1045: a line the push gate's splitter cannot parse still gets its denies.

`_replaced` judged `_segments(command) or []`: a line that did not parse (an
unclosed quote, a trailing backslash) read as no commands at all, so no deny
ran, while bash still runs every line before the one it cannot finish. Now an
unparseable line is judged on a coarse split instead, which can only deny more.
"""

from __future__ import annotations

import pytest

import test_unattended_round_4 as r4

guard = r4.guard
BRANCH = "feature/T001-walking-skeleton"


@pytest.fixture
def repo(tmp_path):
    work, _ = r4.sandbox(tmp_path, [BRANCH])
    return str(work)


@pytest.mark.parametrize("cmd", [
    "gh pr merge 1 \\",                                     # bash and zsh run it at end of input
    "gh pr merge 1\necho '",                                # bash runs the first line, then fails on the quote
    "rm AGENTS.md\necho '",
    "gh pr create --fill\necho '",
    f"git push --force origin {BRANCH}\necho '",
    "git rebase --onto main a b\necho '",
    # shapes the coarse split alone missed (T1045 review): a continuation, a redirect first, a -c string, a quoted ;
    "gh pr \\\nmerge 1\necho '",
    "gh \\\npr merge 1 \\",
    "2>/dev/null gh pr merge 5\necho '",
    "</dev/null gh pr merge 5\necho '",
    "2>/dev/null gh pr merge 1 \\",
    ">x rm AGENTS.md\necho '",
    ">x gh pr create --fill\necho '",
    f">x git push --force origin {BRANCH}\necho '",
    'bash -c "gh pr merge 1"\necho \'',
    "sh -c 'gh pr merge 1'\necho '",
    'bash -c "gh pr merge 1" \\',
    "X='a;b' gh pr merge 1\necho '",
    # a quote spanning lines: no line parses alone, so only the coarse split sees the step
    "echo 'a\nb'; gh pr merge 1\necho 'x",
    "echo 'a\nb'; 2>/dev/null gh pr merge 1\necho 'x",
])
def test_an_unparseable_line_still_gets_its_deny(repo, cmd):
    assert guard._segments(cmd) is None, cmd              # the case this guards: the splitter gives up
    assert guard.decide(cmd, cwd=repo, root=repo) == "deny", cmd


def test_an_unparseable_line_with_no_hand_written_step_is_not_denied(repo):
    cmd = "git status\necho '"
    assert guard._segments(cmd) is None
    assert guard.decide(cmd, cwd=repo, root=repo) != "deny"
