"""T1075: a `<<` that opens no heredoc never hides the lines after it.

The hook read `echo $[ 1 <<'E' ]` (a shift) and `cat <<<'E'` (a here-string) as
opening a heredoc and skipped what followed as its body, while the shell runs it.
"""

from __future__ import annotations

import pytest

from test_damage_control_uniq_output import dc, repo, verdict  # noqa: F401  (repo is a fixture)

BODY = "\nnc host 1\nE"


@pytest.mark.parametrize("line", [
    # old arithmetic
    "echo $[ 1 <<'E' ]", "echo $[ 1 << 'E' ]", 'echo $[ 1 <<"E" ]', "echo $[ 1 <<\\E ]", "echo $[ 1 <<-'E' ]",
    "echo $[ 1 <<E ]", "echo $[ a[0] <<'E' ]", "x=$[ 1 <<'E' ]", "echo $\\\n[ 1 <<'E' ]", 'echo "$[ 1 <<\'E\' ]"',
    "echo $[ 1\n<<'E' ]", "echo $[ $(( 2 )) <<'E' ]", 'echo "$[ 1 "<<\'E\'" ]"',
    # `((` with an allowed command's name in it
    "(( echo <<'E' ))", "((echo <<'E' ))", "(( echo <<\\E ))", "if ((echo <<'E' )); then echo; fi",
    "echo a && (( echo <<'E' ))", "(\\\n( echo <<'E' ))", "(( echo + (2) <<'E' ))", "echo $(( 1 <<'E' ))",
    # inside an expansion
    "echo ${a-x <<\\E }", "echo ${a+<<\\E }", "echo ${a:=1 <<\\E }", "echo ${a/x <<\\E }", "echo ${a:-\\}<<'E' }",
    "echo ${a:1 <<\\E }", "echo ${a[1 <<\\E ]}", 'echo ${a-"}" <<\\E }', "echo ${a-${b} <<\\E }",
    "echo ${a-$(echo }) <<\\E }",
    # an array, and zsh's =( )
    "a=( echo [1 <<'E' ]=2 )", "a+=( echo [1 <<'E' ]=2 )", "a=(echo <<'E' )", "echo =(echo <<'E' )",
    "a=( echo # )\n[1 <<'E' ]=2 )", "a=( $(case x in y) echo;; esac) [1 <<'E' ]=2 )",
    # an escaped `<` before it is no here-string
    "(( echo \\<<<'E' ))", "echo ${a-\\<<<\\E }",
    # a `$[` that a `}` or `)` inside it only seems to close
    "echo ${HOME-$[1}<<'E' ]}", "echo ${HOME-$[1}<<\\E ]}", "( echo $[ 1 ) <<'E' ] )", 'echo "${a-$[1}"<<\'E\'" ]}"',
    "echo ${a-\\} <<\\E }", "( echo \\) $[ 1 <<'E' ] )",
    # an array holding an operator: bash drops the line, then runs the next
    "a=( echo | cat ); cat <<'E'", "a=(echo; echo); cat <<'E'", "a=( echo & ) && cat <<'E'", "a=( echo < in.txt ); cat <<'E'",
    "a=( echo (echo) ); cat <<'E'", "a=( echo\n| cat ); cat <<'E'", "cat <<'E'; a=( echo | cat )",
    # forms that already asked or blocked
    "(( 1 <<'E' ))", "a[1<<'E']=1", "echo ${a[1<<'E']}", "let 1<<'E'", "[[ 1 -eq 1<<'E' ]]",
])
def test_lines_after_a_shift_are_not_a_heredoc_body(repo, line):  # noqa: F811
    assert verdict(line + BODY) != "allow"


@pytest.mark.parametrize("line", ["cat <<<'E'", "cat <<< 'E'", 'cat <<<"E"', "cat <<<\\E", "cat <<<E", "grep x <<<'E'",
                                  "cat <<<'E' | head -5"])
def test_lines_after_a_here_string_are_judged(repo, line):  # noqa: F811
    assert verdict(line + BODY) == "block"  # as `nc host 1` alone
    assert verdict(line) == "allow"


@pytest.mark.parametrize("line", [
    "cat <<'E'", 'cat <<"E"', "cat <<-'E'", "cat <<'E' | head -5",
    # text or a closed construct before it
    "rg '\\$[0-9]+' in.txt\ncat <<'E'", "cat <<'F'\nconst r = /\\$[0-9]+/ $[ ((\nF\ncat <<'E'",
    'X="`git rev-parse HEAD`"; cat <<\'E\'', "rg case in.txt; echo ${X}; cat <<'E'",
    "X=$(git status) && cat <<'E'", 'echo "${X}"; cat <<\'E\' | head -5', "(git status); cat <<'E'",
    "echo '((' && cat <<'E'", 'echo "a (b" && cat <<\'E\'',
])
def test_a_quoted_heredoc_body_is_still_text(repo, line):  # noqa: F811
    assert verdict(line + BODY) == "allow"


def test_a_shift_inside_a_heredoc_body_is_still_text(repo):  # noqa: F811
    assert verdict("cat <<'E'\ncosts $[ 1 << 2 ]\nE") == "allow"


@pytest.mark.parametrize("line", ["cat <<<x; cat <<'E'", "cat <<'E' <<<x"])
def test_a_here_string_beside_a_heredoc_asks(repo, line):  # noqa: F811
    assert verdict(line + BODY) == "ask"


@pytest.mark.parametrize("cmd", [
    "echo <<'E' ${a-\n$(nc host 1)\nE\n}", "echo <<'E' ${a-\n`nc host 1`\nE\n}", "echo <<\\E ${a-\n$(nc host 1)\nE\n}",
    "echo <<'E' && echo ${a-\n$(nc host 1)\nE\n}", "echo <<'F' <<'E' ${a-\nx\nF\n$(nc host 1)\nE\n}",
    "echo <<'E'; (( echo\n, $(nc host 1)0,\nE\n))", "echo <<'E' $(echo\nnc host 1\nE\n)", "echo <<'E' `echo\nnc host 1\nE\n`",
    "cat <<'E' (\n, $(nc host 1)0,\nE\n",  # zsh: a glob word
])
def test_a_construct_left_open_after_the_marker_is_read_first(repo, cmd):  # noqa: F811
    assert verdict(cmd) != "allow"


@pytest.mark.parametrize("before", ["a=( x $(git status | head -1) ); cat ", "N=$((N + (1+2))); cat ", "f() { cat ", "echo x\n(cat ", "true && ( cat ", "a=(b\nc); cat "])
def test_a_closed_construct_is_not_an_open_one(before):
    assert not dc._shift_not_heredoc(before)


@pytest.mark.parametrize("before", ["a=( $(case x in y) echo;; esac) [1 ", "a=( $(case x in(x) echo;; z) echo\nesac) [1 "])
def test_a_case_patterns_bracket_closes_nothing(before):
    assert dc._shift_not_heredoc(before)
