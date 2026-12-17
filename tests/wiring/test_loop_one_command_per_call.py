"""T975: the build loop never writes a command shape the harness escalates.

An unattended /run-epic trial (Dec 2026) lost ~5.75 h to 11 approval stalls.
Every one came from how a command was written, not what it did: test files
edited with `sed -i` or a Python heredoc, and commit + test + push + PR chained
into one Bash call (the harness judges a chained command as a whole, so one
writing segment makes the whole line ask). The loop's rule (LOOP.md → One
command per call) is: anything that writes, commits, pushes or opens a PR is
its own call; files change through Edit/Write; chaining is for read-only looks.

This pins the instructions the loop follows inline — run-epic itself and the
discipline skills it reads (create-pr, fix-bug, new-feature, refactor, tdd,
_shared) — so no example teaches the forbidden shapes again.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
LOOP_SKILLS = ["run-epic", "create-pr", "fix-bug", "new-feature", "refactor", "tdd", "_shared"]

# A segment that changes the repo, the remote or a PR. Read-only git/gh
# (status, diff, log, view, checks) stays chainable.
WRITES = re.compile(
    # Global options first: `git -C dir push`, `git -c k=v commit`.
    r"\bgit(?:\s+-[Cc]\s+\S+|\s+--?[\w-]+(?:=\S+)?)*\s+"
    r"(?:commit|push|pull|checkout|switch|merge|rebase|reset|add|tag|stash|cherry-pick|revert"
    r"|rm|mv|clean|restore)\b"
    r"|\bgh\s+pr\s+(?:create|merge|edit|close|comment|review|ready)\b"
    r"|\bforge(?:\.py)?\s+task\s+(?:complete|pr|lock|status)\b"
)
CHAIN = re.compile(r"&&|\|\||;\s|\|")
# Needs an argument after -i, so prose naming the shape ("never `sed -i`") is not a command.
SED_INPLACE = re.compile(r"\bsed\s+(?:-\w*\s+)*-i\S*\s+\S")
# `python3 - <<EOF`, `cat > f <<EOF`, `tee f <<EOF`: a heredoc that writes a file or runs a script.
FILE_HEREDOC = re.compile(r"(?:\bpython3?\s+-\s*|>\s*\S+\s*|\btee\s+\S+\s*)<<")
# T1027: the owner's merge command, which the waiting line prints for the owner to
# run (the build never does: the push gate denies `gh pr merge`). Only this shape.
OWNER_MERGE = re.compile(r"gh pr checks (<N>|\d+) --watch && gh pr merge (<N>|\d+) --squash "
                         r"--match-head-commit (<head sha>|<full head>|[0-9a-f]{40})(?![0-9a-f])")


def _lines():
    for name in LOOP_SKILLS:
        for path in sorted((REPO_ROOT / "skills" / name).rglob("*.md")):
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                yield path.relative_to(REPO_ROOT), n, line


def _offence(cmd: str) -> str | None:
    cmd = OWNER_MERGE.sub("", cmd)
    if SED_INPLACE.search(cmd):
        return "sed -i (edit with the Edit tool)"
    if FILE_HEREDOC.search(cmd):
        return "file-writing heredoc (edit with Edit/Write)"
    parts = CHAIN.split(cmd)
    if len(parts) > 1 and any(WRITES.search(p) for p in parts):
        return "chained command with a writing step (one command per call)"
    return None


def _fenced(path_lines):
    """Yield (path, n, line, in_fence) so prose mentioning `&&` is judged by its spans only.
    Inside a fence, a line ending in `\\` is joined to the next: it is one call."""
    fence, held = False, None
    for rel, n, line in path_lines:
        if line.lstrip().startswith("```"):
            fence, held = not fence, None
            continue
        if fence and line.rstrip().endswith("\\"):
            held = (held[0], held[1], held[2] + " " + line.rstrip()[:-1]) if held else (rel, n, line.rstrip()[:-1])
            continue
        if held:
            rel, n, line = held[0], held[1], held[2] + " " + line
            held = None
        yield rel, n, line, fence


def find_offenders(lines) -> list[str]:
    out = []
    for rel, n, line, in_fence in _fenced(lines):
        cmds = [line] if in_fence else re.findall(r"`([^`]+)`", line)
        for cmd in cmds:
            why = _offence(cmd)
            if why:
                out.append(f"{rel}:{n}: {why}: {cmd.strip()[:90]}")
    return out


def test_loop_instructions_use_one_command_per_call():
    offenders = find_offenders(_lines())
    assert not offenders, "\n  ".join(["forbidden command shapes in the build loop's instructions:", *offenders])


def test_loop_states_the_rule_with_its_reason():
    text = (REPO_ROOT / "skills/run-epic/LOOP.md").read_text(encoding="utf-8")
    assert "## One command per call" in text
    assert "judges a chained command as a whole" in text


@pytest.mark.parametrize(
    "cmd",
    [
        'git commit -m "x" && git push',
        "pytest -q && git push origin HEAD",
        'git checkout "<target>" && git pull --ff-only',
        "gh pr create --fill; gh pr checks",
        "sed -i '' 's/a/b/' tests/test_x.py",
        "python3 - <<'EOF'",
        "cat > tests/test_x.py <<EOF",
        "pytest -q && git -C repo push",
        "git -c user.name=x commit -m y; gh pr ready 3",
    ],
)
def test_guard_catches_the_trial_shapes(cmd):
    assert find_offenders([(Path("x.md"), 1, f"`{cmd}`")])


def test_guard_joins_continued_lines_in_a_fence():
    block = ["```bash", 'git commit -m "x" \\', "  && git push", "```"]
    assert find_offenders([(Path("x.md"), i, line) for i, line in enumerate(block, 1)])


@pytest.mark.parametrize(
    "cmd",
    [
        "forge task ls --epic E1 --ready --json | jq -r '.[0].id'",
        "git status --short && git diff --stat",
        "gh pr view 3 --json body --jq .body",
        "git push -u origin HEAD",
    ],
)
def test_guard_allows_read_only_chains_and_single_writes(cmd):
    assert not find_offenders([(Path("x.md"), 1, f"`{cmd}`")])


def test_only_the_owners_merge_command_may_chain_a_merge():
    """T1027: the exemption is the owner's exact command, not any chained merge."""
    owner = "gh pr checks <N> --watch && gh pr merge <N> --squash --match-head-commit <head sha>"
    assert _offence(owner) is None
    for build in ("gh pr checks 3 --watch && gh pr merge 3 --squash",
                  "gh pr checks <N> --watch && gh pr merge <N> --squash --match-head-commit <head sha> && git push",
                  "git add -A && gh pr merge <N> --squash --match-head-commit <head sha>"):
        assert _offence(build), build
