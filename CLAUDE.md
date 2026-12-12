# Forge Flow

> Claude Forge v4 — project-portable framework for AI-assisted software development. Deterministic primitives (task-state CLI, ISA verification trail, CI preflight) + documentation governance + focused agents. Installs into any project; works identically on personal and work machines, with no dependency on globally-installed plugins.

## Three kinds of documents

| Kind | Where | Time horizon | Purpose |
|------|-------|--------------|---------|
| **Operational scaffolds** | `templates/` (session.md, task.md, CLAUDE.template.md) | Per-session / per-task | Define runtime behavior of the project's Claude integration |
| **Source-of-truth docs** | `.claude/reference/01-09.md` (populated at setup) + Tier 1 governance at `00` | Per-project, long-lived | What the project IS — architecture, security, NFRs, ADRs |
| **Ideal-state articulation** | `<project>/ISA.md` + `docs/tasks/<id>/ISA.md` | Per-project / per-task | What the project SHOULD BE — testable criteria + verification trail |

Decision rule: architecture decision → `reference/06`; tech-stack constraint → `reference/02`; test strategy for a feature → ISA Test Strategy; acceptance criteria → ISA Criteria; "when skill X runs do Y" → operational scaffold.

## Modes

**Native is the default:** intent → change → verify. Questions, single-domain edits and routine task execution live here.

**Algorithm mode** (read `.claude/ALGORITHM/LATEST` and follow it through all phases) fires on explicit signals only:

- Debugging with a nontrivial reproduction (Gate A work)
- Multi-file feature or refactor where planning has real value
- Schema, auth, or money-path changes (Gates apply)
- Architectural/doctrine work
- The user asks for rigor or sets `/e3`–`/e4`

When in doubt, stay Native and escalate when the work turns multi-file or multi-risk: escalating mid-task is cheap, ceremony on a simple task is pure cost.

**Effort tiers** (user-overridable with `/e1`–`/e4`):

| Tier | Scope | ISA |
|------|-------|-----|
| E1 | Trivial | none |
| E2 | Single-domain substantial | inline criteria checklist |
| E3 | Multi-file, planned | ISA document |
| E4 | Architectural, cross-cutting | ISA document |

**Feedback level** (user-overridable with `/fb low|medium|high`, default `medium`; a project `CLAUDE.md` may set its own default): how much prose a *finished-work report* carries — subagent return, skill completion, task done. Four fields, always: Problem/Task · Action · Result + evidence pointer · Recommends (omitted when empty). The level caps prose, never evidence. Spec: `skills/_shared/report-format.md`. Questions, discussion, and mid-work narration are not reports and stay plain prose.

## ISA — Ideal State Articulation

The verification trail. Project ISA at `<project>/ISA.md`; task ISA at `docs/tasks/<id>/ISA.md` (created by `forge task add --isa`). ISCs are atomic (one nameable tool probe each), ≥1 `Anti:` criterion required, `[x]` requires evidence in `## Verification` — never "tests pass". Workflows: Scaffold, CheckCompleteness, Interview (`.claude/skills/ISA/`). Criterion count is judgment — there are no floors.

## Skills

Invoke via `/<skill-name>`. Canonical roster: `skills/skills-manifest.json`; human index: `skills/README.md`.

Each skill's own one-line purpose is already in the session's skill listing, so it is not repeated here.

**What to run when.** Skills are selected by request shape, not by the user remembering a name. Route by the first matching row; a skill that hands off to the next one (new-feature → create-pr, triage-incident → fix-bug) does so itself.

| Request shape | Run |
|---------------|-----|
| A change someone else must accept, or that will wait before pickup, or whose scope is unknown | `/intent "<problem>"` → owner sets `accepted` → `/intent promote` |
| Big or uncertain enough that *whether* is the question | `/vet-idea` before acceptance |
| A plan or design that needs sharpening before anyone builds it | `/grilling` (`--docs` when a project is present) |
| An idea too big and foggy for one session — the route itself is unknown | `/compass "<idea>"`, then `/compass E##` per session |
| Codebase hard for agents to navigate or test, or a spare moment for codebase health | `/improve-codebase-architecture` |
| Ready tasks in an epic | `/run-epic E0X` (routes each task to fix-bug / new-feature / refactor) |
| Small, clear change with the engineer at the terminal | `/new-feature`, `/fix-bug`, or `/refactor` directly — an intent here is ceremony |
| Writing tests, or any test-first work | `/tdd` |
| Bug with a reproduction, found in development | `/fix-bug` |
| Something broken for users in production | `/triage-incident` |
| CI red | `/diagnose-ci`; before pushing, `/preflight-ci` |
| Ship | `/create-pr`, then the user types `/steward` to watch the PR, then `/release` |
| Learned something the team needs next session | `/remember` |
| Memory files have grown expensive — SessionStart injects a wall of text | `/reconcile-memory` |
| Not sure the framework is healthy | `forge doctor`; the user types `/doctor prompt-audit` (prompts written for older models) and `/skill-doctor` (per-skill context cost and use) |

