"""T1027: mini trial 4's last routine prompts.

Trial 4 (17 Dec 2026, Forge 6ef97ae, 267 Bash commands) asked 5 times. Two
were one merge the owner had already allowed ("if CI is green, merge"),
hand-written as `gh pr merge` (a short SHA GitHub rejects, then the full
one); one was `rm` of the AGENTS.md Next 16 writes on dev start; one was the
forge helper under another name (`f() { … "$@"; }`, read as a `$` beside
git). The fifth, a commit chained with a script full of `$( )`, rightly asks.

Now the build never merges by hand: the push gate denies `gh pr merge`,
naming `forge merge` for tier 1–2, and a PR a person merges stays the
owner's. `forge merge` refuses it and prints the one command the owner runs
(`gh pr checks <N> --watch && gh pr merge <N> --squash --match-head-commit
<full head>`, filled in from GitHub). `forge clean --scratch` removes a root
AGENTS.md git lists as untracked, so `rm AGENTS.md` is denied naming it; and
the helper passes under any name that is not a program the gate reads.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import test_unattended_round_4 as r4

guard, git = r4.guard, r4.git
FIXTURE = Path(__file__).parent / "fixtures" / "trial4-2026-12-17-bash.jsonl"
BRANCHES = ["feature/T001-walking-skeleton", "feature/T002-visitor-sign-in", "feature/T003-visitor-sign-out",
            "feature/T004-remove-visitor", "feature/T005-audit-search", "feature/T006-manage-users",
            "fix/T007-nul-byte-log-leak", "chore/run-close-simplify", "chore/run-close-docs"]
FORGE = "python3 .claude/scripts/forge/forge.py"
HELPER = f'{FORGE} "$@"; }}'

MERGE = "deny: hook ticket-branch-guard.py push gate: hand-written gh pr merge"
CLEAN = "deny: hook ticket-branch-guard.py push gate: rm AGENTS.md"
DOLLAR = "ask: hook ticket-branch-guard.py push gate: a $ or backtick that can expand"
# Every stop in trial 4's 267 commands. Live, #32, #59, #61, #248 and #254
# asked. #254 (`f() { forge … "$@"; } && f task add …`) passes now. The two
# shell-write denies live do not replay: the sandbox sits in the temp folder.
EXPECTED = {32: CLEAN, 59: MERGE, 61: MERGE, 248: DOLLAR}


def test_trial_4_replays_to_one_ask_the_dollar_chain(tmp_path):
    total, got = r4.replayed(tmp_path, FIXTURE, BRANCHES)
    assert total == 267
    assert set(got) == set(EXPECTED), sorted(set(got) ^ set(EXPECTED))
    for n, why in EXPECTED.items():
        assert why in got[n], (n, got[n])
    asks = [n for n, v in got.items() if "ask:" in v and "deny:" not in v]  # a hook's deny wins over an ask rule
    assert asks == [248], asks
    for n in (32, 59, 61):
        assert "stop and tell the owner" in got[n] and f"{FORGE} " in got[n], got[n]


@pytest.fixture
def r4_repo(tmp_path):
    work, _ = r4.sandbox(tmp_path, BRANCHES)
    return work


# --- the hand-written merge and rm --------------------------------------------------------

@pytest.mark.parametrize("cmd", [
    "gh pr merge 1 --squash --match-head-commit 3fdc753a",
    "gh pr merge 1 --squash --match-head-commit 3fdc753a 2>&1 | tail -2; gh pr view 1 --json state",
    "gh pr -R o/r merge 1 --squash",
    "gh pr --repo o/r merge 1",
    "gh pr --repo=o/r merge 1",
    "full=$(git rev-parse HEAD) && gh pr merge 1 --squash --match-head-commit \"$full\"",
    "echo $(gh pr merge 1 --admin)",
    "gh pr merge --auto --squash 1",
    # the owner's own command: the build running it is still a hand-written merge
    "gh pr checks 1 --watch && gh pr merge 1 --squash --match-head-commit " + "a" * 40,
    # T1029: wrapped in a prefix, a shell's -c string, or gh api
    "env gh pr merge 3",
    "env -u X GH_REPO=o/r gh pr merge 3",
    "GH_REPO=o/r gh pr merge 3",
    "time gh pr merge 3",
    "echo 3 | xargs gh pr merge",
    "bash -c 'gh pr merge 3'",
    "sh -ec 'git status; gh pr merge 3 --squash'",
    "bash -c \"zsh -c 'gh pr merge 3'\"",
    "gh api -X PUT repos/o/r/pulls/3/merge",
    "gh api --method PUT repos/{owner}/{repo}/pulls/3/merge -f merge_method=squash",
    "gh api --method=put repos/o/r/pulls/3/merge",
    "gh api graphql -f query='mutation { mergePullRequest(input: {pullRequestId: \"x\"}) { clientMutationId } }'",
    "gh api graphql -f query='mutation { enablePullRequestAutoMerge(input: {pullRequestId: \"x\"}) { clientMutationId } }'",
    # the security review's cases: a path to gh, a piped script, an unparsable -c, a trailing slash, a query file
    "/opt/homebrew/bin/gh pr merge 3",
    "env /usr/local/bin/gh pr merge 3",
    # (an unparsable -c string asks since T1046: test_push_gate_one_scan.py)
    "gh api -X PUT repos/o/r/pulls/3/merge/",
    "gh api -X PUT 'repos/o/r/pulls/3/merge?x=1'",
    "GH pr merge 3",                                   # macOS runs it as gh
    "gh api -XPUT repos/o/r/pulls/3/merge",
    "gh api -fmerge_method=squash -X PUT repos/o/r/pulls/3/merge",
    # T1042: a separator glued to the redirect after it (shlex lexes `\n<` as one token)
    "git status\n</dev/null gh pr merge 5 --squash",
    "git status;</dev/null gh pr merge 5",
    "git status&</dev/null gh pr merge 5",
    "git status&&>/dev/null gh pr merge 5",
    "git status||>&2 gh pr merge 5",
    "git log -1|>/dev/null gh pr merge 5",
    "git log -1|&>&- gh pr merge 5",
    "(git status)</dev/null gh pr merge 5",
    # process substitution: `<(` and `>(` open a command, they redirect nothing
    "cat <(gh pr merge 5)",
    "echo x | tee >(gh pr merge 5)",
    "cat < <(gh pr merge 5)",
    "diff <(echo a) <(gh pr merge 5)",
    "bash -c 'cat <(gh pr merge 5)'",
    # a redirect mid-command keeps it one command: each operator read whole
    "gh pr >&2 merge 5",
    "gh pr <&0 merge 5",
    "gh pr >|f merge 5",
    "gh pr >>|f merge 5",
    # quoted or escaped punctuation is a word (a redirect's file, a here-string), never an operator
    'gh pr <<< ">" merge 5',
    'gh pr > "|" merge 5',
    'gh pr < "<(" merge 5',
    "gh pr >'&' merge 5",
    "gh pr <<< \\> merge 5",
    # a redirect glued to a process substitution: the substitution is its file, the command inside runs
    "echo hi ><(gh pr merge 5)",
    "echo hi 2><(gh pr merge 5)",
    "echo hi &><(gh pr merge 5)",
    "cat <<<<(gh pr merge 5)",
    "echo hi >><(gh pr merge 5)",
    "echo hi <><(gh pr merge 5)",
    "echo hi >|>(gh pr merge 5)",
    "echo x >&>(gh pr merge 5)",
    "echo hi <<(gh pr merge 5)",
    "echo hi >>(gh pr merge 5)",
    "git status 2>>(gh pr merge 5 --squash)",
    "git status &>>(gh pr merge 5 --squash)",
    # bash ends a `<&`/`>&` target at `-`: `<&-gh` closes stdin and runs gh
    "git status; <&-gh pr merge 1",
    "git status && >&-gh pr merge 1",
    "2>&-gh pr merge 1",
    ">& -gh pr merge 1",
    "x=1 <&-gh pr merge 1",
    "<&-bash -c 'gh pr merge 1'",
    # only an unquoted `-` closes: a quoted or escaped `-log` is the redirect's file
    'gh pr >&"-log" merge 5',
    "gh pr >&\\-log merge 5",
    "gh pr >&'-' merge 5",
    # zsh never ends the target at `-`: `>&-x` writes a file named -x, and what follows runs
    ">&-x gh pr merge 1",
    "2>&-1 gh pr merge 1",
    ">& -1 gh pr merge 1",
    "git status; >&-x gh pr merge 1",
    ">&'-'x gh pr merge 1",
    "git status >>>(gh pr merge 5)",
    "git status 2>&>(gh pr merge 5)",
])
def test_the_builds_own_merge_is_denied_naming_the_reason(r4_repo, cmd):
    assert guard.decide(cmd, cwd=str(r4_repo), root=str(r4_repo)) == "deny", cmd
    why = guard._WHY[0]
    assert f"{FORGE} merge <N>" in why and "a person merges" in why and "is the owner's" in why, why
    assert "stop and tell the owner" in why


@pytest.mark.parametrize("cmd", [
    "gh pr view 1 --json mergeCommit",
    "gh pr list --search merge",
    "gh pr checks 1 --watch",
    "git merge --ff-only origin/main",
    'git commit -m "docs: when to run gh pr merge"',   # a message is one word
    "rm -rf AGENTS.md docs",                           # more than the one file: rm asks, as before
    "rm CLAUDE.md",
    # T1029: gh api that does not merge
    "gh api repos/o/r/pulls/3",
    "gh api graphql -f query='{ repository(owner: \"o\", name: \"r\") { name } }'",
    "bash -c 'gh pr view 3'",
    "env gh pr view 3",
    "echo gh pr merge 3",                              # a word, not a command
    "gh api repos/o/r/pulls/3/mergeable",
    # routine chains beside a shell that does not read a merge (advisor's probes)
    "bash scripts/x.sh && gh pr view 3 --json mergeCommit",
    "sh ./check.sh; gh pr checks 3; git merge --ff-only origin/main",
    "gh pr view 3 --json mergeCommit | xargs rg -l bash",
    "env bash scripts/build.sh && gh pr view 3 --json mergeable",
    "timeout 60 bash -c 'bun test' && gh pr view 3 --json mergeStateStatus",
    # an independent false-deny hunt (126 commands): reads and stdin scripts get no decision
    "gh api repos/o/r/pulls/3/merge",
    "gh api -X GET /repos/o/r/pulls/3/merge -i",
    "gh api repos/o/r/pulls/3/merge 2>/dev/null && echo merged",
    "gh api graphql -F query=@.github/queries/checks.graphql",
    "gh api graphql -F number=3 -f query=@scripts/pr-status.graphql --jq .data",
    "gh api graphql --input q.json",
    "bash <<'EOF'\ngh pr view 3 --json mergeable\nEOF",
    "bash -e <<'EOF'\ngh pr checks 3\ngit merge --ff-only origin/main\nEOF",
    "gh pr view 3 --json mergeable; ls | sh",
])
def test_neighbours_are_not_denied(r4_repo, cmd):
    assert guard.decide(cmd, cwd=str(r4_repo), root=str(r4_repo)) != "deny", (cmd, guard._WHY[0])


@pytest.mark.parametrize("cmd", ["rm AGENTS.md", "rm -f ./AGENTS.md", "rm AGENTS.md && git status --short"])
def test_rm_of_the_root_agents_md_is_denied_naming_forge_clean(r4_repo, cmd):
    assert guard.decide(cmd, cwd=str(r4_repo), root=str(r4_repo)) == "deny", cmd
    assert f"{FORGE} clean --scratch AGENTS.md" in guard._WHY[0]


# --- the helper under another name --------------------------------------------------------

def test_the_forge_helper_passes_under_any_name(r4_repo):
    """Trial 4 #254."""
    for name in ("f", "forge", "fg", "_forge"):
        cmd = f'git checkout -q -b chore/x && {name}() {{ {HELPER} && {name} task add T012 --epic E99 --name "x"'
        assert guard.decide(cmd, cwd=str(r4_repo), root=str(r4_repo)) is None, cmd


