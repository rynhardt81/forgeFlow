# Run-Epic Loop Body

One iteration of the loop = one task taken from `ready` to `complete` (or `pr_pending` on `--no-pr`).

## One command per call

Anything that writes, commits, pushes, merges or opens a PR runs as its own Bash call; files change through the Edit and Write tools, never `sed -i`, a heredoc that writes a file or a script run from a heredoc or `python3 -c`. A commit message goes in `-m` arguments: one quoted message may span lines, or give one `-m` per paragraph (`-m "feat: x" -m "Task: T101"`); never `-m "$(cat <<'EOF' …)"` or `-F -` with a heredoc, which make `/damage-control` ask. Chain only read-only looks (`git status`, `git diff`). **Why:** the harness judges a chained command as a whole, so one writing step makes the whole line ask, and an unattended run has nobody to answer: in the Dec 2026 trial, 11 approval stalls (about 5.75 h) came from command shape alone. Each line of a multi-line block below is its own call. Pinned by `tests/wiring/test_loop_one_command_per_call.py`.

## Pick

```bash
python3 .claude/scripts/forge/forge.py task ls --epic <E##> --ready --json
```

Read the JSON: the first entry whose `category` does not start with `decision:` is the task. (No `jq` pipe: it would need its own allow rule, and an unattended run would stop on it.) Highest-priority ready task wins; tie-break lowest ID (oldest first). No such entry → no ready tasks → exit the loop.

**With `--parallel`, the primary comes from `forge task batch --epic <E##> --max-agents <n> --json` instead**, never from the query above: that query releases a task once its dependency's PR is open, but a parallel batch waits until the dependency is merged. `primary` null with tasks under `held` → nothing can start until a held dependency merges: halt with reason `waiting-on-merge` and list the held tasks in the halt summary.

**Decision tickets are skipped.** A task whose category starts with `decision:` is a legacy decision ticket — a question to resolve with a human, not work to build — so the loop never picks it, even in an epic that mixes both.

`task ls` orders by (epic priority, task priority, id), so `.[0]` is genuinely the
highest-priority task — do not re-sort in the loop.

**Backlog epics** are excluded from unscoped queue views, so deferred work is never picked up by accident. Naming one (`--epic E99`) is honoured, but the intended path is to promote it first (`forge epic status E99 in_progress`). Never add `--all` to "see more work" (`skills/_shared/task-triage.md`).

## Lock

```bash
python3 .claude/scripts/forge/forge.py task lock <T###> --session <session-id>
```

Lock conflict (another session holds overlapping `scope-dirs`) → skip and pick the next ready task. Three consecutive lock conflicts on different tasks → halt with `escalation: lock-conflict`.

## Classify

Read the task body (run `forge task show <T###> --json` on its own and read its `file` field: a `jq` pipe would stall an unattended run). If its Notes carry a legacy `Intent: intent/<slug>.md` line, read that file too — its **Proposed outcome** is the done-criterion this task inherits and its **Constraints** bind the implementation; a task ISA that contradicts the intent is a finding, not a tie-break. Classify as **bug**, **feature**, or **refactor** from the task name and first paragraph — this is native judgment, not keyword matching. If genuinely ambiguous, surface a single ask ("T### classifies ambiguously — treat as bug | feature | refactor?") and cache the answer for similar cases this run.

## Execute

**Inline (the default):** follow the matching discipline here, in this conversation, plus `_shared/implementer-rules.md`:

- `bug` → `skills/fix-bug/SKILL.md`
- `feature` → `skills/new-feature/SKILL.md`
- `refactor` → `skills/refactor/SKILL.md`

Inline means: read the discipline file and follow it here, never `Skill(...)` (a sub-skill loses the epic context). A branch is `feature/`, `fix/` or `chore/<name>`, never another prefix (a refactor is `chore/`): the push gate allows only those (T1027). The skills' user-confirmation stops are replaced by this loop's guardrails — the trade the user accepted by invoking `/run-epic`. Run typecheck and the touched test file often; the full suite once, at the end of the task.

**Orchestrated (only with `--orchestrate`, or when the context is near full):** dispatch the task to one implementer per `_shared/orchestrated-development.md`. The main loop still follows `_shared/implementer-rules.md` §6 for what it waits on (agents, reviews, CI).

## Review

