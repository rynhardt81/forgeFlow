# Implementer rules

> Read before writing code for a task — by the implementer subagent under orchestrated development, by the main loop when it implements inline, and by every `--parallel` worktree agent. Short on purpose: each rule closed a defect class a head-to-head trial (Dec 2026) found surviving review.

## 1. Look before writing

Before adding a helper, type, validator, constant table or parsing/formatting function, **search the source tree for one that already does it** (`rg` over `src/`, or the project's source roots, for the name, the concept and the shape). Reuse it. If one nearly fits, extend it, or extract the shared shape and call it from both sites — never copy it into a second file. A duplicated helper is a `MUST-FIX` at review (`create-pr/TWO-AXIS.md` → DRY) and a red CI duplication check (`templates/duplication-check.yml`), so copying only moves the work later.

## 2. Test first, red first

Write each test before the code it covers and **run it to watch it fail** for the expected reason before implementing. A test you never saw fail proves nothing. Work in vertical slices: one test → the code that passes it → the next test (`/tdd`).

## 3. Prove the rule tests fail

For every **money, security or data-integrity rule** the task adds (a balance must reconcile, a posted record is immutable, a role cannot reach a route, a lock date only moves forward), **commit first**, then break the code **once on purpose** — invert the check, drop the constraint, skip the guard — run the tests, and confirm at least one fails. Undo the mutation by reverting that one edit (never `git checkout --` on a dirty tree, which also eats uncommitted work), then confirm green and `git diff` empty. Report each one as `rule → mutation → failing test name`. No test fails → the rule is untested: write the test that does, and repeat.

## 4. Fewer, stronger tests

Prefer one **table-driven** or **exhaustive** test over many near-copies: a table of `(input, expected)` cases through one assertion, or a loop over a whole bounded domain (every cent from 1 to 100000) when the domain is small enough to run. Near-copy tests inflate the count without pinning more behaviour. Count is not the measure; tests that pin a rule and are proven to fail are.

## 5. Keep integrity in the database

Where the stack has a database, enforce invariants there as well as in code: foreign keys on, `CHECK` constraints for ranges and enums, `NOT NULL` where the domain demands it, triggers for immutability of posted or finalised records. Code paths change; constraints hold for every writer.
