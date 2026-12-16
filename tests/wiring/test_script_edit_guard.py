"""T1017: hooks/forge/script-edit-guard.py refuses shell file writes (they
make auto mode ask the owner) with a message to use the Edit or Write tool,
passes read-only commands, and passes writes to the scratchpad or /tmp."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
HOOK = ROOT / "hooks" / "forge" / "script-edit-guard.py"
_spec = importlib.util.spec_from_file_location("script_edit_guard", HOOK)
guard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(guard)
TMP = tempfile.gettempdir()
# A fixed project folder outside every temp folder: a checkout under /tmp (a
# mutation worktree) would make every relative write a temp write.
PROJECT = "/srv/forge-project"

REFUSED = [
    "cat > src/a.ts <<'EOF'\nx\nEOF", "cat <<EOF > src/a.ts\nx\nEOF", "cat >> notes.md", "cat a b > c",
    "echo hi | tee out.txt", "echo hi | tee -a out.txt",
    "sed -i 's/a/b/' src/a.ts", "sed -i '' 's/a/b/' src/a.ts", "sed -Ei 's/a/b/' f", "sed -ni 's/a/b/p' f",
    "sed --in-place -e s/a/b/ f", "sed -i.bak s/a/b/ f",
    "perl -pi -e 's/a/b/' f", "perl -i.bak -pe 's/a/b/' f", "perl -0777pi -e 's/a/b/' f",
    "python3 -c \"open('src/a.py','w').write('x')\"",
    "python3 - <<'EOF'\np='src/a.py'\nopen(p,'w').write('x')\nEOF",           # a variable path
    "python3 <<EOF\nfrom pathlib import Path\nPath('a.txt').write_text('x')\nEOF",
    "python3 - <<'EOF'\nwith open('a.json', mode='a') as f:\n    f.write('x')\nEOF",
    "python3 -c \"from pathlib import Path; Path('a').open('w')\"",
    "python - <<'EOF'\nimport os\nopen(os.path.join('a', 'b'), 'w')\nEOF",
    "python3 -c \"import gzip; gzip.open('out.gz', 'wb').write(b'x')\"",
    "python3 -c \"import io; io.open('a.txt', mode='w')\"",
    "git status && sed -i s/a/b/ f", "ls\ncat > f <<EOF\nx\nEOF", "fd -e ts | xargs sed -i s/a/b/",
    "timeout 5 sed -i s/a/b/ f", "FOO=1 cat > f", "cat > \"$NO_SUCH_VAR_T1017/f\"",
    f"cat > {TMP}/../etc-like/f", "echo x | tee /dev/fd/../../etc/x",
]

PASSED = [
    "cat f", "cat f > /dev/null", "cat f 2>/dev/null", "cat f 2>&1 | head", "cat f 2> /tmp/err.log",
    "sed -n '1,5p' f", "sed 's/-i/x/' f", "sed -e 's/-i/x/' f", "rg 'sed -i' docs/", "echo \"cat > f\"",
    "python3 - <<'EOF'\nimport json\nprint(json.load(open('a.json')))\nEOF",
    "python3 -c \"print(open('a').read())\"", "python3 -c \"open('a', encoding='utf-8').read()\"",
    "python3 -c \"open('a', 'rb').read()\"",
    # review of T1017: other .open() calls take the file first, not the mode
    "python3 -c \"import tarfile; print(tarfile.open('dist/app.tar.gz').getnames())\"",
    "python3 -c \"import gzip; gzip.open('x.gz').read()\"", "python3 -c \"import io; io.open('data.csv').read()\"",
    "python3 -c \"import zipfile; zipfile.ZipFile('a.zip').open('data.txt').read()\"",
    "python3 - <<'EOF'\nimport tarfile\nname = 'a.tar'\nprint(tarfile.open(name).getnames())\nEOF",
    "python3 -c \"m = 'r'; open('a', m).read()\"",                             # a mode it cannot read
    "python3 script.py <<EOF\nopen('x','w')\nEOF",                               # stdin is data, not code
    "git commit -m \"$(cat <<'EOF'\nuse sed -i, open(p,'w') and cat > f\nEOF\n)\"",
    "git commit -m 'feat: tee out.txt and sed -i'",
    f"cat > {TMP}/pr-body.md <<'EOF'\nbody\nEOF",
    "cat > /tmp/x.md <<'EOF'\nx\nEOF",
    "cat <<'EOF' > /tmp/notes.md\nsed -i s/a/b/ src/a.ts\ncat > src/b.ts\nEOF",   # a body is text, not commands
    "echo x | tee /dev/stderr", "sed -i s/a/b/ /tmp/f", "python3 -c \"open('/tmp/x','w')\"",
    "perl -ne 'print if /x/' f", "perl -Mlib -e 'print 1'", "perl -version", "echo x | tee /dev/tty", "cat <<< 'x'", "git log --oneline > /dev/null",
    "echo 'unterminated", "tee", "python3 -m pytest -q", "python3 .claude/scripts/forge/forge.py clean",
]


@pytest.mark.parametrize("cmd", REFUSED)
def test_shell_writes_are_refused_with_the_message(cmd):
    reason = guard.decide(cmd, PROJECT)
    assert reason and "edit files with the Edit or Write tool" in reason, cmd


@pytest.mark.parametrize("cmd", PASSED)
def test_reads_and_temp_writes_pass(cmd):
    assert guard.decide(cmd, PROJECT) is None, cmd


def test_a_relative_target_counts_from_the_call_cwd():
    assert guard.decide("cat > x.md", TMP) is None
    assert guard.decide("cat > x.md", PROJECT)


def run(stdin: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(HOOK)], input=stdin, capture_output=True, text=True, timeout=10)


def test_the_hook_denies_through_the_envelope():
    proc = run(json.dumps({"tool_name": "Bash", "cwd": PROJECT, "tool_input": {"command": "sed -i s/a/b/ f"}}))
    out = json.loads(proc.stdout)["hookSpecificOutput"]
    assert proc.returncode == 0 and out["permissionDecision"] == "deny"
    assert "Edit or Write tool" in out["permissionDecisionReason"]


@pytest.mark.parametrize("stdin", ["", "not json", json.dumps({"tool_input": {"command": 7}}),
                                   json.dumps({"tool_input": {"command": "cat f"}, "cwd": PROJECT})])
def test_it_fails_open(stdin):
    proc = run(stdin)
    assert proc.returncode == 0 and proc.stdout == ""


def test_it_is_wired_by_default_and_never_blocks_on_failure():
    settings = json.loads((ROOT / "hooks" / "settings.json").read_text(encoding="utf-8"))
    hooks = [h for m in settings["hooks"]["PreToolUse"] if m.get("matcher") == "Bash" for h in m["hooks"]]
    [entry] = [h for h in hooks if "script-edit-guard.py" in h["command"]]
    assert "onFailure" not in entry


def test_the_loop_documents_no_shell_write():
    """Every fenced command in the loop and create-pr passes the guard."""
    for f in ("skills/run-epic/LOOP.md", "skills/create-pr/SKILL.md", "skills/create-pr/GATES.md"):
        fence = False
        for line in (ROOT / f).read_text(encoding="utf-8").splitlines():
            if line.lstrip().startswith("```"):
                fence = not fence
            elif fence:
                assert guard.decide(line.strip(), PROJECT) is None, (f, line)


if os.name == "nt":  # pragma: no cover
    pytest.skip("POSIX paths", allow_module_level=True)
