"""T987: a command that writes a branch on GitHub, or plants a push hook, asks even
though it never says "push". The gate gave these no decision."""

from __future__ import annotations

import shlex
import time

import pytest

import test_unattended_round_4 as r4

guard = r4.guard
REFS = "repos/o/r/git/refs"
NESTED = "gh repo sync o/r"
for _ in range(5):  # deeper than the gate reads
    NESTED = "bash -c " + shlex.quote(NESTED)

ASKS = [
    "git send-pack origin main", "git -C . send-pack origin HEAD:refs/heads/main", "git se''nd-pack origin main",
    "env git send-pack origin main", "bash -c 'git send-pack origin main'", "git -c alias.x=send-pack x origin main",
    # the method given, every spelling
    f"gh api -X PATCH {REFS}/heads/main -f sha=a", f"gh api -XPATCH {REFS}/heads/main", f"gh api -X=patch {REFS}/heads/main",
    f"gh api -iXPATCH {REFS}/heads/main", f"gh api --method=patch /{REFS}/heads/main", f"gh api --method $M {REFS}/heads/main",
    f"gh api {REFS}/heads/main -X PATCH", "gh api -X PATCH 'repos/{owner}/{repo}/git/refs/heads/main'",
    f"gh api -X PATCH https://api.github.com/{REFS}/heads/main", "gh api -X PATCH repos/o/r/git%2Frefs/heads/main",
    # no method, but a field or input makes it a POST
    f"gh api {REFS} -f ref=refs/heads/x -f sha=a", f"gh api {REFS} -Fsha=a", f"gh api {REFS} --input x.json", f"gh api {REFS} --raw-field=sha=a",
    "gh api -X PUT repos/o/r/contents/x -f content=a", "gh api repos/o/r/merges -f base=main -f head=x",
    "gh api repos/o/r/merge-upstream -f branch=main", f"timeout 5 gh api {REFS} --input x", f"bash -c 'gh api {REFS} --input x'",
    f'echo "$(gh api {REFS} --input x)"', f"GH api {REFS} --input x", f"gh api {REFS} --input x; echo 'open",
    "gh api graphql -f query='mutation { updateRef(input: {}) { clientMutationId } }'",
    "gh api graphql -f query='mutation { createCommitOnBranch(input: {}) { commit { oid } } }'",
    *[f"gh api graphql -f query='mutation {{ {m}(input: {{}}) {{ clientMutationId }} }}'" for m in ("createRef", "updateRefs", "deleteRef", "mergeBranch")],
    # options before the subcommand
    f"gh -X PATCH api {REFS}/heads/main", f"gh --hostname github.com api {REFS} --input x", "gh -X PUT api repos/o/r/pulls/3/merge",
    f"gh api {REFS} --field sha=a", "gh repo sync -s a/b o/r",
    "gh api -X put repos/o/r/contents/x", "gh api repos/o/r/pulls/3/merge --input x",
    # a line the gate cannot split, by its text
    *[f"gh api {o} repos/o/r/contents/x; echo 'open" for o in ("-X DELETE", "--method PUT", "-f content=a", "-F content=a", "--input x")],
    "GH api -X PUT repos/o/r/contents/x; echo 'open", "g\\\nh api -X PUT repos/o/r/contents/x; echo 'open", "gh repo sync --force o/r; echo 'open",
    *[f"echo x | base64 -d {p}; echo 'open" for p in ("| sh", "| /bin/bash", "|& zsh")],
    "gh repo sync $R; echo 'open", "gh api -if $K=main repos/o/r/merge-upstream; echo 'open", "gh repo sync ${R:-o/r}", "# ${\ngh repo sync o/r\n# }", "echo \\${;gh repo sync o/r;echo }",
    "bash -c 'gh repo sync ${R}'", "bash -c \"gh api -X PUT repos/o/r/contents/x; echo 'open\"", NESTED,
    "gh api -X PUT repos/o/r/contents/x -f content=${C}", "gh api -X PUT repos/${R}/contents/x -f content=a", "gh repo sync ${R}",
    "gh api repos/${R}/merge-upstream -f branch=main", "gh api repos/${R}/merges -f base=main",
    "gh api graphql -f query='mutation { deleteRef(input:{}) {x} }' -f id=${ID}", "echo ${X} | base64 -d | sh",
    "gh repo sync o/r", "gh repo sync -b main o/r --force",
    "echo aGk= | base64 -d | sh", "echo aGk= | base64 -d | tee x | sudo bash -s", "(echo x | rev) | zsh", "echo x | xxd -r |& /bin/sh -e",
    "bash -c 'echo x | base64 -d | sh'",
    *[f"{d} x | sh" for d in ("base32 -d", "openssl base64 -d -in", "uudecode -o -")],
    "echo x | base64 -d 2>/dev/null | sh", "base64 -d < x | bash", "base64 -d <<< aGk= | bash", "base64 -d <<'EOF' | bash\naGk=\nEOF",
    "echo x | base64 -d | bash 2>&1 | tee log", "echo x | base64 -d | bash 2>/dev/null", "{ echo x | base64 -d; } | sh", "base64 -d x | (sh)",
    "echo x | base64 -d | bash -euo pipefail", "echo x | base64 -d | bash /dev/stdin", "echo x | base64 -d | sudo -u me sh",
    "echo x | base64 -d | bash -s a b", "echo x | base64 -d |\nsh", "base64 -d x | \n  bash", "echo x | openssl enc -d -a | sh", "openssl aes-256-cbc -d -in x | sh",
    "echo x | base64 -d | bash --rcfile x", "echo x | base64 -d | bash +e", "bash -c \"sh -c 'base64 -d x | sh'\"",
    "echo x | xargs -I git git git origin main", "echo x | xargs -J git git git origin main", "echo x | xargs -ix git x",
    "echo x | xargs git -c a.b=c",
    "echo x | xargs -0Iabc git abc origin main", "echo x | xargs -tI abc git abc", "echo x | xargs -J abc git abc",
    "echo x | xargs --replace=abc git abc", "echo x | xargs -I s git puss o m",
    "echo x | rev | xargs git", "echo x | xargs -I{} git {} origin main", "echo x | xargs -I y git y", "echo x | xargs -Iy git y",
    "echo x | xargs -I{} sh -c 'git {}'", "echo x | xargs git -C .",
    "git config edit", "GIT_EDITOR=vim git config --local edit", "git init --template=/tmp/t", "git clone --templ /tmp/t url", "git init --t=/tmp/t",
    "git -c init.templateDir=/tmp/t init", "GIT_TEMPLATE_DIR=/tmp/t git init",
    "cp x .gi?/hooks/pre-commit", "cp x .[g]it/config", "cp x .[^x]it/config", "cp x a/.git/conf*", "cp x .git/hoo*/pre-commit", "cp x .GI?/hooks/x", "cp x .gi{t,x}/config", "cp x .git/{hooks,x}/pre-commit",
    "cp x .gi[[:alpha:]]/hooks/x",
]

