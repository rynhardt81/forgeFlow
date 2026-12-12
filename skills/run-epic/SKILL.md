---
name: run-epic
description: Autonomously drains every open task in a single epic. Pulls ready tasks via the forge CLI, executes the work in-context using the matching discipline (fix-bug / new-feature / refactor), files newly-discovered work as follow-up tasks without stopping to ask, opens a PR per completed task via /create-pr, and repeats until the epic has zero ready/in-progress/pending tasks. Use when the user says `/run-epic E##`, "run epic autonomously", "finish all remaining tasks for epic X", or "drive epic X to completion".
---

# Run Epic

Drains a named epic to zero open tasks with no human ping-pong between tasks. It follows `/fix-bug`, `/new-feature` or `/refactor` as discipline files rather than invoking them as sub-skills, which would lose the epic context (queued tasks, files touched, follow-ups filed).

The **self-feeding loop**: a bug, missing prerequisite or oversized task found mid-run is filed as a new task in the epic and the loop continues — the epic grows until reality stops surprising it, then shrinks to zero. All state changes go through `forge task …`.

## Index

| File or section | Read when… |
|---|---|
| `AUTONOMY.md` | Step 3 start — read it and hold its block for the rest of the run; with `--parallel`, paste the block verbatim into every spawned agent's prompt |
| `LOOP.md` | Step 3 — every iteration's body: pick, lock, classify, execute, verify, file follow-ups, PR |
| `GUARDRAILS.md` | Step 1 with `--parallel` (§5 spawn projection); any iteration failure (circuit breaker); an escalation gate (§3) or auto-file rate limit (§4); Step 4 halt-summary format |
| `TASK-CREATION.md` | The loop's file-follow-ups step — auto-file rules, task shapes, dependency wiring, limits |
| `CLOSE.md` | Step 3.5 and `--close` — the end-of-epic simplify pass and adversarial check |
| `PARALLEL.md` | `--parallel` only — per-iteration spawn, checkpoint discipline, reaping, guardrail interactions |
| `_shared/task-triage.md` | Before auto-filing any follow-up, and when the loop meets a backlog epic — "what breaks if this ships later?" |
| `_shared/orchestrated-development.md` | Step 1.6 — the one subagent-driven-development question; then every Execute step when the answer is yes |
| `_shared/implementer-rules.md` | Every Execute step and `--parallel` spawn — look before writing, test red first, prove the rule tests fail |
| `_shared/model-routing.md` | `--parallel` spawn and the §5 cap probe — tier → (model, effort) table and documented environment caps |
| `_shared/report-format.md` | `--parallel` spawn — the four-field report every spawned agent returns |

The loop's execute step follows `/fix-bug`, `/new-feature` (its phase guide) or `/refactor` inline, and the PR step invokes `/create-pr`.

## Invocation

```
/run-epic E37 [--max-iter=20] [--dry-run] [--no-pr | --auto-merge] [--resume] [--close] [--parallel [--max-agents=3]]
```

- `E##` — required; the single epic to drain.
- `--max-iter=<n>` — hard cap on iterations this run. Default: 50.
- `--dry-run` — list what would be done (next task, discipline, projected parallel groups); no mutations.
- `--no-pr` — skip `/create-pr` per task; `forge task complete` and continue (batched-PR workflows).
- `--auto-merge` — merge each task's PR once CI is green, then `forge task complete`, so the next task builds on it and the epic close runs automatically after the last merge. Never for one-way or hard-floor PRs (LOOP.md → Merge). Confirmed at Step 1.
- `--close` — run only the epic close (Step 3.5) — e.g. after the epic's PRs merge.
- `--resume` — explicitly opt in to picking up interrupted (`in_progress`/`pr_pending`) tasks.
- `--parallel` — spawn background agents in isolated worktrees for scope-disjoint ready tasks while the main loop drives the primary task; each agent runs on a model and effort matched to its task's effort tier (`skills/_shared/model-routing.md`). See [PARALLEL.md](PARALLEL.md).
- `--max-agents=<n>` — ceiling on concurrent background agents. Default: 3.

## Step 0: Map the surface

Read `docs/code-map.md` (regenerated each SessionStart); without it the loop re-discovers the code every task. Missing → run `/audit-code-map` first. **Refuse to start without it.**

## Step 1: Validate the epic

