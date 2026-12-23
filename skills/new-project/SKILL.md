---
name: new-project
description: The one planning entry point — grill the idea, write one spec, slice it into short tickets in the forge registry. For a new project, an existing codebase (--current), or a new area or change request in a running project (--change). Use when starting a project, adopting the framework, or planning work bigger than one task. NOT for a single small change (/new-feature) or upgrading framework versions (/migrate).
hooks:
  PostToolUse:
    - matcher: "Write"
      hooks:
        - type: command
          command: "python3 $CLAUDE_PROJECT_DIR/.claude/hooks/validators/skills/new_project_prd.py"
metadata:
  credits:
    - source: mattpocock/skills
      skills: [to-spec, to-tickets]
      license: MIT
---

# New Project

Idea (or existing code, or a change request) → grilling → one spec → short tickets in the forge registry, ready for `/run-epic`. Keep Phases 2–4 in **one unbroken context window**: do not compact or clear until the tickets are filed.

Flow: Setup → Discovery (grilling) → Spec → **CONFIRM #1** → Tickets → **CONFIRM #2** → file → summary.

## Index

| File or section | Read when… |
|-----------------|------------|
| `DOCS.md` | Phase 2 — discovery and stateful-policy checklists; Phase 3 — what the spec must carry |
| `SEEDING.md` | Phase 4 — breakdown table, registry skeleton, `epic add` / `task add`, ticket body, recovery |
| `_shared/domain-docs.md` | Phase 2 — name things in the glossary's terms |
| See Also (bottom) | Templates this one writes from |

## Modes

```
/new-project "project description"   # greenfield — grill the user
/new-project --current               # existing codebase — read the code first, confirm findings, grill only what it can't answer
/new-project --change "<problem>"    # a new area or change request in a running project → docs/specs/<slug>.md + an epic
```

A change request from someone else (a product owner, a client): CONFIRM #1 on the spec is their acceptance; record who accepted it in the spec.

## Confirmation Points (exactly two)

1. **After Discovery + spec** — the user reviews the spec before tickets are cut. This stop is also `/grilling`'s closing "shared understanding" confirmation: when the frontier is empty, draft the spec and confirm both at once (one stop, not two).
2. **Before filing** — the user reviews the ticket breakdown before the registry is written.

No other checkpoints.

## Phase 1 — Setup

1. Verify the framework is installed (`.claude/scripts/forge/forge.py`). If not, stop and point at `install.sh`.
2. Placeholder `CLAUDE.md` → populate from `templates/CLAUDE.template.md`: pointers and the commands that verify work, each run once to record its healthy output. A command you could not run stays a bracketed placeholder.
3. **Definition of done:** set the Stop hook's checks from those commands — `git config forge.check.typecheck "<cmd>"`, `forge.check.lint "<cmd>"`, `forge.check.test "<runner> {files}"` (fast commands only; leave unset what the stack lacks).
4. `git init` + initial commit if not already a repo. On GitHub, copy `.claude/templates/ci.yml` to `.github/workflows/ci.yml`: fill its Checks step with the stack's install, lint, typecheck and test commands and set `SRC_DIRS` to the real source roots. Keep it one workflow with one job, pull requests into main plus `workflow_dispatch` (every extra job or run on main costs Actions minutes).

Existing spec or populated registry → report what exists and offer to resume from the first gap.

## Phase 2 — Discovery (grilling)

Run the `/grilling` interview (`skills/grilling/SKILL.md`) before any spec text exists: walk the design tree with the user, every question carrying your **recommended answer** so a "yes" settles it. Finding facts in the code is your job, never the user's.

The tree always includes the discovery checklist (DOCS.md), plus:

