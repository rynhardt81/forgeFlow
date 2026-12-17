# Run-Epic Guardrails

Autonomy without limits is reckless. Five guardrails define when the loop is allowed to keep running and when it must halt.

## 1. Iteration cap (`--max-iter`)

Default **50**, a hard ceiling per invocation. When hit: print the open task count, suggest `/run-epic <E##>` (a fresh cap), never auto-restart. It stops a loop filing tasks faster than it finishes them, and the re-invoke is a human checkpoint on what was filed.

## 2. Consecutive-failure circuit breaker

**Three failed iterations in a row** (verification failed, PR failed to open, classification ambiguity…) → halt with `escalation: consecutive-failure` and the three failure summaries. A failure is any iteration that did not reach a PR (or `forge task complete` under `--no-pr`); a skip (lock conflict, deferred task) is not. The low threshold catches a class of tasks hitting one blocker before it burns twenty.

## 3. Escalation gates (immediate halt, not a failure)

Some discoveries are worth a human glance before continuing. The loop halts cleanly with `reason: escalation` when:

| Trigger | Why escalate |
|---------|--------------|
| Task surfaces an architecture decision (new ADR needed) | ADRs are a human call, not autonomy |
| Task touches Tier 2 source-of-truth docs (`reference/01-09.md`) | Source-of-truth changes deserve human review |
| Task adds a dependency or modifies CI config | Supply-chain/build changes — never silent |
| Task fails security validation (`security-boss` flag) | Security findings always get a human eye |
| Task reveals a pre-existing breakage in `main` | Means earlier work was wrongly marked complete — halt to investigate |
| Task's required `scope-dirs` overlap an in-progress sibling task across sessions | Cross-session conflict — already protected by lock, but surface it explicitly |

When escalating, file (or update) a follow-up task with the specific decision needed and the context, then halt the loop. The follow-up sits in the epic until a human resumes it.

## 4. Task-creation rate limiter

- **Per iteration: 5 new tasks.** More means the work was wrongly scoped — halt with `escalation: scope-explosion` instead of filing.
- **Per run: 30 new tasks.** The epic's scope has been rewritten on the fly — halt and let the human re-plan.

The autonomy is for *draining* an epic, not expanding it.

## 5. Spawn budget (`--parallel` only)

`--max-agents` caps a *batch*, not a *run*: the defaults project `3 × 50 = 150` spawns, and a run that exhausts the environment's subagent budget mid-epic leaves a half-drained epic. So the loop counts its spawns and checks headroom **before** each batch.

**At init (Step 1, with `--parallel`), project and report:**

```
Spawn projection:  --max-agents 3 x --max-iter 50 = up to 150 agent spawns
Environment caps:  concurrent=6 (set)  depth=1 (set)  per-session=40 (set)
```

Read each cap from the environment (`echo "${CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS:-unset}"`, same for `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH`); `unset` means the documented default applies (`skills/_shared/model-routing.md`), not that there is no cap.

**Before each batch:**

- Clamp `--max-agents` to a lower concurrency cap, and say so in the halt summary.
- Keep a running `spawned` count and print it in the halt summary.
- Where a per-session total is declared, warn when `spawned + --max-agents` would exceed it and **degrade to serial** (main loop only, keep draining) rather than spawn into a refusal.

**Anti:** a guardrail that triggers only when a per-session variable exists. Report the projection and the `spawned` count whether or not it is set: the point is that the human sees 150 before the run.

## Halt summary format

Every halt — clean or otherwise — prints a single block:

```
Run-epic halted.
  Epic:           E37
  Reason:         epic-empty | --max-iter | consecutive-failure | escalation:<gate> | waiting-on-merge
  Iterations:     14 / 50
  Completed:      11
  PRs opened:     11
  New tasks:      6
  Agents spawned: 27 / 150 projected (--parallel runs only)
  Epic close:     simplify done, adversarial 14 rules — 13 held, 1 broken → T320
  Failed:         3 (T315, T316, T317 — see below)
  Open tasks:     T314, T318, T319 (pending deps)
  Waiting on you: PR #12 waits for you to merge: tier 3 (CI workflow): a person merges. Go-ahead (run it with ! or in your terminal, and the build merges it once its checks pass): python3 .claude/scripts/forge/forge.py go-ahead 12 <head sha>. Merge command: gh pr merge 12 --squash --match-head-commit <head sha>
  Next:           [specific suggestion]
```

`Waiting on you` lists every open PR at tier 3, refused by `forge merge` for a person, or refused for a reason the loop could not fix, one `waits for you` line each, as the loop announced it, or `none`.

If `Failed > 0`, list each failure with a one-line summary (the verification message, the PR error, the classification ambiguity). The user should be able to scan the halt block and immediately know what's salvageable and what isn't.
