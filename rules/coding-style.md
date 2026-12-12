---
paths:
  - "**/*.{ts,tsx,js,jsx,mjs,cjs,py,go,rb,java,kt,cs,php,rs,swift,dart}"
---

# Coding Style Rules

> **Loaded when Claude reads a file matching `paths:` above** — via Read, Write, Edit or a single-file Bash read (`cat`, `head`); not at session start. Binding. Keep it short: opt-in depth belongs in a skill or `reference/`. See CONTRIBUTING.md "The rules budget".

## File Size Limits

| Type | Max Lines | If Exceeded |
|------|-----------|-------------|
| Component | 300 | Split |
| Service | 400 | **Warning only** — see below |
| Utility | 200 | Break into modules |
| Test | 500 | Split by concern |

**The service limit is a warning, not a blocker.** Past 400 lines, say so in the task report and split only along a real seam (a separate concept with its own callers). Never split by copying shared logic into a sibling file: a duplicated helper is a review `MUST-FIX` and fails the CI duplication check, so a long file that keeps one copy beats two short files that each carry one.

When a limit is hit, route through `/refactor` (Structural mode) — the skill picks the cleavage and runs `check_undefined_names.py` to catch slicing-bug regressions before they ship.

## Project-specific extensions

`rules/coding-style.local.md` — survives refresh, wins on conflict.
