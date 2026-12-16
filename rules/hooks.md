---
paths:
  - ".claude/hooks/**"
  - "hooks/**"
  - ".claude/settings.json"
  - ".claude/settings.local.json"
---

# Hook Rules

> **Loaded when Claude reads a file matching `paths:` above** — via Read, Write, Edit or a single-file Bash read (`cat`, `head`); not at session start. Binding. Keep it short: opt-in depth belongs in a skill or `reference/`. See CONTRIBUTING.md "The rules budget".
>
> Hooks are Python scripts firing on Claude Code lifecycle events. **Advisory**, except three gates: the Stop check, the no-verify guard (blocks skipping git hooks) and the ticket-branch guard (allows exactly a feature/fix push or branch creation, asks for every other push; `onFailure: block`, so a crash never waves a push through). **No hook may spawn an LLM subprocess.**

## Events wired in `hooks/settings.json`

| Event | Matcher | Hook | Purpose |
|-------|---------|------|---------|
| `SessionStart` | startup, resume, compact | `session/session-context.py` | Inject project memory (`docs/project-memory/index.md` + `key-facts.md`) and auto-create the session file |
| `SessionStart` | startup, resume, compact | `forge/consistency-banner.py --fix --summary` | Auto-fix registry/task-file drift; banner if unfixable |
| `PostToolUse` | `Write` &#124; `Edit` | `forge/consistency-banner.py --fix --json` | Re-check consistency on every write |
| `SessionEnd` | (any) | `session/session-end-cleanup.py` | Archive session files atomically |
| `Stop` | (any) | `session/stop-check.py` | Block the turn from ending while `git config forge.check.*` commands fail |
| `PreToolUse` | `Bash` | `forge/no-verify-guard.py` | Block `--no-verify`, `commit -n` and git-hook overrides |
| `PreToolUse` | `Bash` | `forge/ticket-branch-guard.py` | Push gate for unattended runs (`skills/run-epic/AUTONOMY.md` → Runner allowlist) |
| `PreToolUse` | `Bash` | `forge/script-edit-guard.py` | Refuse shell file writes (`cat > f`, `sed -i`, `tee`, a `python3` heredoc writing a file) outside `/tmp`: use the Edit or Write tool. Fails open |

Validator hooks bind per-agent and per-skill via `hooks:` frontmatter in `agents/*.md` and `skills/*/SKILL.md`. On `PostToolUse` events their advice is emitted as `hookSpecificOutput.additionalContext` so the model actually receives it.

## consistency-banner — the trust boundary

`forge/consistency-banner.py` makes the forge CLI's atomicity guarantees real at the framework level:

1. Reads `docs/tasks/registry.json` and the matching task files
2. Detects drift between registry status and file frontmatter status
3. With `--fix`: auto-corrects trivial drift
4. With `--summary` or `--json`: reports remaining drift requiring human judgment

If the banner shows blocking drift, fix it before continuing.

## See also

- `.claude/hooks/README.md` — hook authoring guidance, token economy, disable/configure procedures
- `.claude/agents/README.md` — agent roster and validator bindings
