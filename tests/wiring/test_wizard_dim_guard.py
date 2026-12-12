"""Finding 1: the wizard template must start on a terminal without dim text.

`DIM=$(tput dim)` exits 1 where terminfo has no dim capability (TERM=ansi,
xterm-color, rxvt all report 8 colours but no dim), and `set -e` killed the
script before its first prompt.
"""

from __future__ import annotations

import os
import pty
import shutil
import subprocess
from pathlib import Path

import pytest

TEMPLATE = Path(__file__).resolve().parents[2] / "skills" / "wizard" / "template.sh"


@pytest.mark.skipif(not shutil.which("tput") or not shutil.which("bash"), reason="needs tput and bash")
@pytest.mark.parametrize("term", ["ansi", "xterm-256color"])
def test_banner_prints_on_a_tty_without_dim(term, tmp_path):
    if subprocess.run(["tput", "-T", term, "colors"], capture_output=True).returncode != 0:
        pytest.skip(f"no terminfo for {term}")
    master, slave = pty.openpty()
    proc = subprocess.Popen(
        ["bash", str(TEMPLATE)], stdin=subprocess.DEVNULL, stdout=slave, stderr=slave,
        env={"PATH": os.environ["PATH"], "TERM": term, "ENV_FILE": str(tmp_path / ".env")},
        cwd=tmp_path,
    )
    os.close(slave)
    out = b""
    while True:  # read while it runs: macOS drops pty output once the child exits
        try:
            chunk = os.read(master, 4096)
        except OSError:
            break
        if not chunk:
            break
        out += chunk
    proc.wait(timeout=20)
    os.close(master)
    assert b"Stripe setup" in out, (proc.returncode, out[-300:])
