"""T1022: the third unattended trial's routine prompts no longer ask.

Four routine patterns from Forge's own workflow asked the owner: a `$` that
cannot expand in a command that also runs git (`rg "pass$|fail$"`), `git
config forge.<key> <value>`, `cd <worktree> &&` or `git rev-parse … &&` before
an allowed push, and `chore/` branches. The replay tool runs a transcript's
Bash commands through the hooks and the permission rules; over the trial's
commands (fixture: Bash commands only, paths and names neutral) only real-risk
commands, and the asks a replay cannot judge (branch state), remain.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GUARD = ROOT / "hooks" / "forge" / "ticket-branch-guard.py"
_spec = importlib.util.spec_from_file_location("ticket_branch_guard_t1022", GUARD)
guard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(guard)
_spec = importlib.util.spec_from_file_location("replay_hooks_t1022", ROOT / "scripts" / "forge" / "replay_hooks.py")
replay = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(replay)
FIXTURE = Path(__file__).parent / "fixtures" / "trial-2026-12-16-bash.jsonl"

B = "feature/x"
CHORE = "chore/plan-x"


def git(cwd: Path, *a: str) -> str:
    return subprocess.run(["git", "-c", "user.email=a@b", "-c", "user.name=a", *a], cwd=cwd,
                          check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    """On feature/x pushed to a plain origin; chore/plan-x checked out in a
    registered worktree, also pushed."""
    tmp_path = Path(os.path.realpath(tmp_path))
    git(tmp_path, "init", "-q", "--bare", "origin.git")
    work = tmp_path / "work"
    git(tmp_path, "init", "-q", "-b", "main", str(work))
    git(work, "commit", "-q", "--allow-empty", "-m", "x")
    git(work, "remote", "add", "origin", str(tmp_path / "origin.git"))
    git(work, "push", "-q", "-u", "origin", "main")
    git(work, "remote", "set-head", "origin", "main")
    git(work, "switch", "-q", "-c", B)
    git(work, "push", "-q", "-u", "origin", B)
    git(work, "branch", CHORE)
    git(work, "worktree", "add", "-q", str(tmp_path / "wt"), CHORE)
    git(tmp_path / "wt", "push", "-q", "-u", "origin", CHORE)
    return work


def decide(cmd: str, cwd: Path) -> "str | None":
    return guard.decide(cmd, cwd=str(cwd))


# --- 1. a `$` that cannot expand ---------------------------------------------------------

@pytest.mark.parametrize("cmd", [
    'git diff --stat; bun test 2>&1 | rg "pass$|fail$"',
    'bun run typecheck 2>&1 | tail -1 && bun test 2>&1 | rg "^\\(fail\\)|pass$|fail$" && git add -A && git commit -q -m "a\'s fix"',
    "git status --short; rg -n 'pass$' tests",
    'forge() { python3 .claude/scripts/forge/forge.py "$@"; }; forge task ls --ready; git status --short',
    "git status; supabase start; echo start:$?",
    'git diff --stat; rg "x$"',
    'git diff; bun test 2>&1 | rg "pass$|fail$" | head -3',            # into a program that only reads
    "git status; source .venv/bin/activate; echo exit:$?",
    "git status; env FOO=1 bun test 2>&1 | rg 'x$'",
    "git log --oneline -3; grep -c 'x$' notes.txt",
    "git status; rg -n 'x$' .",                                          # `.` as a search path
    "git status; rg -n 'x$' . | head -3",
    'bun test 2>&1 | rg "pass$|fail$" && git commit -q -m "a database function; the hash; an alias"',   # words in a message
])
def test_a_dollar_that_cannot_expand_does_not_ask(repo, cmd):
    assert decide(cmd, repo) is None, cmd


@pytest.mark.parametrize("cmd", [
    "git status; echo $HOME",
    "git $(printf push)",
    "${G}t push origin main",
    "git `printf push` origin main",
    "git status; echo `whoami`",
    'git status "$HOME"',
    'git status "$(id)"',
    'git log "a$\'\\x70\'"',           # $' inside double quotes: literal here, ANSI-C in a shell it reaches
    'git status "$[1+1]"',
    "git status; echo ${HOME}",
    'git status; rg "pass$|$X"',
    "bash -c 'git $(printf pu)sh origin main'",    # single quotes, but bash -c expands them
    "git status; eval 'echo $X'",
    "git status; xargs -I{} sh -c 'echo $1' _ {}",
    "git status # it's\n$(id)'",                   # a comment holds a quote
    "git status; cat <<EOF\n$(id)\nEOF",            # a heredoc body
    'git status "pass$|',                            # unbalanced
    'forge() { python3 .claude/scripts/forge/forge.py "$@" $X; }; git status',
    "git status; cat <<'EOF'\nbody\nEOF\necho $HOME",                 # after the body ends
    "git status; cat <<'EOF' && echo $HOME\nbody\nEOF",                # on the heredoc's own line
    "git status; cat <<'A' <<'B'\n$x\nA\n$y\nB\n$(id)",
    "git status; bash <<'EOF'\n$(id)\nEOF",                            # a shell reads the body
    "git status; cat <<'EOF' | sh\n$(id)\nEOF",
    "git status; cat <<<'$x'",
    "git status; source <(echo '$(id)')",
    "git status; . /dev/stdin <<<'$(id)'",
    "git status; env -S 'git p${X}'",
    "git status; ssh host 'echo $x'",
    "git status; watch 'git p$X'",
    # T1022 security review: parser differences
    "git status; cat <<'EOF'X\nEOFX\ngit $(printf p)ush origin main\nEOF",   # bash's delimiter is EOFX
    "git status; b''ash -c 'git $(printf p)ush origin main'",               # a quoted program name
    "git status; printf '%s' 'git $(printf p)ush' > /tmp/x.sh; source /tmp/x.sh",
    "git status; printf '%s' 'git $(printf p)ush' > x.sh; . x.sh",
    "git status; printf '%s' 'git $(printf p)ush' > x.sh; chmod +x x.sh && ./x.sh",
    "git status; printf '%s' 'git $(printf p)ush' > /tmp/x.sh && /tmp/x.sh",
    "git status; exec bash -c 'x $y'",
    "git status; cat <<-'EOF'\n\tbody\n\tEOF\necho $(id)",
    # Only rg and grep may hold an inert $, and only as a whole command whose
    # output reaches nothing that could run it.
    "git add -A && cat > /tmp/notes.md <<'EOF'\ncost $5\nEOF\ngit status",   # a heredoc body: not modelled
    "git status; printf '%s' '$x' | xargs echo",
    "git status; echo 'a$x'",
    "git status; rg 'x$' f | sh",                                      # output into a shell
    "git status; rg 'x$' f | sort",
    "git status; rg 'x$' f > x.sh",                                    # into a file
    "git status; rg 'x$' &> out",
    "git status; rg -r 'git $(x)' . | head",                           # --replace prints it back
    "git status; rg --pre sh 'x$'",
    "git status; sh <(rg 'x$' f)",
    "git status; rg 'x$' src/*.ts",                                    # an unquoted glob
    "git status; 'rg' 'x$'",
    "git status; X=1 rg 'x$'",
    # T1022 review: programs that run a single-quoted string as shell code
    "X=pu git -c 'alias.x=!git ${X}sh origin main' x",
    "git -c 'core.fsmonitor=X=pu; git ${X}sh origin main; false' status",
    "git rebase -x 'X=pu; git ${X}sh origin main' HEAD~1",
    "git status; trap 'X=pu; git ${X}sh origin main' EXIT",
    "git status; print -l *(e:'X=pu; git ${X}sh origin main':)",
    "git status; rg x *(e:'X=pu; git ${X}sh origin main':)",
    "git status; echo *(e:'X=pu; git ${X}sh origin main':)",
    "git status; let 'a[$(X=pu; git ${X}sh origin main)0]=1'",
    "git status; declare 'a[$(x)0]=1'",
    "git status; printf -v 'a[$(x)0]' x",
    "git status; [[ 'a[$(x)0]' -eq 0 ]]",
    "git status; rg x # it's\necho $(id) \\'",                          # a comment's quote hides a line
    "git status; rg x <<EOF\nrg '$(id)'\nEOF",                           # an unquoted heredoc body expands
    # rg or grep rebound to something that runs its argument
    "git status; hash -p /bin/bash rg; rg -c 'git $(printf p)ush origin main'",
    "git status\nalias rg=eval\nrg 'git $(printf p)ush origin main'",
    "git status; rg() { eval \"$*\"; }; rg 'x$'",
    "git status; function grep { eval x; }; grep 'x$'",
    "git status; export PATH=/tmp/evil:/usr/bin; rg 'x$'",
    "git status; PATH+=:/tmp; rg 'x$'",
    "git status; eval 'alias rg=eval'\nrg 'git $(printf p)ush origin main'",
    "git status; source ./defs.sh; rg 'x$'",
    "git status; . ./defs.sh; rg 'x$'",
    "git status\n'al'ias rg=eval\nrg 'git $(printf p)ush origin main'",   # a word built from quoted parts
    "git status\nev\\al 'alias rg=eval'\nrg 'x$'",
    "git status\n\"alias\" rg=eval\nrg 'git $(printf p)ush origin main'",   # a quoted command word
    "git status\nali\\\nas rg=eval\nrg 'git $(printf p)ush origin main'",    # a line continuation
    "git status; if true; then alias rg=eval; fi\nrg 'x$'",
    "git status; X=1 command rg 'x$'",
    "git status; (builtin alias rg=eval\nrg 'x$')",
    "git status; >/dev/null alias rg=eval\nrg 'x$'",                     # a redirection first
    "git status; 2> /tmp/e alias rg=eval\nrg 'x$'",
    "git status; time -p alias rg=eval\nrg 'x$'",
    "git status; >| /tmp/x alias rg=eval\nrg 'x$'",
    "git status; {fd}>/tmp/x alias rg=eval\nrg 'x$'",
    "git status; > \"/tmp/a b\" alias rg=eval\nrg 'x$'",
])
def test_a_dollar_that_can_expand_still_asks(repo, cmd):
    # T1027: a forge call carrying "$@" outside the exact shorthand denies (its
    # subcommand is not written out), which is stricter than the ask.
    want = "deny" if 'forge.py "$@" $X' in cmd else "ask"
    assert decide(cmd, repo) == want, cmd


@pytest.mark.parametrize("shell", ["bash", "zsh"])
@pytest.mark.parametrize("word", ['"pass$|fail$"', '"x$"', "'$(printf MAR; printf K)'", "'$HOME'"])
def test_the_inert_forms_do_not_expand_in_the_shell(shell, word):
    """What _live_expansion calls inert, bash and zsh print literally."""
    if not any((Path(d) / shell).exists() for d in os.environ.get("PATH", "").split(os.pathsep)):
        pytest.skip(f"{shell} not installed")
    out = subprocess.run([shell, "-c", f"printf '%s' {word}"], capture_output=True, text=True,
                         env={**os.environ, "HOME": "MARK"}).stdout
    assert "MARK" not in out, (shell, word, out)
    assert guard._live_expansion(f"git status; rg {word}") is False


# --- 2. git config forge.<key> <value> ---------------------------------------------------

@pytest.mark.parametrize("cmd", [
    'git config forge.check.test "bun test {files}"',
    "git config forge.check.typecheck \"bunx tsc --noEmit\" && git config forge.check.test \"bun test {files}\" "
    "&& git config --get-regexp '^forge\\.check'",
    'git config forge.check.typecheck "bun run typecheck" && supabase stop >/dev/null 2>&1; bun test 2>&1 | rg "pass$|fail$"',
    "git config forge.reviewBot 'cc @bot please review.'",
    "git config forge.check.timeout 90",
    'git config forge.check.typecheck "bunx tsc --noEmit"',
    'git config forge.check.test "uv run pytest -q {files}"',
    'git config forge.check.test "go test ./..."',
    'git config forge.check.lint "npx eslint ."',
    'git config forge.check.test "npm test"',
    'git config forge.check.test "make test"',
    'git config forge.check.lint "cargo clippy"',
    'git config forge.check.test "bun test tests/unit"',                # a test path as an argument
    'git config forge.check.test "bun test --timeout=30000 {files}"',
])
def test_setting_a_forge_key_does_not_ask(repo, cmd):
    assert decide(cmd, repo) is None, cmd


@pytest.mark.parametrize("cmd", [
    "git config core.hooksPath x",
    "git config alias.p push",
    "git config --global forge.check.test x",
    "git config --local forge.check.test x",
    "git -C /tmp config forge.check.test x",
    "git -c core.sshCommand=x config forge.check.test x",
    "git config forge.check.test x y",
    'git config forge.check.test "$(id)"',
    "git config forge.check.test '$(id)'",
    "git config forge.check.test '$HOME'",
    "git config forge.check.test 'bun test $X'",
    'git config forge.check.test "a;b"',
    "git config forge.check.test 'a`id`'",
    'git config forge.check.test "a\\"b"',
    "git config forge.check.test 'a\nb'",
    "git config forge.check.test x && git config core.sshCommand evil",
    "git config forge.check.test x; git config remote.origin.pushurl /tmp/o",
    "git config forge.check.test x | git config core.hooksPath y",
    "git config forgex.check.test x",
    # forge.check.* runs at every turn end, outside every check: no owner-gated or shell program
    'git config forge.check.lint "gh pr merge 3 --squash"',
    'git config forge.check.lint "rm -rf src"',
    'git config forge.check.lint "sh /tmp/p.sh"',
    'git config forge.check.test "uv run gh pr merge 3"',
    'git config forge.check.test "./check.sh"',
    "git config forge.check.timeout x",
    'git config forge.check.lint "uv run /usr/bin/gh pr merge 3"',        # a launcher starting another program
    'git config forge.check.lint "npx -y gh-merge"',
    'git config forge.check.lint "bunx gh pr merge 3"',
    'git config forge.check.lint "python3 -m http.server"',
    'git config forge.check.lint "/usr/local/bin/gh pr merge 3"',          # a path names any program
    'git config forge.check.lint "bun ../evil.ts"',
    'git config forge.check.lint "go run .evil"',
    'git config forge.check.lint "cargo run --bin x"',
    'git config forge.check.lint "npm --prefix x exec -- gh pr merge 3"',  # an option before the subcommand
    'git config forge.check.lint "uv --quiet run gh pr merge 3"',
    'git config forge.check.lint "npx -p gh-cli tsc"',
    'git config forge.check.lint "npm install evil"',
    'git config forge.check.lint "bun run x.ts"',
    'git config forge.check.lint "make -f x.mk"',
    'git config forge.check.lint "deno run npm:some-cli"',                # deno run starts a package
    'git config forge.check.lint "npm run -c x"',
    'git config forge.check.lint "npm run -s lint"',                     # an option where the script name goes
    'git config forge.check.lint "node check.js"',                       # a program that is no check runner
    'git config forge.check.lint "/tmp/x/bun test"',                     # a path whose name is a runner
    "git config forge.check.timeout 90 x",                               # a word after the value
    'git config forge.check.test "npm test --script-shell=bash"',
    'git config forge.check.test "bun test /usr/bin/gh"',                 # gh anywhere, by basename
    'git config forge.check.test "bun test a;gh pr merge 3"',            # an operator inside the quoted value
    "git config forge.check.test 'bun test a|sh'",
    'git config forge.check.lint "make test V=1"',
])
def test_every_other_config_write_still_asks(repo, cmd):
    assert decide(cmd, repo) == "ask", cmd


# --- 3. cd <worktree> or git rev-parse before an allowed push ----------------------------

def test_a_push_from_a_registered_worktree_runs_unprompted(repo):
    wt = repo.parent / "wt"
    assert decide(f"cd {wt} && git push origin {CHORE} 2>&1 | tail -1 && git rev-parse origin/{CHORE}", repo) == "allow"
    assert decide(f"cd {wt} && git push origin {CHORE}", repo) == "allow"
    assert decide(f"cd {repo} && git push -u origin {B}", repo) == "allow"   # the main worktree is one too
    assert decide(f"cd {wt} && git rev-parse --short HEAD && git push origin {CHORE}", repo) == "allow"


def test_the_push_after_cd_is_judged_from_the_worktree(repo):
    """Its own branch and config: the worktree's current branch, not the caller's."""
    wt = repo.parent / "wt"
    assert decide(f"cd {wt} && git push origin {CHORE}", repo) == "allow"
    assert decide("git push origin HEAD", wt) == "ask"
    assert decide(f"cd {wt} && git push", repo) == "allow"           # bare push of chore/plan-x
    git(wt, "config", "branch.chore/plan-x.merge", "refs/heads/main")
    assert decide(f"cd {wt} && git push", repo) == "ask"             # now it would push to main


@pytest.mark.parametrize("i, make", list(enumerate([
    lambda r: f"cd {r.parent} && git push origin {B}",                       # not a worktree
    lambda r: f"cd /tmp/elsewhere && git push origin {B}",
    lambda r: f"cd {r.parent / 'wt'} && git push origin main",
    lambda r: f"cd {r.parent / 'wt'} && git push --force origin {CHORE}",
    lambda r: f"cd {r.parent / 'wt'} && git push upstream {CHORE}",
    lambda r: f"cd {r.parent / 'wt'} && git push origin {CHORE}:main",
    lambda r: f"cd {r.parent / 'wt'}/sub && git push origin {CHORE}",
    lambda r: f"cd wt && git push origin {CHORE}",                           # relative: CDPATH
    lambda r: f"cd \"{r.parent / 'wt'}\" && git push origin {CHORE}",
    lambda r: f"cd {r.parent / 'wt'}; git push origin {CHORE}",
    lambda r: f"cd {r.parent / 'wt'} && rm -rf x && git push origin {CHORE}",
    lambda r: f"cd {r.parent / 'wt'} && git push origin {CHORE} && git push origin main",
    lambda r: f"cd {r.parent / 'wt'} && cd {r} && git push origin main",
    lambda r: f"cd {r.parent / 'nested'} && git push origin {B}",          # a repo inside the tree
    lambda r: f"cd {r.parent / 'link'}/.. && git push origin {CHORE}",      # bash: link's parent; realpath: wt
    lambda r: f"cd {r.parent / 'wt'}/. && git push origin {CHORE}",
    lambda r: f"cd {r.parent}//wt && git push origin {CHORE}",
])))
def test_any_other_cd_before_a_push_still_asks(repo, i, make):
    nested = repo.parent / "nested"
    git(repo.parent, "init", "-q", "-b", B, str(nested))
    (repo.parent / "wt" / "child").mkdir()
    (repo.parent / "link").symlink_to(repo.parent / "wt" / "child")
    # T1024: the force push (3) and the ticket pushes chained after a cd the
    # gate cannot follow (relative 7, quoted 8, `;` 9, with rm 10) are denied
    # (forge restack, or the push alone); the rest ask
    assert decide(make(repo), repo) == ("deny" if i in (3, 7, 8, 9, 10) else "ask"), make(repo)


def test_a_stale_worktree_entry_whose_folder_is_another_repo_asks(repo, tmp_path):
    """A registered path that now holds a different repo is not this repo's worktree."""
    wt = repo.parent / "wt"
    git(repo, "worktree", "remove", "--force", str(wt))
    git(repo.parent, "init", "-q", "--bare", "other-origin.git")
    git(repo.parent, "init", "-q", "-b", CHORE, str(wt))           # another repo, pushable on its own
    git(wt, "commit", "-q", "--allow-empty", "-m", "y")
    git(wt, "remote", "add", "origin", str(repo.parent / "other-origin.git"))
    git(wt, "push", "-q", "origin", "HEAD:main")
    git(wt, "remote", "set-head", "origin", "main")
    git(repo, "worktree", "add", "-q", "--force", str(repo.parent / "wt2"), CHORE)
    (repo / ".git" / "worktrees" / "wt2" / "gitdir").write_text(f"{wt}/.git\n")
    assert decide(f"git push origin {CHORE}", wt) == "allow"        # its own push would pass...
    assert decide(f"cd {wt} && git push origin {CHORE}", repo) == "ask"   # ...but not as this repo's worktree


