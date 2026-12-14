# Claude Forge Skills

One directory per skill. Each skill's `SKILL.md` is its entry point: frontmatter (the description drives triggering), the core steps and gates, and an `## Index` that routes to the skill's bundled files. Layout rules: `_shared/skill-authoring.md`. **`skills-manifest.json` is the canonical machine-readable roster** — this README is a human index only. If they disagree, fix the manifest first, then this table.

## What to run when

Route by the first matching row; a skill that hands off to the next one (new-feature → create-pr) does so itself.

| Request shape | Run |
|---|---|
| A new product or a big new area: decide what to build | `/new-project` (grilling → spec → tickets) |
| A change someone else must accept, or that needs several tickets | `/new-project --change "<problem>"` (spec → owner confirms → tickets) |
| A plan that needs sharpening before anyone builds it | `/grilling` |
| Independent acceptance of an unattended build (hidden scenarios before kickoff, judged after done) | `/acceptance-judge` in a separate session |
| Ready tasks in an epic | `/run-epic E##` |
| Small, clear change with the engineer at the terminal | `/new-feature`, `/fix-bug` or `/refactor` |
| Any test-first work | `/tdd` |
| A bug, in development or live in production | `/fix-bug` |
| CI red | `/diagnose-ci`; before pushing, `/preflight-ci` |
| Ship | `/create-pr`, then the user types `/steward`, then `/release` |
| Learned something the team needs next session | `/remember` |
| Memory has grown expensive | `/remember prune` |
| Codebase hard to navigate or test | `/improve-codebase-architecture` |

## Daily spine

| Skill | Purpose |
|-------|---------|
| `/reflect` | Session continuity — resume, status, handoff, unlock |
| `/create-pr` | PR creation with pre-flight review gate + review-feedback loop |
| `/steward` | Not a Forge command — repo instructions Claude Code's built-in `/steward` / `/ship` PR watch reads (triage buckets, checks, what to hand back) |
| `/run-epic` | Autonomously drain one epic with guardrails (caps, 3-failure halt) |
| `/fix-bug` | Reproduce → root-cause → fix → verify |
| `/new-feature` | Plan → `/tdd` → verify → `/create-pr`, inline |

## Project lifecycle

| Skill | Purpose |
|-------|---------|
| `/new-project` | The one planning entry: grilling → spec → short tickets (new project, `--current`, `--change`) |
| `/migrate` | Onboard an existing project / upgrade framework versions |
| `/refactor` | Risk-scaled refactoring with behavior verification |
| `/release` | Version + changelog + tag, with release-safety checklist |
| `/build` | Stack-aware production build routing |

## CI economics

| Skill | Purpose |
|-------|---------|
| `/preflight-ci` | Mirror GitHub Actions locally before push; pre-push hook |
| `/diagnose-ci` | Diagnose a failed Actions run locally instead of retry-pushing |

## Quality & judgment

| Skill | Purpose |
|-------|---------|
| `/improve-codebase-architecture` | Survey for deepening opportunities → visual HTML report with before/after diagrams → grill the one you pick |
| `/codebase-design` | Deep-module vocabulary (module, interface, depth, seam, adapter, leverage, locality), deepening and design-it-twice |
| `/tdd` | Test-first red → green loop, seams, anti-patterns incl. mock drift — available before any test file is open |
| `/acceptance-judge` | Hidden acceptance scenarios written by a separate session before kickoff; judged after done with its own client and SQL; defects back symptom-only |
| `/grilling` | Relentless design-tree interview in rounds, recommended answer per question (`--docs` also maintains the glossary + ADRs) |
| `/ISA` | Opt-in separate verification trail for a hard-floor task or a project (tickets carry their own criteria by default) |
| `/security-audit` | Business-logic security pass (IDOR, race, state bypass) + secrets scan |
| `/audit-code-map` | (Re)generate `docs/code-map.md` + JSON for the MCP server |

## Knowledge & context

| Skill | Purpose |
|-------|---------|
| `/remember` | Manual knowledge capture → `docs/project-memory/` |
| `/domain-modeling` | Sharpen the domain language: challenge terms, write `GLOSSARY.md` inline, offer ADRs only when they earn one |
| `/refresh-project-context` | Sync CLAUDE.md + project docs with reality |

## Design

| Skill | Purpose |
|-------|---------|
| `/prototype` | Throwaway code that answers one design question — logic demo (one HTML file) or UI variants (`?variant=` + switcher) |
| `/frontend-design` | Design direction (defers to native plugin when present) |

## Human-only steps

| Skill | Purpose |
|-------|---------|
| `/wizard` | Generate a bash walkthrough for steps only a human can do (dashboards, DNS, secrets, cutovers) |

## Security hardening

| Skill | Purpose |
|-------|---------|
| `/damage-control` | Install defense-in-depth blocking hooks (the framework's one blocking security layer) |

## Shared infrastructure

- `_shared/continuity-preservation.md` — what a handoff/continuation artifact must preserve across a context boundary, used by `/reflect handoff`, `/reflect resume`, and `templates/session.md`
- `_shared/skill-authoring.md` — how a skill is laid out (router `SKILL.md` + `## Index`, budgets, one-level references); enforced by `tests/wiring/test_skill_structure.py`

## Removed in v4

`implement-features` (duplicate task system — use the forge registry + `/run-epic`), `pdf` (native Read handles PDFs), `permissions` (native `/permissions`), `post-implementation-check` (folded into `/create-pr` Step 3.7), `/visualize` slash-skill and the `forge dashboard` (removed 2026-12). Vendored `frontend-design` course replaced by a routing card.
