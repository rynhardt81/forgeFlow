#!/usr/bin/env python3
"""Stop hook: Claude cannot end a turn while the project's fast checks fail.

Reads up to three shell commands from git config (per repo, like
forge.reviewBot):

    git config forge.check.typecheck "bunx tsc --noEmit"
    git config forge.check.lint      "bunx eslint ."
    git config forge.check.test      "bun test {files}"   # {files} = touched test files

Nothing configured → exit 0 (stack-agnostic: the hook does nothing until a
project opts in). `stop_hook_active` true → exit 0, so a check that can never
pass cannot trap Claude in a loop. Any configured command failing or timing out
→ exit 2 with its output tail on stderr, which Claude Code hands back to Claude
as the reason to keep working. Each command gets `forge.check.timeout` seconds
(default 60). The test command runs only when a test file changed.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from _hooklib import read_stdin_raw  # noqa: E402

TEST_FILE = re.compile(r"(^|/)(tests?|__tests__)/|(^|/)test_[^/]+\.py$|_test\.(py|go)$|\.(test|spec)\.[cm]?[jt]sx?$")


def git(*args: str) -> str:
    r = subprocess.run(["git", *args], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def touched_tests() -> list[str]:
    changed = git("diff", "--name-only", "HEAD").splitlines()
    changed += git("ls-files", "--others", "--exclude-standard").splitlines()
    return sorted({f for f in changed if TEST_FILE.search(f) and Path(f).exists()})


def main() -> int:
    try:
        envelope = json.loads(read_stdin_raw() or "{}")
    except json.JSONDecodeError:
        envelope = {}
    if envelope.get("stop_hook_active"):
        return 0
    top = git("rev-parse", "--show-toplevel")
    if not top:
        return 0
    os.chdir(top)  # git paths and the configured commands are repo-root relative

    try:
        limit = int(git("config", "forge.check.timeout") or 60)
    except ValueError:
        limit = 60
    checks = []
    for name in ("typecheck", "lint", "test"):
        cmd = git("config", f"forge.check.{name}")
        if not cmd:
            continue
        if "{files}" in cmd:
            files = touched_tests()
            if not files:
                continue
            cmd = cmd.replace("{files}", " ".join(shlex.quote(f) for f in files))
        checks.append((name, cmd))

    for name, cmd in checks:
        try:
            # shell=True on purpose: the command is the user's own git config value
            # (a clone cannot set it); file names were shlex-quoted above.
            r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=limit)
        except subprocess.TimeoutExpired:
            print(f"stop-check: {name} blocked the stop")
            print(f"Stop check '{name}' timed out after {limit}s: {cmd}\nFix the hang (or raise forge.check.timeout), then finish.", file=sys.stderr)
            return 2
        if r.returncode != 0:
            tail = "\n".join((r.stdout + r.stderr).strip().splitlines()[-30:])
            # stdout must not be blank: Claude Code treats a blank stdout plus
            # "No such file" in stderr as a missing script, and would not block.
            print(f"stop-check: {name} blocked the stop")
            print(f"Stop check '{name}' failed (exit {r.returncode}): {cmd}\n{tail}\nFix it, then finish.", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
