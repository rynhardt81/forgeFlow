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

## Runner allowlist

The block tells the model not to ask; the permission rules make sure the runner does not ask either. Limits live in the runner, not the prompt. In a December 2026 trial, approval prompts on routine steps cost about 5.75 hours of an unattended build.

**Allowed without a prompt** (shipped in `hooks/settings.json`, merged into every project): the forge CLI (`python3 .claude/scripts/forge/forge.py …`), `git add`, `git commit`, and the `gh pr` subcommands view, checks, diff and list (PRs are still opened through `/create-pr`; `gh pr create` has no rule: the push hook below allows it only alone on a ticket branch already on origin, since gh pushes an unpushed branch itself). Claude Code's own read-only commands (`git status`, `git diff`, `grep`, `ls`, `cat`) need no rule; `rg`, `fd` and `jq` are not on that list, so the loop's documented steps avoid them, and a project that wants them unattended allows them in its sidecar (`rg --pre` runs programs — allow knowingly). Every fenced command in the loop's steps and in `/create-pr` is checked against these rules by `tests/wiring/test_runner_allowlist.py`. A chained command runs unprompted only when every part is allowed, so one allowed step cannot carry another.

**Pushes and new branches go through a hook, not a rule** (`hooks/forge/ticket-branch-guard.py`). Permission rules are prefix globs and git accepts abbreviated options, so a rule like `git push origin feature/*` also matches `… --mirr` (`--mirror`, which pushes every branch). The hook reads the whole command and allows exactly `git push [-u] origin feature/<name>` or `fix/<name>` when the name is a local branch (not also a tag or a symref), origin pushes to its plain fetch URL (no insteadOf rewrite), `push.default` is not `upstream`/`tracking` (they push to the tracked branch, main), `core.sshCommand` is unset and no other origin or push setting outside a short known list is set (`push.followTags`, `remote.origin.pushurl`, `.receivepack` ask); the **current branch, whatever its name** (T1017), as `git push [-u] origin <current>` or a bare `git push`, when it is not `main`, `master` or what `origin/HEAD` names — a name outside `feature/` and `fix/` only for its first push, while origin does not hold it (a shared branch such as `release/1.2` is a PR target and asks) — (a bare push also needs `push.default` unset, `simple` or `current` — `matching` would push main too — no `pushRemote`/`remote.pushDefault` but origin, and an upstream of the same name); `git checkout -b` / `git switch -c` of a `feature/`/`fix/` branch; and a lone `gh pr create` with only known-safe flags on a branch it pushes whose HEAD origin already holds; its `--body-file` must be an existing `.md` file in the temp folder (`-F .env` would post the file into the PR). A global `insteadOf` rewrite for GitHub makes every push ask. It asks for the push forms it recognises — the default branch, `HEAD`, refspecs, force, delete, other remotes, any other chain, git config and remote writes. It is not a complete denylist: a form it does not recognise (`git send-pack`, a glob onto `.git/config`) gets no decision and goes to the permission rules; the module docstring lists them. Never add a `Bash(git push *)` ask rule: ask rules apply over a hook's allow, so it would stall every push.

**Never allowed:** `gh pr merge` and `gh pr close` (shipped `ask` rules). An `--auto-merge` run merges through `python3 .claude/scripts/forge/forge.py merge <N> --task <T###> --base <target>` (the forge CLI, so unprompted), which applies the merge tier itself: it recomputes the tier from the PR head's diff, refuses tier 3, and merges tier 1 and 2 only with every check on the head green and the head recorded as reviewed (`create-pr/GATES.md` → Merge tier). The tier is the command's decision, never the allowlist's or the caller's. In a project the owner marked `greenfield` (`.claude/project-stage` on the target branch), migrations, auth, money, outbound messages, deletion and `CLAUDE.md`/`AGENTS.md` are tier 2, so a new app's PRs merge without the owner; the shipped settings deny the edit tools on the stage file, and a PR touching it is tier 3.

**The unprompted way to do routine steps (T1018).** Read framework files (`.claude/skills/…`, `.claude/rules/…`) with the Read tool, never `cd .claude/…` and `cat`: auto mode asks on a shell read inside `.claude/`. Delete a throwaway probe file the run wrote with `python3 .claude/scripts/forge/forge.py clean --scratch <path>...` (untracked, not gitignored source or test files only), never `rm`; or write probes in the session scratchpad. The push gate also lets an allowed push carry `2>&1`, `| tail -N` or `| head -N` (or `-n N`) and read-only `&& git rev-parse <ref>` or `&& git log --oneline -N <ref>` checks, and nothing else; `gh pr create --head` may name only the current branch.

**Not covered, so they prompt:** steps outside the routine build — answering review feedback (`gh pr checkout`, `gh pr edit`, `gh pr comment`), `git checkout <target>` / `git pull` after a merge, `git remote set-url`, and `/create-pr --preflight` (preflight runs the workflows' `run:` steps and package scripts, which the branch may have edited). The hook does not see a `cd` made in an earlier call, and a git alias for push already in the user's gitconfig is invisible to it; a push redirect in any config file (`remote.origin.push`, `pushInsteadOf`) is checked at push time. **Known limit:** an allowed push, commit or `checkout -b` runs the repo's git hooks (`.git/hooks/pre-push`, `core.hooksPath=.husky`), as git always does; asking on a set `core.hooksPath` would stall every husky project.

**Per project, in `.claude/settings.local.json`** (survives refresh):
- **Widen** with the exact commands in `git config forge.check.typecheck|lint|test` — a shipped file cannot know them. At Step 1 the run prints each configured check command; for one no allow rule covers, it prints the line to add (`"Bash(bun test *)"`) as part of the drain plan the user confirms.
- **Narrow** with an `ask` rule for any step the project wants a person to see. A push of `main`, `master`, the branch `origin/HEAD` names, or a branch other than the current one that is not `feature/…` or `fix/…`, already asks. When `origin/HEAD` is not set locally (a repo created with `git init` and pushed, not cloned), the default could have any name, so only a `feature/…` or `fix/…` current branch pushes unprompted; `git remote set-head origin --auto` records it once.

**With `/damage-control` installed**, its hook asks on `python3`, `uv run` and a newline outside quotes whatever these rules allow, except the exact forge CLI with the loop's subcommands (`task`, `epic`, `merge-tier`, `merge`, `memory`, `clean`) run from the project root while `.claude/scripts/` matches the commit, and the routine build steps of a bun + Supabase project (reading PRs and CI, `gh pr create` as `/create-pr` runs it, the local Supabase stack, `bun run <script>`, locked playwright or supabase through `bunx`/`npx`; damage-control's `ARCHITECTURE.md` has the exact forms). A multi-line `git commit -m` message, a chain of parts that each pass (`;`, `&&`, `||`, pipes into text filters), `timeout N <cmd>`, `test`, a `for` loop whose body passes as written and a quoted heredoc to a temp `.md`/`.txt` file pass too (T1007). A project that installed damage-control before these changes re-runs `/damage-control install` to get them. In auto mode a command the hook leaves alone goes to Claude Code's own check, not a prompt; in default mode a project allows these commands in its own permission rules.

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
