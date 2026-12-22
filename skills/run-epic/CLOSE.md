# Run close

Runs **once per run**, not per epic: when the loop ends with `epic-empty` and no other non-backlog epic has open work (never on `--max-iter`, consecutive-failure or escalation halts), or on its own with `--close`. Three passes, in this order, so the adversary attacks the code that will ship and the docs describe it:

1. **Simplify** — merge what grew separately across tasks.
2. **Adversarial check** — try to break every rule from outside.
3. **Docs** — `/refresh-project-context`, once for the run.

Per-task review judges each diff against its own spec. Neither pass can be done per task: duplication across tasks only exists once several have landed, and a rule the spec itself got wrong passes every review that judges against that spec.

## The ref

The test is the registry, not a guess. The run is finished when this returns `[]` (it leaves out backlog epics such as E99):

```bash
python3 .claude/scripts/forge/forge.py task ls --status ready,in_progress,pending,pr_pending --json
```

Under `--no-pr` the ref is the current branch's `HEAD`; under `--auto-merge` (each PR merged on green, then `forge task complete`) it is the target branch after `git checkout <target>`, then `git pull --ff-only` (two calls). The **base** is the earliest `epic-base:` SHA among the completed epics whose body file has no `closed:` line yet (each epic's first run writes `epic-base:`, Step 2). After the close, add `closed: <ref sha>` to each epic it covered. No `epic-base:` anywhere (epics started before this step existed) → use the merge-base of the oldest task commit, and say so.

Anything still listed (in practice `pr_pending`: default PR mode without `--auto-merge`, or a PR the loop refused to auto-merge — merge tier 3, `create-pr/GATES.md` → Merge tier) → no single ref holds the work; do not fake it. If it is in the current epic, print `Run close: pending — run /run-epic E## --close after the PRs merge`; if it is in another epic, print `Run close: after the last epic`.

## 1. Simplify

Run `/simplify` (built into Claude Code) over `git diff <base>...<ref>`: the files the run touched, looking for helpers, types and validators that two tasks each wrote, copied logic, and dead code left behind. Behaviour must not change. Apply it inline (under `--orchestrate`, dispatch it to one implementer with that brief and `_shared/implementer-rules.md`).

Then the full test suite must pass (run it yourself and print the output), the change gets the two-axis review (`/create-pr` Step 3.7) and ships as `refactor: simplify` through `/create-pr` (or a plain commit under `--no-pr`). It names no ticket and holds source, so `forge merge` takes it under neither flag: a person merges it, even in an `--auto-merge` run. Nothing to simplify → say so and move on.

## 2. Adversarial check

One fresh agent (`general-purpose`, session model) gets **only**:

- the product brief: `docs/prd.md` (or the intent / brief the epic was built from), including every policy answer from `/new-project`'s grilling;
- the standards: `CLAUDE.md`, `rules/coding-style.md` and their `.local.md` sidecars, `reference/04`, `reference/03` and `reference/08` when present;
- a clean clone: `git clone --no-local --branch <ref> <repo> <scratch>/run-adversarial` (a detached ref: clone, then `git checkout <sha>`).

Never task bodies, ISAs, diffs or implementer reports: those carry the same reading of the spec the builders had, which is the blind spot this pass exists to cover.

```
Use the Task tool:
- subagent_type: "general-purpose"
- description: "Adversarial check"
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
       brief leaves ambiguous, and, separately, hardening suggestions beyond
       the brief (not BROKEN). Under 600 words. Do not fix anything.
```

**Scope:** BROKEN means a rule the brief or standards state or clearly imply. A hardening idea beyond them (a limit nobody asked for, a defence against an input the brief never mentions) is not BROKEN: list it as `suggestion` and file it to E99, so the close doesn't grow the design.

**Findings:** each BROKEN rule becomes a task in this epic (the last one the run drains, so the loop can pick it up) through the auto-file rules (see the Index in SKILL.md) — never deferred to E99: it is the brief failing — with the probe pasted in as its failing test, a hard-floor category when the rule is money, auth or data integrity, and the rate limits applying as for any iteration. Each ambiguous rule is a question for the human, listed in the halt summary — never settled by the loop. Then the loop resumes (Step 3) and drains the new tasks; close does not run a second time in this invocation.

## 3. Docs, once

Last, run `/refresh-project-context` once over the run's diff (README, API docs, CHANGELOG Unreleased). It replaces the per-PR `/create-pr` Step 3.9, which `/run-epic` skips. These changes, with the run's task records and agent-instruction updates (not project memory, which `--closing` refuses), ship on a `chore/run-close` branch (or `chore/run-close-<word>`), opened with `forge pr open` and no task; an `--auto-merge` run merges it with `python3 .claude/scripts/forge/forge.py merge <N> --closing --base <target>`, which takes only docs, agent instructions and the task registry and applies the same tier, review and check rules (T1064).

Record the result in the halt summary: `Run close: simplify <done|nothing|pending>, adversarial <N> rules — <H> held, <B> broken → T###…, <A> ambiguous`.
