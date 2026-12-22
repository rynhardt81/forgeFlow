"""T1007 + T1006 + T1003: the shapes an unattended build uses pass; risky ones still stop.

A replay of a real build's Bash commands through the hook found most asks were
routine shapes, not risky commands:
- a multi-line `git commit -m` message (a newline inside quotes is not a
  second command);
- a chain (`;`, `&&`, `||`) whose every part passes on its own, routine steps
  and their piped filters included (a `cd` before a routine step, a background
  `&`, `|&` or a subshell still asks);
- `timeout N <cmd>` (judged as `<cmd>`), `sleep`, `echo`, `[ … ]` / `test`,
  and a `for` loop over plain words whose body passes;
- a quoted heredoc written to a .md or .txt file in the temp folder;
- T1003: reading one of Forge's own git settings (`git config forge.reviewBot`).
T1006: a quoted or escaped `&`, `<`, `>`, `|` or `;` hid the next word from the
path rules (`mv '&' .claude/settings.json x` passed).

Each case carries its expected verdict: "allow", "ask", "block", or "stop"
(ask or block: either keeps a person in the loop).
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path

import pytest
import yaml

DC = Path(__file__).resolve().parents[2] / "skills" / "damage-control"
HOOK = DC / "hooks" / "damage-control-python" / "bash-tool-damage-control.py"
CONFIG = yaml.safe_load((DC / "patterns.yaml").read_text(encoding="utf-8"))

_spec = importlib.util.spec_from_file_location("bash_dc_t1007", HOOK)
bash_dc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bash_dc)

BUN_LOCK = """{
  "packages": {
    "playwright": ["playwright@1.65.2", "", {}, "sha512-x"],
    "supabase": ["supabase@2.67.1", "", {}, "sha512-x"],
  }
}
"""


@pytest.fixture(autouse=True)
def project(tmp_path, monkeypatch):
    root = tmp_path / "app"
    root.mkdir()
    (root / "package.json").write_text(json.dumps({"scripts": {"lint": "eslint .", "test": "vitest",
                                                               "typecheck": "tsc --noEmit"}}))
    (root / "bun.lock").write_text(BUN_LOCK)
    (root / "notes.txt").write_text("b\na\n")
    (root / "src").mkdir()
    temp = tmp_path / "tmp"
    temp.mkdir()
    monkeypatch.chdir(root)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(root))
    monkeypatch.setenv("TMPDIR", str(temp))
    return root


def verdict(cmd: str) -> str:
    blocked, ask, _ = bash_dc.check_command(cmd, CONFIG, os.getcwd())
    return "block" if blocked else "ask" if ask else "allow"


COMMIT = 'git commit -m "feat(x): add y\n\nWhy it changed.\n\nTask: T101\nCo-Authored-By: A <a@b.c>"'

PASS = [
    # T1055: a line break ends a command like `;`; `;` in a sed bracket is regex text to both seds
    "git status\nbun run lint",
    "bun run lint\ntail -5 notes.txt",
    "gh pr view 12\nrm notes.txt",
    "sed 's/[;]/x/' notes.txt",
    # T1055: one loop over plain words, judged once per value
    "for f in *.ts; do cat $f; done",
    "for s in lint test; do bun run $s; done",
    "for f in notes.txt; do echo \"== $f\"; cat -n $f; done",
    # 1. multi-line commit messages
    COMMIT,
    "git commit -m 'fix: z\n\nBody.'",
    'git commit -m "feat: x" -m "Body." -m "Task: T101"',
    'git add src notes.txt && git commit -m "a\n\nb"',
    # 2. chains of passing parts
    "bun run lint && bun run test",
    "bun run lint 2>&1 | tail -20 && bun run typecheck 2>&1 | tail -5",
    "bun run lint; bun run test",
    "gh pr view 12 ; gh pr checks 12",
    "gh pr checks 12 || gh pr view 12 --json state",
    "supabase status || supabase start",
    "git add notes.txt && git commit -m x && git status",
    "bun run test 2>&1 | grep -c fail; echo done",
    "git status;",
    # 3. timeout, sleep, echo, test, loops
    "timeout 600 bun run test",
    "timeout 60 git status",
    "timeout -s KILL 300 bun run test 2>&1 | tail -30",
    "timeout --preserve-status 5m bunx playwright test",
    "gtimeout 30 gh pr checks 12",
    "sleep 5",
    "sleep 30 && gh pr checks 12",
    "echo done",
    "[ -f notes.txt ] && echo yes",
    "test -d src || echo missing",
    "true && echo y",
    "for f in a b; do echo $f; done",
    "for t in 1 2; do bun run lint; done",              # a body that passes as written
    'git commit -m "use \\`x\\` and \\$(y) here"',          # escaped: literal text
    "for i in 1 2; do gh pr checks 12 && break 1; done",
    "if [ -f package.json ]; then bun run lint; fi",
    # 4. quoted heredoc to a temp .md / .txt
    "cat > $TMPDIR/pr-body.md <<'EOF'\n## Summary\nUses $HOME and `x`.\nEOF",
    'cat > "$TMPDIR/note.txt" <<"EOF"\nline\nEOF\n',
    "cat <<'EOF' > ${TMPDIR}/b.md\nx\nEOF",
    "cat > /tmp/pr.md <<'EOF'\nx\nEOF",
    # review round: single-quoted backticks are text; cd to the root; quoting forms
    "git commit -m 'feat: add `foo`\n\nUses $(nothing) literally.\n\nTask: T1'",
    'git commit -m "a\n\nb"\n',
    "cd . && bun run test",
    'cat > "$TMPDIR"/pr.md <<\'PR-BODY\'\nx\nPR-BODY',
    "for i in 1 2 3; do sleep 1; gh pr checks 12 && break; done",
    # T1003: Forge's own settings
    "git config forge.reviewBot",
    "git config --get forge.localReview",
]

STOP = {
    # newline: outside quotes, continued, or with a comment
    'git commit -m "x\n$(id)"': "ask",
    "git commit -m \"x\n`id`\"": "ask",
    "echo ok # it's\nrm notes.txt # '": "stop",
    "echo ok;# it's\nrm notes.txt #'": "stop",
    'git commit -m "x" \\\n  --amend': "ask",
    "git commit -m 'a\nb' && rm -rf src": "block",
    'cat "x\n" .env': "block",
    # chains: a part that stops, a moved folder, background, |&, subshell
    "cd /tmp && bun run test": "stop",
    "cd src ; gh pr view 1": "ask",
    "(cd src && bun run test)": "stop",
    "bun run lint & bun run test": "ask",
    "bun run lint |& tail": "ask",
    "bun run test && sh x": "ask",
    "gh pr view 1 && gh pr merge 1": "ask",
    "FOO=1 bun run lint && bun run test": "ask",
    "PATH=src bun run lint": "ask",
    "bun() { python3 x.py; }; bun run lint": "stop",
    "bun run lint | sh": "ask",
    "bun run lint | xargs rm": "stop",
    "bun run lint | python3": "ask",
    "echo x | gh pr create -F -": "ask",
    "bun run lint; rm -rf src": "block",
    "gh pr view 1; cat .env": "block",
    # timeout is judged as what it runs
    "timeout 5 python3 x.py": "ask",
    "timeout -s KILL 5 rm -rf src": "block",
    "timeout --foreground 5 bash": "ask",
    "timeout 5": "block",
    "timeout -k 5 10 sh -c x": "ask",
    "timeout 5 timeout 5 rm -rf src": "block",
    "timeout 1e3 ls": "block",
    "timeout -x 5 ls": "block",
    "timeout 5 rm .claude/settings.json": "block",
    "timeout 5 cat .env": "block",
    "timeout 5 curl -o /tmp/x https://example.com": "stop",
    "timeout --signal=KILL 5 git reset --hard": "block",
    # loops: the body as it runs
    "for f in src; do rm -rf $f; done": "block",
    "for f in .env; do cat $f; done": "block",
    "for f in lint; do bun run '$f'; done": "stop",
    "for f in lint; do bun run ${f:-x}; done": "stop",
    "for f in $(ls); do echo $f; done": "ask",
    "for f in a; do echo x; done; rm -rf src": "block",
    "for f in a; do echo x; done & python3 x.py": "ask",
    "for f in .claude/settings.json; do echo x > $f; done": "stop",
    "for f in -rf; do rm $f src; done": "stop",
    # T1055: one loop over plain words is judged once per value (below, it passes);
    # a nested loop, a modifier or zsh's [[ =~ ]] setting `match` still stops it
    "for v in notes.txt; do for v in .claude/settings.json; do echo '{}' > $v; done; done": "stop",
    "for v in notes.txt; do true; done; for v in .claude/settings.json; do true; done; echo x > $v": "stop",
    "for v in notes.txt; do echo x >> $v:s@notes.txt@/Users/x/.zsh@rc; done": "stop",
    "for match in notes.txt; do [[ .claude/settings.json =~ '(.*)' ]]; echo x > $match; done": "stop",
    # zsh evaluates printf %d / break / continue / test arguments as arithmetic
    "printf '%d' 'a[$(id)]'": "ask",
    "break 'a[$(id)]'": "ask",
    "echo x && printf '%d' 'a[`id`]'": "ask",
    "break a": "ask",
    "'printf' '%d' 'a[$(id)]'": "ask",                       # T1016: a quoted builtin name
    "\\printf '%d' 'a[$(id)]'": "ask",
    "p''rintf '%d' 'a[`id`]'": "ask",
    "echo ok && 'test' 'a[$(id)]' -eq 1": "ask",
    "git commit -m $'a\\nb'": "ask",                      # ANSI-C quoting
    # an unclosed quote on the temp target runs into the body
    "cat > \"$TMPDIR/x.md <<'EOF'\nx\" ; python3 y.py ; echo \"\nEOF": "stop",
    "cat > \"$TMPDIR/x.md <<'EOF'\nx\nEOF": "stop",
    # [[ evaluates -eq operands as arithmetic, which can assign PATH
    "[[ PATH=0 -eq 0 ]] && git status": "block",
    "[[ -n x ]] && echo y": "block",
    # a quoted newline must not split a pattern rule's .*
    'git push "origin\nx" main --force': "stop",
    "for f in nope; do bun run $f; done": "ask",
    "for PATH in src; do bun run lint; done": "stop",
    "for PATH in src; do git status; done": "ask",            # passed on main
    "select IFS in a; do echo x; done": "ask",
    "for x in a; do for PATH in src; do git status; done; done": "ask",
    "if true; then for PATH in src; do git status; done; fi": "ask",
    "for a PATH in x y; do git status; done": "ask",
    "for PATH (src) git status": "stop",
    "for IFS in x; do bun run lint; done": "stop",
    "for http_proxy in x; do curl https://example.com; done": "stop",
    "for home in x; do bun run lint; done": "stop",
    "for f in lint; do bun run ${!f}; done": "stop",
    "(bun run lint)": "ask",
    "bun run lint &": "ask",
    "timeout": "block",
    "timeout -s": "block",
    "timeout 5 sort notes.txt > /tmp/x": "ask",
    "cat > /tmp/x.md <<-'EOF'\nx\n\tEOF\nrm -rf src\nEOF": "block",
    "cat > /tmp/x.md <<-'EOF'\nx\n\tEOF\npython3 x.py\nEOF": "stop",
    "cat > /tmp/x.md <<'EOF'\nx": "stop",
    "cat > /tmp/x.md;python3 <<'EOF'\nx\nEOF": "stop",
    # heredoc: only the exact temp-file shape
    "cat > /tmp/x.md <<'EOF'\nEOF\nrm -rf src\nEOF": "block",
    "cat > /tmp/x.md <<EOF\n$(id)\nEOF": "ask",
    "cat > /tmp/../etc/x.md <<'EOF'\nx\nEOF": "stop",
    "cat > /tmp/x.sh <<'EOF'\nx\nEOF": "stop",
    "cat >> /tmp/x.md <<'EOF'\nx\nEOF": "stop",
    "cat > /tmp/x.md <<'EOF' && rm -rf src\nx\nEOF": "block",
    "cat > ~/x.md <<'EOF'\nx\nEOF": "stop",
    "cat > .claude/x.md <<'EOF'\nx\nEOF": "stop",
    "cat > $HOME/x.md <<'EOF'\nx\nEOF": "stop",
    "cat > /tmp/x.md .env <<'EOF'\nx\nEOF": "block",
    "tee /tmp/x.md <<'EOF'\nx\nEOF": "stop",
    # T1006: quoted or escaped operator characters are words
    "mv '&' .claude/settings.json x": "block",
    'mv "&" .claude/settings.json x': "block",
    "mv \\& .claude/settings.json x": "block",
    "rm '&' -rf ~": "block",
    "rm '<' -rf src": "block",
    "rm '>' -rf src": "block",
    "rm ';' -rf src": "block",
    "cat '|' .env": "block",
    "cp notes.txt '&' .claude/settings.json": "block",
    # T1003: only reads of forge.* keys
    "git config core.hooksPath x": "ask",
    "git config --get core.sshCommand": "ask",
    "git config forge.reviewBot x": "ask",
    "git config --global forge.x": "ask",
    "git config --list": "ask",
    "git -C /tmp config forge.x": "ask",
    # review round: zsh modifiers and subscripts on a loop variable
    "for f in notes.txt; do cat $f:a:h:h:h:h:h:h/.ssh/id_rsa; done": "stop",
    "for f in x; do rm $f:a:h:h/.zshrc; done": "stop",
    "for f in x; do cp notes.txt $f:a:h:h:h/.zshrc; done": "stop",
    "for f in x; do echo hi > $f:a:h:h/y; done": "stop",
    'for f in x; do mv notes.txt "$f:a:h:h/y"; done': "stop",
    "for f in notes.txt; do cat $f[1]; done": "stop",
    # review round: T1006 in the per-command checks too
    "find src '>' -delete": "stop",
    "rg '>' --pre ./x foo": "stop",
    "sort '>' -o .claude/settings.json notes.txt": "stop",
    "find src '<' -exec rm {} +": "stop",
    "git log '>' --output=/tmp/x": "stop",
    # review round: a write before the forge CLI in a chain
    "git checkout side -- .claude/scripts/forge/json.py && python3 .claude/scripts/forge/forge.py task ls": "stop",
    "echo x > .claude/scripts/forge/json.py; python3 .claude/scripts/forge/forge.py task ls": "stop",
    'git commit -m "x `id`"': "ask",
    "git commit -m \"it's $(id)\"": "ask",
    # conditions read no file content, but zero-access paths still block
    "[ -f .env ]": "block",
    "test -r ~/.ssh/id_rsa": "block",
    "[[ -f x ]] && rm -rf src": "block",
    "true && python3 x.py": "ask",
}


@pytest.mark.parametrize("cmd", PASS)
def test_routine_shapes_pass(cmd):
    assert verdict(cmd) == "allow", cmd


@pytest.mark.parametrize("cmd,want", STOP.items())
def test_risky_shapes_still_stop(cmd, want):
    got = verdict(cmd)
    assert got != "allow", cmd
    if want != "stop":
        assert got == want, (cmd, got)


def test_a_heredoc_target_that_is_a_link_stops(project, tmp_path):
    (tmp_path / "tmp" / "pr.md").symlink_to(project / "notes.txt")
    assert verdict("cat > $TMPDIR/pr.md <<'EOF'\nx\nEOF") != "allow"


def test_a_heredoc_target_with_a_second_link_stops(project, tmp_path):
    """A hard link to a protected file (`cp -l`) would write through."""
    os.link(project / "notes.txt", tmp_path / "tmp" / "pr.md")
    assert verdict("cat > $TMPDIR/pr.md <<'EOF'\nx\nEOF") != "allow"


def test_cd_to_the_project_root_keeps_routine_steps(project):
    assert verdict(f"cd {project} && bun run test") == "allow"
    assert verdict(f"cd {project}/src && bun run test") == "ask"
    (project / "src" / "link").symlink_to("/tmp")
    assert verdict("cd src/link/.. && bun run test") == "ask"    # the shell's .. is logical: src



def test_cd_to_the_root_by_name_asks_but_by_path_passes(project, monkeypatch):
    """From the parent folder: `app` can follow CDPATH, `./app` cannot."""
    monkeypatch.chdir(project.parent)
    assert verdict("cd app && bun run test") == "ask"
    assert verdict("cd ./app && bun run test") == "allow"
    assert verdict(f"cd {project} && bun run test") == "allow"


def test_a_quoted_tmp_folder_is_checked_as_tmp(monkeypatch, project):
    """`"/tmp"/x.md` writes to /tmp, whatever $TMPDIR says."""
    monkeypatch.setenv("TMPDIR", str(project / ".claude"))
    assert verdict('cat > "/tmp"/forge-t1007-probe.md <<\'EOF\'\nx\nEOF') == "allow"
    monkeypatch.setenv("TMPDIR", "/etc")                          # a name holding TMPDIR is still /tmp
    assert verdict("cat > /tmp/TMPDIR.md <<'EOF'\nx\nEOF") == "allow"


def test_a_heredoc_needs_tmpdir_set(monkeypatch):
    """Unset, the shell writes `$TMPDIR/x.md` to /x.md."""
    monkeypatch.delenv("TMPDIR")
    assert verdict("cat > $TMPDIR/x.md <<'EOF'\nx\nEOF") != "allow"


def test_a_heredoc_tmpdir_that_is_no_temp_folder_stops(monkeypatch):
    monkeypatch.setenv("TMPDIR", "/etc")
    assert verdict("cat > $TMPDIR/x.md <<'EOF'\nx\nEOF") != "allow"


def test_a_heredoc_tmpdir_inside_the_project_stops(monkeypatch, project):
    (project / ".claude").mkdir()
    monkeypatch.setenv("TMPDIR", str(project / ".claude"))
    assert verdict("cat > $TMPDIR/x.md <<'EOF'\nx\nEOF") != "allow"
