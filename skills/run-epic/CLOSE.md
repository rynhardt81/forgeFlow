# Run-Epic Close

Runs once per invocation, when the loop ends with `epic-empty` (never on `--max-iter`, consecutive-failure or escalation halts), or on its own with `--close`. Three passes, in this order, so the adversary attacks the code that will ship and the docs describe it:

1. **Simplify** — merge what grew separately across tasks.
2. **Adversarial check** — try to break every rule from outside.
3. **Docs** — `/refresh-project-context`, once for the epic.

Per-task review judges each diff against its own spec. Neither pass can be done per task: duplication across tasks only exists once several have landed, and a rule the spec itself got wrong passes every review that judges against that spec.

## The ref

Both passes need one ref holding every task's commits. The test is the registry, not a guess:

```bash
python3 .claude/scripts/forge/forge.py task ls --epic <E##> --status ready,in_progress,pending,pr_pending --json
```

`[]` means every task is `completed`: under `--no-pr` the ref is the current branch's `HEAD`; under `--auto-merge` (each PR merged on green, then `forge task complete`) it is the target branch after `git checkout <target> && git pull --ff-only`. So with `--auto-merge` the close runs automatically right after the last task's PR merges. The **epic base** is the `epic-base:` SHA in the epic body file, written once by the first run (Step 2). Missing (an epic started before this step existed) → use the merge-base of the epic's first task commit, and say so.

Any task still listed (in practice `pr_pending`: default PR mode without `--auto-merge`, or a PR the loop refused to auto-merge) → no single ref holds the work; do not fake it. Skip both passes and print `Epic close: pending — run /run-epic E## --close after the PRs merge` in the halt summary.

## 1. Simplify

Run `/simplify` (built into Claude Code) over `git diff <epic-base>...<ref>`: the files the epic touched, looking for helpers, types and validators that two tasks each wrote, copied logic, and dead code left behind. Behaviour must not change. Under orchestrated development the orchestrator does not edit source: dispatch it to an implementer subagent with that brief and `_shared/implementer-rules.md`.

Then the full test suite must pass (run it yourself), the change gets the two-axis review (`/create-pr` Step 3.7) and ships as `refactor: simplify E##` through `/create-pr` (or a plain commit under `--no-pr`). Nothing to simplify → say so and move on.

## 2. Adversarial check

One fresh agent (`general-purpose`, session model) gets **only**:

- the product brief: `docs/prd.md` (or the intent / brief the epic was built from), including every policy answer from `/new-project`'s grilling;
- the standards: `CLAUDE.md`, `rules/coding-style.md` and their `.local.md` sidecars, `reference/04`, `reference/03` and `reference/08` when present;
- a clean clone: `git clone --no-local --branch <ref> <repo> <scratch>/<E##>-adversarial` (a detached ref: clone, then `git checkout <sha>`).

Never task bodies, ISAs, diffs or implementer reports: those carry the same reading of the spec the builders had, which is the blind spot this pass exists to cover.

```
Use the Task tool:
- subagent_type: "general-purpose"
- description: "Adversarial check <E##>"
- prompt: |
    You are trying to break this system. Clean clone: <path>. Brief: <path>.
    Standards: <paths>. You have not seen how it was built; don't look for it.
    1. List every rule the brief and standards state or clearly imply
       (money, permissions, data integrity, state transitions, policy answers:
       what can be undone, changed after first use, deleted, allowed where).
    2. For each rule, try to break it through the public API only (HTTP
       routes, CLI, exported module functions) — never by editing source or
       writing to the database directly. Write each probe as a runnable test
       or script in the clone and run it.
    3. Report per rule: HELD (probe + output) or BROKEN (probe, output, and
       the expected behaviour quoted from the brief). Also list rules the
       brief leaves ambiguous. Under 600 words. Do not fix anything.
```

**Findings:** each BROKEN rule becomes a task in this epic through the auto-file rules (see the Index in SKILL.md) — always in this epic, never deferred to E99: it is the epic's own brief failing — with the probe pasted in as its failing test, a hard-floor category when the rule is money, auth or data integrity, and the rate limits applying as for any iteration. Each ambiguous rule is a question for the human, listed in the halt summary — never settled by the loop. Then the loop resumes (Step 3) and drains the new tasks; close does not run a second time in this invocation.

## 3. Docs, once

Last, run `/refresh-project-context` once over the epic's diff (README, API docs, CHANGELOG Unreleased). It replaces the per-PR `/create-pr` Step 3.9, which `/run-epic` skips; changes ship like the simplify commit.

Record the result in the halt summary: `Epic close: simplify <done|nothing|pending>, adversarial <N> rules — <H> held, <B> broken → T###…, <A> ambiguous`.
