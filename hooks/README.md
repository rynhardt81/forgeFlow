# Claude Code Hooks

Claude Forge hooks are helper scripts that provide context. Two block — the Stop check, which keeps Claude working while the project's configured checks fail, and the no-verify guard — and one decides pushes (the ticket-branch guard).

> **Cross-Platform:** All hooks are written in Python for compatibility with Windows, macOS, and Linux.

## Philosophy

Hooks are **informational**, except three gates. They:
- Provide session status on startup (task counts and the next task)
- Auto-fix registry/task drift on every Write/Edit
- Clear stale task locks at SessionEnd
- Never return exit code 2, except the gates: `session/stop-check.py` (a turn cannot end while configured checks fail) and `forge/no-verify-guard.py` (git hooks cannot be skipped)
- `forge/ticket-branch-guard.py` decides pushes: it allows exactly `git push [-u] origin feature|fix|chore/<name>`, a bare `git push` or `git push [-u] origin <current>` of a current branch that is not main, master or origin's HEAD (outside `feature|fix|chore/`, only its first push), any of those followed only by `2>&1`, `| tail -N`/`| head -N` and read-only `&& git rev-parse`/`git log --oneline -N` checks (T1018), or preceded by `cd <a worktree of this repo> &&` and the same checks (T1022), and creating a `feature|fix|chore/` branch; denies, naming the forge command that does the step (T1024), `gh pr create` (`forge pr open`), a force push or `git rebase --onto` of a ticket branch and the forge CLI beside a `cd` (`forge restack`), a ticket push chained with other commands, and (T1027) `gh pr merge` (`forge merge`), `rm AGENTS.md` (`forge clean --scratch`) and the owner's `forge go-ahead` when the build writes it out (a spelling built at run time in an interpreter is not caught: AUTONOMY.md); and asks for any other command naming git and push, a `$` beside git outside an `rg`/`grep` pattern (T1022), and a git config write outside `forge.<key> <value>` (a `forge.check.*` value must be a test or typecheck command) (`skills/run-epic/AUTONOMY.md` → Runner allowlist)
- `forge/script-edit-guard.py` refuses a shell file write (`cat > f`, `cat >> f`, `tee f`, `sed -i`, `perl -pi`, a `python3 -c` or heredoc script that opens a file for writing) outside `/tmp` and the temp folder, with "edit files with the Edit or Write tool": auto mode asks the owner on those, so an unattended build would stall. It fails open (no decision on anything it cannot read) and is not a security boundary

## Directory Structure

```
hooks/
├── session/                # Session lifecycle
│   ├── session-context.py      # SessionStart context (informational)
│   ├── stop-check.py           # Stop: exit 2 while forge.check.* commands fail
│   └── session-end-cleanup.py  # Final cleanup at SessionEnd
│
├── validators/             # Domain validators bound via agent/skill frontmatter
│   ├── base.py                 # Base validator class (PostToolUse → additionalContext)
│   ├── agents/                 # Agent-bound validators
│   │   └── security_secrets.py     # Secret detection (bound to security-boss)
│   └── skills/                 # Skill-bound validators
│       ├── fix_bug_regression.py   # Regression test check
│       ├── create_pr_format.py     # PR description format
│       ├── diagnose_ci_format.py   # /diagnose-ci diagnosis-only contract
│       └── new_project_prd.py      # PRD completeness
│
├── config/                 # Configuration
│   ├── secret-patterns.yaml    # Secret detection patterns
│   └── README.md               # Config documentation
│
├── forge/                  # Framework integrity
│   ├── consistency-banner.py   # Wrapper around scripts/forge/check_consistency.py
│   ├── no-verify-guard.py      # PreToolUse(Bash): blocks skipping git hooks
│   ├── ticket-branch-guard.py  # PreToolUse(Bash): the push gate for unattended runs
│   └── script-edit-guard.py    # PreToolUse(Bash): shell file writes → use Edit/Write
│
├── settings.json           # Default settings template (the only runtime wiring)
└── README.md               # This documentation
```

## Stop check (`session/stop-check.py`)

