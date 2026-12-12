# When to use a subagent, and orchestrated development (opt-in)

## The rule: three questions before any subagent

Before a skill or the main loop starts a subagent, ask:

1. Would the work flood the main session's context (long logs, a large unrelated search)?
2. Does it need different tools, permissions or a cheaper model?
3. Can it run in parallel with other work?

All three no → do it inline, in the main conversation. A fresh subagent first has to rebuild context the conversation already holds, so it is usually slower and dearer.

How the framework applies it:

| Work | Answer | Where it runs |
|---|---|---|
| Implementing a task | no, no, no | **inline** (the default everywhere) |
| The two reviewers (Spec, Standards) | parallel, read-only, and a fresh view that has not seen the code being written | **subagents**, one pass |
| Conditional security reviewer | same as the reviewers | subagent, only when its triggers hold (`create-pr/GATES.md`) |
| End-of-run adversarial check | must not share the builders' reading of the spec | subagent, once per run |
| `--parallel` worktree tasks | parallel | subagents in worktrees (`run-epic/PARALLEL.md`) |
| Fixing review findings, running tests, reading CI logs | no, no, no | inline |

## Orchestrated mode (opt-in)

Only with `/run-epic --orchestrate`, or when the main context is close to full partway through a long run (say so in one line). The main loop then dispatches each task to one implementer subagent and keeps the registry, the review and the PR step.

1. Record BASE (`git rev-parse HEAD`); never `HEAD~1`, which drops all but the last commit.
2. The dispatch points at the task file (`forge task show <T###> --json` → `file`) instead of copying it, and adds only what the file cannot know: interfaces from earlier tasks and your ruling on any ambiguity. It names the discipline file and `_shared/implementer-rules.md`, says "commit, do not push", and asks for a report: status (`DONE` / `DONE_WITH_CONCERNS` / `NEEDS_CONTEXT` / `BLOCKED`), commits, the test command and its output, and the `rule → mutation → failing test` lines.
3. Route by `_shared/model-routing.md`. Hard-floor tasks (schema, auth, permissions, real payments, security) run at the session model.
4. Run the full suite yourself once and print the output before the review; `/create-pr` reuses that run. Record `orchestrated: yes` in the session file so `/reflect resume` restores it.
5. Review exactly as inline, once: `/create-pr` Step 3.7 (or the loop's Review step under `--no-pr`), plus security when triggered. In this mode the orchestrator does not fix findings itself: it sends the MUST-FIX list back to the same implementer (`SendMessage`), once. One re-review of the fix diff by the axis that raised the finding. Still open after that → rule on it yourself and record the ruling in the task file's Notes; a silent discard is not allowed.

<!-- Implementer statuses and the report contract adapted from obra/superpowers subagent-driven-development (MIT, © 2025 Jesse Vincent) — see THIRD-PARTY-NOTICES.md -->
