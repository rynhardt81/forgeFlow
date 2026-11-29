---
name: steward
description: Repo instructions for Claude Code's built-in PR watch (/steward, and the watch /ship starts) — how a Forge project triages CI failures and review comments, which checks to run before pushing a fix, and what the watch must stop and hand back. Not a separate command; the built-in /steward reads this file during a watch. Use when a /steward or /ship watch is handling a pull request in this repository.
---

# Steward — PR watch rules for a Forge project

Claude Code's bundled `/steward` keeps running; it reads this file from the checkout as instructions (docs: code.claude.com/docs/en/ship-command). The PR itself is opened by `/create-pr`, whose pre-push gates the watch does not repeat.

## Index

| Section | Read when… |
|---------|------------|
| Triage | Every CI failure or review comment |
| Before pushing a fix | Any fix commit |
| Stop and hand back | The finding touches a hard floor |
| Never | Always |

## Triage

Bucket every failure and comment the way `/create-pr review` does: **MUST-FIX** (bug, security, broken test, regression) / **NICE-TO-HAVE** (style, small refactor) / **NO-ACTION**. Ambiguous severity → MUST-FIX.

- MUST-FIX → fix on the **same PR** (never close-and-recreate), commit `fix(review): address review feedback on <topic> (PR #<N>)`.
- NICE-TO-HAVE → apply if cheap; otherwise reply saying it is deferred so the user can file it (`skills/_shared/task-triage.md`).
- Reply through `gh pr comment <N> --body-file <file>` — `Addressed in <sha>:` per finding. Never `--body "…"` with finding or bot text in it.
- If `git config forge.reviewBot` is set, end each reply with that exact line so the bot re-reviews.

## Before pushing a fix

Run the project's test, type and lint commands (from `CLAUDE.md` / `AGENTS.md`). When `.forge/preflight/` exists, also run `python3 .claude/scripts/preflight/preflight.py --project-root .`; exit 3 or 5 means the fix is not ready to push.

## Stop and hand back

Do not fix these in a watch; post one PR comment naming the finding and why it needs the user, then leave it:

- A security finding (it needs a `@security-boss` re-review in the main loop).
- Anything touching a schema migration — never edit an applied migration (`rules/migrations.md`).
- Auth, permissions or money paths beyond the exact line the finding names.
- A fix that would need files outside the PR's existing scope.

## Never

- Merge, enable auto-merge, or mark the PR ready on the user's behalf.
- Change task state (`forge task complete`, `task pr`) — that is the user's step after merge.
- Run `forge.localReview` (Codex et al.) in the watch — it is capped at 3 attended rounds in `/create-pr`.

---

**Project-specific overrides:** if `SKILL.local.md` exists in this directory, read it — it is consumer-owned, survives framework refresh, and **wins on conflict**. A sidecar that relaxes a gate defined above must state how to prove the gate is wrong in that case. Doctrine: `rules/framework-vs-project-root.md`.
