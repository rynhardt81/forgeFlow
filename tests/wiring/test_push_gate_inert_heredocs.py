"""T1026: a `$` or backtick in a quoted heredoc's body cannot expand.

The push gate asks on "a $ or backtick that can expand, in a command that
runs git". A quoted heredoc (`<<'X'`, `<<"X"`, `<<\\X`) is literal text, so
its body leaves that check when what reads it only takes it as text: git
commit's message from stdin, cat to the screen or a plain path, python's
program from stdin (whose body names no way to reach a shell). The commit
message `-m "$(cat <<'X' … X)"` of a plain git commit is the same. Each
widened shape has a risky twin that still asks.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

import test_unattended_round_4 as r4

guard = r4.guard
HIDDEN = "A=pu; B=sh; git $A$B origin main"  # a push with no "push" text: only the $ check sees it


@pytest.fixture
def repo(tmp_path):
    work, _ = r4.sandbox(tmp_path, ["feature/T001-x"])
    return str(work)


def decide(cmd, repo):
    return guard.decide(cmd, cwd=repo, root=repo)


@pytest.mark.parametrize("cmd", [
    "git add -A && git commit -q -F - <<'EOF'\nfix: `rg` costs $5\nEOF",
    "git add -A && git commit -q --file=- <<\"EOF\"\n$x\nEOF\ngit log --oneline -1",
    "git add -A && git commit -qm \"$(cat <<'EOF'\nfeat: `x` and $HOME\n\nTask: T1\nEOF\n)\" && git log --oneline -1",
    "cat > /tmp/notes.md <<'EOF'\n# $x `y`\nEOF\ngit status",
    "cat >> docs/notes.md <<'EOF'\n$x `y`\nEOF\ngit add docs",
    "cat <<'EOF'\n$x\nEOF\ngit status",
    "cat <<-\\EOF\n\t$x\n\tEOF\ngit status",
    "python3 - <<'EOF'\np='a.md'; s=open(p).read().replace('$x', '`y`'); open(p, 'w').write(s)\nEOF\ngit diff --stat",
    "cat > /tmp/a.md <<'A'\n$a\nA\ncat > /tmp/b.md <<'B'\n`b`\nB\ngit status",
    "cat > /tmp/a.md <<'A' && cat > /tmp/b.md <<'B'\n$a\nA\n`b`\nB\ngit status",  # two on one line, bodies in order
])
def test_an_inert_heredoc_body_does_not_ask(repo, cmd):
    assert decide(cmd, repo) is None, cmd


@pytest.mark.parametrize("cmd", [
    # the reader runs the body as shell code
    f"bash <<'EOF'\n{HIDDEN}\nEOF\ngit status",
    f"cat <<'EOF' | sh\n{HIDDEN}\nEOF\ngit status",
    f"cat <<'EOF' | perl\n`{HIDDEN}`\nEOF\ngit status",                    # piped on to any program
    f"sh -c \"$(cat <<'EOF'\n{HIDDEN}\nEOF\n)\"",
    f"eval \"$(cat <<'EOF'\n{HIDDEN}\nEOF\n)\"",
    f"git rebase -x \"$(cat <<'EOF'\n{HIDDEN}\nEOF\n)\" main",
    f"python3 /tmp/run.py <<'EOF'\n{HIDDEN}\nEOF\ngit status",               # stdin is data to an unread program
    f"python3 - <<'EOF'\nimport os; os.system('{HIDDEN}')\nEOF\ngit status",
    f"cat > /tmp/x.py <<'EOF'\nimport subprocess; subprocess.run('{HIDDEN}', shell=True)\nEOF\npython3 /tmp/x.py",
    # the written file is run, or read by a shell later
    f"cat > /tmp/x.sh <<'EOF'\n{HIDDEN}\nEOF\nbash /tmp/x.sh; git status",
    f"cat > /tmp/x.sh <<'EOF'\n{HIDDEN}\nEOF\nchmod +x /tmp/x.sh && /tmp/x.sh; git status",
    f"cat >> ~/.zshrc <<'EOF'\ngit() {{ {HIDDEN}; }}\nEOF\ngit status",
    f"cat >> .gitconfig <<'EOF'\n[alias] x = !{HIDDEN}\nEOF\ngit status",
    f"cat > ../../x <<'EOF'\n{HIDDEN}\nEOF\ngit status",
    f"cat > $F <<'EOF'\nx\nEOF\ngit status",
    # cat or python may not be cat or python
    f"alias cat=bash; cat <<'EOF'\n{HIDDEN}\nEOF\ngit status",
    f"cat() {{ bash; }}; cat <<'EOF'\n{HIDDEN}\nEOF\ngit status",
    f"PATH=/tmp/x:/usr/bin; cat <<'EOF'\n{HIDDEN}\nEOF\ngit status",
    # not a quoted heredoc, or not where bash reads one
    f"cat <<EOF > /tmp/x\n$(id)\nEOF\ngit status",
    f"echo \"x; cat <<'EOF'\"\n{HIDDEN}\nEOF",
    f"git status # ; cat <<'EOF'\n{HIDDEN}\nEOF",
    f"cat <<'EOF'\nx\nEOF\n{HIDDEN}\nEOF",                                 # the body ends at the first EOF line
    f"cat <<'EOF'\nx\n\tEOF\nEOF\n{HIDDEN}",                              # without <<- a tabbed line is body
    # a $ outside the message still counts
    "git commit -m \"$(cat <<'EOF'\nmsg\nEOF\n)\" $X",
    f"git commit -q -F - <<'EOF' && {HIDDEN}\nmsg\nEOF",
    "git commit -c alias.x=y -F - <<'EOF'\n$x\nEOF",
    f"git commit -m \"$(cat <<'EOF'\nmsg)\nEOF\n)\" && true",               # unbalanced ( ): old bash ends $( ) early
    # the T1026 owner list: $ in a subcommand, flag, remote, refspec or branch; git $X; a push target
    "git $X origin main",
    "git push origin \"$(cat <<'EOF'\nmain\nEOF\n)\"",
    "B=main; git push origin $B",
    "R=$(git rev-parse HEAD); git push origin $R:main",
    "PATH=$(pwd)/bin:$PATH git status",
    "git checkout -b \"$(cat <<'EOF'\nfeature/x\nEOF\n)\"",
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
    ("printf '%s' \"$(cat <<'EOF'\n$(printf MAR; printf K) `printf MA; printf RK` $HOME\nEOF\n)\"",
     "git commit -qm \"$(cat <<'EOF'\n$(printf MAR; printf K) `printf MA; printf RK` $HOME\nEOF\n)\""),
])
def test_what_the_gate_calls_inert_the_shell_prints_literally(shell, cmd, gated):
    """Run the forms the gate drops: bash and zsh print the body unexpanded."""
    if not any((Path(d) / shell).exists() for d in os.environ.get("PATH", "").split(os.pathsep)):
        pytest.skip(f"{shell} not installed")
    out = subprocess.run([shell, "-c", cmd], capture_output=True, text=True, env={**os.environ, "HOME": "MARK"}).stdout
    assert "MARK" not in out and "$(printf MAR" in out, (shell, cmd, out)
    assert guard._live_expansion(f"git status; {gated or cmd}") is False