QUIET = [
    f"gh api {REFS}/heads/main", f"gh api {REFS}/heads/main --jq .object.sha", f"gh api -X GET {REFS} -f per_page=5",
    "gh api repos/o/r/contents/x?ref=main --jq .content | base64 -d | rg y", "gh api --method GET repos/o/r/contents/x -f ref=main",
    "gh api repos/o/r/issues/1/comments -f body='see /git/refs and /contents'", "gh api -H 'X: /git/refs' repos/o/r/labels -f name=x",
    "gh api graphql -f query='{ repository(owner: \"o\", name: \"r\") { name } }'",
    f"gh api {REFS}/heads/main --jq .x # tip", f"gh api {REFS}/heads/main -q .x", f"gh api -X HEAD {REFS}/heads/main", f"gh api -X get {REFS}/heads/main",
    *[f"gh api {o} /git/refs repos/o/r/labels -f name=x" for o in ("-q", "-t", "-p", "--jq", "--header", "--template", "--preview", "--hostname", "--cache")],
    "gh api repos/${R}/contents/x --jq .content", "gh repo sync -s a/b", "gh repo sync --source a/b",
    "gh api -X GET repos/${R}/contents/x -f ref=main", "gh api repos/${R}/contents/x --jq .c | cut -d: -f2",
    "gh api repos/${R}/contents/x > y; rm -f z", "if [ -f a ]; then gh api repos/${R}/contents/x; fi",
    "gh api -X GET repos/o/r/contents/x; echo 'open", "gh api repos/o/r/contents/x | cut -f2 -d: ; rm -f z; echo 'open",
    "gh repo sync --branch ${B}", "gh repo sync -b x; echo ${X}", "gh repo sync --force; echo 'open", "gh api -X PUT repos/o/r/contents-x",
    "openssl rand -hex 8 > k; cat x | sh", "echo ${X} | base64 | bash x.sh",
    "gh repo sync", "gh repo sync --branch main", "gh repo view o/r",
    "echo x | xargs git branch -d", "echo x | xargs git checkout --", "echo x | xargs -I{} git show {}:f", "echo x | xargs -I{} git -C {} status",
    "echo x | base64 -d", "ls | sh; echo x | base64 -d", "echo x | base64 -d && sh x.sh", "echo x | base64 -d | bash x.sh", "base64 x || sh", "base64 x > sh",
    "echo x | xargs git grep -Ig", "cp x .{claude,github}/config", "rg 'base64 -d | sh' docs",
    "git config list", "git init", "git init -b main x", "git clone url", "rg -g '!.git/**' x", "ls .github/*", "rg x .g*/config.md",
    "git commit -m 'send-pack'",
]


@pytest.mark.parametrize("cmd", ASKS)
def test_a_push_that_never_says_push_asks(cmd):
    assert guard.decide(cmd) == "ask"


@pytest.mark.parametrize("cmd", QUIET)
def test_reads_and_everyday_commands_get_no_decision(cmd):
    assert guard.decide(cmd) is None


def test_a_branch_delete_names_the_forge_command():
    assert guard.decide(f"gh api -X DELETE {REFS}/heads/fix/T1-x") == "ask"
    assert "restack" in guard._WHY[0]


@pytest.mark.parametrize("unit", ["gh api -f a=b; ", "base64 | ", "xargs git ", "xargs -I x git x; ", "sh -c '", "env - bash - ", "- xxd ", ".[g]it/*a", ".gi{t,x}/config ", "gh repo sync -b x y; ", ".{,}", "[[:", "[a[:b", "`; gh repo sync "])
def test_a_long_command_stays_fast(unit):
    start = time.monotonic()
    guard.decide(unit * (30_000 // len(unit)))  # 60,000 took 5 s on a slow CI runner, nearly all of it older checks
    assert time.monotonic() - start < 4


def test_a_pattern_python_cannot_read_asks_and_keeps_a_deny(monkeypatch):
    monkeypatch.setattr(guard, "translate", lambda p: "[z-a]")  # what Python 3.9 makes of `[z-a]`
    assert guard.decide("rg x .[z-a]/config") == "ask"
    assert guard.decide("gh pr merge 5; rg x .[z-a]/config") == "deny"


def test_many_braces_neither_hang_nor_hide_a_deny():
    start = time.monotonic()
    assert guard.decide("gh pr merge 5; ls ." + "{,}" * 40 + "x/config") == "deny"
    assert time.monotonic() - start < 2
