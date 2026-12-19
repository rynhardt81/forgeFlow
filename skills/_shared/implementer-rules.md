# Implementer rules

> Read before writing code for a task — by the main loop (inline is the default), and by any implementer or `--parallel` worktree agent. Short on purpose: each rule closed a defect class a head-to-head trial (Dec 2026) found surviving review.

## 1. Look before writing

Before adding a helper, type, validator, constant table or parsing/formatting function, **search the source tree for one that already does it** (`rg` over `src/`, or the project's source roots, for the name, the concept and the shape). Reuse it. If one nearly fits, extend it, or extract the shared shape and call it from both sites — never copy it into a second file. A duplicated helper is a `MUST-FIX` at review (`create-pr/TWO-AXIS.md` → DRY) and a red CI duplication check (`templates/ci.yml`), so copying only moves the work later.

## 2. Test first, red first

Write each test before the code it covers and **run it to watch it fail** for the expected reason before implementing. A test you never saw fail proves nothing. Work in vertical slices: one test → the code that passes it → the next test (`/tdd`).

## 3. Prove the rule tests fail

For every **money, security or data-integrity rule** the task adds (a balance must reconcile, a posted record is immutable, a role cannot reach a route, a lock date only moves forward), **commit first**, then break the code **once on purpose** — invert the check, drop the constraint, skip the guard — and confirm at least one test fails. Undo the mutation by reverting that one edit (never `git checkout --` on a dirty tree, which also eats uncommitted work), then confirm green and `git diff` empty. Report each one as `rule → mutation → failing test name`. No test fails → the rule is untested: write the test that does, and repeat.

How to run a mutant: **in the foreground, one mutant at a time, only the one test file that covers the rule, with a hard timeout** — the runner's own flag (`bun test --timeout 5000`, `pytest --timeout 30` with pytest-timeout, `vitest --testTimeout`) plus a wall-clock limit (`timeout 120 <cmd>` where `timeout` exists, and the Bash tool's `timeout`). A mutant that times out counts as **caught**: a loop the change introduced is a failure the suite noticed.

## 4. Fewer, stronger tests

Prefer one **table-driven** or **exhaustive** test over many near-copies: a table of `(input, expected)` cases through one assertion, or a loop over a whole bounded domain (every cent from 1 to 100000) when the domain is small enough to run. Near-copy tests inflate the count without pinning more behaviour. Count is not the measure; tests that pin a rule and are proven to fail are.

## 5. Keep integrity in the database

Where the stack has a database, it guards the data itself: foreign keys on, `CHECK` constraints for ranges and enums, `NOT NULL` where the domain demands it, triggers for immutability of posted or finalised records. Code paths change; constraints hold for every writer. Don't mirror business rules (limits, sequences, state transitions, lock dates) in triggers: they live once, in code. A trial (Dec 2026) found a 290-line trigger layer copying code rules cost more in simplicity and DRY than it bought.

## 6. Every background job has a deadline

Run tests and checks in the foreground unless they may pass the Bash tool's 10-minute limit. When something must run in the background (a dev server, a long build), give it a deadline when you start it. Past the deadline, check whether its output is still growing and whether it is using CPU; if it is stuck, kill it and report it as a failure. Never end a turn "waiting for a notification" on a job nobody will check (an armed check-in counts as checking).

**Check in without being asked (T1032).** A job expected to run more than about 5 minutes (a full suite, a review agent, a CI watch, a Codex review) gets a check-in armed when it starts: a Monitor whose script prints one line every 5 minutes (a shell job's output size or last line; for an agent, just the elapsed time — read its progress yourself) and exits when the job does (30-minute timeout, re-armed on expiry); in `/loop` dynamic mode, a ScheduleWakeup instead. Each Monitor line reaches you, not the owner: turn it into one line for the owner, unasked: what is running, for how long, and its last progress (output size or last line, finished checks, the agent's last step). No progress across two check-ins in a row → say it looks stuck and what you will do now (kill and report it as a failure, or wait to a stated deadline). The owner should never have to ask "is it stuck?".

## 7. Never skip the checks

A hook that blocks you is reporting a real failure: fix the cause or stop and report it. Skipping git hooks (`--no-verify`, `git commit -n`, overriding `core.hooksPath`) is blocked by the `no-verify-guard` PreToolUse hook.

## 8. One command per call

Commit, push, merge and PR commands each run as their own Bash call, files change through Edit/Write, never `sed -i`, a heredoc or a `python3 -`/`python3 -c` script, and a commit message goes in `-m` arguments (a quoted message may span lines; never `$(cat <<'EOF' …)` or `-F -` with a heredoc): the harness judges a chained command as a whole, so an unattended run stalls on an approval nobody answers (`run-epic/LOOP.md` → One command per call).
