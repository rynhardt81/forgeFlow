# New Project — Discovery and Spec Checklists

The Phase 2 checklists and what the Phase 3 spec must carry.

## Discovery checklist (Phase 2)

- **What** — the problem, the outcome, the smallest version worth shipping
- **Who** — users/personas, and who is explicitly NOT a user
- **Stack** — languages, frameworks, database, hosting (`--current`: detected, present for confirmation)
- **Constraints** — deadlines, integrations, compliance, team conventions, budget for external services
- **Data sensitivity** — what data flows through this system, where it's stored, who can see it

## Stateful-policy checklist (Phase 2)

Ask each item for every stateful thing in the design (a record, setting, period, account, status), with a recommended answer: the smallest policy that meets the brief (see `/grilling`). Unasked, each becomes a silent default, and silent defaults are where holes ship.

- **Undo / reopen** — once done, can it be undone, reversed or reopened? By whom? (A lock date: can it move backwards or be cleared? A closed period: can it reopen? A posted record: edit, or only reverse with a new record?)
- **Change after first use** — can its configuration change once something depends on it? (Swap the account a ledger posts to after postings exist? Change a tax rate retroactively? Rename a code other records reference?)
- **Delete / deactivate / reactivate** — what may be deleted outright, what only deactivated, and can a deactivated thing come back? What happens to records that point at it?
- **Allowed where** — which records, accounts or types are allowed in which place? (Which account types a line may use; whether a control account may take manual entries; which statuses a transition may start from.)
- **Who** — which role may do each of the above, and is it audited?

Each answer is a spec rule, and each rule a money, security or data-integrity rule the implementer must prove with a failing test (the implementer rules, §3).

## What the spec must carry (Phase 3)

The validator (`new_project_prd.py`) checks four sections exist: Problem Statement, Requirements, User Stories, Acceptance Criteria (alternatives accepted: Vision/Overview; Goals/Objectives; Users/Personas; Success Criteria/Definition of Done). It reports via `additionalContext`, never blocks.

Beyond those, the spec is worth its words only where it carries what the tickets cannot: the policy answers as rules, the anti-criteria (what must never happen), where each rule is enforced (once: data integrity in the database, business rules in code), the agreed test seams, and what is out of scope. User stories stay short; the acceptance criteria do the work.