@pytest.mark.parametrize("cmd", [
    f'git() {{ {HELPER}; git log | rg "x$"',        # a name the gate reads as a program
    f'rg() {{ {HELPER}; git log | rg "x$"',
    f"f() {{ {HELPER} && f task add $(git push origin main)",
    f'f() {{ {FORGE} "$@" && git push origin main; }}; f x',  # another body
    f'f() {{ {HELPER}; git log | rg "$HOME"',
])
def test_anything_but_the_exact_helper_still_counts_its_dollar(r4_repo, cmd):
    assert guard.decide(cmd, cwd=str(r4_repo), root=str(r4_repo)) == "ask", cmd


@pytest.mark.parametrize("sep", ["\n", ";", "&", "&&", "||", "|", "|&"])
@pytest.mark.parametrize("redirect", ["<f.txt", ">/dev/null", ">&2", ">&-", ">>f.txt", "&>f.txt", ">|f.txt"])
def test_a_separator_glued_to_a_redirect_splits_as_bash_does(sep, redirect):
    """T1042: `git status;<f sh` is two commands, as `git status; <f sh` is. But
    `&` glued to `>` is bash's `&>` (and `&>>`): one command, its output redirected."""
    glued, spaced = f"git status{sep}{redirect} sh x", f"git status {sep} {redirect} sh x"
    if sep == "&" and redirect.startswith(">&"):
        pass  # `&>&2`: bash and zsh refuse the line (nothing runs), so no split to match
    elif sep == "&" and redirect.startswith(">"):
        assert guard._segments(glued) == [["git", "status", "sh", "x"]], glued
    else:
        assert guard._segments(glued) == [["git", "status"], ["sh", "x"]], glued
    assert guard._segments(spaced) == [["git", "status"], ["sh", "x"]], spaced


