"""T1045: a line the push gate's splitter cannot parse still gets its denies.

`_replaced` judged `_segments(command) or []`: a line that did not parse (an
unclosed quote, a trailing backslash) read as no commands at all, so no deny
ran, while bash still runs every line before the one it cannot finish.

Now such a line is read leniently (an unclosed quote runs to the end, a
trailing backslash is dropped, a comment ends at its line), and a step on that
reading denies as before. Where that reading can be misled (a `$'…'` holding
an apostrophe, a heredoc the body stripper does not match), any hand-written
step the text names asks: no splitting, so no shape can run unasked, and text
is never denied. bash runs the lines before the bad one; zsh -c refuses an
unclosed quote anywhere but runs the trailing-backslash forms.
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
    # a continuation, a redirect first, a -c string, a quoted ; (the lenient reading keeps them exact)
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
    # a heredoc the stripper matched, or a here-string, does not cut the lenient reading short
    "cat <<EOF\nbody\nEOF\ngh pr merge 1\necho '",
    "cat <<<x\ngh pr merge 1\necho '",
    # a quote spanning lines: bash runs the step after it
    "echo 'a\nb'; gh pr merge 1\necho 'x",
    "echo 'a\nb'; 2>/dev/null gh pr merge 1\necho 'x",
    # a comment holding an apostrophe ends at its line: the next line runs
    "echo hi # it's\ngh pr merge 1",
    # a trailing space and backslash adds no empty word to the step
    "rm AGENTS.md \\",
    f"git push -f origin {BRANCH} \\",
    # a redirect first, on the line after a comment holding an apostrophe
    "# it's\n2>&1 gh pr merge 1",
    "echo ok # it's\n>&2 rm AGENTS.md",
])
def test_an_unparseable_line_still_gets_its_deny(repo, cmd):
    assert guard._segments(cmd) is None, cmd              # the case this guards: the splitter gives up
    assert guard.decide(cmd, cwd=repo, root=repo) == "deny", cmd


@pytest.mark.parametrize("cmd", [
    "git status\necho '",
    "echo \\\ngh pr merge 1\n# it's documentation",          # a continuation: echo prints the words
])
def test_an_unparseable_line_with_no_hand_written_step_is_not_denied(repo, cmd):
    assert guard._segments(cmd) is None, cmd
    assert guard.decide(cmd, cwd=repo, root=repo) != "deny", cmd


@pytest.mark.parametrize("cmd", [
    # valid lines the splitter does not model (`#` holding an apostrophe, `$'…'`): quoted text, nothing runs
    'rg "foo|gh pr merge" docs # it\'s',
    'git commit -m "x" # don\'t (gh pr merge)',
    "echo $'it\\'s' \"x; gh pr merge 5\"",
    # a heredoc the body stripper does not match (`END-BODY`): its lines may be body text, never denied
    "cat > /tmp/b <<'END-BODY'\nDon't do it\ngh pr merge 12 when green\nEND-BODY",
    # text, not commands: a multi-line quote before a comment holding an apostrophe
    'git commit -m "x\ngh pr merge 1 is forbidden\n" # it\'s',
    # comment text and an unmatched heredoc's body are never read as commands (bash prints ok / runs cat)
    'echo ok # example: ; gh pr merge 1 "',
    "cat > /dev/null <<'END-BODY'\nrun: ; gh pr merge 3\nit's\nEND-BODY",
    # quoted text after a comment or $'…' holding an apostrophe (nothing runs)
    "# won't\ngit commit -m 'fix; gh pr create later'",
    "# it's\necho ';gh pr merge 1'",
    "echo $'it\\'s'\necho 'a|gh pr merge 2'",
    # after a $'…' the reading is uncertain, but bash runs this merge: it must at least ask
    "echo $'it\\'s'\nX=\"a;b\" gh pr merge 1\necho \"",
    # bash runs these merges; no reading splits them right, so the text floor must ask
    "echo hi # it's \\\ngh pr merge 1",                        # a backslash does not continue a comment
    "echo $'it\\'s'\n>&2 gh pr merge 2",
    # a step word split by a backslash-newline, or by an empty $'' / $"" (bash joins both)
    "echo $'it\\'s'\ng\\\nh pr merge 1",
    "echo $'it\\'s'\ngh pr mer\\\nge 1",
    "echo $'it\\'s'\nrm AGENTS.m\\\nd",
    "g$''h pr merge 1\necho '",
    "rm AGENTS$''.md\necho '",
    # but an escaped backslash before a newline joins nothing: rm runs as its own command
    "echo a\\\\\nrm AGENTS.md\necho '",
])
def test_a_step_the_text_names_asks(repo, cmd):
    """Text the lenient reading cannot place: a step it names asks (the owner
    looks), never denies (a deny would halt a run on what may be text)."""
    assert guard._segments(cmd) is None, cmd
    assert guard.decide(cmd, cwd=repo, root=repo) == "ask", cmd