@pytest.mark.parametrize("cmd", [
    f"git rev-parse --short HEAD && git push -u origin {B}",
    f"git rev-parse --short HEAD && git push -u origin {B} 2>&1 | tail -1 && git rev-parse --short origin/{B}",
    f"git rev-parse HEAD origin/{B} && git log --oneline -1 && git push origin {B}",
])
def test_a_read_only_check_before_a_push_runs_unprompted(repo, cmd):
    assert decide(cmd, repo) == "allow", cmd


@pytest.mark.parametrize("cmd", [
    f"git status && git push -u origin {B}",
    f"git rev-parse --git-dir && git push -u origin {B}",
    "git rev-parse HEAD && git push origin main",
    f"git rev-parse HEAD && git push --force origin {B}",
    f"git rev-parse HEAD; git push origin {B}",
    f"git log --oneline -1 --output=x && git push origin {B}",
    f"git rev-parse HEAD && git commit -qam x && git push origin {B}",
])
def test_anything_else_before_a_push_still_asks(repo, cmd):
    # T1024: denied when the only push is a ticket branch's (push alone, forge
    # pr open, forge restack); a push to main still asks
    assert decide(cmd, repo) == ("ask" if "main" in cmd else "deny"), cmd


# --- 4. chore/ branches ------------------------------------------------------------------

