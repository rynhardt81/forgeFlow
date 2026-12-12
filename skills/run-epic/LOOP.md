# Run-Epic Loop Body

One iteration of the loop = one task taken from `ready` to `complete` (or `pr_pending` on `--no-pr`).

## Pick

```bash
python3 .claude/scripts/forge/forge.py task ls --epic <E##> --ready --json \
  | jq -r '[.[] | select((.category // "") | startswith("decision:") | not)][0].id'
```

Highest-priority ready task wins; tie-break lowest ID (oldest first). `null` → no ready tasks → exit the loop.

**Decision tickets are skipped.** A task whose category starts with `decision:` is a `/compass` ticket — a question to resolve with a human, not work to build — so the loop never picks it, even in an epic that mixes both.

`task ls` orders by (epic priority, task priority, id), so `.[0]` is genuinely the
highest-priority task — do not re-sort in the loop.

**Backlog epics.** Tasks in a `backlog` epic are excluded from every unscoped
queue view, so the loop never picks up deferred work incidentally. Naming a
backlog epic directly (`--epic E99`) is an explicit request and IS honoured —
but the intended path is to promote it first (`forge epic status E99
in_progress`), which is the decision to spend a cycle on hardening. Never add
`--all` here to "see more work": that is precisely the failure the backlog
exists to prevent. See `skills/_shared/task-triage.md`.

## Lock

```bash
python3 .claude/scripts/forge/forge.py task lock <T###> --session <session-id>
```

Lock conflict (another session holds overlapping `scope-dirs`) → skip and pick the next ready task. Three consecutive lock conflicts on different tasks → halt with `escalation: lock-conflict`.

## Classify

Read the task body (`forge task show <T###> --json | jq -r '.file'`). If its Notes carry an `Intent: intent/<slug>.md` line, read that file too — its **Proposed outcome** is the done-criterion this task inherits and its **Constraints** bind the implementation; a task ISA that contradicts the intent is a finding, not a tie-break. Classify as **bug**, **feature**, or **refactor** from the task name and first paragraph — this is native judgment, not keyword matching. If genuinely ambiguous, surface a single ask ("T### classifies ambiguously — treat as bug | feature | refactor?") and cache the answer for similar cases this run.

## Execute

**Orchestrated (the Step 1.6 answer was yes, the default):** do not implement here. Dispatch the task to an implementer subagent and run the task review and fix loop per `_shared/orchestrated-development.md`, handing the implementer the matching discipline file below. The orchestrator still verifies, files follow-ups and runs the PR step.

**Inline (answer was no):** follow the matching discipline **inline**, in this context, plus `_shared/implementer-rules.md`:

- `bug` → `skills/fix-bug/SKILL.md`
- `feature` → `skills/new-feature/SKILL.md` (follow its Index to the phase guide)
- `refactor` → `skills/refactor/SKILL.md`

Inline means: read the discipline file and follow its phases here — do not invoke the skill via `Skill(...)`. Spawning a sub-skill loses the epic-level context (queued tasks, files touched in earlier iterations, follow-ups already filed). The loop is the orchestrator; the discipline files are how-to guides. The skills' user-confirmation stops are replaced by this loop's guardrails — that's the autonomy trade the user accepted by invoking `/run-epic`.

## Verify

Per `ALGORITHM/LATEST` (v1.2.0): every ISC/criterion for the task flips `[x]` only with tool-verified evidence in the same block. Forbidden language: "should work", "looks fine", "tests pass" without the actual output.

Verification failure → the iteration is a failure; see the circuit breaker (Index in SKILL.md).

## File follow-ups

New work discovered (bug found mid-fix, missing prerequisite, oversized sub-task) → file it without stopping to ask — current epic or E99 per the triage rule — and log one `+ Filed` line for each. Rules and shapes: the auto-file guide (see the Index in SKILL.md).

## PR

Unless `--no-pr`: invoke `Skill("create-pr")`. It runs its own pre-flight gates; on success it flips the task to `pr_pending` via `forge task pr <T###>`. If PR creation fails, the iteration fails — do not move on with uncommitted work. Completion happens externally on merge.

## Complete (only on `--no-pr`)

```bash
python3 .claude/scripts/forge/forge.py task complete <T###>
```

This unblocks downstream tasks (`pending → ready`); the next iteration picks one up.

## Iteration end

Increment the counter. Loop back to **Pick**.
