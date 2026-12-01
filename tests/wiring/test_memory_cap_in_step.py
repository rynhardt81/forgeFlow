"""Doctrine test: the SessionStart injection cap has two owners, keep them equal.

`hooks/session/session-context.py` truncates index.md and key-facts.md at a
hardcoded character count. `scripts/forge/doctor.py` warns when those files
cross the same line. The hook is a standalone script — it runs with no package
context and cannot import from `scripts/forge/` — so the number is duplicated
rather than shared.

Duplicated constants drift, and this pair drifts silently in the worst
direction: doctor would report a file healthy while the hook was already
dropping its tail from every session, which is precisely the failure the check
exists to surface. This test is what makes the duplication safe.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
HOOK = REPO_ROOT / "hooks" / "session" / "session-context.py"
DOCTOR = REPO_ROOT / "scripts" / "forge" / "doctor.py"


def test_hook_and_doctor_agree_on_the_injection_cap():
    m_hook = re.search(r"^OUTPUT_CAP = (\d+)", HOOK.read_text(), re.M)
    assert m_hook, f"no `OUTPUT_CAP = N` found in {HOOK} — did the hook change shape?"
    m = re.search(r"INJECTED_CAP_CHARS = (\d+)", DOCTOR.read_text())
    assert m, f"INJECTED_CAP_CHARS not found in {DOCTOR}"
    assert int(m.group(1)) == int(m_hook.group(1)), (
        "forge doctor's INJECTED_CAP_CHARS no longer matches the hook's OUTPUT_CAP — "
        "doctor would call memory healthy while the hook trims it"
    )


def test_hook_budget_is_under_claude_codes_10k_cap():
    """Claude Code saves hook stdout over 10,000 chars to a file and shows only a
    2,000-char preview, unread. One consumer's output was 22 952 chars."""
    cap = int(re.search(r"^OUTPUT_CAP = (\d+)", HOOK.read_text(), re.M).group(1))
    assert cap < 10_000


def test_hook_output_fits_cap_and_names_the_cut_file(tmp_path):
    import json, os, subprocess
    mem = tmp_path / "docs" / "project-memory"
    mem.mkdir(parents=True)
    (mem / "index.md").write_text("# Index\n" + "- entry line\n" * 300)
    (mem / "key-facts.md").write_text("# Key facts\n" + "- a real fact line here\n" * 1000)
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(tmp_path)}
    env.pop("CLAUDE_ENV_FILE", None)
    out = subprocess.run(["python3", str(HOOK)], input=json.dumps({}), cwd=tmp_path,
                         env=env, capture_output=True, text=True, check=True).stdout
    assert len(out) < 10_000, len(out)
    assert "Read docs/project-memory/key-facts.md in full" in out
    assert "=== PROJECT MEMORY ===" in out and "CTX:" in out


def test_doctor_compares_characters_not_bytes():
    """The cap is a character count; st_size is bytes, and bytes >= chars always.

    Found by Codex reviewing the 4.7.0 refresh. A 19 823-character CJK
    key-facts.md is 59 427 bytes: the hook injects it whole, while a byte
    comparison reported it as over the cap and turned `forge doctor` red on a
    correct install. The name was right and the value was wrong, which is the
    shape that survives review because every reader checks the name.
    """
    src = DOCTOR.read_text()
    block = src[src.index("def check_memory"):src.index("def check_rules_budget")]
    assert "chars > INJECTED_CAP_CHARS" in block, "cap must be compared in characters"
    assert "chars > INJECTED_WARN_CHARS" in block, "warn must be compared in characters"
    assert "size > INJECTED" not in block, "a byte count must never meet a _CHARS threshold"


def test_no_byte_count_is_compared_against_a_chars_threshold():
    """The general form of the same defect, swept across the module."""
    import re
    offenders = []
    for i, line in enumerate(DOCTOR.read_text().splitlines(), 1):
        if re.search(r"\bsize\b.*[<>]=?\s*\w+_CHARS", line) or \
           re.search(r"\bchars\b.*[<>]=?\s*\w+_BYTES", line):
            offenders.append(f"{DOCTOR.name}:{i}: {line.strip()}")
    assert not offenders, (
        "unit mismatch between a measured value and its threshold: " + "; ".join(offenders)
    )


def test_index_is_trimmed_before_key_facts(tmp_path):
    """Index lines are pointers to files a session can open; key facts are the
    facts. One consumer's 6.7 KB index left 1.9 KB of key-facts reaching sessions."""
    import json, os, subprocess
    mem = tmp_path / "docs" / "project-memory"
    mem.mkdir(parents=True)
    (mem / "index.md").write_text("# Index\n" + "- 2026-01-01 [bug] an index pointer line\n" * 400)
    facts = "# Key facts\n" + "- a real fact line here\n" * 100 + "- LAST FACT SENTINEL\n"
    (mem / "key-facts.md").write_text(facts)
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(tmp_path)}
    env.pop("CLAUDE_ENV_FILE", None)
    out = subprocess.run(["python3", str(HOOK)], input=json.dumps({}), cwd=tmp_path,
                         env=env, capture_output=True, text=True, check=True).stdout
    assert len(out) < 10_000, len(out)
    assert "LAST FACT SENTINEL" in out, "key-facts.md was cut while the index had room to give"
    assert "Read docs/project-memory/index.md in full" in out
    assert "key-facts.md cut" not in out