1. `forge task ls --epic <E##> --json` — confirm the epic exists.
2. Compute the work surface: `ready`, `in_progress`, `pr_pending`, `pending` counts.
3. **Refuse to start** if all four are 0 — nothing to do — unless `--close` (then skip to Step 3.5).
4. **Refuse to start** if `in_progress > 0` without `--resume` — interrupted runs deserve a human glance before clobbering.
5. With `--parallel`: probe the environment's subagent caps and compute the spawn projection ([GUARDRAILS.md](GUARDRAILS.md) §5). `--max-agents` caps a batch, not the run.
6. Print the drain plan (counts + cap, and the spawn projection under `--parallel`) and confirm once with the user. In the same confirmation ask the **subagent-driven development** question (`_shared/orchestrated-development.md`; default yes) and record the answer in the session file. With `--auto-merge`, name it in the plan ("PRs merge on green; one-way and hard-floor PRs wait for you") so the confirmation covers it; record `auto-merge: yes` in the session file.

## Step 2: Session start

Generate a session ID and declare scope — the union of `scope-dirs` across the epic's tasks. If the epic body file (`docs/epics/<id>-<slug>/`) has no `epic-base:` line, add `epic-base: <git rev-parse HEAD>` to its Notes — once, on the first run; later runs and `--close` reuse it. Same conflict-scan protocol as any `/reflect` session.

## Step 3: Run the loop

**Read [AUTONOMY.md](AUTONOMY.md) and hold its block for the rest of the run.** The Step 1 confirmation was the last one; an iteration ending "Shall I apply this?" burns without moving the epic. The block's stop list is this framework's gates, so it constrains the loop rather than loosening it.

The per-iteration body — pick, lock, classify, execute, verify, file follow-ups, PR — is defined in [LOOP.md](LOOP.md). With `--parallel`, each iteration also spawns background agents per [PARALLEL.md](PARALLEL.md).

The loop terminates when any of these is true:

- `forge task ls --epic E## --status ready,in_progress,pending --json` returns `[]`
- Iteration count hits `--max-iter`
- **Three consecutive iterations fail** ([GUARDRAILS.md](GUARDRAILS.md))
- A task trips an escalation gate ([GUARDRAILS.md](GUARDRAILS.md) — halts, not failures)

## Step 3.5: Epic close

When the loop ends `epic-empty`, run the close once ([CLOSE.md](CLOSE.md)) — automatically under `--no-pr` or `--auto-merge`, since every task is then merged: a `/simplify` pass across everything the epic touched, then an adversarial check — one agent with only the brief, the standards and a clean clone tries to break every rule through the public API. BROKEN rules become tasks in this epic and the loop resumes to drain them; close does not repeat in the same invocation. Last, `/refresh-project-context` once for the epic (`/create-pr` Step 3.9 is skipped per task).

## Step 4: Loop end

Print the halt summary (format in [GUARDRAILS.md](GUARDRAILS.md)): completed, PRs opened, new tasks filed, remaining, reason for halt. On `--max-iter` or `consecutive-failure`, surface the next-task suggestion explicitly; on `escalation`, surface the specific blocker.

## Hard rules

- **Never silently mutate registry.json** — all state changes via `forge task ...`.
- **Never auto-merge without `--auto-merge` confirmed at Step 1**, and never a one-way or hard-floor PR even with it.
- **Never skip `/create-pr` failures** — a PR failure halts on that task; don't move on with uncommitted work.
- **Never run forever** — `--max-iter` is the ceiling; consecutive-failure is the circuit breaker.
- **Never spawn into a refusal** — with `--parallel`, check spawn-budget headroom before each batch and degrade to serial rather than failing mid-epic (GUARDRAILS.md §5).
- **Auto-file only into the current epic or the backlog epic (E99)**, per `skills/_shared/task-triage.md` — work that belongs to another roadmap epic is surfaced at end-of-run, not filed there.
- **Never resume `in_progress` tasks without `--resume`.**

## Gotchas

- **Single-epic by design.** Two epics → run it twice. Cross-epic dependencies resolve via `pending → ready` transitions, not by the skill.
- **`--resume` is opt-in** because auto-resuming `in_progress` tasks has clobbered uncommitted work.
- **The classification ask (LOOP.md → Classify) is a sanctioned stop** in AUTONOMY.md's list. Ambiguous means ambiguous after reading the body and scope.
- **`/create-pr` may itself surface follow-up work** (DRY hotspots, review findings) — those land in the same epic under the same auto-file rules.
- **Code-map staleness is the silent killer.** A map older than the newest commit routes fixes to outdated locations. Do not relax the Step 0 gate.

---

**Project-specific overrides:** if `SKILL.local.md` exists in this directory, read it — it is consumer-owned, survives framework refresh, and **wins on conflict**. A sidecar that relaxes a gate defined above must state how to prove the gate is wrong in that case. Doctrine: `rules/framework-vs-project-root.md`.
