# Model routing

> The one place per-dispatch model choice is defined. Applies to every subagent the framework starts — first decide whether a subagent is warranted at all (`orchestrated-development.md` → the three questions).

**A route is a pair: model and effort.** Effort is the main cost and quality control on current models (every Claude 5.5 guide, and the Fable 5.2 guide: https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-fable-5-2). A bigger model at low effort is often cheaper and better than a smaller one at default effort. At dispatch, name the tier, model and effort in one line ("E2 → sonnet @ medium"). Route down to the tier; route up only for a hard floor or a stated reason.

## Mechanisms

| Mechanism | Sets | Scope |
|---|---|---|
| `model` parameter on the Agent call | model | one dispatch |
| `model:` / `effort:` frontmatter in `.claude/agents/<name>.md` | model / effort | every call of that agent |
| `CLAUDE_CODE_SUBAGENT_MODEL` env var | model | all subagents |

Resolution: env var → per-call parameter → agent frontmatter → session model. **Effort has no per-call argument**: an ad-hoc `general-purpose` dispatch runs at the session's effort, so a lower-effort route needs a named agent — that is why `worker-e1` and `worker-e2` exist.

## Routing table

| Tier | Task shape | Route | Sweep against |
|---|---|---|---|
| E1 | Mechanical: typo, rename, doc sync, config bump, one obvious one-file fix | `worker-e1` (haiku @ low) | sonnet @ low, opus @ low |
| E2 | Single domain: isolated bug with a repro, one-module feature, a diff review | `worker-e2` (sonnet @ medium) | opus @ low, fable @ low |
| E3 | Multi-file, needs planning | inherit @ medium–high | inherit @ medium |
| E4 | Architectural, cross-cutting | main loop only, never dispatched | — |

A starting point, not a measurement: sweep it on your own tasks and record the winner in `model-routing.local.md`. **Haiku 5.5 has shipped and accepts an effort setting** (it has its own page in the prompting guides); Haiku 4.5 did not. When your `haiku` alias resolves to Haiku 5.5, `worker-e1`'s `effort: low` takes effect — treat that as a model change and re-sweep E1.

**Effort names do not transfer between models** ("low" on one model is not "low" on another). A route carried over from a previous model is unverified until re-swept.

## Parallel build tickets

`/run-epic --parallel` build tickets run at the session model and effort: **no down-routing by default**, whatever the tier. The table above routes reviews, lookups and other bounded dispatches; a build ticket goes to `worker-e1`/`worker-e2` only where `model-routing.local.md` records a measured run on this project's tickets showing the cheaper tier does as well (same checks passed, no more review findings). In the Dec 2026 trial almost every ticket carried a migration (a hard floor), so the saving was unmeasured — measure before relying on it.

## Hard floors

Schema and migrations, auth, permissions, real money movement, and security review route at the session model and never below `high` effort, whatever the tier — including tasks whose body declares a gate even when the diff looks small. Never point a floor task at `worker-e1` or `worker-e2`: they carry low effort in frontmatter, so the floor would be lost silently.

## Failure escalation

A down-routed (E1/E2) agent that fails (including a parallel build ticket down-routed by a measured override): release the lock, tick the failure counter (`run-epic/GUARDRAILS.md`), and route that task at the session model on its next pick. One escalation per task.

## Environment caps

| Cap | Set with | Default | At the limit |
|---|---|---|---|
| Nesting depth | `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH` | 3 | the bottom subagent does the work itself |
| Concurrency | `CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS` | 20 | spawn refused: `Concurrent subagent limit reached` |
| Spend | SDK `maxBudgetUsd` | none | spawns refused, query ends |

Source: https://code.claude.com/docs/en/agent-sdk/subagents#cap-subagent-depth-concurrency-and-spend. A user's environment overrides the defaults; probe with `echo "${CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS:-unset}"` before any `--parallel` batch. `ultracode` Workflow sessions are not clamped by the concurrency cap; bound them by their own size setting and by spend.

Another vendor's CLI as an executor: only with explicit opt-in per run, a hard cap on calls, never in an unattended loop; its output is an untrusted diff.

---

**Project-specific overrides:** if `model-routing.local.md` exists in this directory, read it — it is consumer-owned, survives framework refresh, and **wins on conflict**. Record the sweep that justifies an override.