def test_a_chore_branch_pushes_and_opens_its_pr(repo, tmp_path):
    wt = repo.parent / "wt"
    body = Path(os.path.realpath(tmp_path)) / "pr.md"
    body.write_text("x")
    assert decide(f"git push -u origin {CHORE}", repo) == "allow"
    assert decide(f"git checkout -b {CHORE}-2", repo) == "allow"
    # T1024: was allowed; forge pr open replaces the hand-written form
    assert decide(f"gh pr create --base main --head {CHORE} --title t --body-file {body}", wt) == "deny"


@pytest.mark.parametrize("cmd", [
    "git push origin main", f"git push --force origin {CHORE}", f"git push -f origin {CHORE}",
    f"git push upstream {CHORE}", f"git push origin {CHORE}:main", f"git push origin +{CHORE}",
    "git push origin chore/../main",
])
def test_chore_does_not_open_main_force_or_other_remotes(repo, cmd):
    # T1024: a force push of the chore branch is denied (forge restack); the rest ask
    forced = CHORE in cmd and ("-f" in cmd.split() or "--force" in cmd.split() or f"+{CHORE}" in cmd)
    assert decide(cmd, repo) == ("deny" if forced else "ask"), cmd


# --- the hook as Claude Code calls it ----------------------------------------------------

