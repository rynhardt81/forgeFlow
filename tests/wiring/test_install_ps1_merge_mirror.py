"""T984: install.ps1 merges settings.json exactly as install.sh does.

install.ps1 kept an older merge: it replaced each hook event with the
framework's list (dropping a project's own hooks outside .claude/hooks/),
merged only the allow tier (ask and deny rules never reached Windows
consumers) and never retired a withdrawn rule (`Edit(.claude/**)`, `awk`
stayed). It now runs install.sh's merge block verbatim, so the merge tests
(test_settings_merge_tiers.py, test_settings_merge_preserves_project_hooks.py)
cover Windows too, and a later change to install.sh's block (T995 keeping
damage-control's entries) must reach install.ps1 or this test fails.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SH = (ROOT / "scripts" / "install" / "install.sh").read_text(encoding="utf-8")
PS1 = (ROOT / "scripts" / "install" / "install.ps1").read_text(encoding="utf-8")


def sh_block() -> str:
    m = re.search(r"<<'MERGE_EOF'\n(.*?)\nMERGE_EOF", SH, re.DOTALL)
    assert m, "merge heredoc not found in install.sh"
    return m.group(1)


def ps1_block() -> str:
    m = re.search(r"\$merge = @'\n(.*?)\n'@\n", PS1, re.DOTALL)
    assert m, "merge here-string not found in install.ps1"
    lines = m.group(1).split("\n")
    while lines and lines[0].startswith("#"):
        lines.pop(0)  # the mirror note
    return "\n".join(lines)


def test_install_ps1_runs_install_shs_merge_block_verbatim():
    assert ps1_block() == sh_block()


def test_the_block_survives_a_powershell_single_quoted_here_string():
    """A line starting with '@ would end the here-string early, and PowerShell
    re-encodes the piped text with $OutputEncoding: only ASCII is safe."""
    assert not any(line.startswith("'@") for line in sh_block().split("\n"))
    assert sh_block().isascii()


def test_the_merge_reads_and_writes_utf8(tmp_path):
    """Windows' default encoding is not UTF-8; settings hold an em dash or two."""
    fw = tmp_path / "fw.json"
    pr = tmp_path / ".claude" / "settings.json"
    pr.parent.mkdir()
    fw.write_text(json.dumps({"permissions": {"ask": ["Bash(rm *)"]}, "_note": "a — b"}, ensure_ascii=False),
                  encoding="utf-8")
    pr.write_text(json.dumps({"permissions": {}, "_mine": "c — d"}, ensure_ascii=False), encoding="utf-8")
    script = tmp_path / "merge.py"
    script.write_text(ps1_block(), encoding="utf-8")
    out = subprocess.run([sys.executable, str(script), str(fw), str(pr)], capture_output=True, text=True,
                         env={"PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "0", "LC_ALL": "C", "PATH": ""})
    assert out.returncode == 0, out.stderr
    merged = json.loads(pr.read_text(encoding="utf-8"))
    assert merged["_mine"] == "c — d" and "Bash(rm *)" in merged["permissions"]["ask"]
