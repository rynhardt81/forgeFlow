---
name: vet-idea
description: Vets an idea, decision, or plan BEFORE it is built. Five adversarial advisors run as independent subagents, then a chairman synthesis emits a halt-capable GO / NO-GO / RECONSIDER verdict with a minority report. Advisory and non-mutating — outputs a report, never writes task state. Use when an idea, feature, or costly hard-to-reverse decision is of uncertain worth and the question is whether to build it at all. NOT FOR settled work (bug fixes, approved features) or for shaping how to build it (the ISA Interview workflow).
allowed-tools: Read, Glob, Grep, Bash, Write, TodoWrite, Task
---

# vet-idea Workflow

Decides *whether* an idea is worth building, before time or money is spent. Input: an idea, decision or plan (optionally an ISA or design doc). Output: a council report ending in **GO / NO-GO / RECONSIDER** plus a minority report. Mutates nothing.

## Index

| File or section | Read when… |
|---|---|
| When to use | Deciding whether this skill applies |
| Invocation | Choosing flags |
| Steps 1–4 | Running the council and writing the verdict |
| Anti-criteria | Checking the run stayed advisory and non-averaging |
| `_shared/model-routing.md` | Dispatching the advisors |

**Not the ISA Interview** (that settles *how* to shape the work) and **not the Algorithm premortem** (failure modes after the decision to build). This is the *whether* gate, run before either.

## When to use

- A new product, feature or project of uncertain worth, before scaffolding its ISA.
- A costly or hard-to-reverse decision: an architecture bet, a dependency you can't easily drop, weeks of direction.
- When you catch yourself rationalising an exciting idea without saying what would make it a bad call.

**Not** for settled work (bug fixes, refactors, approved features) or trivial reversible (E1) work.

## Invocation

```
/vet-idea "<the idea or decision, stated plainly>"
/vet-idea "<idea>" --isa <path>     # ground the council in an existing ISA / design doc
/vet-idea "<idea>" --roles 7        # add the 3 optional roles (default 5)
/vet-idea "<idea>" --output PATH    # default: memories/vet-idea-{slug}-{date}.md
```

**User-driven, never automatic.** It runs when the user asks whether something is worth building or types `/vet-idea`. The Algorithm may mention it at OBSERVE but never runs it unprompted.

## Step 1: Frame the idea

Restate the idea as one concrete sentence the council can attack ("a dashboard" → "a read-only local HTTP dashboard for the task registry, for solo use"), plus one line on what building the wrong thing costs. With `--isa`, read its Goal, Constraints and Out-of-Scope first.

## Step 2: Five independent advisors

Dispatch every role **in one message, one subagent each**, so no role sees another's take: independence comes from separate contexts, not from one model playing five parts. Route per `_shared/model-routing.md`: critique of a stated idea is E2 work (`worker-e2`); an idea in a hard-floor domain (auth, money, personal data) goes to `general-purpose` at the session model. Each gets the framed idea, the stakes line, any ISA path, its mandate and its forbidden move, and returns 2–4 sharp sentences.

| Role | Mandate | Forbidden move |
|------|---------|----------------|
| **Contrarian** | The strongest case *against* building this. | Validating any part of the idea. |
| **First-Principles** | Strip it to its base premise and rebuild; may conclude it solves the wrong problem. | Accepting the original framing. |
| **Outsider** | The naive questions; what's obvious to you but opaque to everyone else. | Assuming insider context or jargon. |
| **Executor** | The concrete first steps and real costs — "what do you do Monday morning?" | Staying abstract. |
| **Expansionist** | The upside everyone else misses — adjacent wins, the bigger version. | Cataloguing risks. |

`--roles 7` adds **Strategist** (market, ROI, timing), **Scientist** (base rates, evidence) and **Humanist** (people, second-order effects), each with one concrete prohibition.

## Step 3: Chairman synthesis

The main loop is the chairman: it did not write any take. First set the takes against each other — name each point where two roles contradict and say which holds and why; unresolved disagreement is signal, not noise. Then emit one decisive verdict, never an average:

```markdown
## Verdict: GO | NO-GO | RECONSIDER   (confidence: low | medium | high)

**Strongest case for:** <the best reason to build it>
**Primary objection:** <the most serious reason not to>
**Named risks:** 1. <risk> — <why it matters> 2. … 3. …
**Next steps (if GO or RECONSIDER):** 1. <concrete first action> 2. …
**Minority report:** <the strongest dissent, in full; the chairman may side with it>
```

**GO** — build it; scaffold the ISA. **NO-GO** — not worth it as framed; **halt**. **RECONSIDER** — merit, but a load-bearing assumption is unresolved; validate or reframe, then re-vet. One coarse confidence band only: a multi-axis score is false precision.

## Step 4: Write the report and surface

Write the role takes, the contradictions and the verdict to the report path. Print one paragraph: verdict, primary objection, next step. Then stop.

Inside an Algorithm flow, record the verdict in the ISA `## Decisions` and seed the named risks as candidate `Anti:` ISCs. **A NO-GO halts the run** ("plan means stop", `ALGORITHM/v1.2.0.md`) until the user overrides.

## Anti-criteria

- **Anti:** Does NOT auto-fire — user-invoked only.
- **Anti:** Does NOT mutate task state, the registry or governance files — advisory only, like `/audit-rules`.
- **Anti:** Does NOT emit a design plan or a premortem — a *whether* verdict, then stop.
- **Anti:** Does NOT let one context write more than one role's take, or the chairman write any.
- **Anti:** Does NOT average dissent away — the minority report keeps the strongest opposing view.

---

**Project-specific overrides:** if `SKILL.local.md` exists in this directory, read it — it is consumer-owned, survives framework refresh, and **wins on conflict**. A sidecar that relaxes a gate defined above must state how to prove the gate is wrong in that case. Doctrine: `rules/framework-vs-project-root.md`.
