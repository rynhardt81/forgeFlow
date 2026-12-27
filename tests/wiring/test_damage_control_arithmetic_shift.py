"""T1075: a `<<` that opens no heredoc never hides the lines after it.

The hook read `echo $[ 1 <<'E' ]` (a shift) and `cat <<<'E'` (a here-string) as
opening a heredoc and skipped what followed as its body, while the shell runs it.
"""

from __future__ import annotations

import pytest

from test_damage_control_uniq_output import repo, verdict  # noqa: F401  (repo is a fixture)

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
    "echo '((' && cat <<'E'", 'echo "a (b" && cat <<\'E\'',
])
def test_a_quoted_heredoc_body_is_still_text(repo, line):  # noqa: F811
    assert verdict(line + BODY) == "allow"


def test_a_shift_inside_a_heredoc_body_is_still_text(repo):  # noqa: F811
    assert verdict("cat <<'E'\ncosts $[ 1 << 2 ]\nE") == "allow"


@pytest.mark.parametrize("line", ["cat <<<x; cat <<'E'", "cat <<'E' <<<x"])
def test_a_here_string_beside_a_heredoc_asks(repo, line):  # noqa: F811
    assert verdict(line + BODY) == "ask"
