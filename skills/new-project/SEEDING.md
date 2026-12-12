# New Project — Ticket Filing Reference

CLI detail for Phase 4. The slicing rules and the confirmation are in SKILL.md.

## Contents

- Breakdown table (CONFIRM #2)
- Registry skeleton
- Epic and task commands
- Ticket body
- Recovery and gotchas

## Breakdown table (CONFIRM #2)

```markdown
| # | Title | Blocked by | What it delivers |
|---|-------|------------|------------------|
| T001 | Post a balanced journal | — | a balanced journal posts and shows in the trial balance; unbalanced is refused |
| T002 | Lock date | T001 | postings before the lock date are refused; the date only moves forward |

[X] epics, [Y] tickets, [Z] ready now. File them?
```

## Registry skeleton

The one sanctioned hand-write — `docs/tasks/registry.json`, settings only (forge recomputes `stats`):

```json
{
  "project": "[PROJECT_NAME]",
  "version": "1.0.0",
  "settings": { "lockTimeoutSeconds": 3600, "allowManualUnlock": true, "maxParallelAgents": 3, "autoAssignNext": true },
  "stats": {},
  "epics": [],
  "tasks": []
}
```

## Epic and task commands

```bash
python3 .claude/scripts/forge/forge.py epic add E01 --name "Ledger core" --priority 1
python3 .claude/scripts/forge/forge.py task add T001 --epic E01 --name "Post a balanced journal" --scope-dirs src/ledger/
python3 .claude/scripts/forge/forge.py task add T002 --epic E01 --name "Lock date" --deps T001 --scope-dirs src/ledger/
```

- `epic add` creates the registry entry and `docs/epics/E##-<slug>/`; it must exist before its tasks (`EpicNotFound` otherwise).
- `task add` writes the body from `templates/task.md`; never pass `--no-file`. No `--deps` → `ready`; with `--deps` → `pending`, flipping to `ready` as blockers complete. No cycles.
- `--scope-dirs` / `--scope-files` feed lock-time conflict detection between parallel sessions. They live in the registry, not in the ticket text.
- `--isa` is legacy and opt-in (a separate verification-trail file); acceptance criteria and checks belong in the ticket body.

## Ticket body

Fill the sections `templates/task.md` creates — what to build (end to end, user's view), acceptance criteria, checks (the test file or command that must pass, by name), anti-criteria for rules. A few lines each. Edit the body only; frontmatter belongs to forge (the consistency hook reverts a hand-set `status:`).

## Recovery and gotchas

- **Interrupted mid-filing:** `forge task ls` shows what landed; `task add` rejects duplicate ids, so re-running the remaining commands is safe.
- **Every registry task needs its file** at the recorded path (`/reflect resume` relies on it); `forge task reconcile-files` dry-runs the check, `--apply` writes stubs.
- **A ticket that cannot finish in one session** ends as a `continuation` with degraded context: split it now and wire `--deps`.
- **`--current` mode confirms before writing**: detected stacks can be wrong (monorepos, vendored deps, abandoned configs).