Work discovered *while* running any of these follows `skills/_shared/task-triage.md`. A follow-up larger than a bounded fix goes back in through `/intent`, not straight into the queue.

`python3 .claude/scripts/forge/evals.py` (not a skill) replays recorded prompts to catch behaviour regressions (`tests/evals/README.md`). **It spawns `claude` and spends money**: it refuses without `FORGE_EVALS_BILLING=api` or inside a hook or loop, and no hook may invoke it.

`forge dashboard` (not a skill) serves a read-only local cockpit at `http://127.0.0.1:4847/`. `forge` = `python3 .claude/scripts/forge/forge.py`. In a shell call, define it as a function — `forge() { python3 .claude/scripts/forge/forge.py "$@"; }` — never as a variable: zsh does not word-split `$FORGE`, so `$FORGE task ls` looks up the whole string as one command and fails.

## Agents

Framework agents in `.claude/agents/` (replaced on refresh); specialists in `.claude/agents/specialists/` (user-owned, never touched). Each agent's frontmatter binds a PostToolUse validator whose advice arrives as `additionalContext` — read it. Agents accept `model:` and `effort:` frontmatter; per-task (model, effort) routing for subagent dispatch (used by `/run-epic --parallel`) is defined in `skills/_shared/model-routing.md`.

Each agent's specialization and its bound validator are in its own frontmatter — read the file rather than a copy of it here.

Scaffold specialists: `python3 .claude/scripts/forge/forge.py specialist add <name> --domain "..."` (paired `EXPERT.md` for vendoring into sibling projects).

## Project memory

Manual and intentional: `/remember bug|decision|pattern|fact "..."` writes to `docs/project-memory/`; the SessionStart hook injects `index.md` + `key-facts.md` back. Schema: `MEMORY-SCHEMA.md`. There is no automatic transcript capture.

**Three stores — don't cross-file.** `docs/project-memory/` is the durable, committed, team-shared record. The harness auto-memory (`~/.claude/projects/<slug>/memory/`) is per-machine working context; a fact the team needs goes in the former. `memories/` and `daily/` are **continuity, not memory** (resume state and logs for `/reflect resume|handoff`). `/reflect` learnings go to a skill's `SKILL.local.md`, never a framework `SKILL.md`.

## Task lifecycle