- **Privacy** — ask verbatim: *"Does this handle personal data, children's data, or health data?"* → if yes, `rules/privacy.md` binds all later work on this project; record the answer in the spec and create `.claude/reference/03-security-auth-and-access.md` with its data inventory.
- **Damage-control** (T1055) — ask which kinds of command run without asking, one category at a time, with this recommended answer: reading files (the framework's own `.claude/` included), writing inside the project, tests and type checks, the project's own tools (its package runner and scripts, its local database CLI, docker for its own stack) and read-only git run; network calls ask. Destructive commands (deletes, force pushes, writes outside the project, secrets) always ask or block: they are not a choice. Record the answers in the spec. To apply them, the owner runs `python3 .claude/scripts/forge/forge.py damage-control categories --set read=allow …` (or `--recommended`) in their own terminal: letting a category run needs a typed `yes` there, so the agent cannot run it. The installer makes the same offer when run from a terminal. A refresh keeps the choice.
- **The stateful-policy checklist** (DOCS.md) — for every stateful thing (records, settings, periods, accounts, statuses), one question per item. Never settle these silently: a policy chosen by default is how holes ship.

Capture explicit non-goals. Done when the grilling frontier is empty; its confirmation happens at CONFIRM #1.

## Phase 3 — Spec

Write `docs/prd.md` (or `docs/specs/<slug>.md` under `--change`) from `templates/prd.md`: synthesise what the grilling settled — do not re-interview. Every policy answer becomes a rule in **Rules and anti-criteria**; Each rule lives in one place. The database guards the data itself: foreign keys on, `CHECK` and `NOT NULL`, and posted or finalised records immutable. It does not repeat business rules (limits, sequences, state transitions, lock dates); those live once in code. Say what the database guarantee assumes (e.g. the app's own connection settings), so reviewers know where it ends. Agree the **test seams** with the user: prefer existing ones, the highest possible, as few as possible.

Seed only what is used: the glossary and ADRs are created lazily by `/domain-modeling` (an ADR only when a decision is hard to reverse, surprising and a real trade-off). Do not populate the `reference/` templates up front.

**CONFIRM #1:** present the spec summary (problem, rules, seams, out of scope); the user approves or amends.

## Phase 4 — Tickets

Slice the spec into **tracer-bullet tickets**:

- Each cuts a narrow but complete path through every layer (schema, API, UI, tests) — vertical, not one layer.
- Each is demoable or verifiable on its own, and sized for one fresh context window.
- Prefactoring that makes the work easier goes first. A wide mechanical refactor goes expand → migrate in batches → contract.
- Each declares its **blocking edges** (`--deps`); open questions become a blocking spike ticket, never a silent assumption.
- Each ticket body is short (`templates/task.md`): what to build, end to end, from the user's view; acceptance criteria; the **checks** that decide pass/fail (which test, which command); anti-criteria for its rules. **No file paths or code** — they go stale. The registry holds the state.

**CONFIRM #2:** present the breakdown (SEEDING.md table: title, blocked by, what it delivers) and ask: granularity right? edges right? merge or split anything? Iterate until approved. Then file through the CLI in dependency order (SEEDING.md): registry skeleton → `forge epic add` → `forge task add` per ticket → fill each body. Never hand-edit the registry. Verify: `forge task ls --ready` is non-empty and every task file exists.

## Phase 5 — Summary

Commit everything (`chore: plan <name> — spec, tickets`) on the first ticket's branch (`git checkout -b feature/<T###>-<slug>`), not main and not a branch of its own, and leave it checked out: build the first ticket on it, so the plan rides that ticket's PR and the owner merges once. A plan PR alone touches `.claude/` or `.github/`, which is tier 3, a second owner gate before the first ticket (T1022). Then print: spec path, epics and tickets (ready count), rules count, the Stop-hook checks set, and **Next:** `/run-epic E01`.

When the build will run unattended, offer independent acceptance first: before `/run-epic`, open a separate session outside this repo and run `/acceptance-judge write` — it writes hidden pass/fail scenarios from the spec's requirements, which the build never sees and which are judged after it says done.

## Key Rules

- **One task system.** The forge registry is the only tracker.
- **One planning entry point.** Grilling → spec → tickets, here.

## See Also

`templates/prd.md` (spec), `templates/task.md` (ticket), `templates/CLAUDE.template.md`, `/grilling`, `/domain-modeling`, `/run-epic`.

<!-- Spec and ticket shape (to-spec, to-tickets: tracer bullets, blocking edges, the breakdown quiz, no file paths) adapted from mattpocock/skills (MIT) — see THIRD-PARTY-NOTICES.md -->

---

**Project-specific overrides:** if `SKILL.local.md` exists in this directory, read it — it is consumer-owned, survives framework refresh, and **wins on conflict**. A sidecar that relaxes a gate defined above must state how to prove the gate is wrong in that case. Doctrine: `rules/framework-vs-project-root.md`.
