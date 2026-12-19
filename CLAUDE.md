# Forge Flow

> Project-portable framework for AI-assisted development: a task-state CLI, a build loop, review gates and CI preflight. Installs into `.claude/`; no dependency on globally installed plugins.

## Where things are

- Skills: `skills/` — index and "what to run when": `skills/README.md`. Planning starts at `/new-project`; ready tasks run through `/run-epic E##`; a single change through `/new-feature`, `/fix-bug` or `/refactor`; tests through `/tdd`; shipping through `/create-pr`, then the user types `/steward`.
- Tasks: `docs/tasks/registry.json` (state) and `docs/epics/<id>-<slug>/T###-*.md` (short ticket bodies). `forge` = `python3 .claude/scripts/forge/forge.py`; in a shell call define it as a function — `forge() { python3 .claude/scripts/forge/forge.py "$@"; }` — never as a variable (zsh does not word-split `$FORGE`). Flags: `forge <cmd> --help`.
- Project memory: `/remember` writes `docs/project-memory/` (committed, team-shared; `index.md` + `key-facts.md` load at session start; schema `MEMORY-SCHEMA.md`; prune with `/remember prune`). Harness auto-memory is per-machine; `memories/` and `daily/` are resume state, not memory. Don't cross-file.
- Health: `forge doctor` (`--status` for task/epic drift); the user types `/doctor prompt-audit` and `/skill-doctor`.

## Rules (one line each; the linked file has the detail)

- **No claim without a probe.** Every statement about this system — what a file holds, what a test returned, whether a fix is complete — follows a tool call that establishes it, and names it. "Should work" and "tests pass" without output are guesses. Delegated output and a green focus-test are inputs, not proof (`rules/agent-verification.md`). Load-bearing: never cut or relax on the grounds that a newer model "does it natively".
- **Subagents only when one of three questions is yes** — would it flood this context, does it need other tools or a cheaper model, can it run in parallel (`skills/_shared/orchestrated-development.md`). Otherwise work inline. The two reviewers stay subagents.
- **Hard floors** — schema, auth, permissions, real money movement, security: never deferred by default, never routed to a cheaper model, never auto-merged (in a project the owner marked `greenfield`, auto-merged at tier 2 after a second review: `skills/create-pr/GATES.md` → Merge tier).
- **Task state changes only through the forge CLI.** Never hand-edit `registry.json`; the consistency hook fixes drift on every write.
- **Derived work defers by default** (`skills/_shared/task-triage.md`): ask "what breaks if this ships later?" — Blocker, Next, or Deferred to `E99` (the backlog epic, excluded from `/run-epic`).
- **Model routing** (`skills/_shared/model-routing.md`): name tier, model and effort at dispatch; E1 → `worker-e1`, E2 → `worker-e2`, E3 → inherit, E4 → main loop; never route up by default. `--parallel` build tickets run at the session model — no down-routing without a measured override.
- **Definition of done:** every ticket names its pass/fail checks, and the output is printed. The Stop hook (`hooks/session/stop-check.py`) blocks a turn from ending while a command in `git config forge.check.typecheck|lint|test` fails (`{files}` = touched test files; nothing set → no-op). Other hooks are informational; no hook spawns an LLM subprocess. Opt-in blocking: `/damage-control`, `consistency-banner --strict`.
- **Shell steps that would ask:** read `.claude/` files with the Read tool, not `cd`/`cat`; delete your own throwaway files with `forge clean --scratch <path>`, not `rm`; edit with Edit/Write, not a shell write (`rules/coding-style.md`).
- **Docker made to test a task:** run `forge docker label <T###>` first and start every name you create with the printed prefix (`--name`, `-t`, volume and network names, `docker compose -p`); completing the task removes exactly those and prints the space reclaimed. Untagged containers, volumes and images are the owner's: never removed.
- **UI work** is verified in a real browser (`/run`), never from reading code.
- **Rules** in `.claude/rules/`: those without `paths:` load at session start; scoped ones load when Claude Reads, Writes or Edits a matching file, or views one with a single-file Bash read. Reached the files another way (`rg`, a subagent)? Read the rule directly. Schema → `migrations.md`; shipping → `release-engineering.md`; **personal data → `rules/privacy.md`**; adding or updating a dependency → `dependencies.md`.
- **Project-specific content goes in sidecars** — `rules/<name>.local.md`, `skills/<name>/SKILL.local.md` (wins on conflict; keep the pointer line at the end of each `SKILL.md`). Refresh never touches sidecars.
- `scripts/forge/evals.py` replays prompts and **spends money**: it refuses without `FORGE_EVALS_BILLING=api` and never runs from a hook or loop (`tests/evals/README.md`).
- Framework rules load via the root `CLAUDE.md` line `@.claude/CLAUDE.md`, which `install.sh` maintains.
