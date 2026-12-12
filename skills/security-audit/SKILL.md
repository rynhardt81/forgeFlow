---
name: security-audit
description: Full security audit of a feature or change, on request — the built-in /security-review for the generic vulnerability pass, plus the business-logic walkthrough it misses (IDOR, races, workflow bypass, privilege escalation, price/quantity tampering, invariant breaks). Advisory; real findings become tasks. Use when someone asks for a full security audit of a money, access-control or multi-step-state feature.
disable-model-invocation: true
---

# Security audit

Routine per-change security review is the conditional `security-boss` reviewer in `/create-pr` Step 3.7. This skill is the full audit someone asks for: an existing money, access or multi-step-state feature, or a flow where "the auth looks fine" but the sequence could be abused. Advisory: it never blocks a ship; findings become tasks.

## Index

| File or section | Read when… |
|---|---|
| Steps 1–4 (below) | Every run |
| `_shared/task-triage.md` | Step 4 — security findings are a hard floor |

## Invocation

`/security-audit` (current diff) · `/security-audit T###` (a task's change) · `/security-audit --files <glob>`

## Step 1: Scope

Identify the surfaces that touch **money, access control or multi-step state** (handlers, input parsers, state mutations, external calls). Those are where business-logic flaws live.

## Step 2: Generic pass — built-in `/security-review`

Run Claude Code's built-in `/security-review` over the change (if it cannot be started from here, ask the user to type it). It covers injection, broken auth and access control, XSS, SSRF and the rest; do not restate that list. Secrets: the `security_secrets.py` validator fires on writes; grep the diff for keys, tokens and `.env` content.

## Step 3: Business-logic walkthrough (the part `/security-review` misses)

For each surface, walk these — each is a flaw where every request is valid but the logic is exploitable:

- **IDOR / object-level:** can a user act on another user's object by changing an ID?
- **Race / TOCTOU:** can two concurrent requests both pass a check that should pass once (double-spend, coupon reuse, negative balance)?
- **Workflow bypass:** can a step be skipped or replayed out of order ("shipped" without "paid", a one-time action resubmitted)?
- **Privilege escalation:** horizontal or vertical, via a role, tenant or flag the server trusts without re-checking.
- **Price / quantity tampering:** is an amount, price, discount or quantity taken from the client and trusted?
- **Invariant breaks:** which rule must always hold (balance ≥ 0, one vote per user, total = sum of lines), and can a sequence of valid calls violate it?

Record per surface: the invariant, the abuse, and whether the server enforces it on every relevant operation.

## Step 4: Report and file

Write the findings (severity, surface, abuse, fix direction) to `memories/security-audit-<date>.md`. File each real finding with `forge task add` (severity in `--category`). Security findings are a hard floor under `_shared/task-triage.md`: blocker or next, never deferred by default. A finding wider than a bounded patch goes to `/new-project --change` with the report as evidence. Print a one-paragraph summary and stop.

---

**Project-specific overrides:** if `SKILL.local.md` exists in this directory, read it — it is consumer-owned, survives framework refresh, and **wins on conflict**. A sidecar that relaxes a gate defined above must state how to prove the gate is wrong in that case. Doctrine: `rules/framework-vs-project-root.md`.
