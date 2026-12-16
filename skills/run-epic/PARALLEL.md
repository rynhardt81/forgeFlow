# Run-Epic Parallel Mode

`--parallel` makes the loop spawn background agents for non-conflicting ready tasks while the main loop drives the primary task. Spawning is plain Task-tool worktree dispatch — no separate dispatch infrastructure.

## Per-iteration shape

1. **Reap finished agents first.** Integrate results from agents spawned in prior iterations: their `pr_pending` flips, the follow-up tasks they filed, lock release. A failed agent run ticks the consecutive-failure counter.
2. **Select the batch with the CLI, not by eye:** `python3 .claude/scripts/forge/forge.py task batch --epic <E##> --max-agents <n> --json`. In parallel mode this replaces the loop's Pick step: `primary` is the main loop's task, `parallel` the tasks to spawn, `held` each skipped task with its reason; `primary` null with tasks held → halt with reason `waiting-on-merge`. It is stricter than the serial queue, and each rule is tested (`tests/forge/test_parallel_batch.py`):
   - **A dependency counts only once it is `completed` (merged).** The serial queue releases it at `pr_pending`, but a worktree starts from the default branch, so a dependant spawned then builds without its dependency's code.
   - **Scope-disjoint:** declared `scope-dirs`/`scope-files` overlap neither the primary nor each other; a task with no declared scope stays in the main loop, and an unscoped primary runs alone.
   - **One migration task per batch:** two tasks whose scope touches a migrations folder never run together, because parallel migrations collide on name and order.
3. **Cap** the batch at `--max-agents` (default 3), clamped to the environment's concurrency cap when that is lower (pass the clamped value to `task batch`). The cap is a ceiling, not a target. Check spawn-budget headroom first — guardrails §5 (see the Index in SKILL.md); `--max-agents` bounds the batch, not the run.
4. **Spawn each** as a background agent in an isolated worktree:

   ```
   Task tool:
   - subagent_type: "general-purpose", no model: every build ticket runs at
     the session model and effort. No down-routing to worker-e1/worker-e2 by
     default: a cheaper tier is used only where model-routing.local.md records
     a measured run showing it does as well on this project's tickets
     (skills/_shared/model-routing.md → Parallel build tickets). State the
     route you used.
   - description: "T### : <task name>"
   - isolation: "worktree"
   - run_in_background: true
   - prompt: the autonomy block verbatim (a background agent in a worktree
     is at least as unattended as the loop that spawned it — without it the
     agent ends its turn describing what it would do next, and the parent
     reaps a worktree with no commits) + task body + scope declaration + the
     matching discipline (bug/feature/refactor, same inline rules as the main loop)
     + skills/_shared/implementer-rules.md
     + the epic's session ID + instruction to follow Background Agent
     Checkpoint Discipline (ALGORITHM v1.2.0) and finish via Skill("create-pr")
   - report: the session's feedback level + report back in the four fields
     of skills/_shared/report-format.md (evidence pointer required in Result
     at every level — the parent must ground-truth the claim per
     rules/agent-verification.md)
   ```

   Then `forge task lock <T###> --session <session-id>-agent-<n>` so the registry shows who owns what.
5. **Main loop continues** with the primary task using the standard per-iteration body (see the Index in SKILL.md).

## Checkpoint Discipline (binding for every spawned agent)

Per `ALGORITHM/v1.2.0.md` — background agents have no commit safety net; the git history is the only truthful record:

- Gate D fires on entry: commit `wip(checkpoint): observe start` before any tool action; periodic `wip:` checkpoints every ~5 min / ~10 tool actions; checkpoint before long operations.
- The parent reads progress via `python3 .claude/scripts/forge/forge.py agent heartbeat <branch> [--json]` — never the agent's transcript (context overflow). Heartbeat over commit log is the contract.
- No-commit-no-reap: cleanup refuses to delete a dirty worktree; forced cleanup promotes state to `wip(reaped): ...` first.
- Before signalling completion, the agent's `git status --porcelain` must be empty.

## Reaping and integration

At the start of every iteration the parent scans:

```bash
forge task ls --epic <E##> --status pr_pending --json          # completed agents
forge task ls --epic <E##> --locked-by <session-id>-agent-* --json  # still running / stalled
```

plus the heartbeat per active agent branch. Completed → integrate (their auto-filed follow-ups already sit in the same epic). Failed or stalled-past-heartbeat → tick the consecutive-failure counter, release the lock, do not retry automatically. **Stalled** has a deadline: no new commit or heartbeat for 20 minutes → stop the agent (`TaskStop`) and count it failed; never end a turn waiting on it (`_shared/implementer-rules.md` §6). Where a measured override did down-route the failed agent, the task re-enters the ready set flagged to run at the session model on its next pick — the counter still ticks, and a session-model failure is final.

## Merge conflict: rebase and re-run

Parallel branches land one after another, so a later one can conflict with, or silently break against, an earlier merge. When a PR from a parallel branch conflicts at merge time (or its base has moved since its last green run): rebase the branch onto the current default branch, resolve the conflict, and **re-run the full suite on the rebased head** before it merges. The force push of the rebased branch is the owner's (T1024: the push gate denies a hand-written force push and `forge restack` handles only stacks after a merge): announce it with the branch and its old head, and wait. A green run from before the rebase never counts. A rebase that changes code the reviewers saw gets the fix-diff re-review (the loop's Review step). Each step is its own Bash call.

## When to use / when to skip

**Use** when the epic has many small scope-disjoint tasks with clean `scope-dirs` declarations (isolated bug fixes, parallel CRUD endpoints, per-component UI work) and you're running unattended.

**Skip** when tasks make cross-cutting changes (shared interfaces, refactor cascades), when most tasks lack scope declarations (selection yields nothing), or when early-stage architecture wants a single brain in the room.

## Guardrail interactions

The guardrail caps (see the Index in SKILL.md) apply with these clarifications:

- **`--max-iter`** counts main-loop iterations, not agent spawns. Agent spawns are counted separately against the spawn budget (§5) — `--max-agents x --max-iter` is the projection, and it is reported at init and in the halt summary.
- **Consecutive-failure counter** ticks on either a main-loop failure or an agent failure; three across the run → halt.
- **Auto-file rate limit:** the 5/iteration cap is per-agent; the 30/run cap is total across all agents.
- **Escalation gates** trigger from any agent — an agent hitting one halts the entire run, not just itself; the parent reaps it, surfaces the escalation, and stops.