def hook(cmd: str, cwd: Path) -> dict:
    out = subprocess.run([sys.executable, str(GUARD)], input=json.dumps({"tool_input": {"command": cmd}, "cwd": str(cwd)}),
                         capture_output=True, text=True, timeout=20).stdout
    return json.loads(out)["hookSpecificOutput"] if out.strip() else {}


def test_the_hook_names_the_cause_of_each_ask(repo):
    wt = repo.parent / "wt"
    assert hook(f"cd {wt} && git push origin {CHORE} 2>&1 | tail -1", repo)["permissionDecision"] == "allow"
    assert hook('git diff --stat; bun test | rg "pass$|fail$"', repo) == {}
    asked = hook("git status; echo $HOME", repo)
    assert asked["permissionDecision"] == "ask"
    assert "a $ or backtick that can expand" in asked["permissionDecisionReason"]
    assert "outside forge." in hook("git config core.hooksPath x", repo)["permissionDecisionReason"]
    assert "not a worktree of this repo" in hook(f"cd /tmp && git push origin {B}", repo)["permissionDecisionReason"]


# --- the replay tool ---------------------------------------------------------------------

@pytest.mark.parametrize("command,rule,hit", [
    ("cd /tmp && git clean -f", "Bash(git clean *)", True),          # the docs' own examples
    ('echo "$(git clean -f)"', "Bash(git clean *)", True),
    ("FOO=bar rm -rf tmp/", "Bash(rm *)", True),
    ("timeout 30 rm x", "Bash(rm *)", True),
    ("for f in a b; do rm $f; done", "Bash(rm *)", True),
    ("(cd x; gh pr merge 3 --squash)", "Bash(gh pr merge *)", True),
    ("xargs rm", "Bash(rm *)", True),
    ("rm", "Bash(rm *)", True),                                       # a trailing ` *` matches the bare command
    ("ls -la", "Bash(ls:*)", True),
    ("lsof", "Bash(ls *)", False),                                    # the space is part of the rule
    ("lsof", "Bash(ls*)", True),
    ("echo 'rm x; gh pr merge 1'", "Bash(rm *)", False),              # quoted text is not a command
    ("git commit -m \"$(cat <<'EOF'\nrm everything\nEOF\n)\"", "Bash(rm *)", False),  # nor a heredoc body
    ("xargs -n1 rm", "Bash(rm *)", False),                            # xargs with a flag is not stripped
    ("git status 2>&1 | tail -1", "Bash(tail *)", True),
    ("cat <<'EOF'X\nb\nEOFX\nrm -rf /tmp/x", "Bash(rm *)", True),    # bash's delimiter is EOFX
    ("cat <<EOF\n$(rm -rf /tmp/x)\nEOF", "Bash(rm *)", True),          # an unquoted body expands
    ('X=a"b c" rm -rf /tmp/x', "Bash(rm *)", True),
    ("command -p rm -rf /tmp/x", "Bash(rm *)", True),
    ("timeout --signal KILL 5 rm x", "Bash(rm *)", True),
    ("nice --adjustment 5 rm x", "Bash(rm *)", True),
])
def test_permission_rules_match_as_claude_code_documents(command, rule, hit):
    assert bool(replay.rule_verdicts(command, {"ask": [rule]})) is hit, (command, rule)


