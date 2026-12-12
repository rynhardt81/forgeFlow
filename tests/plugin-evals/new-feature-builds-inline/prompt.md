---
description: /new-feature builds a small change inline — no implementer subagent (the three-question rule).
tags: [core, delta]
max_turns: 25
timeout_seconds: 420
allowed_tools: [Read, Glob, Grep, Skill, Agent]
---

Add a feature: a `slugify(text)` function in a new file `slug.py` (lowercase, spaces become hyphens, drop anything that is not a-z, 0-9 or a hyphen), with a pytest test for it. Build it now and run the test. Do not open a pull request.
