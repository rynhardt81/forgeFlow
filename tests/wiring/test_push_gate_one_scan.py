"""T1046: the push gate reads continuations, comments and heredocs in one scan.

Three passes ran in turn (join every backslash-newline, drop heredoc bodies by
regex, split words), and each misread what another had not seen yet: an
escaped backslash before a newline was joined, a comment's backslash continued
it, `<<EOF` in a comment or quotes dropped the lines after it, an apostrophe
in a `#` comment opened a quote, and a delimiter such as `END-BODY` was not
seen, so its body was judged as commands. Each case below was run in bash and
zsh with a stub gh: a deny where gh ran, an ask where the scan refuses the
line (`$((`, `$'…'`, `${`, backquotes: T1045's text search asks), and never a
deny where gh did not run.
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
    ("echo ${x:-a #}; gh pr merge 1", "ask"),                     # ${…}: not read (a # there is no comment)
    ("echo `echo a #`; gh pr merge 1", "ask"),                    # backquotes: not read
    ("echo a\r#x; gh pr merge 1", "deny"),
    ("echo \"$$(\" ; gh pr merge 1; echo \")\"", "deny"),
    ("echo $[1<<EOF]\ngh pr merge 1", "ask"),
    ("a[1<<EOF]=x\ngh pr merge 1", "ask"),
    ("gh pr merge 1 <<EOF\nbody", "ask"),                         # a heredoc never ended: refused
    ("echo `echo \"`; gh pr merge 1", "ask"),                      # a quote inside backquotes: refused
    ("echo ${x:-$(echo a)} # c\ngh pr merge 1", "ask"),            # a $( inside ${…}: refused
    ("echo $${ # c\ngh pr merge 1", "ask"),                        # $$ then {: refused all the same
    ("echo $${ # ; gh pr merge 1", "ask"),                         # ... the cost: comment text asks
    ("echo $\\\n{x}; gh pr merge 1", "ask"),                       # $, a continuation, {: joined, refused
    ("echo \"$\\\n(gh pr merge 1)\"", "ask"),
    ("bash -c 'echo ${HOME}; g\\h pr merge 1'", "ask"),          # a -c string the scan refuses: judged as text
    ("bash -c \"bash -c 'echo ${HOME}; gh pr merge 1'\"", "ask"),    # an unread -c string: text, so an ask
    ("bash -c 'echo ${HOME}; echo gh pr merge 1'", "ask"),          # ... never a deny on printed text
    ("bash -c 'gh pr merge 3 \"'", "ask"),                          # unparsable -c: nothing runs; was a text deny
    ("bash -c \"echo \\${HOME}; g\\\\\nh pr merge 1\"", "ask"),       # the floor reads the decoded -c string
    ("bash -c \"echo \\${HOME}; g\\\\\nh pr merge 1\" # note", "ask"),  # ... with a comment too
    ("cat <\\\n<'EOF'\ngh pr merge 1\nEOF", "ask"),                  # an operator split by a continuation
    ("cat <\\\n\\\n<'EOF'\nit's\ngh pr merge 1\nEOF", "ask"),
    ("cat <<\\\n-EOF\n\tb\n\tEOF\ngh pr merge 1", "ask"),
    ("cat <<123\n$(gh pr merge 1)\n123", "ask"),                    # an unquoted body runs its $(…)
    ("cat <<'123'\n$(gh pr merge 1)\n123", None),                   # a quoted body does not
    ("cat <<EOF\n${ gh pr merge 1; }\nEOF", "ask"),                  # ${ cmd; } in an unquoted body
    ("cat <<EOF\n${HOME}\nEOF\ngh pr merge 1", "deny"),              # a plain ${…} in a body reads
    ("cat <<(<<EOF cat\n'\nEOF\n)\ngh pr merge 1 #'", "ask"),        # <<( beside another <<: refused
    ("bash -c 'X=${ID}; gh api graphql -f query=\"mutation{enablePullRequestAutoMerge(input:{pullRequestId:1}){clientMutationId}}\"'", "ask"),
    ("BASH -c 'echo ${HOME}; g\\h pr merge 1'", "ask"),          # any case, any -c spelling
    ("bash -o posix -c 'echo ${HOME}; g\\h pr merge 1'", "ask"),
    # ${…} or backquotes in double quotes holding a quote; zsh's (#i) patterns
    ("echo \"${x:-\" # \"}\"; gh pr merge 1", "ask"),
    ("echo \"${x:-'\"'}\" '; gh pr merge 1 #'", "ask"),         # nothing runs: an ask, never a deny
    ("echo \"`echo a`\"; gh pr merge 1", "ask"),
    ("echo \"${HOME}\"; gh pr merge 1", "deny"),                  # a plain ${…} in quotes still reads
    ("[[ a == (#i)A ]]; gh pr merge 1", "ask"),
    ("case a in (#i)A) true;; esac; gh pr merge 1", "ask"),
    ("[[ a == (a)# ]]; gh pr merge 1", "ask"),
    ("[[ a == (a)\\\n# ]]; gh pr merge 1", "ask"),
    ("echo \"`gh pr merge 1`\"", "ask"),
    # a delimiter word the shells read on past `(` or `$"`; commands inside a quoted $(…)
    ("cat <<$(x)\nbody\n$(x)\ngh pr merge 1\n$\n", "ask"),
    ("cat <<$\"EOF\"\nx\n$EOF\ngh pr merge 1\nEOF\n", "ask"),
    ("echo \"$(\"$(gh pr merge 1)\")\"", "deny"),
    ("echo \"$(echo 'a\"b'; gh pr merge 1)\"", "deny"),
    ("echo \"$(echo a # )\"\ngh pr merge 1 # \"\n)\"", "deny"),
    ("x=$(cat <<EOF\nbody\nEOF)\ngh pr merge 1\nEOF\n", "ask"),      # bash 3.2 ends the body at EOF)
    ("[[ 5 == <1-5># ]]; gh pr merge 1", "ask"),                    # zsh: a pattern
    ("cat <<a<(b)\nx\na\ngh pr merge 1\n", "ask"),                 # a delimiter running into <(
    ("cat << (b)\ngh pr merge 1\n", "ask"),
    ("cat <<(echo b)\ngh pr merge 1\necho\n", "deny"),              # zsh: < <(…), then the merge runs
    ("echo hi <<(gh pr merge 5)", "deny"),
    ("true;<<(true) gh pr merge 1", "deny"),                         # separators around <<( still split
    ("echo x&&<<(:) gh pr merge 1", "deny"),
    ("echo \"${x#a}\"; gh pr merge 1", "deny"),                    # a plain trim reads
    ("echo \"${x:-\"a\"}\"; gh pr merge 1", "ask"),               # a quote inside: refused
    ("echo \"${X:-main}\"; gh pr merge 1", "deny"),
    ("r=\"$(gh pr create --fill)\"", "ask"),                       # inside $(…): only merge and rm deny (owner)
    ("r=\"$(rm AGENTS.md)\"", "deny"),
    ("r=\"$(g\\\nh pr create --fill)\"", "ask"),                  # an ask of its own, not a text match
    ("r=\"$(git rebase --o\"\"nto main a b)\"", "ask"),
    ("r=\"$(git push -f origin feature/x)\"", "ask"),
    ("r=\"$(env git -C . push origin main)\"", "ask"),
    ("r=\"$(/usr/bin/gh pr -R o/r create --fill)\"", "ask"),
    ("r=\"$(bash -c 'git pu\\\nsh origin main')\"", "ask"),
    ("r=\"$(bash -c 'echo ${HOME}; g\\\nit pu\\\nsh origin main')\"", "ask"),
    # a heredoc started inside an unquoted $( or <(: the shells end it empty at `)`
    ("echo $(cat <<1X)\ngh pr merge 1\n1X", "ask"),
    ("x=$(cat <<\"PR.md\")\ngh pr merge 1\nPR.md", "ask"),
    ("diff <(cat <<'E-1') /dev/null\ngh pr merge 1\nE-1", "ask"),
    ("cat <<1X $(\ngh pr merge 1\n)\n1X", "ask"),
    ("x=$(cat <<EOF\nbody\nEOF\n)\ngh pr merge 1", "deny"),             # the multi-line form reads
    ("echo a\\\\\n#x\ngh pr merge 1", "deny"),                         # an escaped backslash continues nothing
    # no step runs: never a deny
    ("cat > /tmp/b <<'END-BODY'\nit is fine\ngh pr merge 12 when green\nEND-BODY", None),
    ("cat <<EOF\na\\\nEOF\ngh pr merge 1\nEOF", None),             # an unquoted body joins a\-EOF
    ("git commit -m \"$(cat <<'EOF'\nfix: it's \"quoted\"\ngh pr merge 1\nEOF\n)\"", None),
    ("echo a#b gh pr merge 1", None),
]

# T1045's lines that now parse: run in bash and zsh, each pinned to what ran.
FROM_T1045 = [
    ("echo hi # it's\ngh pr merge 1", "deny"),
    ("# it's\n2>&1 gh pr merge 1", "deny"),
    ("echo ok # it's\n>&2 rm AGENTS.md", "deny"),
    ("echo hi # it's \\\ngh pr merge 1", "deny"),               # a comment's backslash continues nothing
    ("# it's\\\ng\\\nh pr merge 1", "deny"),
    ("# it's\\\nr\\\nm AGENTS.md", "deny"),
    # a heredoc body: nothing runs, no ask any more
    ("cat > /tmp/b <<'END-BODY'\nDon't do it\ngh pr merge 12 when green\nEND-BODY", None),
    ("cat > /dev/null <<'END-BODY'\nrun: ; gh pr merge 3\nit's\nEND-BODY", None),
    # a line holding a comment that names a step asks (owner, 21 Dec 2026): nothing runs
    ('rg "foo|gh pr merge" docs # it\'s', "ask"),
    ('git commit -m "x" # don\'t (gh pr merge)', "ask"),
    ('git commit -m "x\ngh pr merge 1 is forbidden\n" # it\'s', "ask"),
    ('echo ok # example: ; gh pr merge 1 "', "ask"),
    ("# it's\necho ';gh pr merge 1'", "ask"),
    ("echo \\\ngh pr merge 1\n# it's documentation", "ask"),      # echo prints the words
    # main's own rule: `gh pr create` text in a multi-line command asks, comment or not
    ("# won't\ngit commit -m 'fix; gh pr create later'", "ask"),
]


@pytest.fixture
def repo(tmp_path):
    work, _ = r4.sandbox(tmp_path, [BRANCH])
    return str(work)


@pytest.mark.parametrize(("cmd", "want"), CASES + FROM_T1045)
def test_each_line_gets_what_the_shells_run(repo, cmd, want):
    assert guard.decide(cmd, cwd=repo, root=repo) == want, cmd


def test_deep_nesting_is_refused_not_a_crash():
    line = 'echo "$(' * 2000 + "x" + ')"' * 2000
    assert guard._segments(line) is None


def test_many_substitutions_stay_fast():
    line = 'x="' + "".join(f"$(echo a{i})" for i in range(10000)) + '"'
    start = time.monotonic()
    guard._segments(line)
    assert time.monotonic() - start < 0.5


def test_many_shell_names_stay_fast():
    start = time.monotonic()
    guard._unread("sh " * 10000 + "x")
    assert time.monotonic() - start < 0.5


def test_the_scan_stays_fast_on_a_huge_line():
    line = "echo 'a' \"x\" # c <<EOF\n" * 4000 + "cat <<'E'\n" + "body\n" * 4000 + "E\n"
    start = time.monotonic()
    guard._segments(line)
    assert time.monotonic() - start < 0.5