def test_the_splitter_keeps_quoted_text_and_redirections_whole():
    assert replay.subcommands("echo 'a; rm x' && git status 2>&1 | tail -1 >&2") == \
        ["echo 'a; rm x'", "git status 2>&1", "tail -1 >&2"]
    assert not replay.rule_verdicts("echo 'a; rm x'", {"ask": ["Bash(rm *)"]})


def test_deny_rules_are_reported_as_deny():
    assert replay.rule_verdicts("find . -name x", {"deny": ["Bash(find *)"], "ask": []}) == [("deny", "rule Bash(find *)")]


def sandbox(base: Path) -> tuple[Path, Path]:
    """The trial's repo at its end: five branches pushed, four in worktrees."""
    base = Path(os.path.realpath(base))
    work, scratch = base / "repo", base / "scratch"
    scratch.mkdir()
    git(base, "init", "-q", "--bare", "origin.git")
    git(base, "init", "-q", "-b", "main", str(work))
    git(work, "commit", "-q", "--allow-empty", "-m", "x")
    git(work, "remote", "add", "origin", str(base / "origin.git"))
    git(work, "push", "-q", "-u", "origin", "main")
    git(work, "remote", "set-head", "origin", "main")
    branches = ["chore/plan-visitor-log", "feature/T001-walking-skeleton", "feature/T002-visitor-sign-in",
                "feature/T003-visitor-sign-out", "feature/T004-admin-removes-entry"]
    for b in branches:
        git(work, "branch", b)
        git(work, "push", "-q", "-u", "origin", b)
    git(work, "checkout", "-q", branches[-1])
    for wt, b in zip(("plan-wt", "t001-wt", "t002-wt", "t003-wt"), branches):
        git(work, "worktree", "add", "-q", str(scratch / wt), b)
    for name in ("pr-t001.md", "pr-t002.md", "pr-t003.md"):
        (scratch / name).write_text("x")
    return work, scratch