Once per task, the two fresh reviewers (`create-pr/TWO-AXIS.md`), plus the security reviewer only when its triggers hold (`create-pr/GATES.md` → Review set). With a PR, this is `/create-pr` Step 3.7. Under `--no-pr` run the same review set here, before `forge task complete`. Fix every MUST-FIX inline in one pass and commit the fixes on top; one re-review of the fix diff by the axis that raised the finding, and only when the fix changed code (a one-way or merge tier 2–3 change gets its full second pass, GATES.md, recorded in the PR's Pre-flight notes). No further rounds: anything still open after the re-review halts the task as an iteration failure. At most two review dispatches per task (GATES.md); a threat-model widening goes to the user as a spec question.

## Verify

Every check the task file names is run and its **output printed** (the `/goal` evaluator and the reviewer can only judge what is in the conversation). Forbidden language: "should work", "looks fine", "tests pass" without the actual output.

Verification failure → the iteration is a failure; see the circuit breaker (Index in SKILL.md).

## File follow-ups

New work discovered (bug found mid-fix, missing prerequisite, oversized sub-task) → file it without stopping to ask — current epic or E99 per the triage rule — and log one `+ Filed` line for each. Rules and shapes: the auto-file guide (see the Index in SKILL.md).

## PR

Unless `--no-pr`: invoke `Skill("create-pr")`. It runs its own pre-flight gates and opens the PR with `forge pr open`, which flips the task to `pr_pending`. That command is the only way a run opens a PR (T1024): the push gate denies a hand-written `gh pr create`. If PR creation fails, the iteration fails — do not move on with uncommitted work. Without `--auto-merge`, completion happens externally on merge.

**Announce a PR that waits for the owner (T1018).** A PR at merge tier 3 (`forge merge-tier`, run in create-pr Step 3.7) or one `forge merge` refuses for a person is announced the moment it is known, on its own line, before any other work:

```text
PR #<N> waits for you to merge: <reason>. Merge command (in Claude Code type ! before it; in a terminal run it as is): gh pr checks <N> --watch && gh pr merge <N> --squash --match-head-commit <head sha>
```

`forge merge` prints this line itself when it refuses; copy it as printed. **The merge command is the owner's (T1027):** one command, filled in by `forge merge` with the full head GitHub reports, that waits for CI and then merges that head only, by the project's method (`git config forge.mergeMethod`, default `squash`; T1030). The owner types `!` before it in Claude Code, or runs it as is in their own terminal (there a leading `!` would negate the checks and merge on red). Never run it or any `gh pr merge` yourself: the push gate denies it. A go-ahead in chat ("merge it when CI is green") is answered with the waiting line, not a merge. Once the owner has merged it, run `python3 .claude/scripts/forge/forge.py restack <N>` before the next build step (Merge, below). Then, while it is open, end **every turn's summary** with the same line (one per waiting PR) and list each in the halt summary's `Waiting on you:` row. A PR nobody was told about waits unseen while later tasks build on it.

## Merge (only on `--auto-merge`)

The user opted in at Step 1 to merge PRs the merge tier allows, so the next task builds on them. The tier rules are in `create-pr/GATES.md` → Merge tier; this step only applies them:

```bash
gh pr checks "<N>" --watch --fail-fast          # wait for CI; red → the iteration fails (in the background with a §6 check-in: CI can pass 10 minutes)
python3 .claude/scripts/forge/forge.py merge "<N>" --task <T###> --base "<target>"   # the run's closing PR: --closing (the run close)
git checkout "<target>"
git pull --ff-only
```

**Restack is part of the merge (T1024).** `forge merge` runs `forge restack` itself after the merge: it completes the merged ticket (no separate `task complete`), retargets every open PR based on the merged branch to its base *before* deleting that branch (so GitHub does not close them), rebases each and the PRs stacked on it in its worktree, and force-pushes each with a lease on the exact commit origin holds, printing old and new heads and how far each moved from its reviewed head. After a merge the owner made, run `python3 .claude/scripts/forge/forge.py restack <N>`. These commands are the only way a run restacks: the push gate denies a hand-written force push or `git rebase --onto` of a ticket branch, and the forge CLI beside a `cd`. A rebased head needs its review re-recorded before `forge merge` takes it. If one fails (a conflict, a dirty worktree, origin moved), stop and tell the owner. **Tier 3 is never merged by the loop.** `forge merge` decides, not the loop: it recomputes the tier from the PR head's own diff, refuses tier 3, and merges a tier 1 or 2 PR only when every check on the head is green, the PR body's Pre-flight notes record `Review: clean at <head>` (tier 2 also `Second review: clean at <head>`) and no `--proceed-anyway` override (`create-pr/GATES.md` → Merge tier). **A refusal is not a failure to work around.** When `forge merge` says `a person merges` (tier 3, a one-way door, an override), leave the task `pr_pending` — its body already states the tier and asks the owner to merge — announce it at once with the `waits for you to merge` line `forge merge` printed (PR → Announce), repeat it in every turn's summary while it waits, and name it in the halt summary. Any other refusal is the loop's to fix (no `Review: clean at <head>` line: run the review and record it; a red check: fix it and push), then run `forge merge` again; one it cannot fix is announced the same way, with the reason `forge merge` printed in place of a merge command (`PR #<N> waits for you: <reason>`). Never fall back to `gh pr merge`. Those tasks keep the close pending until they merge.

## Complete (only on `--no-pr`)

```bash
python3 .claude/scripts/forge/forge.py task complete <T###>
```

This unblocks downstream tasks (`pending → ready`); the next iteration picks one up.

## Iteration end

Increment the counter. Loop back to **Pick**.
