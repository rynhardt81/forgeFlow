# [Project Name]

> [brief description]

Uses the Forge Flow framework (rules load via `@.claude/CLAUDE.md`). This file holds only what Claude cannot work out from the code.

## Stack

- [Language / runtime, framework, data, test runner — terse]

## Verifying your work

_(The commands "no claim without a probe" runs. `/new-project` fills these from the repo, each run once to record its healthy output; keep them current. The fast ones also go in `git config forge.check.typecheck|lint|test` for the Stop hook.)_

- **Typecheck:** `[bunx tsc --noEmit]` — healthy: `[no output]`
- **Lint:** `[bun lint]` — healthy: `[zero warnings]`
- **Single test file:** `[bun test <file>]` — run often
- **Full suite:** `[bun test]` — healthy: `[N pass, 0 fail]`; once per task, at the end; never skip or delete a test to get here

A bug fix starts with a failing test committed before the fix. Paste the output of every check you rely on.

## Feedback level

`medium` _(prose in a finished-work report: `low` | `medium` | `high`; `.claude/skills/_shared/report-format.md`)_

## Session hygiene

`/clear` between unrelated tasks. On `/compact`, keep the active task id, the last verified check outputs and any decision made this session.

## Project-specific rules

_(Invariants that bite repeatedly — "always use the X helper, never bare Y". Pointers, not essays.)_