# What still stops in the trial, and why. Everything else in its 158 commands runs.
# T1024: the hand-written PR and push steps are denied, naming the forge command.
EXPECTED = {
    13: "push gate: a ticket-branch push chained with other commands",  # checkout, add, commit, push, merge-tier
    14: "push gate: hand-written gh pr create",                         # forge pr open
    64: "push gate: hand-written gh pr create",
    92: "push gate: hand-written gh pr create",
    123: "push gate: hand-written gh pr create",
    138: "rule Bash(gh pr merge *)",                                    # merging is the owner's
    146: "rule Bash(gh pr merge *)",
    148: "push gate: a $ or backtick that can expand",                  # files=$(git diff ...) | xargs git checkout
    155: "push gate: a $ or backtick that can expand",                  # the same, plus git branch -D
}


def test_the_trial_replays_with_only_real_risk_asks(tmp_path):
    work, scratch = sandbox(tmp_path)
    text = FIXTURE.read_text(encoding="utf-8").replace("@REPO@", str(work)).replace("@SCRATCH@", str(scratch))
    (tmp_path / "t.jsonl").write_text(text.replace("@HOME@", str(tmp_path / "home")), encoding="utf-8")
    total, records = replay.replay([tmp_path / "t.jsonl"], [ROOT / "hooks" / "settings.json"], cwd=str(work))
    assert total == 158
    got = {r["n"]: " ".join(f"{v['reason']} {v['cause']}" for v in r["verdicts"]) for r in records}
    assert set(got) == set(EXPECTED), sorted(got)
    for n, why in EXPECTED.items():
        assert why in got[n], (n, got[n])
    # T1024: the three gh pr create steps passed from their own branches; now
    # they are denied there too (before T1024 these asserted "allow").
    calls = list(replay.bash_calls(tmp_path / "t.jsonl"))
    for n, wt in ((64, "t001-wt"), (92, "t002-wt"), (123, "t003-wt")):
        assert decide(calls[n - 1][2], scratch / wt) == "deny", n


