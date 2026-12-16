"""T1007: every command Forge's loop skills prescribe runs under /damage-control.

Built from the docs, not hand-picked: each fenced bash/sh command in
/create-pr, /run-epic (LOOP.md included) and /diagnose-ci goes through the
hook in a project with the forge CLI committed, placeholders filled with
sample values. A step a person runs on purpose is listed in PERSON_STEPS and
must still stop. (test_runner_allowlist.py checks the same commands against
the shipped permission rules; this checks the damage-control hook.)
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
DC = REPO / "skills" / "damage-control"
CONFIG = yaml.safe_load((DC / "patterns.yaml").read_text(encoding="utf-8"))
_spec = importlib.util.spec_from_file_location(
    "bash_dc_skills", DC / "hooks" / "damage-control-python" / "bash-tool-damage-control.py")
bash_dc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bash_dc)

FORGE = "python3 .claude/scripts/forge/forge.py"
DOCS = sorted([*REPO.glob("skills/create-pr/*.md"), *REPO.glob("skills/run-epic/*.md"),
               REPO / "skills" / "diagnose-ci" / "SKILL.md"])
# Run by a person on purpose, so a prompt is right: the preflight script runs
# the project's own interpreter, and writing a git setting is a setup step.
PERSON_STEPS = ("python3 .claude/scripts/preflight/", "git config forge.localReview '")
SAMPLES = {"N": "12", "PR#": "12", "#": "12", "run-id": "1", "session-id": "s1", "target": "main",
           "E##": "E01", "current-epic": "E01", "branch": "feature/T101-x"}


def _fill(cmd: str) -> str:
    def one(m: re.Match) -> str:
        inner = m.group(1)
        if inner.startswith("T###"):
            return "T101"
        return SAMPLES.get(inner, "x")
    cmd = re.sub(r"<([^<>]+)>", one, cmd)
    cmd = re.sub(r"\bT###", "T101", cmd)
    return re.sub(r"^forge ", FORGE + " ", cmd)


def _commands() -> list[tuple[str, str]]:
    out = []
    for doc in DOCS:
        fence, lang, held = False, "", ""
        for line in doc.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if s.startswith("```"):
                fence, lang, held = not fence, s[3:].strip(), ""
                continue
            if not fence or lang not in ("bash", "sh"):
                continue
            s = held + s
            if s.endswith("\\"):
                held = s[:-1] + " "
                continue
            held = ""
            s = re.sub(r"\s+#\s.*$", "", s)
            if s:
                out.append((doc.relative_to(REPO).as_posix(), _fill(s)))
    return out


COMMANDS = _commands()


@pytest.fixture(autouse=True)
def project(tmp_path, monkeypatch):
    root = tmp_path / "app"
    cli = root / ".claude" / "scripts" / "forge"
    cli.mkdir(parents=True)
    (cli / "forge.py").write_text("print('forge')\n")
    (root / "package.json").write_text(json.dumps({"scripts": {"test": "x"}}))
    git = ["git", "-c", "user.email=a@b", "-c", "user.name=a"]
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run(git + ["-C", str(root), "add", "."], check=True)
    subprocess.run(git + ["-C", str(root), "commit", "-q", "-m", "install"], check=True)
    # On the ticket branch, as /create-pr runs (its `--head <branch>` must be the current one).
    subprocess.run(git + ["-C", str(root), "switch", "-q", "-c", SAMPLES["branch"]], check=True)
    monkeypatch.chdir(root)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(root))
    return root


def verdict(cmd: str) -> str:
    blocked, ask, _ = bash_dc.check_command(cmd, CONFIG, os.getcwd())
    return "block" if blocked else "ask" if ask else "allow"


def test_the_docs_hold_commands():
    assert len(COMMANDS) >= 10, COMMANDS


@pytest.mark.parametrize("doc,cmd", COMMANDS)
def test_every_documented_command_runs_unprompted(doc, cmd, tmp_path):
    # create-pr's body file exists in the temp folder when the PR is opened.
    body = tmp_path / "x.md"
    body.write_text("body")
    cmd = cmd.replace("/tmp/x.md", str(body))
    if cmd.startswith(PERSON_STEPS):
        assert verdict(cmd) != "allow", (doc, cmd)
    else:
        assert verdict(cmd) == "allow", (doc, cmd)
