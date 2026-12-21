"""T1046: the push gate reads continuations, comments and heredocs in one scan.

Three passes ran in turn (join every backslash-newline, drop heredoc bodies by
regex, split words), and each misread what another had not seen yet: an
escaped backslash before a newline was joined, a comment's backslash continued
it, `<<EOF` in a comment or quotes dropped the lines after it, an apostrophe
in a `#` comment opened a quote, and a delimiter such as `END-BODY` was not
seen, so its body was judged as commands. Each case below was run in bash and
zsh with a stub gh: a deny where gh ran, an ask where the scan refuses the
line (`$((`, `$'…'`: T1045's text search asks), and never a deny where gh did
not run.
"""

from __future__ import annotations

import time

import pytest

import test_unattended_round_4 as r4

guard = r4.guard
BRANCH = "feature/T001-walking-skeleton"

CASES = [
    ("echo a\\\\\ngh pr merge 3", "deny"),                        # escaped backslash, then a newline
    ("# x \\\ngh pr merge 3", "deny"),                            # a comment's backslash continues nothing
    ("# it's\ngh pr merge 3\n# it's", "deny"),                    # apostrophes in comments
    ("echo done #'\ngh pr merge 1\n#'", "deny"),
    ("echo hi # <<EOF\ngh pr merge 1", "deny"),                   # <<EOF in a comment
    ("echo \"<<EOF\"\ngh pr merge 1", "deny"),                    # <<EOF in quotes
    ("echo '<<EOF'\ngh pr merge 1", "deny"),
    ("cat <<'EOF'\nbody \\\nEOF\ngh pr merge 1", "deny"),          # a quoted body joins no lines
    ("cat <<-EOF\n\tbody\n\tEOF\ngh pr merge 1", "deny"),          # <<- drops the end line's tabs
    ("git commit -m \"$(cat <<'EOF'\nfix: it's \"quoted\"\nEOF\n)\"\ngh pr merge 1", "deny"),
    ("echo $((1<<EOF))\ngh pr merge 1", "ask"),                   # arithmetic: not read, T1045 asks
    ("echo $'\\'';gh pr merge 5 #'", "ask"),                      # $'…': not read, T1045 asks
    # a `#` the shells do not read as a comment, and `<<` that is no heredoc
    ("echo ${x:-a #}; gh pr merge 1", "deny"),
    ("echo `echo a #`; gh pr merge 1", "deny"),
    ("echo a\r#x; gh pr merge 1", "deny"),
    ("echo \"$$(\" ; gh pr merge 1; echo \")\"", "deny"),
    ("echo $[1<<EOF]\ngh pr merge 1", "ask"),
    ("a[1<<EOF]=x\ngh pr merge 1", "ask"),
    ("gh pr merge 1 <<EOF\nbody", "ask"),                         # a heredoc never ended: refused
    # no step runs: never a deny
    ("cat > /tmp/b <<'END-BODY'\nit is fine\ngh pr merge 12 when green\nEND-BODY", None),
    ("cat <<EOF\na\\\nEOF\ngh pr merge 1\nEOF", None),             # an unquoted body joins a\-EOF
    ("git commit -m \"$(cat <<'EOF'\nfix: it's \"quoted\"\ngh pr merge 1\nEOF\n)\"", None),
    ("echo a#b gh pr merge 1", None),
]


@pytest.fixture
def repo(tmp_path):
    work, _ = r4.sandbox(tmp_path, [BRANCH])
    return str(work)


@pytest.mark.parametrize(("cmd", "want"), CASES)
def test_each_line_gets_what_the_shells_run(repo, cmd, want):
    assert guard.decide(cmd, cwd=repo, root=repo) == want, cmd


def test_the_scan_stays_fast_on_a_huge_line():
    line = "echo 'a' \"x\" # c <<EOF\n" * 4000 + "cat <<'E'\n" + "body\n" * 4000 + "E\n"
    start = time.monotonic()
    guard._segments(line)
    assert time.monotonic() - start < 0.5
