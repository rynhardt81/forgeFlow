"""T1045: a line the push gate's splitter cannot parse is never waved through.

`_replaced` judged `_segments(command) or []`: a line that did not parse (an
unclosed quote, a trailing backslash) read as no commands at all, so no deny
ran, while bash still runs every line before the one it cannot finish. No
reading of such a line is exact (a quote may span lines, a comment or `$'…'`
may hold an apostrophe), so the gate does not try: if the text names a
hand-written step (merge, rm AGENTS.md, gh pr create, force push, rebase
--onto) anywhere, the line asks. bash runs the lines before the bad one;
zsh -c refuses an unclosed quote anywhere but runs the trailing-backslash forms.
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
    # a continuation, a redirect first, a -c string, a quoted ; (the step's text is still there)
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
    # a heredoc the stripper matched, or a here-string, does not hide the step's text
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
    # bash runs this merge; the gate does not read the line, so the text search must ask
    "echo $'it\\'s'\nX=\"a;b\" gh pr merge 1\necho \"",
    # bash runs these steps; the gate does not read the line, so the text search must ask
    "echo hi # it's \\\ngh pr merge 1",                        # a backslash does not continue a comment
    "echo $'it\\'s'\n>&2 gh pr merge 2",
    # a step word split by a backslash-newline or an empty $"" (bash joins both); $'' asks on its own
    "echo $'it\\'s'\ng\\\nh pr merge 1",
    "echo $'it\\'s'\ngh pr mer\\\nge 1",
    "echo $'it\\'s'\nrm AGENTS.m\\\nd",
    "g$''h pr merge 1\necho '",
    "rm AGENTS$''.md\necho '",
    # but an escaped backslash before a newline joins nothing: rm runs as its own command
    "echo a\\\\\nrm AGENTS.md\necho '",
    # an escaped backslash-newline before a step word split by a real continuation
    "echo a\\\\\ng\\\nh pr merge 1\necho '",
    "echo a\\\\\ng\\\nh pr merge 1 \\",
    # $'…' can spell a step in escapes no text search sees: an unparseable line holding one asks
    "$'\\x67'h pr merge 1\necho '",
    "$\\\n'\\x67'h pr merge 1\necho '",                     # $, a continuation, then the quote
    # a comment ends at its newline even after a backslash: joining would glue it to the step
    "# it's\\\ng\\\nh pr merge 1",
    "# it's\\\nr\\\nm AGENTS.md",
    # text that names a step asks too: the cost of not reading the line (bash only echoes this)
    "echo \\\ngh pr merge 1\n# it's documentation",
])
def test_an_unparseable_line_naming_a_step_asks(repo, cmd):
    assert guard._segments(cmd) is None, cmd              # the case this guards: the splitter gives up
    assert guard.decide(cmd, cwd=repo, root=repo) == "ask", cmd


@pytest.mark.parametrize("cmd", [
    "git status\necho '",
])
def test_an_unparseable_line_naming_no_step_is_left_as_main_left_it(repo, cmd):
    assert guard._segments(cmd) is None, cmd
    assert guard.decide(cmd, cwd=repo, root=repo) is None, cmd


def test_the_text_search_stays_fast_on_a_huge_line():
    """The hook has 5 seconds: the text search must add no time on a huge line
    (a `gh.*pr.*create` search backtracks; `_decide`'s own one is T1053)."""
    import time
    text = "git push origin main\necho \"" + "see gh pr view for it, " * 3700
    start = time.monotonic()
    guard._names_step(text)
    assert time.monotonic() - start < 0.5
