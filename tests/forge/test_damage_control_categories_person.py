"""T1077: only a person lets a damage-control category run.

`forge damage-control categories --set <c>=allow` and `--recommended` wrote
the file from any shell, so an agent could switch its own asks off before
the hooks were wired. Like `approve`, they now need a terminal and a typed
`yes`; showing the categories and setting one back to `ask` need neither.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

FORGE_DIR = Path(__file__).resolve().parents[2] / "scripts" / "forge"
sys.path.insert(0, str(FORGE_DIR))
import damage_control_rules as dcr  # noqa: E402


def cli(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(FORGE_DIR / "forge.py"), "--project-root", str(root),
                           "damage-control", "categories", *args], text=True, capture_output=True,
                          stdin=subprocess.DEVNULL)


def stored(root: Path) -> dict | None:
    path = root / dcr.CATEGORIES_FILE
    return json.loads(path.read_text()) if path.exists() else None


@pytest.mark.parametrize("args", [["--recommended"], ["--set", "read=allow"], ["--set", "tests=allow", "network=ask"],
                                  ["--recommended", "--set", "network=ask"]])
def test_letting_a_category_run_refuses_without_a_terminal(tmp_path, args):
    out = cli(tmp_path, *args)
    assert out.returncode == 1 and "own terminal" in out.stderr
    assert stored(tmp_path) is None


def test_a_refusal_leaves_an_existing_choice_as_it_was(tmp_path):
    assert dcr.set_categories(tmp_path, ["read=allow"], False, interactive=True, confirm=lambda _: "yes") == 0
    before = (tmp_path / dcr.CATEGORIES_FILE).read_bytes()
    assert cli(tmp_path, "--set", "write=allow").returncode == 1
    assert (tmp_path / dcr.CATEGORIES_FILE).read_bytes() == before


def test_showing_and_setting_back_to_ask_need_no_terminal(tmp_path):
    shown = cli(tmp_path)
    assert shown.returncode == 0 and "every category asks" in shown.stdout
    out = cli(tmp_path, "--set", "read=ask", "network=ask")
    assert out.returncode == 0, out.stderr
    assert stored(tmp_path)["read"] == "ask"


def test_at_a_terminal_it_lists_what_runs_and_needs_a_typed_yes(tmp_path, capsys):
    prompts = []
    assert dcr.set_categories(tmp_path, [], True, interactive=True,
                              confirm=lambda p: prompts.append(p) or "y") == 1
    assert stored(tmp_path) is None and prompts == ["Type yes to set them: "]
    listing = capsys.readouterr().out
    assert "will run without asking" in listing and "tests" in listing and "network" not in listing.split("Type")[0]
    assert dcr.set_categories(tmp_path, [], True, interactive=True, confirm=lambda _: "yes") == 0
    assert stored(tmp_path)["read"] == "allow" and stored(tmp_path)["network"] == "ask"


def test_the_installer_asks_once_through_the_command():
    script = (Path(__file__).resolve().parents[2] / "scripts" / "install" / "install.sh").read_text()
    body = script.split("choose_damage_control_categories() {", 1)[1].split("\n}\n", 1)[0]
    assert "read -r" not in body and ">/dev/null" not in body
    assert '$forge_cmd --recommended)' in body
