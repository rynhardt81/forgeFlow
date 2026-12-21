"""T1043: dropping a harmless expansion must not hand its backslash to the next `$`.

The `$` check skipped `$?` and `$(git config KEY)` by deleting them. In
`echo \\$?$(id)` the shell reads `\\$` as a literal dollar, then `?`, then runs
`$(id)`; with the first `$?` deleted, the scan saw `\\$(id)` and took that `$`
as escaped. Now only an unescaped one is set aside, as `""`: an escaped `\\$?`
is literal text and stays, and `""` adds nothing to the word before it (a stand-in such as
`0` or `%` turned `hash$(git config K)`, `--pre…` and `>&…` into other words).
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
    "git status; echo \\$?$(id)",
    "git status; echo \\$(git config a.b)$(id)",
    "git status; echo \\$?`id`",
    # the stand-in must not join a word or make an fd: `0` turns these into
    # `--pre0` and `>&0`, which the rg check passes
    "git status; rg 'x$' --pre$(git config a.b) f",
    "git status; rg 'x$' f >&$(git config a.b)",
    # ... nor hide a builtin that rebinds rg: an unset key expands to nothing,
    # so the word is `hash`, which `%` turned into `hash%`
    "git status; hash$(git config forge.nope)\\\n rg=/bin/sh; rg -c 'echo PW$(echo NED)' f",
    "git status; hash$(git config forge.nope)\\\n -p /bin/sh rg; rg -c 'echo PW$(echo NED)' f",
    "git status; hash$(git config forge.nope)\\\n rg=/bin/sh; rg -c 'git $(printf \"\\x70\\x75sh\") origin main' f",
])
def test_a_dollar_after_a_removed_expansion_still_asks(repo, cmd):
    assert guard.decide(cmd, cwd=repo, root=repo) == "ask", cmd
    # the $ check's own ask, not a later rule's (`git config a.b)` alone reads
    # as a config write, which would pass these whatever the stand-in)
    assert guard._WHY[0] == "a $ or backtick that can expand, in a command that runs git", cmd


@pytest.mark.parametrize("cmd", [
    "git status; echo $?",
    "git status; echo \\$?",
    "git status; x=$(git config a.b); echo done",
])
def test_the_harmless_expansions_alone_still_pass(repo, cmd):
    assert guard.decide(cmd, cwd=repo, root=repo) is None, cmd
