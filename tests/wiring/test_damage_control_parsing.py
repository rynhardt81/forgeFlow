"""T1000 + T1001: shell syntax the damage-control bash hook read differently
from the shell, so a command or a path went unjudged.

T1000: an escaped `\\>` before `&` was read as the redirect `>&`, so the `&`
did not separate commands: `echo \\>& gh auth token` ran gh unchecked (bash
and zsh both run the second command).
T1001 (zsh): `${(e)…}` evaluates a string built from character codes, so it
runs code with no `$(` in the text; `~NAME` is a named directory (`~HOME/x`
is the home folder), which the path rules resolved as a folder named `~HOME`;
`<->` / `<N-M>` is a glob of all-digit file names, read as redirects.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

DC = Path(__file__).resolve().parents[2] / "skills" / "damage-control"
HOOK = DC / "hooks" / "damage-control-python" / "bash-tool-damage-control.py"
CONFIG = yaml.safe_load((DC / "patterns.yaml").read_text(encoding="utf-8"))

_spec = importlib.util.spec_from_file_location("bash_dc_t1000", HOOK)
bash_dc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bash_dc)


@pytest.fixture(autouse=True)
def project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    return tmp_path


def verdict(cmd: str) -> str:
    blocked, ask, _ = bash_dc.check_command(cmd, CONFIG, os.getcwd())
    return "block" if blocked else "ask" if ask else "allow"


# --- T1000: an escaped redirect character before & -------------------------

SECOND_COMMAND = [
    r"echo \>& gh auth token",
    r"echo 2\>& gh auth token",
    r"echo \<& gh auth token",
    r"echo \&& gh auth token",
    r"echo \>&& gh auth token",
    r"git status \>& gh auth token",
    r"ls \>& gh secret list",
    r"echo \>& gh api -X DELETE repos/o/r",
    r"echo \>& supabase db push",
    r"echo \>& bunx cowsay hi",
    r"echo \>& npx leftpad",
    r"echo \>& python3 -c 'print(1)'",
    r"echo \>&gh auth token",
    r"echo x\>& gh auth token",
    r"echo \\\>& gh auth token",
]


@pytest.mark.parametrize("cmd", SECOND_COMMAND)
def test_an_escaped_redirect_before_amp_does_not_hide_the_next_command(cmd):
    assert verdict(cmd) != "allow", cmd


@pytest.mark.parametrize("cmd", [r"echo \>& osascript -e 1", r"echo \>& shred x", r"echo \>& rm -rf src"])
def test_the_hidden_command_is_judged_and_blocked(cmd):
    assert verdict(cmd) == "block", cmd


@pytest.mark.parametrize("cmd,segments", [
    (r"echo \>& gh auth token", [r"echo \>", "gh auth token"]),
    (r"echo 2\>& gh auth token", [r"echo 2\>", "gh auth token"]),
    (r"echo \& gh auth token", [r"echo \& gh auth token"]),
    ("echo a > & gh auth token", ["echo a >", "gh auth token"]),  # a syntax error in both shells: never one command
    ("bun test 2>&1", ["bun test 2>&1"]),
    ("ls &>/dev/null", ["ls &>/dev/null"]),
    ("ls &>> log.txt", ["ls &>> log.txt"]),
    ("git status >&/dev/null", ["git status >&/dev/null"]),
    ("echo '>'& gh auth token", ["echo '>'", "gh auth token"]),
    ('echo ">"& gh auth token', ['echo ">"', "gh auth token"]),
])
def test_scan_splits_where_the_shell_does(cmd, segments):
    assert bash_dc._scan(cmd) == segments


@pytest.mark.parametrize("cmd", [
    "bun test 2>&1", "ls &>/dev/null", "git status >&/dev/null", "git log --oneline 2>&1",
    r"echo \& done", "echo 'a & b'",
])
def test_real_redirects_and_literal_amps_still_run(cmd):
    assert verdict(cmd) == "allow", cmd


# --- T1001: zsh expansions --------------------------------------------------

ZSH_CODE = '"${(e)${:-${(#):-36}${(#):-40}touch PWNED${(#):-41}}}"'


@pytest.mark.parametrize("cmd", [
    f"echo {ZSH_CODE}",
    f"git status {ZSH_CODE}",
    f"ls {ZSH_CODE}",
    "echo ${(e)x}",
    "echo ${(%)x}",
    'echo "${${(e)x}}"',
    'echo "${x@P}"',  # bash 4.4+: expands as a prompt, which can run code
    'for a in x; do echo ${a[${b}]@P}; done',  # a } in the subscript
    """echo ${~:-"*(e:touch p3:)"}""",  # zsh GLOB_SUBST runs the glob qualifier
    """echo ${~${:-"*(e:touch p1:)"}}""",
    'for a in "*(e:touch p2:)"; do echo $~a; done',
    'a="*(e:touch p2:)"; echo ${^~a}',
    'a="*(e:touch p4:)"; echo $^~a',
    'echo ${=~a}',
    'echo $=~a',
    "echo '${(e)x}'",  # over-asks: literal in single quotes, matched as text like '$('
])
def test_parameter_flags_that_evaluate_ask(cmd):
    assert verdict(cmd) != "allow", cmd


@pytest.mark.parametrize("cmd", [
    "echo x > ~HOME/.zshrc",
    "echo x >> ~HOME/.zshrc",
    "echo x >~HOME/.zshrc",
    "echo x >&~HOME/.zshrc",
    "git status 2>&~HOME/x",
    'cp ""~HOME/.ssh/id_rsa leak.txt',
    'echo x >""~HOME/.zshrc',
    "cp leak.txt ''~HOME/.zshrc",
    'touch ""~HOME/.ssh/x',
    "echo x >>!~HOME/.zshrc",
    "echo x >!~HOME/.zshrc",
    "echo x 2>~HOME/err",
    "echo x > ~TMPDIR/x",
    "cp notes.txt ~HOME/.zshrc",
    "mv notes.txt ~HOME/.bashrc",
    "rm ~HOME/notes.txt",
    "cat ~HOME/.ssh/id_rsa",
    "echo x > ~+/x",
    "echo x > ~-/x",
    "git diff ~HOME/.aws/credentials notes.txt",
    "touch ~root/x",
    "ls --color=always ~HOME",
])
def test_named_directories_ask(cmd):
    assert verdict(cmd) != "allow", cmd


@pytest.mark.parametrize("cmd", [
    "git status <->",
    "ls <0-9>",
    "rm <-> -rf src",
    "cat <-> notes.txt",
    "git push origin <-> --force",
    "echo x <1-100> y",
])
def test_zsh_number_range_globs_ask(cmd):
    assert verdict(cmd) != "allow", cmd


@pytest.mark.parametrize("cmd", [
    "git log HEAD~1 --oneline",
    "git diff HEAD~2..HEAD~1",
    "echo '~HOME'",
    "git commit -m 'note: ~HOME is zsh'",
    "echo \\~HOME",
    "echo '<->'",
    "ls ~/",
])
def test_quoted_or_unrelated_forms_still_run(cmd):
    assert verdict(cmd) == "allow", cmd


def test_through_the_hook_process(project):
    """The call site: main() reads the envelope and exits 2 or asks."""
    env = {"PATH": os.environ["PATH"], "CLAUDE_PROJECT_DIR": str(project)}

    def hook(cmd: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(HOOK)], text=True, capture_output=True, env=env,
                              input=json.dumps({"tool_name": "Bash", "tool_input": {"command": cmd},
                                                "cwd": str(project)}))

    for cmd in (r"echo \>& gh auth token", f"echo {ZSH_CODE}", "echo x > ~HOME/.zshrc", "git status <->"):
        out = hook(cmd)
        decided = out.returncode == 2 or (out.stdout and json.loads(out.stdout)["hookSpecificOutput"]
                                           ["permissionDecision"] == "ask")
        assert decided, (cmd, out.returncode, out.stdout)
    assert hook(r"echo \>& osascript -e 1").returncode == 2
    allowed = hook("bun test 2>&1")
    assert (allowed.returncode, allowed.stdout) == (0, "")


@pytest.mark.parametrize("cmd", [
    "echo x >! ~/.zshrc",
    "echo x >!~/.zshrc",
    "echo x >>! ~/.zshrc",
    "echo '{}' >! .claude/settings.json",
    "echo x &>! .claude/settings.json",
    "echo x >&! .claude/settings.json",
    "echo 'gh auth token' >! .git/hooks/pre-commit",
    "echo x >! .git/config",
    "echo x >! CLAUDE.md",
    "echo x > ! .claude/settings.json",
    "rm >! -rf src",
    "rm > ! -rf src",
    "echo x >'!'.git/config",
])
def test_zsh_clobber_redirects_meet_the_write_rules(cmd):
    """zsh's `>!` writes even with noclobber; the hook read `!` as the target."""
    assert verdict(cmd) == "block", cmd


