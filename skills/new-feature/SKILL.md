---
name: new-feature
description: Builds a new feature in this conversation — scope it, plan it (plan mode for anything beyond one domain), build test-first, verify, then hand off to /create-pr. Use when the user wants to add a feature or capability. NOT FOR draining a forge-registry epic (use /run-epic).
---

# New Feature

Plan → build test-first → verify → `/create-pr`. Everything runs inline in this conversation; the only subagents are the two reviewers `/create-pr` starts (`_shared/orchestrated-development.md` → the three questions).

## Index

| File | Read when… |
|---|---|
| `_shared/implementer-rules.md` | Before writing code — look before writing, test red first, prove the rule tests fail, timeouts |
| `_shared/domain-docs.md` | Step 1 — name things in the glossary's terms, flag ADR conflicts |
| `_shared/task-triage.md` | A finding you will not fix in this change |

## Step 1: Scope and plan

1. Infer scope — **small**: one domain, 1–3 files, no schema or API change; **medium**: crosses one boundary (UI↔API or API↔data) or adds API surface; **large**: two or more boundaries, schema, or auth/payments. When in doubt, pick the larger.
2. Open design decisions → `/grilling` first (`/prototype` when only something runnable can settle one).
3. Medium or large → write the plan in plan mode (`/plan`): vertical slices, each with the check that proves it (which test, which command). Small → state the plan in two or three lines.
4. Present scope + plan; get one approval before building.

## Step 2: Build

Follow `/tdd` and `_shared/implementer-rules.md` slice by slice: failing test, code, green. Run typecheck and the touched test file often. A significant refactor that surfaces goes to `/refactor`.

## Step 3: Verify

Run the full suite once, plus typecheck and lint, and print the output. UI or user flows → drive the real app with `/run`. Every check the plan named must pass; no "should work".

## Step 4: Ship

Commit only the files this feature changed, then `Skill("create-pr")`: it runs the checks, the two-axis review and the PR. Never raw `gh pr create`. If the user asked for no PR, say so and stop.

---

**Project-specific overrides:** if `SKILL.local.md` exists in this directory, read it — it is consumer-owned, survives framework refresh, and **wins on conflict**. A sidecar that relaxes a gate defined above must state how to prove the gate is wrong in that case. Doctrine: `rules/framework-vs-project-root.md`.
