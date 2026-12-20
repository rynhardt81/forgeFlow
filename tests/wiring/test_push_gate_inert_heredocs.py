"""T1026: a `$` or backtick in a quoted heredoc's body cannot expand.

The push gate asks on "a $ or backtick that can expand, in a command that
runs git". A quoted heredoc (`<<'X'`, `<<"X"`, `<<\\X`) is literal text, so
its body leaves that check when what reads it only takes it as text: git
commit's message from stdin, cat printing it, or cat writing it to a .md or
.txt file. The commit message `-m "$(cat <<'X' … X)"` of a plain git
commit is the same. In every case each other command in the line must run no
file and write none. Each widened shape has a risky twin that still asks.
Many checks overlap on purpose, so removing one alone may leave every twin
asking: the no-file rule also stops what the pipe, group/exec, rebind and
reader checks stop, and the marker and reader patterns each refuse odd
whitespace (see the PR's mutation notes). `HIDDEN` holds no word `sh`, so
no other check catches it by luck.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

import test_unattended_round_4 as r4

guard = r4.guard
HIDDEN = "A=pu; B=s; C=h; git $A$B$C origin main"  # a push with no "push" text: only the $ check sees it


@pytest.fixture
def repo(tmp_path):
    work, _ = r4.sandbox(tmp_path, ["feature/T001-x"])
    return str(work)


def decide(cmd, repo):
    return guard.decide(cmd, cwd=repo, root=repo)


@pytest.mark.parametrize("cmd", [
    "git add -A && git commit -q -F - <<'EOF'\nfix: `rg` costs $5\nEOF",
    "git add -A && git commit -q --file=- <<\"EOF\"\n$x\nEOF\ngit log --oneline -1",
    "git add -A && git commit -qm \"$(cat <<'EOF'\nfeat: $HOME costs $5\n\nTask: T1\nEOF\n)\" && git log --oneline -1",
    "cat > /tmp/notes.md <<'EOF'\n# $x `y`\nEOF\ngit status",
    "cat >> docs/notes.md <<'EOF'\n$x `y`\nEOF\ngit add docs",
    "cat <<'EOF'\n$x\nEOF\ngit status",
    "cat <<-\\EOF\n\t$x\n\tEOF\ngit status",
    "cat > /tmp/a.md <<'A'\n$a\nA\ncat > /tmp/b.txt <<'B'\n`b`\nB\ngit status",
    "cat > /tmp/a.md <<'A' && cat > /tmp/b.md <<'B'\n$a\nA\n`b`\nB\ngit status",  # two on one line, bodies in order
    "cat >> docs/a.md <<'EOF'\n$x\nEOF\ngit status 2>&1 | tail -1; git diff --stat >/dev/null",  # fd copies, /dev/null
])
def test_an_inert_heredoc_body_does_not_ask(repo, cmd):
    assert decide(cmd, repo) is None, cmd


@pytest.mark.parametrize("cmd", [
    # the reader runs the body, or its output, as code
    f"bash <<'EOF'\n{HIDDEN}\nEOF\ngit status",
    f"cat <<'EOF' | sh\n{HIDDEN}\nEOF\ngit status",
    f"cat <<'EOF' | perl\n`{HIDDEN}`\nEOF\ngit status",                    # piped on: the pipe check and the no-file rule (perl)
    f"sh -c \"$(cat <<'EOF'\n{HIDDEN}\nEOF\n)\"",
    f"eval \"$(cat <<'EOF'\n{HIDDEN}\nEOF\n)\"",
    f"git rebase -x \"$(cat <<'EOF'\n{HIDDEN}\nEOF\n)\" main",
    f"python3 - <<'EOF'\nimport os; os.system('{HIDDEN}')\nEOF\ngit status",  # python is not a reader
    "python3 - <<'EOF'\np = 'a.md'\nEOF\ngit status; echo $X",
    f"python3 /tmp/run.py <<'EOF'\n{HIDDEN}\nEOF\ngit status",
    # the written file is run later in the command, by any name
    f"cat > /tmp/x.sh <<'EOF'\n{HIDDEN}\nEOF\nbash /tmp/x.sh; git status",
    f"cat > /tmp/x.py <<'EOF'\nimport os; os.system('{HIDDEN}')\nEOF\npython3 /tmp/x.py",
    f"cat > /tmp/Makefile <<'EOF'\nall:\n\t{HIDDEN}\nEOF\nmake -C /tmp; git status",  # the .md/.txt rule and the no-file rule (make)
    # the document is run by a program not on the no-file list, by any spelling
    f"cat > /tmp/x.md <<'EOF'\n{HIDDEN}\nEOF\n/bin/bash /tmp/x.md; git status",
    f"cat > /tmp/x.md <<'EOF'\n{HIDDEN}\nEOF\n/bin/bash /tmp/?.md; git status",
    f"cat > /tmp/x.md <<'EOF'\n{HIDDEN}\nEOF\n/bin/bash /tmp/x.{{md,}}; git status",
    f"cat > /tmp/x.md <<'EOF'\n{HIDDEN}\nEOF\n/bin/bash /tmp/X.MD; git status",
    f"cd .claude/commands && cat > x.md <<'EOF'\n!`{HIDDEN}`\nEOF\ngit status",          # cd moves the target
    # zsh and bash rebind a name by assignment, with no alias or function word
    f"functions[cat]=sh\ncat <<'EOF'\n{HIDDEN}\nEOF\ngit status",
    f"commands[cat]=/bin/sh; cat <<'EOF'\n{HIDDEN}\nEOF\ngit status",
    f"functions[git]=sh; git commit -q -F - <<'EOF'\n{HIDDEN}\nEOF",
    f"BASH_CMDS[cat]=/bin/sh; cat <<'EOF'\n{HIDDEN}\nEOF\ngit status",
    f"path[1]=/tmp/evil; cat <<'EOF'\n{HIDDEN}\nEOF\ngit status",
    f"printf -v 'functions[cat]' sh; cat <<'EOF'\n{HIDDEN}\nEOF\ngit status",
    f"X=1 printf -v 'functions[cat]' sh; cat <<'EOF'\n{HIDDEN}\nEOF\ngit status",
    f"noglob printf -v 'functions[cat]' sh; cat <<'EOF'\n{HIDDEN}\nEOF\ngit status",
    f"! pri\"ntf\" -v 'functions[cat]' sh; cat <<'EOF'\n{HIDDEN}\nEOF\ngit status",
    f"zformat -a 'commands[cat]' : x:/bin/sh; cat <<'EOF'\n{HIDDEN}\nEOF\ngit status",   # a builtin, by name and by target
    f"wait -p 'BASH_CMDS[cat]'; cat <<'EOF'\n{HIDDEN}\nEOF\ngit status",
    f"read -A path < /tmp/p.txt; cat <<'EOF'\n{HIDDEN}\nEOF\ngit status",
    f"typeset -n r=path; r=/tmp/evil; cat <<'EOF'\n{HIDDEN}\nEOF\ngit status",          # a nameref
    f"\"typeset\" -A commands; read 'commands[cat]' < /tmp/sh.txt; cat <<'EOF'\n{HIDDEN}\nEOF\ngit status",
    # bash 3.2 reads a quote in the message as opening one: $( ) then ends later
    f"git commit -qm \"$(cat <<'EOF'\nit's\nEOF\n)\" && rg 'a)\" ; {HIDDEN} ; echo \\' f",
    f"cat > /tmp/x.md <<'EOF'\n{HIDDEN}\nEOF\necho \\\"; /bin/bash /tmp/x.{{md,}}; echo \"a\"",  # \" fakes a quote
    f"cat > /tmp/x.md <<'EOF'\n{HIDDEN}\nEOF\necho dm.x/pmt/ | rev | xargs perl",      # a name no count sees
    f"cat > scripts/hooks/pre-commit <<'EOF'\n{HIDDEN}\nEOF\ngit commit -qm x",        # git runs a hook: .md/.txt only
    f"cat > /tmp/x.md <<'EOF'\n{HIDDEN}\nEOF\ngit -c core.pager=/tmp/x.md log",         # git only as a plain subcommand
    f"cat > /tmp/x.md <<'EOF'\n{HIDDEN}\nEOF\ngit difftool -x /tmp/x.md",
    f"cat > /tmp/x.md <<'EOF'\n{HIDDEN}\nEOF\nrg --pre /tmp/x.md y .",                  # rg --pre runs a program
    f"cat > /tmp/x.md <<'EOF'\n{HIDDEN}\nEOF\ncat /tmp/x.md > scripts/hooks/pre-commit; git commit -qm x",
    f"cat > /tmp/x.md <<'EOF'\n{HIDDEN}\nEOF\ncat /tmp/x.md &> scripts/hooks/pre-commit; git commit -qm x",
    f"cat > /tmp/x.md <<'EOF'\n{HIDDEN}\nEOF\ncat /tmp/x.md >&scripts/hooks/pre-commit; git commit -qm x",
    f"cat > /tmp/x.md <<'EOF'\n{HIDDEN}\nEOF\ncat /tmp/x.md <>scripts/hooks/pre-commit; git commit -qm x",
    f"cat > /tmp/x.md <<'EOF'\n{HIDDEN}\nEOF\ncd scripts/hooks && cat /tmp/x.md >&1\"pre-commit\"; git commit -qm x",
    f"cat > /tmp/x.md <<'EOF'\n{HIDDEN}\nEOF\ncat /tmp/x.md > /dev/null\"x\"; git status",
    f"cat > /tmp/x.md <<'EOF'\n{HIDDEN}\nEOF\necho \\\\\n> scripts/hooks/pre-commit cat /tmp/x.md; git commit -qm x",  # \\ then newline
    f"cat > /tmp/x.md <<'EOF'\n{HIDDEN}\nEOF\ngit diff --output=scripts/hooks/pre-commit; git commit -qm x",
    f"cat > /tmp/x.md <<'EOF'\n{HIDDEN}\nEOF\ngit diff --outp=scripts/hooks/pre-commit; git commit -qm x",
    f"cat > x.md <<'EOF'\n{HIDDEN}\nEOF\ngit add --chm=+x x.md && git checkout -- x.md",
    f"cat > x.md <<'EOF'\n{HIDDEN}\nEOF\ngit add --chmod=+x x.md && git checkout -- x.md",
    f"echo \\\"; (cat <<'EOF') | perl; echo \\\"\n`{HIDDEN}`\nEOF",                    # \" fakes quotes around ( )
    f"cat > /tmp/x.md <<'EOF'\n{HIDDEN}\nEOF\nls /tmp | rg \"x.m?d\" | perl -ne 'system \"/bin/bash /tmp/$_\"'",
    # the output goes on from a group, loop or if, or stdout was moved
    f"\"exec\" > /tmp/x.pl; cat <<'EOF'\n`{HIDDEN}`\nEOF\nperl /tmp/x.pl; git status",
    f"(cat <<'EOF') | perl\n`{HIDDEN}`\nEOF\ngit status",
    f"{{\ncat <<'EOF'\n`{HIDDEN}`\nEOF\n}} | perl; git status",
    f"while true; do\ncat <<'EOF'\n`{HIDDEN}`\nEOF\nbreak\ndone | perl; git status",
    f"if true; then\ncat <<'EOF'\n`{HIDDEN}`\nEOF\nfi | perl; git status",
    f"exec > /tmp/x.pl; cat <<'EOF'\n`{HIDDEN}`\nEOF\nperl /tmp/x.pl; git status",
    f"cat >> ~/.zshrc <<'EOF'\ngit() {{ {HIDDEN}; }}\nEOF\ngit status",
    f"cat >> .gitconfig <<'EOF'\n[alias] x = !{HIDDEN}\nEOF\ngit status",
    f"cat >> .git/info/x.md <<'EOF'\n{HIDDEN}\nEOF\ngit status",                       # a dot-folder
    "cat > $F <<'EOF'\nx\nEOF\ngit status",
    # cat may not be cat
    f"alias cat=perl; cat <<'EOF'\n`{HIDDEN}`\nEOF\ngit status",                       # the rebind check and the no-file rule (alias)
    f"cat() {{ perl; }}; cat <<'EOF'\n`{HIDDEN}`\nEOF\ngit status",
    f"PATH=/tmp/x:/usr/bin; cat <<'EOF'\n{HIDDEN}\nEOF\ngit status",
    # not a quoted heredoc, or not where bash reads one
    "cat <<EOF > /tmp/x.md\n$(id)\nEOF\ngit status",
    f"echo \"x; cat <<'EOF'\"\n{HIDDEN}\nEOF",                             # inside quotes
    f"echo \"a\ncat <<'EOF'\nb\"; {HIDDEN}\nEOF",                          # a quote spanning lines
    f"echo \"a\ncat <<'EOF'\nb\"; {HIDDEN}; echo \"\nEOF\n\"",                # the same, quotes balanced
    f"git status # ; cat <<'EOF'\n{HIDDEN}\nEOF",                         # inside a comment
    f"cat <<'EOF'\nx\nEOF\n{HIDDEN}\nEOF",                                 # the body ends at the first EOF line
    f"cat <<'EOF'\nx\n\tEOF\nEOF\n{HIDDEN}",                              # without <<- a tabbed line is body
    f"cat <<-'EOF'\n\tx\n\tEOF\n{HIDDEN}\nEOF",                           # with <<- a tabbed EOF ends it
    # a $ outside the message still counts
    "git commit -m \"$(cat <<'EOF'\nmsg\nEOF\n)\" $X",
    f"git commit -q -F - <<'EOF' && {HIDDEN}\nmsg\nEOF",
    "git commit -m \"$(cat <<'EOF'\nmsg)\nEOF\n)\" && true",               # unbalanced ( ): old bash ends $( ) early
    "git commit -c alias.x=y -F - <<'EOF'\n$x\nEOF",                       # commit's -c (reuse a message): not a reader
    # the T1026 owner list: $ in a subcommand, flag, remote, refspec or branch; git $X; a push target
    "git $X origin main",
    "git push origin \"$(cat <<'EOF'\nmain\nEOF\n)\"",
    "B=main; git push origin $B",
    "R=$(git rev-parse HEAD); git push origin $R:main",
    "PATH=$(pwd)/bin:$PATH git status",
    "git checkout -b \"$(cat <<'EOF'\nfeature/x\nEOF\n)\"",
    # T1026 review round 1: a marker the shell reads with one more character (only space, tab, newline split)
    *[f"cat <<'EOF'{c}\n$x\nEOF{c}\n{HIDDEN}\nEOF\ngit status" for c in ("\r", "\v", "\f", "\u00a0", "\x1f", "\u2028")],
    f"git commit -q -F - <<'EOF'\r\nmsg $x\nEOF\r\n{HIDDEN}\nEOF\ngit log --oneline -1",
    f"cat <<-'EOF'\r\n\t$x\n\tEOF\r\n{HIDDEN}\nEOF\ngit status",
    # the message is stored, then read back into a shell by a later command
    f"git add -A && git commit -q -F - <<'EOF'\n{HIDDEN}\nEOF\ngit log -1 --format=%s | sh",
    f"git commit -qm \"$(cat <<'EOF'\n{HIDDEN}\nEOF\n)\" && git log -1 --format=%B | bash",
    f"git commit -q -F - <<'EOF'\n{HIDDEN}\nEOF\ngit show -s --format=%B > /tmp/r.sh; zsh /tmp/r.sh",
    f"git add -A && git commit -m \"$(cat <<'EOF'\ny; {HIDDEN}\nEOF\n)\" | sh",           # commit prints the subject
    # text the gate removes before its scan must not join two `<` into a heredoc the shell never sees
    f"cat <$?<'EOF'\n{HIDDEN}\nEOF\ngit status",
    f"cat <$(git config user.name)<'EOF'\n{HIDDEN}\nEOF\ngit status",
    f"git commit -q -F - <$?<'EOF'\n{HIDDEN}\nEOF",
    # T1026 test review: the -m cut belongs to git commit alone (`bash -c -m` runs its argument)
    f"bash -c -m \"$(cat <<'EOF'\n{HIDDEN}\nEOF\n)\"",
    f"git status; sh -c -am \"$(cat <<'EOF'\n{HIDDEN}\nEOF\n)\"",
    # the commit reader is the whole command: commit prints the subject, here into a file run next
    f"git commit -F - <<'EOF' > /tmp/x.sh\nx; {HIDDEN}\nEOF\nbash /tmp/x.sh",
    f"git commit -F - <<'EOF' > scripts/hooks/post-commit\nx; {HIDDEN}\nEOF",
    # a `<<` the scan does not model ends it: bash ends this body at EOF and runs the next line
    f"cat <<EOF\ncat <<'Y'\nEOF\n{HIDDEN}\nY\ngit status",
    # documents only where named: no `..`, no absolute path outside a temp folder
    "cat > ../x.md <<'EOF'\n$x\nEOF\ngit status",
    "cat > /Users/x/notes.md <<'EOF'\n$x\nEOF\ngit status",
    # piped on with |& too
    f"cat <<'EOF' |& perl\n`{HIDDEN}`\nEOF\ngit status",
    # round 2: text the gate rewrites before its scan must not forge an end line inside a body
    f"cat > /tmp/a.md <<'EOF0'\nEOF$?\ncat > /tmp/b.md <<'Y'\nEOF0\n{HIDDEN}\nY",
    f"cat > /tmp/a.md <<'EOF'\nEOF$?\ncat > /tmp/b.md <<'Y'\nEOF\n{HIDDEN}\nY",
    f"cat > /tmp/a.md <<'EOF0'\nEOF$(git config user.name)\ncat > /tmp/b.md <<'Y'\nEOF0\n{HIDDEN}\nY",
    f"cat > /tmp/a.md <<'EOF'\nf() {{ python3 .claude/scripts/forge/forge.py \"$@\"; }}EOF\ncat > /tmp/b.md <<'Y'\nEOF\n{HIDDEN}\nY",
    f"cat <<'EOF$?'\nEOF0\ncat <<'B'\nEOF$?\n{HIDDEN}\nB\ngit status",
    f"cat <<-'E'\n\tf() {{ python3 .claude/scripts/forge/forge.py \"$@\"; }}E\ncat <<'B'\nE\n{HIDDEN}\nB\ngit status",
    f"git commit -q -F - <<'E0'\nE$?\ncat <<'B'\nE0\n{HIDDEN}\nB\n",
    f"cat <<$?'EOF'\nx\nEOF\ncat <<'Y'\n$?EOF\n{HIDDEN}\nY\ngit status",               # any rewrite value can be forged
    # a `<<` left in the line (quoted, escaped, <<<) makes the body-stripping word reader drop what follows
    f"git commit -q -F - <<'A'\n{HIDDEN}\nA\necho \\<<ls\ngit log -1 --format=%B | sh\nls",
    f"cat > /tmp/x.md <<'A'\n{HIDDEN}\nA\necho \"<<git x\"\nsh /tmp/x.md\ngit status --short",
    f"cat > /tmp/x.md <<'A'\n{HIDDEN}\nA\necho '<<ls x'\nsh /tmp/x.md\nls",
    f"cat > /tmp/x.md <<'A'\n{HIDDEN}\nA\ncat <<<ls\nsh /tmp/x.md\nls",
    # a character the shell and shlex split differently: bash writes a file named "\r1"
    f"cat > /tmp/x.md <<'A'\n{HIDDEN}\nA\ngit show >&\r1",
    # a stored message copied into an existing hook (> keeps its executable bit), then run by a commit
    f"git add -A && git commit -q -F - <<'EOF'\n{HIDDEN}\nEOF\ncat .git/COMMIT_EDITMSG > scripts/hooks/pre-commit; git commit -qm x",
    f"git add -A && git commit -qm \"$(cat <<'EOF'\n{HIDDEN}\nEOF\n)\" && git show -s > scripts/hooks/pre-commit && git commit -qm y",
    f"cat > /tmp/x.md <<'EOF'\nimport os; os.system('{HIDDEN}')\nEOF\npython3 /tmp/x.md",       # python3, not only forge's CLI
    # a removed `$?` must not leave a backslash escaping the next `$` (on main before T1026 too)
    "git status; echo \\$?$(id)",
    "git status; echo \\$(git config a.b)$(id)",
])
def test_a_body_that_can_reach_git_still_asks(repo, cmd):
    assert decide(cmd, repo) in ("ask", "deny"), cmd


@pytest.mark.parametrize("shell", ["bash", "zsh"])
@pytest.mark.parametrize("cmd,gated", [
    ("cat <<'EOF'\n$(printf MAR; printf K) `printf MA; printf RK` $HOME\nEOF", None),
    ("cat <<\"EOF\"\n$(printf MAR; printf K) $HOME\nEOF", None),
    ("cat <<\\EOF\n$(printf MAR; printf K) $HOME\nEOF", None),
    ("cat <<-'EOF'\n\t$(printf MAR; printf K) $HOME\n\tEOF", None),
    # The commit message form: the shell runs it as printf's argument, the gate judges it as git commit's.
    ("printf '%s' \"$(cat <<'EOF'\n$(printf MAR; printf K) $HOME\nEOF\n)\"",
     "git commit -qm \"$(cat <<'EOF'\n$(printf MAR; printf K) $HOME\nEOF\n)\""),
])
def test_what_the_gate_calls_inert_the_shell_prints_literally(shell, cmd, gated):
    """Run the forms the gate drops: bash and zsh print the body unexpanded."""
    if not any((Path(d) / shell).exists() for d in os.environ.get("PATH", "").split(os.pathsep)):
        pytest.skip(f"{shell} not installed")
    out = subprocess.run([shell, "-c", cmd], capture_output=True, text=True, env={**os.environ, "HOME": "MARK"}).stdout
    assert "MARK" not in out and "$(printf MAR" in out, (shell, cmd, out)
    assert guard._live_expansion(f"git status; {gated or cmd}") is False


def test_a_document_written_from_inside_a_dot_folder_still_asks(repo):
    """`.claude/commands/x.md` is a slash command Claude Code runs later: a relative
    target is judged from the cwd too, not only by its own spelling."""
    here = Path(repo) / ".claude" / "commands"
    here.mkdir(parents=True)
    cmd = "cat > x.md <<'EOF'\n!`A=pu; B=s; C=h; git $A$B$C origin main`\nEOF\ngit status"
    assert guard.decide(cmd, cwd=str(here), root=repo) in ("ask", "deny")
    assert decide(cmd, repo) is None                    # the same from the project root: a plain document


def test_a_dollar_outside_a_dropped_body_still_asks(repo):
    """Beside a dropped body every other command must run no file, so even the
    rg/grep pattern `$` main lets through asks there (rg can run a file: --pre)."""
    assert decide("cat <<'EOF'\n$x\nEOF\ngit status; rg 'x$' f", repo) in ("ask", "deny")
    assert decide("cat <<'EOF'\n$x\nEOF\ngit status; echo $x", repo) in ("ask", "deny")


def test_a_document_through_a_symlink_into_a_dot_folder_still_asks(repo):
    """The target's folder is resolved, not only the cwd: `notes -> .claude/commands`."""
    (Path(repo) / ".claude" / "commands").mkdir(parents=True)
    (Path(repo) / "notes").symlink_to(".claude/commands")
    assert decide("cat > notes/x.md <<'E'\n!`$x`\nE\ngit status", repo) in ("ask", "deny")
    assert decide("cat > x.md <<'E'\n!`$x`\nE\ngit status", repo) is None


def test_a_document_from_a_symlinked_dot_folder_cwd_still_asks(repo, tmp_path):
    """A dot-folder linked to a plain one (a shared `.claude`): Claude Code reads it by its name."""
    plain = tmp_path / "shared"
    plain.mkdir()
    (Path(repo) / ".agents").symlink_to(plain)
    cmd = "cat > x.md <<'EOF'\n!`$x`\nEOF\ngit status"
    assert guard.decide(cmd, cwd=str(Path(repo) / ".agents"), root=repo) in ("ask", "deny")