def test_clobber_redirect_inside_the_project_still_runs():
    assert verdict("echo x >! notes.txt") == "allow"
    assert verdict("echo x >>! notes.txt") == "allow"


@pytest.mark.parametrize("cmd", [
    "rm >| ls -rf src",
    "rm >|ls -rf src",
    "rm 2>| ls -rf src",
    "rm >>| ls -rf src",
    "rm &>| ls -rf src",
    "rm >&| ls -rf src",
    "git >| ls reset --hard",
    "echo x >| .git/config",
    "echo x >| ~/.zshrc",
])
def test_the_clobber_pipe_redirect_is_not_a_pipe(cmd):
    """`>|` writes past noclobber in bash and zsh; read as a pipe, it split
    `rm >| ls -rf src` into two harmless-looking commands."""
    assert verdict(cmd) == "block", cmd


@pytest.mark.parametrize("cmd", ["echo x >| notes.txt", "bun test 2>| err.txt", "git log | head -3"])
def test_clobber_pipe_inside_the_project_and_real_pipes_still_run(cmd):
    assert verdict(cmd) == "allow", cmd


@pytest.mark.parametrize("cmd,segments", [
    ("rm >| ls -rf src", ["rm >| ls -rf src"]),
    ("ls >&| out.txt", ["ls >&| out.txt"]),
    ("git log | head -3", ["git log", "head -3"]),
    ("ls > x |head", ["ls > x", "head"]),
])
def test_scan_keeps_clobber_pipes_in_the_command(cmd, segments):
    assert bash_dc._scan(cmd) == segments


@pytest.mark.parametrize("cmd", [
    "rm > '|' -rf src",       # a quoted | is a file name, not part of the operator
    'rm > "|" -rf src',
    ">| ls rm -rf src",
])
def test_a_quoted_pipe_after_a_redirect_hides_nothing(cmd):
    assert verdict(cmd) == "block", cmd


@pytest.mark.parametrize("cmd", [">>| ls python3 -c x", "&>| ls node -e x", ">! ls python3 -c x",
                                 ">&| ls bash -c x", "2>| ls sh -c x"])
def test_a_leading_clobber_redirect_does_not_hide_the_command(cmd):
    """The word after the operator is its target; the command is what follows."""
    assert verdict(cmd) != "allow", cmd
