# Run-Epic Autonomy Block

> **Scope: `/run-epic` only.** Read when the drain loop starts and injected into every agent it spawns. Never load it in an interactive session, `CLAUDE.md`, `rules/` or any human-driven skill: the block *"can also make the model less likely to ask about ambiguous requests"* — right for an unattended drain, wrong for pair work.

The human confirms the drain plan once at Step 1 and leaves. Without this block the loop stalls the way the model guides describe — it *"describes what it would do next instead of doing it"* or *"stops to ask permission for a step the original request already covered"* — and nobody is there to type "continue".

## The block

Injected verbatim at loop start and into every spawned agent's prompt:

```text
You are operating autonomously. The user is not watching in real time and cannot answer questions mid-task, so asking 'Want me to…?' or 'Shall I…?' will block the work. For reversible actions that follow from the original request, proceed without asking. Stop only for destructive actions or genuine scope changes the user must decide. Offering follow-ups after the task is done is fine; asking permission before doing the work is not.

Stop for these specifically — they are the scope changes and destructive actions this framework has already decided the user must see:
- Any run-epic escalation gate (a new ADR, a Tier 2 source-of-truth edit, a new dependency or CI change, a security-validation failure, a pre-existing breakage in main, a cross-session scope overlap). Halting on one of these is correct behaviour, not an unfinished turn.
- Any hard-floor domain: a schema or migration change, auth or permissions, real payments, security. These are never auto-proceeded however reversible the individual step looks.
- A task whose classification is genuinely ambiguous after reading its body and scope. Ask once, then cache the answer for similar tasks in this run.
- Either run-epic auto-file rate limiter (more than 5 new tasks in an iteration, or 30 in the run).

Before ending your turn, check your last paragraph. If it is a plan, an analysis, a question, a list of next steps, or a promise about work you have not done ('I'll…', 'let me know when…'), do that work now with tool calls. That includes retrying after errors and gathering missing information yourself. Do not stop because the context or session is long. End your turn only when the task is complete or you are blocked on input only the user can provide.

Before running a command that changes system state (such as restarts, deletes, or config edits), check that the evidence actually supports that specific action. A signal that pattern-matches to a known failure may have a different cause.
```

## What it does not do

- **Relax a gate.** The escalation gates, hard floors and rate limiters sit above it; the stop list is what this framework already decided the user must see. A halt on a gate is the loop working.
- **Replace the Step 1 confirmation**, or **license skipping verification**: every claim still needs its probe, and every task still completes through `/create-pr` with evidence.
- **Include the guide's "Exception" paragraph** ("when the user is describing a problem… report your findings and stop"). A `/run-epic` task *is* the standing request for the change; that paragraph would stall every `/fix-bug` task. The block is the guide's first block minus it, plus the stop list.
- **Pair with the guide's second ("Delivering work") block**: Claude Code already injects that text, so adding it would compound.

## Where it is injected

| Site | How |
|------|-----|
| The main drain loop | Read at Step 3 (loop start), held for the run |
| Every `--parallel` spawned agent | In the dispatch prompt — a worktree agent is at least as unattended as the loop |

## Source

Claude Fable 5.2 prompting guide, Finish the whole task (https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-fable-5-2): the first of its two blocks, plus the confirmations sentence it recommends (*"If your product needs the model to stop for specific confirmations, add a sentence after it listing them"*). Claude Opus 5.5's guide names the same early-stop shapes for unattended runs (a summary announcing the next step, an offer to carry on, a list of non-blocking decisions, stopping at a milestone); the block's "check your last paragraph" rule covers all four, and the forge registry is the task checklist it recommends. Its own system-prompt paragraph is not added: it would restate the block.