def test_a_force_push_inside_process_substitution_is_still_a_force_push(r4_repo):
    assert guard.decide("cat <(git push --force origin feature/T001-walking-skeleton)", cwd=str(r4_repo), root=str(r4_repo)) == "deny"


@pytest.mark.parametrize("cmd", [
    "git status\n</dev/null rm AGENTS.md",
    "git status;>/dev/null gh pr create --fill",
    "git status\n<f git push -f origin feature/T001-walking-skeleton",
    "echo x >&>(rm AGENTS.md)",
    "git status >>(rm AGENTS.md)",
    "<&-rm AGENTS.md",
    ">&-x rm AGENTS.md",
])
def test_the_other_hand_written_steps_are_denied_when_glued(r4_repo, cmd):
    """T1042: every _replaced check reads the same split (test the call site)."""
    assert guard.decide(cmd, cwd=str(r4_repo), root=str(r4_repo)) == "deny", cmd


@pytest.mark.parametrize("cmd,want", [
    ('echo ">" ";" "|" x', [["echo", ">", ";", "|", "x"]]),
    ("echo \\; x; ls", [["echo", ";", "x"], ["ls"]]),
    ("echo 'a|b' | wc", [["echo", "a|b"], ["wc"]]),
    ('echo "a\\"b" ; ls', [["echo", 'a"b'], ["ls"]]),
])
def test_quoted_punctuation_is_a_word(cmd, want):
    assert guard._segments(cmd) == want, cmd


def test_an_unbalanced_quote_does_not_parse():
    assert guard._segments("echo 'a") is None and guard._segments('echo "a') is None