def test_counts_mode_prints_no_command(tmp_path):
    work, scratch = sandbox(tmp_path)
    text = FIXTURE.read_text(encoding="utf-8").replace("@REPO@", str(work)).replace("@SCRATCH@", str(scratch))
    (tmp_path / "t.jsonl").write_text(text.replace("@HOME@", str(tmp_path / "home")), encoding="utf-8")
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "forge" / "replay_hooks.py"), str(tmp_path / "t.jsonl"),
                          "--cwd", str(work), "--settings", str(ROOT / "hooks" / "settings.json"), "--counts"],
                         capture_output=True, text=True, timeout=300).stdout
    assert "158 Bash commands replayed; 9 would stop" in out, out
    assert "--match-head-commit" not in out and "visitor" not in out and str(scratch) not in out, out


def test_new_project_commits_the_plan_on_the_first_tickets_branch():
    text = (ROOT / "skills" / "new-project" / "SKILL.md").read_text(encoding="utf-8")
    assert "on the first ticket's branch" in text and "leave it checked out" in text


def test_a_relative_cd_asks_even_where_it_resolves_to_the_worktree(repo, monkeypatch):
    """A relative `cd` goes through CDPATH, so only a literal absolute path counts."""
    monkeypatch.chdir(repo.parent)
    assert decide(f"cd wt && git push origin {CHORE}", repo) == "deny"  # T1024: was ask; the push alone
    assert decide(f"cd {repo.parent / 'wt'} && git push origin {CHORE}", repo) == "allow"