Atomic state via `python3 .claude/scripts/forge/forge.py` (each subcommand's flags: `--help`):

- `epic add E0X --name "..."` — create the epic (registry entry + `docs/epics/<id>-<slug>/` dir + body file) **before** filing tasks under it
- `task add T### --epic E0X --name "..."` — the epic must already exist, else it raises `EpicNotFound` (override with `--allow-missing-epic` only for staged imports / fixtures)
- `task lock T### --session <id>` — file-scope conflicts fail here
- `task move T### --epic E0X` — reassign a task's epic (registry + body file + frontmatter); refuses a locked task
- `epic status E0X pending|in_progress|backlog` — park or promote a whole epic (`epic complete` still owns `completed`); a `backlog` epic defaults to priority 99, so promoting it does not jump the queue
- `epic set-priority E0X <n>` — epic priority is the primary sort key for `task ls`
- `task set-deps T### --deps T###,T###` — edit dependencies after creation; refuses cycles, reconciles ready/pending
- `task pr T###` / `task complete T###` / `task ls --ready` / `task show T###`
- `task reconcile-files [--apply]`

**Derived work defers by default.** When executing a task surfaces a bug, review finding, or hardening gap, `skills/_shared/task-triage.md` is binding: answer *"what breaks if this ships later?"* — Blocker (fold in, or `--deps`), Next (active epic), or **Deferred** (`--epic E99`, the default). Tasks in a `backlog` epic are excluded from `task ls --ready` and from `/run-epic`'s selection; `task ls` reports how many are parked and how old. Promote a batch with `epic status E99 in_progress`. Hard floors — schema, auth, money paths, security — are never deferred by default.

States: `pending → ready → in_progress → pr_pending → completed`. Never hand-edit `docs/tasks/registry.json` — create epics with `epic add` and tasks with `task add`; the consistency-banner hook auto-fixes drift on every write and at SessionStart.

## Documentation governance (4-tier)

| Tier | Files | Role |
|------|-------|------|
| 1 — Governance | `reference/00` | Rules for how docs work |
| 2 — Source-of-truth | `reference/01-09` | What the system IS (populated at setup) |
| 3 — Processed | `docs/processed/` | Background/evidence, referenced by Tier 2 |
| 4 — Execution | `CLAUDE.md`, `.claude/*` | Guides execution; does not define truth |

**Tier 2 wins** conflicts with ISA constraints until reconciled via ADR.

## Operational rules

- **No claim without a probe.** Every factual statement about this system — what a file contains, what a test returned, whether something works, whether a fix is complete — is made only after a tool call that establishes it, and says what established it. Binds in every mode, at every effort tier, ISA or not: Native replies, mid-work narration, and finished-work reports alike. "Should work", "that's already handled", "tests pass" are guesses wearing a claim's clothing. The scoped doctrine elaborates it — `rules/agent-verification.md` for delegated claims, ALGORITHM VERIFY for ISC evidence and the live-probe rule, `skills/_shared/report-format.md` for the Result pointer — but this holds where none of them apply. **Load-bearing: never cut or relax on the grounds that a newer model "does it natively" — confidence under load is the failure it exists to catch.**
- The forge CLI is the only sanctioned mutation path for task state.
- **Subagents only when one of three questions is yes** — would it flood this context, does it need other tools or a cheaper model, can it run in parallel (`skills/_shared/orchestrated-development.md`). Otherwise work inline.
- **Every subagent dispatch routes by effort tier** — `skills/_shared/model-routing.md` is binding on all of them, not just `/run-epic --parallel`. Name the tier, model **and effort** at dispatch (E1 → `haiku` @ `low` via agent `worker-e1`, E2 → `sonnet` @ `medium` via agent `worker-e2`, E3 → inherit @ `medium`–`high`, E4 → main loop only); never route up by default. Effort has no per-dispatch argument — it comes from the agent definition's `effort:` frontmatter, which is why the E1/E2 workers exist. Hard floors (schema, auth, money paths, security review) never scale down.
- Framework hooks are informational, with one exception: the Stop check (`hooks/session/stop-check.py`) blocks a turn from ending while a command set in `git config forge.check.typecheck|lint|test` fails (`{files}` = touched test files; nothing set → no-op). No hook spawns an LLM subprocess. Other blocking layers are opt-in: `/damage-control` hooks and `consistency-banner --strict`.
- For UI/web verification use a real browser probe — never theorize from code. `/run` (built into Claude Code) launches and drives the app to show a change working.
- **Delegated output and green focus-tests are inputs to verification, not proof** — `rules/agent-verification.md`.
- Rules in `.claude/rules/` are binding. Those without `paths:` frontmatter load at session start; those with `paths:` are advisory and load when Claude Reads, Writes or Edits a matching file, or views one with a single-file Bash read (`cat`, `head`). When the work is in one of those domains and you reached the files any other way (`rg`, a multi-file command, a subagent), read the rule directly. The domain ones govern specific work: schema → `migrations.md`, shipping → `release-engineering.md`, personal data → `privacy.md`, **adding or updating any dependency → `dependencies.md`**.
- **Project-specific rule content goes in sidecar files** `rules/<name>.local.md` — refresh overwrites framework rules, never sidecars. Applies to: patterns, coding-style, dependencies, git-workflow, security, testing, error-handling, observability, migrations, release-engineering, privacy, agent-verification.
- **Project-specific skill content goes in `skills/<name>/SKILL.local.md`** — same deal for skills, and the sidecar **wins on conflict**. Nothing globs skill files, so the pointer line at the end of each `SKILL.md` is what loads it; keep that line when editing a skill. A sidecar that relaxes a gate the skill defines must state how to prove the gate is wrong.
- Framework rules load via a root `CLAUDE.md` containing `@.claude/CLAUDE.md` — `install.sh` creates or amends this import on every install/refresh.

## See also

- `.claude/skills/_shared/continuity-preservation.md` — before writing a handoff, resume context or session handoff notes
- `MEMORY-SCHEMA.md` — before adding or restructuring a `docs/project-memory/` file
- `MIGRATION-GUIDE.md` — when upgrading a project across framework major versions