The definition-of-done gate ("Give Claude a check to run", https://code.claude.com/docs/en/best-practices). Commands come from git config, so the hook stays stack-agnostic and does nothing until a project sets them:

```bash
git config forge.check.typecheck "bunx tsc --noEmit"
git config forge.check.lint      "bunx eslint ."
git config forge.check.test      "bun test {files}"   # {files} = touched test files; skipped when none
git config forge.check.timeout   60                   # seconds per command
```

A failing or timed-out command → exit 2 with the output tail on stderr; Claude keeps working. `stop_hook_active` → exit 0, so it cannot loop on a check that never passes (Claude Code also caps consecutive blocks at 8). Keep the commands fast: the full suite belongs in CI and in the task's own verify step.

**Hard rule:** no hook spawns an LLM subprocess. Hooks are deterministic scripts. Knowledge capture is manual and intentional (`/remember`); rule reflection is the built-in `/doctor prompt-audit`, run by a human.

## Installation

Copy the settings template to your project:

```bash
cp .claude/hooks/settings.json .claude/settings.json
```

**Requirements:**
- Python 3.6+ (`python3` on macOS/Linux, `python` on Windows)

## Active Hooks

### session-context.py

**Runs on SessionStart.** Displays compact session status (~100 tokens):

```
=== FORGE ===
S:20240115-143022-a7x9    # Session ID (or NONE)
T:5/20|R3|A1|next:T007    # Task status and the next task
===
```

### consistency-banner.py (forge/)

**Runs on SessionStart and PostToolUse (Write|Edit).** Wraps
`scripts/forge/check_consistency.py` to detect and auto-fix drift between
`docs/tasks/registry.json` and the task files on disk.

What gets auto-fixed silently (4 classes — registry-as-truth direction):
- `registry.stats` recompute when counts disagree (drift #4)
- `pending → ready` flip when all dependencies are done (drift #5)
- task file frontmatter `status:` rewrite to match registry (drift #6)
- stale `lock` cleanup on `in_progress` tasks past `lockTimeoutSeconds` (drift #7)
- task file frontmatter `name:` rewrite to match registry (drift #8)

What's surfaced as a banner (max 300 chars, silent on clean — 3 classes blocking):
- task file on disk missing from registry (drift #1)
- epic dir on disk missing from registry (drift #2)
- `completedAt < createdAt` monotonicity violations (drift #3)

For drift #1 (orphan task files), the recovery path is `forge task reconcile-from-files` — an opt-in command that seeds registry entries from the orphan files' frontmatter. Useful for v2 → v3 migrations where task files predate the v3 registry schema.

The PostToolUse hook self-filters to only run when the touched path
matches `registry.json` or a task file, and uses an env-var recursion
guard so the auto-fix's own registry write doesn't re-trigger the hook.

#### Optional: PreToolUse commit gate

Not enabled by default. Add this manually to `.claude/settings.json` to
block `git commit` when blocking drift remains:

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash",
        "hooks": [{
          "type": "command",
          "command": "python3 \"$CLAUDE_PROJECT_DIR/.claude/hooks/forge/consistency-banner.py\" --strict",
          "timeout": 10
        }]
      }
    ]
  }
}
```

The hook self-filters on `git commit` substring match, so it doesn't
slow other Bash calls. Off by default because workflows vary; enable per-
project if you want a hard gate.

## Configuration

Hooks are configured in `.claude/settings.json`:

```json
{
  "hooks": {
    "SessionStart": [
      { "matcher": "startup", "hooks": [{ "type": "command", "command": "python3 .claude/hooks/session/session-context.py" }] }
    ],
    "SessionEnd": [
      { "matcher": "", "hooks": [{ "type": "command", "command": "python3 .claude/hooks/session/session-end-cleanup.py" }] }
    ]
  }
}
```

## Validators

Domain validators in `validators/` provide helpful suggestions but never block.

### Exit Codes

| Exit Code | Meaning |
|-----------|---------|
| 0 | Success (always) |

Validators may print warnings to stderr for informational purposes.

## Disabling Hooks

Create `.claude/settings.local.json`:

```json
{
  "hooks": {}
}
```

## Creating Custom Hooks

### Hook Input

Hooks receive JSON via stdin:

```json
{
  "session_id": "abc123",
  "hook_event_name": "SessionStart"
}
```

### Hook Output

- Print to stdout for context
- Print to stderr for warnings
- Always exit 0 (never block)

### Environment Variables

Available to all hooks:
- `CLAUDE_PROJECT_DIR` - Absolute path to project root

## Token Optimization

Keep output minimal to preserve context:

```python
# Good - minimal output
print("Session: active")

# Bad - verbose output
print("Session check complete. Session found at /path/to/session-abc123.md")
```
