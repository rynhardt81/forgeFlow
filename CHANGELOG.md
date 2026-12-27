# Changelog

All notable changes to Claude Forge are documented here. Format follows [Keep a Changelog](https://keepachangelog.com/); the project follows semantic versioning where the major version tracks framework epochs (v2 → v3 → v4) and minor versions track feature additions.

## [Unreleased]

> E97: lessons from an unattended build trial (Dec 2026) — no approval stalls on routine steps, safe parallel mode, independent acceptance judging, two testing rules. **Behaviour changes:** routine `/run-epic` steps no longer prompt (forge CLI, `git add`/`commit`, ticket-branch pushes, `gh pr` reads and create); pushes are decided by a new hook; `/damage-control`'s bash hook checks reader arguments more strictly — **re-run `/damage-control install`**, a refresh doesn't update installed hooks.

### Added

- **Fewer routine asks, and the owner chooses per category** (T1055). In a real build with damage-control on, about one ask a minute came from routine steps; with it off, nearly every multi-line command still stopped at the push gate. Replayed (rebuilt from the logged ask shapes, and the prompted commands themselves): the push gate alone goes from 51 asks to 26 on those commands; damage-control with the recommended categories lets 30 of 72 rebuilt asks run (7 without a choice). Each relaxation a review showed could be turned against the hooks was taken back out rather than refined, so the rest still ask: any heredoc, inline interpreter code, a script run through an interpreter, `bunx` of packages other than the named few, `docker exec`, `gh` and the database CLI beyond its local forms. Every destructive, outward or unseen command in the test corpus, and every probe the reviews wrote, still stops under all 64 category choices.
  - **Categories.** Each damage-control ask is tagged read, write, tests, tools, git or network; `forge damage-control categories --set …` (or `--recommended`), run by the owner, lets a category's routine asks run (each category lifts only the reasons listed for it). Destructive commands and what the hook cannot see are never lifted, and a block never is. `/new-project` asks, `install.sh` offers the recommended choice when damage-control is wired and none is set (never silently), and a refresh keeps it. Without a choice every category asks.
  - **Exact readings, for everyone.** Literal `S=/path` variables are written in (push gate and damage-control share `hooks/_shell_literals.py`); a line break ends a command like `;`; one `for` loop over plain words is judged per value; a readable `$(…)` or backtick pair is judged by its inner command; read-only `git config` and `ls-tree`; a reader's `{a,b}` is spelled out. The push gate also ignores a `$` in an interpreter's single-quoted code, `$\` in an rg pattern and a JavaScript `.push(`. Nothing is written in when the command holds a heredoc, `source`, `eval`, `.` or any builtin that can set a variable.
  - **Re-run `/damage-control install`** to get it: a refresh never updates installed hooks.

- **A run's closing PR merges through `forge merge`** (T1064). A run's closing PR (task records, agent instructions, docs) names no ticket, so `forge merge` refused it and it fell to the owner. `forge merge <N> --closing --base <target>` takes it from a `chore/run-close` (or `chore/run-close-<word>`) branch with the same tier, review and check rules, the tier computed from its diff (a ticket it does name still counts); it refuses any other branch and any file that is not docs, agent instructions or the task registry, and marks no ticket complete (each is done by its own PR). Without `--closing`, a ticket-less PR is still refused.

- **Long background work checks in without being asked** (T1032). In one pilot, 25 of the owner's messages were "status?" or "is it stuck?" while suites and review agents ran for hours silently. Any job expected to run more than about 5 minutes now arms a check-in when it starts (a Monitor printing a line every 5 minutes; ScheduleWakeup in `/loop`); each reports one line — what is running, for how long, its last progress — and two check-ins without progress are called stuck, with what happens next. Stated once, in the implementer rules' background-job section, which every build path and create-pr already read.
- **Completing a task removes the Docker things the session made to test it** (T1034). A pilot owner asked four times for test containers and volumes to be removed, and a manual cleanup freed about 73 GB. `forge docker label T###` prints a name prefix that holds the repository's identity (a hash of its git folder: task ids and folder names repeat across projects) and is the same in every worktree; the session starts every name it creates with it (`--name`, `-t`, volume and network names, `docker compose -p <prefix>`). Completing the task (`forge task complete`, or `forge restack` after a merge) then removes exactly the containers (with their anonymous volumes), volumes, networks and images so named, and prints `docker system df` before and after; `forge docker clean T###` does it on demand. Names, not labels: a container inherits its image's labels, and a compose volume with a pinned name keeps its label after the project's own stack reuses it. It runs only for a task that was labelled, never prunes, and leaves anything else alone. Build cache is reported, not removed: Docker cannot filter it by label, and every filter it has reaches other projects' cache. A failed removal keeps the task armed so a rerun finishes it.
- **Routine steps of an unattended build never ask the owner** (T1017). The second build trial (16 Dec 2026) took 18+ approvals in about 5 hours from four sources, each fixed:
  - **Merge tier by project stage.** The owner commits `.claude/project-stage` holding `greenfield` (never deployed, no real data) on the target branch; then migrations, auth, money, outbound messages, deletion and `CLAUDE.md`/`AGENTS.md` are merge tier 2 (a second full review, then `forge merge`), and the review set writes those as two-way doors. No file, or anything else in it, is `live`: unchanged. The stage is read from the target branch's commit, never the working tree; `.claude/` (the stage file included), hooks and CI stay tier 3; the shipped settings deny the edit tools on the file. A `**Door:** one-way` line still makes `forge merge` refuse in every stage.
  - **`forge clean [DIR …]`** deletes the `.next`, `test-results`, `coverage` and `playwright-report` folders inside the project root (or each folder given, `apps/web`) without `rm`, which asks. It refuses an absolute path, `..`, a way out of the root, a symlink, a dot-folder, `node_modules`, `docs/`, `security/` or a folder git tracks files in; damage-control allows it with the loop's other subcommands.
  - **`hooks/forge/script-edit-guard.py`** (wired by default) refuses shell file writes — `cat > f`, `cat >> f`, `tee f`, `sed -i`, `perl -pi`, a `python3 -c` or heredoc script that opens a file for writing — with "edit files with the Edit or Write tool". Writes under `/tmp` or the temp folder pass, and so does every read. It fails open.
  - **The push gate** allows a bare `git push` and `git push [-u] origin <current>` for the current branch whatever its name, and `gh pr create` on it once pushed, when it is not `main`, `master` or what `origin/HEAD` names (with `origin/HEAD` unknown, only `feature/`/`fix/`; any other name only for its first push, so a shared `release/1.2` asks); a bare push also needs `push.default` unset, `simple` or `current`. Main, force and other branches still ask.
- **Unattended build, round 4: routine PR steps are forge commands, and the push gate denies the hand-written forms** (T1024). Three rounds taught the push gate more command shapes and each live trial found new ones; replayed, the third small build (16 Dec 2026) asked 36 times, where Forge before the gate asked 18. Now each routine sequence is one command with its checks inside, and the gate **denies** (which costs the owner nothing: the build reads the reason and switches) the hand-written form, naming the command; if the command fails, the build stops and tells the owner. Over that run's 317 commands the asks drop from 31 to 5: the owner's 3 merges and 2 `$( )` commands beside git. Of the other 25 prompts the owner answered, 23 are now denies and 2 pass.
  - **`forge pr open [T###] --base <target> --title <title> --body-file <temp .md>`** pushes the current ticket branch (`feature/`, `fix/`, `chore/`; never main, master or origin's HEAD; never forced) to a plain origin if origin lacks its head, checks origin holds it, opens the PR or finds this repo's open one for that head (a review fix reruns it), records `forge task pr`, and prints the PR URL, number and head.
  - **`forge restack <merged PR>`** completes the merged ticket, retargets every open PR based on the merged branch to its base *before* deleting that branch (deleting first made GitHub close stacked PRs in the trial; supersedes T1025), rebases each and the PRs stacked on it in the worktree that has it checked out (clean) or a throwaway one, force-pushes each with a lease on the exact commit origin holds, and prints old and new heads and the change against the reviewed head. The unpushed branch being built on top is rebased too, never pushed. It refuses main, master, origin's HEAD, a branch with no open PR, another repository's branch, a moved origin and a dirty worktree; a conflict aborts with nothing pushed. **`forge merge`** no longer passes `--delete-branch`: it runs restack, and refuses a PR from another repository.
  - **The push gate denies**, naming the command: `gh pr create`/`gh pr new` run as a command (it was allowed alone); a force push or `git rebase --onto` of a ticket branch; the forge CLI beside a `cd` or from outside the project root; a ticket-branch push chained with commands the gate would not allow beside it (push alone, or `forge pr open`). A push or force push to main, master, origin's HEAD or another remote, `--mirror`, a delete, a refspec, a `$` beside git and `gh pr merge` still ask. `cd <the project root> && …` is now the root, and a `.` git pathspec beside an `rg`/`grep` `$` pattern no longer asks. Damage-control allows `forge pr` and `forge restack` with the loop's other subcommands.
  - /create-pr, /run-epic's loop, AUTONOMY.md and GATES.md name these as the only way a run opens a PR or restacks; a parallel run's rebased conflict branch is force-pushed by the owner.
- **Unattended build, round 5: trial 4's last routine prompts, and one command for the owner's merges** (T1027). The fourth small build (17 Dec 2026, 267 Bash commands) asked 5 times; replayed now, once: a commit chained with a script full of `$( )`, which rightly asks.
  - **The push gate denies `gh pr merge`** in any form (`gh pr -R o/r merge` too). The reason names `forge merge` for tier 1–2 and says a PR a person merges is the owner's. Trial 4's build hand-wrote the owner's merge after a go-ahead in chat, with a short SHA GitHub rejects, then retried.
  - **The waiting line prints the owner's one command**, filled in by `forge merge` with the full head GitHub reports: `gh pr checks <N> --watch && gh pr merge <N> --squash --match-head-commit <full head>`. It waits for CI, then merges that head only. The owner types `!` before it in Claude Code, or runs it as is in their own terminal (there a leading `!` would negate the checks and merge on red). After they merge, the run calls `forge restack <N>` as before. Tier 3 stays refused by `forge merge`.
  - **`forge clean --scratch AGENTS.md`** removes the AGENTS.md a tool writes into the project root (Next 16 does on dev start) while git lists it as untracked and not ignored; the push gate denies `rm AGENTS.md`, naming it. Forge's install did not write it: it seeds one only when a review bot is configured.
  - **The forge helper passes under any name** (`f() { python3 .claude/scripts/forge/forge.py "$@"; }`), not only `forge()`, unless the name is a program the gate reads (`git`, `gh`, `rg`, …). /run-epic names the branch prefixes it may use: `feature/`, `fix/`, `chore/`.
- **One CI template that spends few Actions minutes** (T1028). `templates/duplication-check.yml` became `templates/ci.yml`: one workflow, one job (a Checks step `/new-project` fills in for the stack, then the duplicate-code check as a step), on pull requests into main plus `workflow_dispatch`, with superseded runs cancelled. A build trial spent ~15 minutes a task with a job per check and a second run on main; this shape spent 1-2. The unfilled Checks step fails, so CI is never green with no checks. Refresh removes the old template from consumers.
- **Damage-control and the push gate agree on worktrees and forge settings** (T1023). `cd <a worktree of this repo> && git push` no longer asks in a project that wires damage-control, and reading nested forge keys (`forge.check.test`) passes. Setting a forge key still asks there, on purpose: a `forge.check.*` value runs at every turn end and other keys steer the gates.
- **Damage-control follows symlinks, globs and folders to what is really read** (T990, T989, T985, T991). A path through a symlink (`sshlink -> ~/.ssh`) is checked where it leads. Any tool's operand that is a glob outside the project or a variable the hook cannot resolve asks, not only a reader's (`esbuild --loader=text ~/.ss?/id_rsa`); `echo`, `printf`, `test` and a loop's own variables are exempt. A search of a folder that holds a zero-access path asks: `grep` given any folder (Claude Code's grep is ugrep, which recurses without `-r`) or `-r`, and `rg` judged by what it would really read (hidden and gitignored files skipped unless `--hidden`/`-u`, from git's own file list, because rg is a shell function the hook cannot call; a nested repo or submodule is walked instead). Only untracked files count: a committed `.env.example` or test certificate is in the repo already. grep's `--include`/`--exclude`/`--exclude-dir` are honoured, a symlink under the folder is followed to where it leads, and git runs with `core.fsmonitor` off so the searched folder's config runs nothing. Past 20,000 files it asks.
- **Damage-control sees five more shell spellings** (T1009–T1012, T1014). Deleting outside the project asks (`rm ~/x`, `time rm ../x`, `2>&1 rm ../x`, `mv`'s sources, `rmdir`/`unlink`/`shred`/`trash`; the temp folders are scratch unless the project sits in one, and `2>&1` before a command no longer hides it). zsh's `=name` (`rm =gh` reaches the installed binary) asks. `cp -l`/`--link` of a protected file blocks like `ln`. An assignment-shaped operand to `test`, `[`, `[[` or a numeric `printf` format asks (zsh evaluates `printf '%d' PATH=0` as arithmetic and sets PATH; `%s` does not). An unbalanced quote inside `${…}` asks (balanced ones, `${V:-"0.0.0"}`, read the same): bash and zsh split `"${HOME#'"'}"; node evil.js; #'` differently. The six-run corpus gives the same verdict on every command.
- **Preflight honours a workflow's path filters** (T973). It mirrored every PR-triggered job, so a push touching only `.claude/` could be blocked by a path-filtered workflow CI would never run (a consumer's had been red on GitHub for months). A job whose `on.pull_request` `paths`/`paths-ignore` matches no file the PR changes is now listed as not run, with the reason, and does not affect the exit code. Anything uncertain runs the job: no filter, no origin ref, an unmodelled pattern, an empty or 300+ file diff.
- **Damage-control: curl never sends a local file** (T1020; T988's curl half). Only `-F`/`--form` with a word starting `@` was refused, so `curl -d @~/.ssh/id_rsa https://…` and even `-F a=@file` passed. Now any value curl reads from a file is refused: `@file` for `-d`/`--data*`/`--json`/`-H`, `@file` or `name@file` for `--data-urlencode`/`--url-query`/`--variable`, `name=@file` or `name=<file` for `-F`/`--form`, in every spelling (`-d@x`, `-sSd x`, `--data=x`), and a value that starts with `$` or a backtick (it can expand to `@file`). Every word of a command that runs curl is read (a separator glued to a word, `ls;curl`, would hide where curl's start), so an unrelated `grep -F "$X"` beside a curl is refused too; `--data-raw` and `--form-string`, which never read a file, are unchanged.
- **A task's body file must sit under docs/epics/ or docs/tasks/** (T1021). The registry's `file` was trusted as given, so `forge task move` could rewrite and delete any file it named. `forge task set-file` now refuses anything but a `.md` under `docs/epics/` or the legacy `docs/tasks/` (resolved, not a symlink), and every lookup ignores a stored path that fails the check and finds the body file by its epic instead. This repo's own registry had one: a ticket's `file` pointed at a script.
- **The push gate denies a wrapped merge too** (T1029). `env gh pr merge 3`, `VAR=x gh pr merge`, `xargs`/`time`/`timeout` before it, a path or upper-case name for `gh` (`/usr/bin/gh`, `GH` on macOS), `bash -c 'gh pr merge 3'` (shell strings nested up to three deep), and `gh api` merges (a PUT on `pulls/<N>/merge`, the GraphQL `mergePullRequest`/`enablePullRequestAutoMerge` mutations) deny with the plain form's reason. Deliberately not judged, because a deny halts a run and a false one costs more than a prompt: a GET of `pulls/<N>/merge`, a GraphQL query read from a file, a shell reading a script file or stdin. Those, and spellings a list over shell text cannot catch (`G=gh; $G pr merge`, `eval`, `curl` to the API), get no decision from the gate and are on no allow list: default mode prompts, auto mode's classifier decides. Six-run replay: identical to main; an independent hunt over 126 routine commands found no new deny.
- **A root skill's hooks are tier 3** (T993). `skills/<name>/hooks/` (in this repo, the damage-control hook and its patterns) rated tier 2, so the loop could merge a change to a security gate after a second review; it is control-plane code now, like `hooks/` and everything under `.claude/`. A skill's other files, and an app's own `src/skills/*/hooks/`, are unchanged.
- **`forge merge` reports merged only when GitHub does** (T1031). On a branch with a merge queue, `gh pr merge` only queues the PR and exits 0; `forge merge` now reads the PR's state after the call, and anything but MERGED prints `PR #N waits for you: … not merged (a merge queue holds it); once it merges, run forge restack N` and exits 1, with no completion, retarget or branch delete.
- **The merge method is the project's** (T1030). `forge merge` and the owner's printed merge command used `--squash` always, so a project that keeps merge commits had no allowed way to merge once the push gate denied a hand-written `gh pr merge`. `git config forge.mergeMethod squash|merge|rebase` now sets it (unset is `squash`, unchanged); the PR title is passed as the subject for a squash only; any other value refuses rather than squashing.
- **Unattended build, round 3: four routine push-gate patterns pass, and a replay counts the prompts** (T1022). The second small greenfield build (16 Dec 2026) still asked the owner about 18 times; replaying its 158 Bash commands through the hooks traced them to four patterns from Forge's own workflow, each fixed. Over that run, hook asks drop from 22 to 7 (9 stops with the two `gh pr merge` rule asks), each pinned in `tests/wiring/test_unattended_round_3.py` with its reason.
  - **A `$` that cannot expand no longer counts** in a command that runs git, when it sits in an `rg` or `grep` pattern (inside single quotes, or before `|` or the closing quote of a double-quoted string: `rg "pass$|fail$"`) whose output reaches only programs that read text; so do a bare `$?` and the documented `forge()` shorthand. Everything else still asks: a real expansion, a backtick, a heredoc, and a quoted `$` anywhere else, because programs such as `git -c alias.x=!…`, `git rebase -x`, `trap`, `let` and zsh glob qualifiers run a quoted string as code; and every `$` counts once `rg` itself could be something else (a function, alias, `hash` entry, changed `PATH`, `eval`, `source`). bash and zsh were checked to print each inert form literally.
  - **`git config forge.<key> <value>` passes** (Forge's own settings, such as `forge.check.test`). Exactly that shape: no flag, no `-c`/`-C`, one value with no `$`, backtick, backslash, quote, newline or operator. Because the Stop hook runs `forge.check.*` values in a shell at every turn end, outside every hook and rule, a check value is parsed strictly: a check tool (`tsc`, `eslint`, `pytest`, `ruff`, …) with plain arguments, a package manager's `test`/`lint`/`typecheck`/`check` or `run <script name>`, a check subcommand of `go`/`cargo`/`dotnet`/`make`/…, or a launcher (`bunx`, `npx`, `uv run`, `python -m`) whose next word is a check tool; the program a plain name (its arguments may name test paths), and no `gh`, `git`, `rm` or shell anywhere, by basename: `gh pr merge 3` as a check would merge, unseen. `forge.check.timeout` takes a number. Every other `git config` write still asks.
  - **`cd <worktree> && <allowed push>`** passes when the folder is a worktree of this repo (a literal, canonical absolute path that `git worktree list` names, sharing this repo's git folder; bash resolves `link/..` by text); the push is then judged from that worktree. **`git rev-parse … &&` or `git log --oneline -N &&` before an allowed push** passes too. Anything else before a push, a relative or quoted `cd`, or a folder that is not this repo's worktree, still asks.
  - **`chore/` branches** push, open their PR and are created like `feature/` and `fix/`; main, force pushes and other remotes still ask.
  - **`scripts/forge/replay_hooks.py <transcript.jsonl>…`** replays every Bash call through the PreToolUse hooks and the settings' `permissions.ask`/`deny` rules (matched as Claude Code documents: any subcommand of a chain, inside `$( )`, past wrappers and `VAR=` assignments), and lists each stop with its cause; the push gate now names the cause of each ask. `--counts` prints only totals by cause. A prompt count for a trial comes from this replay, not from timing.
  - **/new-project commits the plan on the first ticket's branch**, so it rides that ticket's PR: one owner merge, not a separate tier-3 plan PR first.
- **Unattended build, round 2: five more routine prompts closed** (T1018). A small greenfield build run unattended (16 Dec 2026) proved tier-2 self-merge works but still took 12 approvals in about 2 hours:
  - **The push gate allows a push with its own check**: an allowed push followed only by `2>&1`, `| tail -N` or `| head -N` (or `-n N`) and any number of `&& git rev-parse [--short] <ref>…` or `&& git log --oneline -N [<ref>]`. The push part is judged exactly as alone, so main, the default branch, force and other remotes still ask with or without a pipe, and any other chained command (`; rm`, `&& curl`, `| sh`, `git log --output=`) asks.
  - **`gh pr create --head`/`-H`** runs unprompted when it names the current branch; another branch or `owner:branch` asks. `/create-pr` Step 5 now documents the exact push and `gh pr create` forms, and wiring tests run them through the push gate and damage-control (which takes `--head` the same way).
  - **`forge clean --scratch <path>…`** deletes throwaway probe files the agent wrote without `rm`: only source or test files (the code extensions `rules/coding-style.md` lists, so never an un-ignored `server.key`, `dump.sql` or `*.tfstate`) that git lists as untracked and not ignored (never anything tracked, `.env.local` or another gitignored file), inside the root, not a symlink, outside dot-folders (`.git`, `.claude`), `node_modules`, `docs/tasks` and `security`. One refused path deletes nothing.
  - **Framework files are read with the Read tool**: `CLAUDE.md`, `rules/coding-style.md` and run-epic's `AUTONOMY.md` say so (auto mode asks on `cd .claude/… && cat`), and point at `forge clean --scratch` for probes. No hook refuses those reads: T1017's script-edit guard never blocks a read-only command.
  - **A PR that waits for the owner is announced**: `forge merge` prints `PR #N waits for you to merge: <reason>. Merge command: gh pr merge N --squash --match-head-commit <sha>` when only a person may merge it; `/run-epic` prints that line as soon as a tier-3 or refused PR is known, ends every turn's summary with it while it waits, and lists it in the halt summary's new `Waiting on you` row.
- **`/damage-control` learns per project** (T1008): every ask is logged by shape (values replaced, no secrets or file contents) to `.claude/damage-control/asks.jsonl`; `forge damage-control review` groups it and `forge damage-control approve` writes the shapes a person picks, after a typed `yes` in their own terminal, to `.claude/hooks/damage-control/approved.local.json` (a refresh keeps it). An approved shape stops asking; a block never lifts, and a pipe into a shell or runner, a delete outside the project, `~/.ssh`, a `.env` file, hidden code, and anything a shape cannot pin down (code runners, a program by path, `cd`, git options before the subcommand, wrappers, `docker`, `gh … merge`) can never be approved; `--all` takes only rows with no placeholder but `<n>`. Approvals guard an honest agent's run, not a determined one (it can already edit the hook's own files). Re-run `/damage-control install` to get the hook change
- **`forge merge <PR> --task T### --base <target>`** (T1005): the merge tier takes effect in an unattended run. `gh pr merge` always asks, so every tier 1 and 2 PR waited for the owner like tier 3; `forge merge` recomputes the tier from the diff between the base and head commits GitHub reports, for every ticket the PR names, refuses tier 3 or a body that records a one-way door, and squash-merges a tier 1 or 2 PR only when every check GitHub reports for the head passed or was skipped and the PR body's Pre-flight notes record `Review: clean at <head>` (tier 2 also `Second review: clean at <head>`), pinned to that head; any `gh` error refuses. `/damage-control` runs it unprompted; the `gh pr merge` / `gh pr close` ask rules stay. **Behaviour change:** `/create-pr` now always writes the Pre-flight notes section with the review lines, and puts the ticket ID in the PR title. Re-run `/damage-control install` to get the hook change
- **`/acceptance-judge`** (T980): a separate session writes hidden pass/fail scenarios before kickoff (fixed as-at dates, every role, API and UI, SQL cross-checks), keeps them where the build can't read them, logs every point raised, and after "done" judges a production build with its own client and SQL — paging row caps, evidence from one clean run, judge-script bugs kept apart from app bugs, defects sent back as symptoms only. Offered at `/new-project`
- **`forge task batch --epic E##`** (T979): what `/run-epic --parallel` may dispatch together — dependencies merged (not just PR open), scope-disjoint, one migration task per batch; the parallel primary comes from it, with a `waiting-on-merge` halt
- **Runner allowlist + push gate** (T977): `hooks/settings.json` allows the forge CLI, `git add`/`commit` and `gh pr` view/checks/diff/list; new PreToolUse hook `hooks/forge/ticket-branch-guard.py` allows exactly `git push [-u] origin feature|fix/<name>` while origin pushes where it fetches and the name can only land on the same-named branch (no symref, no `push.default=upstream`), creating such a branch, and a lone `gh pr create` with nothing left to push and a body file only from the temp folder, and asks for the push forms it recognises (a glob rule could not stop git's abbreviated `--mirr`; not a complete denylist — see its docstring). The blanket `Bash(git push *)` ask is retired, and so is the `preflight.py --regenerate` allow rule (preflight runs the workflows' `run:` steps, which a branch can edit), so `/create-pr --preflight` prompts. `skills/run-epic/AUTONOMY.md` → Runner allowlist says how a project adds its test commands

- **Merge tier** (T978): who merges follows the cost of undoing the change — `forge merge-tier --base <target> --task <T###>` reads the changed paths and the ticket: tier 1 (docs, and test-named files in a test folder) merges on green, tier 2 (any source or config change) after a second full review pass, tier 3 (migrations, auth/permissions/security, money, outbound messages, data deletion, CI/deps/deploy/build config, agent instructions, anything one-way or hard-floor) waits for a person; no paths or a base that is not a branch is tier 3. Rules live once, in `create-pr/GATES.md` → Merge tier

### Changed

- **This repo's tests run in parallel** (T1082). `python3 -m pytest tests/ -n auto` (pytest-xdist, pinned) takes 3 to 3.5 minutes on a 12-core Mac where one at a time takes about 12; CI runs the same way. The longest test, a loop over 64 choices, is now 64 tests; nothing it checked is gone. Leave out `-n auto` to debug.

- **The review set is computed from the merge tier** (T1033). `forge merge-tier` prints `Review set: light | standard | full` beside the tier. Light (tier 1: docs and tests only) is the Spec axis alone; standard (tier 2) is the Spec + Standards axes, plus `security-boss` on a security-sensitive diff; full (tier 3, and every hard-floor reason in a greenfield project, whose tier is 2) adds the second full pass and is never reduced. An unknown tier is full. /create-pr takes the printed set or a larger one, never a smaller one, and names it in Pre-flight notes; extra reviewers a project adds in a sidecar belong on the full set.
- **`/damage-control` stops stalling an unattended build on routine shapes** (T1007, T1003): a multi-line `git commit -m` message (a newline inside quotes); a chain (`;`, `&&`, `||`) whose every part passes on its own, routine steps and their piped filters included; `timeout N <cmd>` (judged as `<cmd>`), `test`/`[`, and a `for` loop whose body passes as written; a quoted heredoc to a `.md`/`.txt` file in the temp folder; and `git config forge.<key>` reads. A part that asks still makes the chain ask, and a `cd` before a routine step (unless to the project root), a background `&`, `|&` or a subshell still ask; a backtick or `$(` inside single quotes is text. A `for`/`select` loop that sets a variable already in use (`PATH`, `IFS`, anything set) now asks; it passed before. The loop's skills now say how to commit (`-m`, never `$(cat <<'EOF' …)`) and never to edit through a `python3 -` script; `/diagnose-ci` reads the branch in its own step. Re-run `/damage-control install` to get the hook change.
- **`/damage-control`: routine steps piped into text filters, read-only `sed`, `sort` and `printf`** (T1002, T999, T998): a T997 routine step piped into `tail`, `head`, `wc`, `grep` or `rg` that read the pipe (no file operand, no `$`, glob or redirect but `2>&1` / `>/dev/null`) runs unprompted (`bun run lint 2>&1 | tail -20`); `| sh`, `| bash`, `| xargs`, `| python3` still ask. `/create-pr`'s review-bot check reads `gh pr view <N> --json body --jq .body | tail -8` instead of a `$(…)` it can't run unattended. `sed` (read-only scripts, parsed command by command; `-i` refused), `sort` (ordering and key options) and `printf` join the allowlist; a variable in them or a write outside the project asks. A command holding `json.dumps` is no longer refused as a `*.dump` file. Re-run `/damage-control install` to get it
- **`/damage-control` lets routine build steps run** (T997): reading PRs and CI (`gh pr view`/`checks`/`diff`/`list`, `gh run list`/`view`/`watch`, `gh repo view`), `gh pr create` (push gate's form), `supabase start`/`status`/`stop`/`db reset` on the local stack, `bun run <package.json script>` (no extra arguments), and `bunx`/`bun x`/`npx` of locked `playwright` (`test` with filters and run settings) or `supabase` (as above) no longer stop an unattended build. Only alone, from inside the project, with no `$`, glob or brace expansion, redirecting only to a plain path inside it. **Behaviour change:** every other `gh`, `supabase` and `bunx` form now asks; before, all three were refused outright (`gh repo delete` still is). Re-run `/damage-control install` to get it
- **`/damage-control` lets the exact forge CLI run** (T986): `python3 .claude/scripts/forge/forge.py` with the loop's subcommands (`task`, `epic`, `merge-tier`, `memory`) no longer asks when it is the whole command, runs from the project root and `.claude/scripts/` matches the commit (an edited CLI or a planted module still asks), so an unattended run with damage-control installed does not stall on task state. Every other `python3` call still asks. Re-run `/damage-control install` to get it
- **`forge task add` / `epic add` refuse ids that are not letters, digits, `_` and `-`** (T986): `--epic ../../x` created folders and a `.md` file outside the project
- **One command per Bash call** in the build loop (T975): commit, push, merge and PR commands are separate calls and files change through Edit/Write, because the harness judges a chained command as a whole; pinned by a wiring test
- **Parallel mode** (T979): on a merge conflict, rebase and re-run the full suite before merging; build tickets run at the session model (no down-routing without a measured override)
- **Testing rule** (T981, T982): test a limit just past every layer that enforces it; browser tests use the URL the README gives; every reader of a row-capped API pages, tests and judges included

### Fixed

- **A folder set with `&&` no longer makes the push gate ask** (T1092). `S=/tmp/x && cd /repo && git archive HEAD src | tar -x -C $S` asked, while the same line with `;` after the folder passed. Both are now read alike, by the push gate and by damage-control. With a background `&` later in the command it still asks, because bash may not have the variable set there. Two forms the hooks already misread are closed too: a blank line inside an `&&` chain, and a file named like an assignment (`>S=x`).

- **A preflight rebuild keeps hand-written scripts** (T1091). A Forge update that changes the script generator, or `/preflight-ci --regenerate`, rewrote every job's script, one the project had written by hand included. In one project that would have swapped a live test that starts its own throwaway database for one that uses the shared database. A script without the "Generated by /preflight-ci" banner is now left alone, and a note names it.

- **damage-control asks before curl sends data to another computer** (T1066). Only uploads from a file were refused, so `curl -d …`, `--json`, `-F` and `-X DELETE` ran unprompted to any site. A curl that sends a body, or uses a method other than GET, HEAD or OPTIONS, now asks unless every address is localhost; a proxy, or an option the hook does not know, beside such a request asks too, even to localhost. So does a search written with `-G -d`, though the same search in the address does not. No category setting or approved shape lifts it, since a shape does not show the address. Plain reads of any site and requests to localhost run as before. Projects that use damage-control get this with a refresh and `/damage-control install`.

- **The push gate asks about pushes that never say "push"** (T987). `git send-pack`, a `gh api` call that writes a branch, a file or a merge on GitHub (`git/refs`, `contents`, `merges`, `merge-upstream`, or the matching GraphQL calls) and `gh repo sync <repo>` got no decision. They now ask; so do decoded text piped into a shell (`… | base64 -d | sh`), `xargs git` with no named git command, `git config edit`, an init or clone template, and a glob that can match `.git/config` or `.git/hooks`. Deleting a branch with `gh api -X DELETE …/git/refs/heads/<branch>` asks too, and the message names `forge restack`, which deletes a merged PR's branch. Reads of the same addresses are not affected. No text check catches every disguise; the hook's docstring lists what it still misses.

- **A word in front no longer hides a step the push gate denies** (T1044, T1048, T1059). `gh pr merge`, `gh pr create`, `rm AGENTS.md`, `git rebase --onto` and a ticket branch's force push were judged by a command's first word, so `if true; then gh pr merge 5; fi`, `A=1 rm AGENTS.md`, `nohup rm AGENTS.md` and `bash -c 'rm AGENTS.md'` got no decision. They are now denied as they are alone, behind a reserved word, `!`, a prefix such as `env` or `timeout`, an assignment, or a shell's `-c`. `timeout 120 gh pr create …`, which asked, is denied too, naming `forge pr open`. An ordinary ticket-branch push with something in front (`PATH=… git push origin fix/x`) still asks.

- **damage-control reads a bundle of short curl options the way curl does** (T1076). `curl -Kw` (read the config file `w`), `-Dw`, `-co` and `-oxw` (write a file) ran unasked because their last letter was taken for `-o` or `-w`; so did an option after a value that looks like one (`curl -H -w -Kcfg`, `curl -H -- -Kcfg`), and curl 8.3's `--expand-config` and its like. They ask now. `curl -so /dev/null -w '%{http_code}'` still runs. Re-run `/damage-control install` to get it.

- **damage-control no longer takes a `<<` that opens no heredoc for one** (T1075). The bash hook skipped the lines after a here-string (`cat <<<'E'`) or a shift (`echo $[ 1 <<'E' ]`, `(( … ))`, `${…}`, an array) as heredoc text, so commands there ran unasked. The lines after a here-string are now judged like any others, and a `<<` with an open `((`, `${` or `=(` around it or after it on its line, or any `$[` before it, asks. So does a here-string beside a heredoc. Ordinary heredocs keep their verdict. Re-run `/damage-control install` to get it.

- **A crash in damage-control's bash hook no longer lets a command through** (T1068). A word that names nothing (`rm ""`, `rg foo ""`, `rg --pre=`, `grep -r --label= foo`, `… > ""`) crashed the hook, and a crash blocks only where the settings hold `"onFailure": "block"`; without it the whole line ran unasked, `rm ""; cat ~/.ssh/id_rsa` included. These now ask, and what else the line does is still judged. Any other crash in the hook, unreadable input included, exits 2 (blocked) whatever the settings. Re-run `/damage-control install` to get it: a refresh never updates installed hooks.

- **A local rename of a ticket no longer lowers its merge tier** (T1070). A ticket's name and category raise the tier (one about login waits for a person), but `forge merge` and `forge merge-tier` read them from the working tree alone, so an uncommitted edit took a tier 3 PR to tier 2. The registries committed on the target branch and on the PR's head count too now, and any of them can raise the tier. A committed registry that cannot be read, or sits behind a symlink or submodule, is tier 3. To correct a wrong name, change it on the target branch, then bring that into the PR's branch. A project that does not commit its registry has only the local one, as before.

- **Two jobs with the same name each run in preflight** (T1085). The generated script was named after the job alone, so with a `test` job in two workflow files the last one's script ran twice and the other never did: a failing job could read as green. Such jobs now get a script each and are reported as `test (a.yml)` and `test (b.yml)`; `--only test` runs both, `--only "test (a.yml)"` one, and a name no job has exits 4 instead of 0. `Test` and `test` count as the same name (one file on macOS), and a workflow that does not gate counts too. A name used once keeps its plain `test.sh`. Scripts are rebuilt on the next run, and a rebuild now removes generated scripts no longer used: a leftover one could stand in for a job that gates another branch. The shims, and any script without the generated banner, stay.

- **Text from a workflow file no longer runs as a command in the scripts preflight generates** (T1051, T1052). A line break in a step name, `if:`, `uses:`, job name or file name ended a comment and made the rest live; an odd env name, `$(…)` beside a template in an env value, and the database host ran too. All of it is written as data now, and an env name the shell cannot export is left out with a note. A job name such as `../x` could write outside the output folder, and a job named `_local_shims` overwrote the shim every script needs; both get a safe file name. Generated scripts are rebuilt on the next run; for ordinary workflows they are unchanged.

- **A reading command beside git no longer stops the push gate** (T1083). `git status; tail -5 push.log` asked because a file name held the word push, and `git log -1; echo $i` because of a `$` git never sees: the gate judged the whole line at once. A plain reader (`cat`, `tail`, `echo`, `rg`, `sed -n '1,5p'` and similar) is now left out of those two checks, but only on a line where the gate knows every command (readers, git, the forge CLI, `gh pr view`, `cd`, a simple loop or assignment), every pipe ends in a reader and nothing is written to a file. For `rg`, `grep`, `fd`, `sort`, `uniq` and `sed`, which can run or write, only listed options count and no expansion does. Any other line is judged as before. Of 9,300 recorded commands 27 stop asking and no other verdict changes; seven harmless lines older tests pinned as asking (`git status; echo $HOME`) now pass.

- **damage-control's curl check refuses an upload however `-T` is written** (T1049). It refused `-T` and `--upload-file` only as exact words, and `file://` only with two slashes. Now every word of curl's own arguments (found with the hook's quote-aware splitter, so a quoted `;` or `&` ends nothing and another program's words beside curl are not read) is checked as written and with empty-able expansions removed (`${1}-sT f`): `-T` in a short bundle (`-sT f`, `-fsSLT f`, `-Tf`; a `T` after an option that takes a value is that value, `-XTRACE`); a prefix of `--upload-file` (`--upl`; refused defensively, as curl 8.7 takes no prefix); `--expand-upload-file` and `--expand-proto-default` (curl 8.3+); `--proto-default` other than `http`/`https`; a word whose curl globs can expand to a `file:` URL in any case (`file:/x`, `{x.com,file:/x}`, `[f-f]ile:/x`; a JSON body such as `-d '{"a":1}'` spells none, and `-e 'file:/x'` errs closed); a `{{variable}}` in an `--expand-url` value; an expansion or glob inside an option name (`--da"$X"ta`, `--dat?`); and an unquoted shell glob before a word's first `/`, which can expand to an option, an `@file` value or a `file:` scheme (`?-data`, `-d [@]f`, `fil?:/x`; `https://x/?a=1` stays a path). The `@file` checks (T988/T1020) also cover the `--expand-` forms (`--expand-data @f`, and a `{{var}}` value that may hold one). No recorded command changes verdict.
- **The push gate reads continuations, comments and heredocs in one scan** (T1046). Three passes ran in turn: join every backslash-newline, drop heredoc bodies by regex, split words. Each misread what another had not seen yet, so bash ran a merge the gate never saw:
  - `echo a\\` then a newline: the escaped backslash was joined to the next line;
  - `# x \` then a newline: the backslash continued the comment;
  - `echo hi # <<EOF` and a quoted body line ending in `\`: lines after them were dropped as heredoc body;
  - `# it's`: the apostrophe in the comment opened a quote.

  A delimiter such as `END-BODY` was not recognised, so its body was judged as commands (a false deny on a PR-body write). One scan now reads all of these in order, including a heredoc inside a double-quoted `$(…)`, as in the commit-message form; the commands inside a double-quoted `$(…)` are now judged too. What it does not model it refuses, and T1045's text search asks: `$'…'`, `$((`, `((`, `$[`, a backquote, an unquoted `${` (in double quotes, any but a plain `${NAME…}` with no quote, `\`, `$` or backquote inside), a `$` before a continuation, `<<` in a subscript, a heredoc delimiter that is not a plain word (bare or wholly quoted) or that runs on into `(`, `<` or `>`, `<< (` (zsh reads `<<(` as `< <(…)`, which is judged), a heredoc that never ends or holds a line `EOF)` (bash 3.2 ends one there), an unquoted heredoc body holding `$(`, a backquote or a `${…}` that is not plain (the shell runs them), a `(` or `)` while a heredoc is pending, `$(` nested past 20 (`echo $(cat <<E)` ends it empty at `)`), and a `#` at a word start that does not follow a blank, newline, `;`, `&` or `|` outside `(…)` (zsh reads `(#i)`, `(a)#` and `<1-5>#` as patterns); a `bash -c` string it refuses is judged the same way, and so is a line holding a comment (a comment that names a step asks, as before). Inside a double-quoted `$(…)` only a merge and `rm AGENTS.md` deny; a create, force push or rebase there keeps its ask. A `\r` is part of a word, as in bash (`rm AGENTS.md\r` removes another file). No recorded command changes verdict. A line that holds an apostrophe in a comment and was unparseable before now parses, so it gets the same verdict as without the comment (T1059 covers the prefix forms that still miss).
- **A `$` right after a skipped `$?` no longer reads as escaped** (T1043). The push gate's `$` check set aside `$?` and `$(git config KEY)` by deleting them, so in `git status; echo \$?$(id)` the backslash landed in front of `$(id)`, the scan took that `$` as escaped, and the command ran unasked. Now only an unescaped one is set aside, as `""`: an escaped `\$?` is literal text and stays, and `""` adds nothing to the word before it and makes no file descriptor, so `hash$(git config KEY)` still reads as `hash` (which can rebind `rg`), `rg --pre$(git config KEY)` as `--pre`, and `>&$(git config KEY)` as a redirect. No recorded command changes verdict.
- **A line the push gate cannot parse is never waved through** (T1045). `gh pr merge 1 \` (a trailing backslash), or a merge followed by a line with an unclosed quote, got no decision: `_replaced` read an unparseable line as no commands, while bash still runs every line before the one it cannot finish. Now, if such a line names a hand-written step anywhere (merge, `rm AGENTS.md`, `gh pr create`, force push, `rebase --onto`), the gate asks; one holding a `$'…'` asks outright, since its escapes can spell any step, and so does one holding a `#` beside a line continuation (a comment ends at its newline, so joining could glue it to the step). It is a text search with no splitting (quotes dropped; continuations and empty `$""` joined), so no literal spelling of a step runs unasked and text is never denied; the cost is an ask on an unparseable line that only mentions a step. 2 of 7,087 recorded commands fail to parse.
- **The push gate splits a separator glued to a redirect** (T1042). `git status` then a newline and `</dev/null gh pr merge 5` was read as one command, `git status gh pr merge 5`, because Python's shlex returns `\n<` (or `;<`, `|>`, `&&>`) as a single token. The hand-written `gh pr merge` deny and every per-command check missed the second command. The gate now splits commands with its own quote-aware reader and reads each run as bash's and zsh's operators one by one (`&>` and zsh's `&>|`, `>>&`, `>&|` stay redirects, and a quoted `">"` stays a word). A process substitution `<(…)`/`>(…)`, glued to a redirect or not, is read as the command it runs, so `cat <(gh pr merge 5)` is denied too.
- **`forge restack` runs no project hooks in its throwaway worktree** (T1038). Replaying a branch there fired post-checkout, pre-rebase and post-rewrite, so a hook such as `post-checkout: npm install` ran an install under the 300 s limit and was orphaned when killed, and a failing pre-rebase was reported as a conflict. The worktree's `core.hooksPath` now names a folder that does not exist, and hooks set in git config (`hook.<name>.command`, git 2.54) are turned off by name; the push that follows still runs pre-push.
- **`forge pr open` and `forge restack` wait for a slow pre-push hook** (T1037). Their pushes ran under the same 300 s limit as every other git call; a pilot project's pre-push preflight took longer, so the push was killed, no branch reached origin, no PR opened, and the hook and preflight were left running as orphans. Pushes now get `git config forge.pushTimeout <seconds>` (default 1800), run in their own process group, and a timeout stops git, the hook and everything it started, and says how to retry. Forge waits for git itself, not for output a hook's leftover daemon holds open, and a push stopped after origin took it counts as done. Ctrl-C or a SIGTERM to forge stops the group too. A restack push that fails puts the local branch back on the PR's head, so running `forge restack` again works. Other git calls keep their limits: they run no pre-push hook.

- **Decision tickets no longer show as the next task to build** (T971). A ticket whose category starts with `decision:` is a question for the owner, but only `/run-epic`'s loop skipped it: the status band, `/reflect status`, `forge task ls` and the session-start `next:` line offered it as work. `forge task ls --ready` now hides it (inside a named epic too), says how many it hid, and shows it with `--all`; the session-start line no longer counts or offers it. Other listings still show it, so `/run-epic`'s "nothing left open" checks keep an epic with an open question open.
- **Damage-control lets the forge CLI run after `cd <project root>` or `cd <a worktree of it>`** (T1036), as the push gate does since T1024 and T1035, and with the shell already in such a worktree. Its check runs in that folder and needs forge.py tracked, nothing under `.claude/scripts/` changed, added or ignored there (`__pycache__` aside), and, in a worktree, the committed tree to be the root's. A file marked skip-worktree or assume-unchanged there asks, at the root too. Another cd, a write before forge, or a differing forge CLI still asks; other routine steps after a cd are unchanged. Corpus: no verdict changes.
- **Two push-gate false alarms from a pilot run** (T1035). The words `git stash push` no longer count as a push: stashing saves local changes and sends nothing. The pilot stashed its locked task files, added a worktree, moved there and committed, in one chain, and the gate asked; such a chain is now judged by every other check, and any other "push" in it still asks (a stash message that says "push" too: quotes are dropped before the search). `cd <a worktree of the project> && forge …`, and the forge CLI run with the shell already in one, are no longer denied as "outside the project root" when the worktree's `.claude/scripts/` is the root's committed tree with nothing changed or added (a branch may carry an edited forge CLI); everything after that `cd` is judged as if run there, as after `cd <project root> &&`. Another folder, another repo's worktree or a differing forge CLI is still denied. Six-run replay: identical to main; the pilot's own session: 18 asks to 17 (its worktree is gone, so its forge calls still deny in a replay).
- **A refresh disarmed `/damage-control`** (T995, install.sh; install.ps1 is T984): the settings merge treated every hook under `.claude/hooks/` as the framework's and re-added only the template's, so damage-control's entries vanished from `.claude/settings.json` on every refresh. `.claude/hooks/damage-control/` is the project's now, and its entries are kept

### Security

- **A comment cannot change what the push gate reads** (T1072). The shared reader that writes literal variables in could take an assignment the shell never runs; a command the reader may misread (an unquoted comment or backtick, a blank the shell does not split on such as a carriage return or no-break space, a name running on into non-ASCII text or over a backslash-newline) is now judged both as written and with its values written in, and the stricter verdict wins, in the push gate and in damage-control. Re-run `/damage-control install` for damage-control's copy.
- **A push through a git library in inline code asks again** (T1073). T1055 let an inline `.push(` pass as an array method; beside a git library's name or a way to start a program, the word push now asks however it is written. An array push in a command that also runs git asks again too: the gate cannot tell the two apart.
- **Damage-control closes several routes past its checks** (T1055): a copy, move, touch, mkdir or redirect that writes outside the project (the temp folder excepted) asks; `git -C` into a folder that is not the project or one of its worktrees asks; a test or build tool (and `bun test`) given a path outside the project asks; an interpreter's script or loader outside the project, or a URL, is never lifted; chmod and pkill are checked in every part of a chain; the hook folder, its patterns, the owner's categories and the shared shell reader are read-only, and the Write and Edit hooks check where a path really leads.
- **uniq's output file is checked as a write** (T1074). `uniq <in> <out>` overwrites its second file operand; damage-control now judges that operand as it judges a redirect to it (inside the project, outside it, or a protected path), and a glob, variable or brace in a uniq command asks. The other filters T1055 allowed write nothing. Re-run `/damage-control install` to get it: a refresh never updates installed hooks.

- **`/damage-control`: a command after a sed `a`/`i`/`c` line went unchecked**: the sed reader stopped at the text command, so a write, read or run on the next line (`1a x` then `w ~/.zshrc`, or `s/a/b/e`; also after BSD's `1a\` form) passed. It now skips only the text (with backslash-continued lines) and keeps reading; a newline separates commands
- **Only a person lets a damage-control category run** (T1077). `forge damage-control categories --set <c>=allow` and `--recommended` now refuse without a terminal and ask for a typed `yes`, as `approve` does, so an agent cannot lift its own asks before the hooks are wired; showing the categories and setting one to `ask` need no terminal (once wired, the hook refuses any `--set` to the agent). The installer's offer is that one question.
- **`/damage-control` approvals: one shape covered other asks of that shape** (T1008 follow-up): a shape writes every quoted value as `<str>`, so approving `sed -n '/[.]/p' f` also approved `sed -n 's/x/y/e' f`. An approval now lifts an ask only when its reason matches the one approved too (an approval without a reason lifts nothing; `review` lists one row per shape and reason), and a sed script that asks and holds `e`/`w`/`r`, an unknown sed option (`-f`), and `find -exec`/`-ok`/`-fprint`/`-fls` are never approvable
- **`/damage-control`: a quoted builtin name hid code from the arithmetic check** (T1016): zsh evaluates `printf %d`, `test`, `break` and `continue` arguments as arithmetic, which runs a `$(…)` even from single quotes; the check looked for those names in the quote-masked text, so `'printf' '%d' 'a[$(id)]'` or `\printf …` passed. It now also reads the parsed command words
- **`/damage-control`: a quoted operator hid the next word from the path rules** (T1006): `mv '&' .claude/settings.json x` and `rm '&' -rf ~` passed, because the tokenizer read a quoted `&` as a redirect; a quoted or escaped `&`, `<`, `>`, `|` or `;` is now a word for the path rules and the per-command checks (`find src '>' -delete` had hidden `-delete`, `rg '>' --pre ./x` the `--pre` program).
- **`/damage-control` Write and Edit hooks matched no relative protected path** (T1008): an entry like `.git/`, `.venv/`, `.next/` was compared with the tool's absolute path and never matched, so those tools could write there. Relative dot-path entries are now matched against the project folder, without regard to letter case. **Behaviour change:** the Write and Edit tools can no longer write under `.git/`, `.venv/`, `.next/`, `.terraform/` or a `.env` file; `build/`, `dist/` and lockfiles are unchanged
- **Windows refreshes dropped ask and deny rules and a project's own hooks** (T984): install.ps1 merged settings.json with an older block — each hook event replaced whole (a project's PreToolUse guard, damage-control's included, vanished), only the allow tier merged (ask and deny rules never reached Windows consumers), and withdrawn rules (`Edit(.claude/**)`, `awk`) never retired. It now runs install.sh's merge block verbatim (a test keeps the two identical), reading and writing UTF-8
- **Windows refreshes dropped ask and deny rules and a project's own hooks** (T984): install.ps1 merged settings.json with an older block — each hook event replaced whole (a project's own hooks outside `.claude/hooks/` vanished), only the allow tier merged (ask and deny rules never reached Windows consumers), and withdrawn rules (`Edit(.claude/**)`, `awk`) never retired. It now runs install.sh's merge block verbatim (a test keeps the two identical), reading and writing UTF-8, and warns when the merge fails instead of reporting success
- **`/damage-control`: an escaped `\>` before `&` hid the next command** (T1000, critical): the scanner read `\>&` as a redirect, so `echo \>& gh auth token` ran `gh` unjudged (bash and zsh both run it). Only an unquoted, unescaped `>` right before `&` is a redirect now. Re-run `/damage-control install` to get it
- **`/damage-control`: zsh and bash expansions it could not see now ask** (T1001): `${(e)…}` and other zsh parameter flags, `${~…}` / `$~x` (code with no `$(` in the text), bash 4.4+ `${…@P}`, zsh's `<N-M>` number-range glob, and an unquoted `~NAME` / `~user` / `~+` / `~-` path, also after `>&` or `""` (zsh's `~HOME/.zshrc` got past the protected-path rules). clobber redirects (`>|`, zsh's `>!` family) wrote past every write rule (`.claude/settings.json`, `.git/hooks/`) or hid a second command (`rm >| x -rf src` read as a pipe); any unquoted one is now refused (a plain `>` does the job)
- **`/damage-control` bash hook** (T976): a reader's file operand holding a variable the hook cannot trust, an unevaluated expansion (`${X:-y}`, `$X:h`), `~user`, a glob outside the project or past 1000 matches now asks; set variables and in-project globs (zsh `**/`, through symlinks) are expanded and checked; grep/rg/fd options are parsed per tool and fail closed; an ask no longer hides a later block in the same command. Shipped settings no longer list `Edit(.claude/**)` (retired; `.claude/` is a protected path in Claude Code either way)

## [v4.11.2] — 2026-12-13

> Patch. A refresh keeps the project's own `*.local` files when it removes a retired framework folder (T974).

### Fixed

- **A refresh no longer deletes the project's own files in a cut directory** (T974). Cutting a retired skill ran `rm -rf` on its folder, taking any `SKILL.local.md` or `*.local` override with it. Those now stay, empty folders are pruned, and the refresh names each kept file in a warning; `forge doctor` lists such a folder with "move them into the skill that replaced it" instead of "run a refresh". `install.ps1` mirrors the installer change

## [v4.11.1] — 2026-12-13

> Patch. `/damage-control`'s bash hook: commands and options that run programs ask, tools with many subcommands fail closed, and path rules are checked on the parsed command. From an automated commit review and three adversarial review rounds. **Behaviour change:** more everyday commands ask once (`npm install`/`test`, `git worktree add`, `git clean`, `docker compose up`, `cd` out of the project). **Re-run `/damage-control install`**; a refresh doesn't update installed hooks.

### Security

- **`/damage-control` bash hook: more commands that run programs now ask.** `rg --pre`/`--pre-glob`/`-z`/`--search-zip`/`--hostname-bin` and `fd -x`/`-X`/`--exec`/`--exec-batch` could run any program while auto-allowed. git, npm, pnpm and pip now fail closed: only a short safe subcommand list auto-allows (so git aliases, `npm install`/`test`/`run`, `pip install` ask), and git options that run a program or write a file ask in abbreviated, `=value` and bundled forms. `make` is a code runner. docker, docker-compose, uv and poetry fail closed the same way; an option before the subcommand asks (`npm --prefix ls exec …` hid `exec`); npm/pnpm/pip options outside a safe list ask. `find -fprint*`/`-fls`, curl options that write files, `cp`/`mv -t`, `git --work-tree`/`--git-dir`/`worktree add`/`clone`/`init`, `bun --trust`, `cd` into a protected path, and a non-reader naming a read-only path (`esbuild --outfile=.git/config`) ask. Path rules now also run on the parsed command: every word and redirect target is resolved before comparing, so `~/./.zshrc`, `../.git/…`, `.e''nv`, `cd ~ && rm .zshrc` and `rm -vr docs/tasks` no longer slip past; `git clean` always asks; `git reset --ha` blocks; matching ignores case; `>&file` and `<>` count as writes; `x#y` no longer hides the rest of a command from the parser; brace expansion asks. ARCHITECTURE.md now says plainly that the hook stops accidents, not a determined agent: the sandbox is that boundary. **Re-run `/damage-control install`**: a refresh doesn't update installed hooks

## [v4.11.0] — 2026-12-13

> Minor. The lean loop: build inline by default, two-axis review, one planning entry point (`/new-project`: grilling → spec → short tickets), a Stop hook that won't end a turn while checks fail, and a hook that enforces the `--no-verify` ban. From head-to-head build trials: same quality on hidden scenarios and blind review, about half the tokens of v4.10. **Behaviour changes to know about:** the dashboard, `/vet-idea`, `/compass`, `/intent` and four agents are removed (refresh deletes them); `/create-pr` no longer fans out specialist reviewers; `/damage-control`'s bash hook now asks before multi-line commands, interpreters and package runners — **re-run `/damage-control install`**, a refresh doesn't update it.

### Trial fixes (round 4)

- **Schema is a one-way door only once a database is deployed or holds real data.** Greenfield schema gets the two-way review set; it still runs at the session model and is never auto-merged. When unsure, treat it as deployed (`create-pr/GATES.md`)
- **`/grilling` recommends the fewest rules:** no extra bans and no extra storage (history, audit trail, versioning, log tables) the brief doesn't ask for; where the brief is silent, leave it open and say so
- **`no-verify-guard` PreToolUse hook** blocks `git … --no-verify` (and abbreviations, `bash -c`/`eval` wrappers, `core.hooksPath` and `GIT_CONFIG_*` overrides). Fails closed on unreadable or partial input. The ban was skill text only before

### Lean loop (round 3)

> Per-task cost was the remaining gap (a re-run on this branch: ~10 min and 3–8 subagent launches per task). Matt Pocock's inline build does the same job cheaper, so it is now the default.

- **Build inline by default.** Subagents only when one of three questions is yes (floods context, needs other tools or model, runs in parallel); orchestrated mode is opt-in (`/run-epic --orchestrate`). Per task: two reviewers, one fix pass, at most one re-review. Security reviewer only for auth, permissions, personal data, real payments.
- **Definition of done.** Tickets name their checks; a Stop hook (`hooks/session/stop-check.py`, `git config forge.check.*`) blocks a turn from ending while they fail; `/run-epic` prints a `/goal` line with a turn bound. Mutants run in the foreground with a hard timeout (timeout = caught); background jobs get deadlines.
- **One planning entry point:** `/new-project` (grilling → spec → short tickets; `--change` replaces `/intent`). Matt's spec and ticket templates. ISA is opt-in.
- **Run close once per run**, not per epic.
- **Removed:** dashboard; `/vet-idea`, `/compass`, `/intent`; architect, project-manager, quality-engineer and devops agents; five hooks that never reached the model; session-start code-map regeneration and `/run-epic`'s gate on it; `worktree_safe_cleanup.py`; CI specialist routing. **Merged:** `/reconcile-memory` → `/remember prune`, `/audit-task-status` → `forge doctor --status`, `/triage-incident` → `/fix-bug`, `/audit-rules` → built-in `/doctor prompt-audit`, `/security-audit`'s generic pass → built-in `/security-review`.
- **Context diet:** CLAUDE.md 2,015 → 575 words; `privacy.md` path-scoped; `model-routing.md` 2,295 → 644 words (Haiku 5.5 shipped); seven user-typed skills off the always-on listing; installer stops shipping the framework's `ISA.md`, `CHEATSHEET.md`, `plans/`, `memories/`.
- **Evals:** by-hand, fixed-run rule for `claude plugin eval`; Δ cases for the kept core rules.

> Lean review, from a head-to-head trial (Dec 2026): Forge Flow passed every hidden scenario but took about twice the time and three times the tokens of a two-reviewer setup, and its nine-reviewer tiers did not change the result. Review drops to two axes; the time moves to checks that caught what review missed. **Behaviour changes to know about:** `/create-pr` no longer fans out `pr-review-toolkit` specialists; `/new-project` discovery is now a grilling interview; `/run-epic` ends an epic with a simplify pass and an adversarial check.

### Added

- **`/run-epic` epic close** (`skills/run-epic/CLOSE.md`, Step 3.5, `--close`) — when the epic drains: `/simplify` across everything it touched, then one agent with only the brief, the standards and a clean clone tries to break every rule through the public API. BROKEN rules become tasks in the epic; ambiguous ones go to the human
- **`skills/_shared/implementer-rules.md`**, read by every implementing path: search `src/` before adding a helper; watch each test fail first; break the code once per money, security or data-integrity rule and confirm a test fails; prefer table-driven or exhaustive tests; keep integrity in the database
- **`templates/duplication-check.yml`** — CI gate failing any PR that adds a copy-pasted block (jscpd 5.4.3, `--baseline-from-ref` + `--fail-on-new-clones`: zero new clones, existing ones tolerated). `/new-project` installs it
- **`/new-project` stateful-policy checklist** (`DOCS.md`) — undo/reopen, change after first use, delete/deactivate/reactivate, allowed where, who

- **`/tdd` skill** (from mattpocock/skills, MIT): the red → green loop, seams and anti-patterns including mock drift, available before any test file is open
- **`forge task lock` refuses a task whose scope overlaps one locked by another session** (`ScopeConflict`, exit 2) — documented for a long time, never implemented

### Security

- **S1 `/damage-control` bash hook auto-allows only simple commands.** It checked only the first word of each `;` part, so newlines, `$(…)`, `bash -c`, `find -exec`, `git -c alias…`, `python -c` and runners ran anything. Now every command must be allowlisted and simple; substitutions, shells, interpreters, package runners, `find -exec/-delete`, `git -c` and unsafe env assignments ask. **Behaviour change:** multi-line commands (including the heredoc commit form), `uv run`, `python3 …` (so the forge CLI and preflight), `bash script.sh`, `npx`, `docker run`/`exec` and `git -c user.name=…` now ask. `rg` and `fd` join the allowlist. **The hooks are copied at install time and a framework refresh does not update them: re-run `/damage-control install` to get the fix**
- **S2** session values written to `CLAUDE_ENV_FILE` are shell-quoted (a crafted session file ran commands when sourced)
- **S3** dashboard: `/static//etc/hosts` read any file; static paths now resolve inside the static root, and a foreign `Host` header is refused (DNS rebinding)
- **Dashboard error pages** escape the requested path and exception text (reflected script injection)
- **S4** tasks view escapes dependency IDs; **S5** markdown links and images allow only http, https, mailto, relative and `#` URLs

### Changed

- **`/vet-idea` advisors run as independent subagents**; the main loop is the chairman
- **Fewer per-task steps.** `/create-pr` Step 3.8 (local review bot) is opt-in (`--local-review`); Step 3.9 (`/refresh-project-context`) runs once at epic close under `/run-epic`; `/new-feature` drops its extra `quality-engineer` review and its own `security-boss`/`/security-audit` step (one conditional security reviewer per change, now also asked for business-logic flaws); the orchestrator runs the full suite once per task and `/create-pr` reuses it
- **`/run-epic --auto-merge`** merges each PR on green and completes the task, so the epic close (simplify, adversarial check, docs) runs automatically after the last merge. Never for one-way or hard-floor PRs
- **`/new-project`:** `/grilling`'s closing confirmation is CONFIRM #1, so it still has two stops
- **README:** version line points at `VERSION`; agent count fixed; says plainly that wired hooks and skill validators advise and never block
- **Path-scoped rule headers** now say they load on Read, Write, Edit or a single-file Bash read, matching `CLAUDE.md`
- **Glossary format:** bold other glossary terms inside a definition

- **`/create-pr` review: two axes replace the three tiers.** Spec + Standards always; the Standards reviewer searches the whole source tree for duplicated helpers (`MUST-FIX`). A security reviewer joins only for one-way changes or diffs touching auth, permissions, money movement or personal data. One pass; a second only when MUST-FIX fixes changed code. One-way changes keep the hard floor of a second full pass over the whole diff. With no spec, the Spec axis still runs against the commit messages and hunts bugs
- **The orchestrated task review is the same two-axis review**, and Step 3.7 reuses it when the ledger records it clean at the current `HEAD`, so a single-task PR is reviewed once, not twice
- **`/new-project` Phase 2 runs `/grilling`** (every question with a recommended answer) instead of a 4–8 question discovery
- **The 400-line service limit is a warning**, and splitting a file by copying shared logic is forbidden

### Fixed

- **`/wizard` template** died before its first prompt on a terminal without dim text (`TERM=ansi`)
- **`forge task ls --status`** accepted one value only, so `/run-epic`'s `--status ready,in_progress,pending` termination check always read empty; it now takes a comma list
- **`/wizard` template:** `WIZARD_NO_OPEN=1` prints URLs instead of opening a browser and skips `gh` (the test sets it)

## [v4.10.0] — 2026-12-03

> Minor. SessionStart output now fits under Claude Code's 10,000-char hook cap, so a large memory store is no longer lost at session start; every memory entry carries a date. Skills lean on Claude Code's built-in `/steward`, `/ship`, `/code-review`, `/simplify` and `/run`. **Behaviour change to know about:** `/security-review` is renamed `/security-audit` (the old name shadowed Claude Code's built-in command); refresh removes the old directory from consumers.

### Added

- **`skills/steward/SKILL.md`** — repo instructions read by Claude Code's built-in `/steward` and `/ship` PR watch: triage buckets, checks before a fix push, hard floors handed back. `/create-pr` Steps 5–6 point at `/steward` instead of `/loop`, and Step 3.7 falls back to the built-in `/code-review high` when pr-review-toolkit is absent. `/refactor` runs a `/simplify` cleanup pass after behaviour is verified. `CLAUDE.md` names `/run` for UI verification and `/doctor prompt-audit` + `/skill-doctor` in the routing table

### Changed

- **`/security-review` renamed `/security-audit`** — the framework skill shadowed Claude Code's built-in `/security-review`; `cut-paths.txt` retires the old directory on the next refresh
- **`CLAUDE.md`: path-scoped rules also load on Write, Edit and single-file Bash reads** (`cat`, `head`), not only Read

### Fixed

- **SessionStart output fits under Claude Code's 10,000-char hook cap.** Output over the cap is saved to a file and Claude sees only a 2,000-char preview, so a consumer with an 18 KB `key-facts.md` lost most of its memory every session. One 9,500-char budget now bounds the whole output; the memory index is trimmed before `key-facts.md` (index lines are pointers, key facts are the facts), each with a note to read the file in full. `forge doctor` checks the combined size against the same budget
- **`/reconcile-memory` described the old 20,000-char per-file cap**; it now describes the 9,500-char budget, and `forge doctor` warns at 8,000 combined (was 6,000) so a correctly reconciled store is no longer flagged
- **Undated memory entries were cut first at SessionStart** — they sorted last in `index.md` and were usually the newest. `forge memory reindex` now writes a `- **Date:**` line under each undated entry (the date the heading first appeared in git, else today); reindex runs on every refresh, so consumers are backfilled there
- **`AGENTS.template.md` trailing spaces** that consumers' whitespace hooks kept rewriting are stripped

## [v4.9.0] — 2026-10-23

> Minor. The main agent now orchestrates by default: subagents implement and review each task in `/run-epic` and `/new-feature`, behind one yes/no question. Seven skills arrive from mattpocock/skills (`/grilling`, `/domain-modeling`, `/codebase-design`, `/improve-codebase-architecture`, `/prototype`, `/wizard`, `/compass`) and the existing ones are rebuilt on their disciplines; `/create-pr` scales review depth by door and blast radius; `/reflect` can retro a past session; forge-band loads per project by default. Task-registry internals are deepened with no CLI change. **Behaviour changes to know about:** the orchestration question defaults to yes, and refresh enables forge-band in every project unless it sets `forge-band@forge-flow: false`.

### Added

- **Orchestrated (subagent-driven) development is the default for `/run-epic` and `/new-feature`**, behind one question at their existing confirmation point. The main agent orchestrates and verifies; a fresh implementer subagent per task (routed by effort tier), a spec + quality task review, and a capped five-round fix loop do the work. Answer *no* to keep the inline path. Protocol: `skills/_shared/orchestrated-development.md`, ported from obra/superpowers `subagent-driven-development` (MIT).
- **`/compass`** (ported from mattpocock/skills `wayfinder`, MIT): plan work too big and foggy for one session as a map epic of `decision:` tickets — research, prototype, grilling, task — resolved one per session until the route is clear. `/run-epic` skips decision tickets.
- **`/create-pr` review tiers.** Door and blast radius, classified from diff signals, now decide review depth: tier 1 (two-way, narrow) is the previous set; tier 2 (two-way, wide) runs every specialist; tier 3 (one-way) adds `security-boss` and a second full pass after fixes. Hard-floor domains are always one-way.
- **`/reflect retro <session>`** runs the learning pass on a past session from its transcript (`Tools/transcript_digest.py`), and `/reflect` now checks steering files (CLAUDE.md/AGENTS.md) for instructions that belong in standards or a check.

- **Six skills ported from mattpocock/skills (MIT; `THIRD-PARTY-NOTICES.md`).** `/grilling` — a design-tree interview asked in rounds, every answerable question at once with a recommended answer, facts looked up rather than asked (`--docs` also runs `/domain-modeling`). `/domain-modeling` — challenges terms, writes a root `GLOSSARY.md` inline (now a Tier 2 doc, `reference/00` §3.1), offers ADRs in `reference/06` only when a decision is hard to reverse, surprising and a real trade-off. `/improve-codebase-architecture` — surveys git hot spots for shallow modules and renders a visual HTML report with before/after diagrams, then grills the chosen candidate; changes no code. `/codebase-design` — the deep-module vocabulary (module, interface, depth, seam, adapter, leverage, locality), deepening and design-it-twice. `/prototype` — throwaway logic demos (one HTML file) or UI variants (`?variant=` switcher), kept on a `prototype/<name>` branch. `/wizard` — generates a bash walkthrough for steps only a human can do.

- **`claude plugin eval` pilot suite for skills** (`tests/plugin-evals/`). Anthropic's eval command loads the framework's `skills/` and `agents/` as a plugin (via an eval-only `.claude-plugin/plugin.json`, excluded from every installer copy), runs each case three times with and without it, and reports `Δ` — what a skill adds. Four cases, all free graders: `/fix-bug` runs a command before its first edit and parameterises the query in a seeded login app; `/create-pr` and `/vet-idea` trigger on natural phrasing; a plain question triggers no skill. Runs use the normal Claude Code login and count against plan usage — always pass `--max-cost-usd`, run by hand.

- **`forge-band` mod** (`mods/forge-band/`, Claude Code v2.1.287+). A bordered band above the prompt: prompt-cache countdown (60 minutes from the last main-thread reply, an estimate), context size, next ready task, registry drift, and buttons for `/reflect status|resume|handoff` and `/run-epic` (Run needs a confirming second press). The band's refresh only reads; a button press runs its skill, which may write (`/run-epic`, `/reflect handoff`). Buttons for skills a project lacks are hidden. Refresh copies it to `.claude/mods/` and enables it by default through the vendored `forge-flow` marketplace (`extraKnownMarketplaces` + `enabledPlugins` in `.claude/settings.json`; set `forge-band@forge-flow` to `false` to keep it off — refresh respects that).

### Changed

- **Task-registry internals deepened (no CLI change).** `scripts/forge/task_file.py` is now the one owner of the task body-file format (frontmatter parse/rewrite, YAML quoting, lookup, scope block, the `docs/epics` walk); `registry_ops` and `check_consistency` both go through it instead of each carrying copies. `check_consistency` only detects; `--fix` calls `registry_ops.reconcile()`, which owns the fix order. `registry_ops.registry_transaction()` replaces 15 hand-written lock/load/stats/save sequences, and one `_cli_errors` decorator replaces 19 copies of the CLI's except blocks — exit codes verified identical old vs new and pinned in `tests/forge/test_cli_errors.py`. Two small deltas: a quoted `status:` in frontmatter is unquoted before comparison, and task-file mirrors now run just before the registry save (same lock) rather than just after.

- **Framework text audit (T956–T960).** Six statements that were false about the system corrected (notably `/migrate`'s rollback command is `./.claude_restore.sh`). Always-on text (CLAUDE.md + 7 unscoped rules) cut from 35.1 to 32.3 KB; within-skill duplication, weak pointers, no-op sentences and unpaired negations removed across 20+ skills.
- **Refresh keeps replaced reference templates out (T961).** A consumer that populated `reference/NN-*.md` and deleted the template no longer gets it back; `verify.sh` no longer reports it missing (refresh used to exit 1). Fresh installs still get all nine.
- **forge-band loads per project, on by default** via the vendored `forge-flow` marketplace (`mods/.claude-plugin/marketplace.json`): the settings merge writes `extraKnownMarketplaces` + `enabledPlugins` into each project's `.claude/settings.json`, re-sets the marketplace on every refresh, and leaves a project's `forge-band@forge-flow: false` alone. Verified live in a consumer (T940).
- **Three skill descriptions were invalid YAML** (`ISA`, `improve-codebase-architecture`, `prototype` — `: ` inside an unquoted value); quoted, and every SKILL.md frontmatter is now parsed in a wiring test.

- **Existing skills rebuilt on the ported disciplines.** `/fix-bug` now requires a tight feedback loop that goes red on the bug before any theory, then minimise → 3–5 falsifiable hypotheses → tagged `[DEBUG-xxxx]` instrumentation → regression test at a seam that reproduces the call site; it governs whatever debugging plugins are installed. `/create-pr` Step 3.7 adds a Standards axis (documented standards + a Fowler smell baseline that never blocks alone) and a Spec axis (task, intent, ISA) reported side by side, plus `review-since <ref>`; PR bodies lead with the smallest visual, before/after evidence, and a one-way/two-way door call. The ISA Interview asks a whole round of ready decisions at once. `/intent promote` slices tasks as tracer bullets with blocking edges. `/refactor` sequences wide refactors as expand → migrate → contract. `/reflect` turns mechanical mistakes into check tasks instead of written learnings. `rules/testing.md` adds pre-agreed seams and the implementation-coupled / tautological / horizontal-slicing anti-patterns. `reference/06` gains the three-condition ADR test. `skills/_shared/skill-authoring.md` absorbs the writing-for-agents guide (context pointers, completion criteria, leading words, pruning).

- **Two always-on rules cut to their binding core** (every session of every consumer pays for them). `rules/framework-vs-project-root.md` 7.1 → 1.9 KB and `rules/dependencies.md` 5.4 → 2.0 KB; both stay unscoped hard floors. The worked detail moved verbatim to `reference/framework-roots.md` (marker history, resolver code, sidecar rationale) and `reference/dependencies-setup.md` (uv/bun/npm/cargo enforcement, the CLAUDE.md agent snippet), which nothing auto-loads.

### Fixed

- **Installer dropped every nested `.claude-plugin/`.** The rsync exclude for the framework's eval-only manifest was unanchored, so it also stripped `plugin.json` from mods and left them unloadable. Anchored to `/.claude-plugin` in all three copies; `install.ps1` already matched from the root.
- **`evals.py` runs tested plain Claude, not Forge Flow** (v4.8.0 regression). The temp workspace introduced in v4.8.0 held a fixture app and no framework, so a run loaded none of the `CLAUDE.md`/rules a case guards. Each run now installs the framework into the temp dir as `.claude/` with a root `CLAUDE.md` importing it. `evals.py` is now scoped to always-on doctrine (`CLAUDE.md`, `rules/`), which plugin eval cannot load; the `/fix-bug` case moved to the plugin suite. `no-claim-without-a-probe` gains a `tool_called` check, so an answer that names `settings.json` without reading it fails.

## [v4.8.0] — 2026-10-02

> Minor. Every skill becomes a short router with an index, following Anthropic's skill-authoring guidance; model routing catches up to Claude Opus 5.5 and Sonnet 5.5; two tier-worker agents make the effort half of a route real; `/ui-ux-pro-max` is removed and the deferred backlog is cleared.

### Changed

- **All 27 skills restructured to a router layout** (`skills/_shared/skill-authoring.md`). `SKILL.md` keeps the steps, gates, exit codes and key rules, opens with an `## Index` that routes to bundled files (templates, worked examples, long sub-flows, rationale), and stays within 200 lines / 10 KB. Why the budget: after auto-compaction Claude Code keeps only the first 5,000 tokens of an invoked skill, so a long skill lost its tail mid-session. The three largest drop from 20.8–24.8 KB to 9.9–10.2 KB (create-pr, preflight-ci, new-project); all `SKILL.md` files together go from 236 KB to 185 KB (ui-ux-pro-max removal included). Bundled files over 100 lines open with a `## Contents` list; bundled files no longer name each other or reach into another skill's files, so every reference is one level deep from `SKILL.md`. The "Quick Scan" convention is retired in favour of the Index.
- **Every skill description says when to use it.** Ten skills had no `Use when …` clause (build, create-pr, diagnose-ci, frontend-design, preflight-ci, refactor, release, security-review, triage-incident, vet-idea); the description is what triggers a skill.
- **Model routing refreshed for the 5.5 generation** (`skills/_shared/model-routing.md`). Cites the Claude Opus 5.5 and Sonnet 5.5 guides; E2 starts at `sonnet` @ `medium` (Sonnet 5.5's recommended start for well-specified agentic coding); `opus` @ `low` joins the sweep column as first challenger (Opus 5.5's guide: `low` "comes close" to `medium` on coding at much lower cost), with 2026-10 prices shown. Documents that Claude Haiku 4.5 does not accept `effort`, so E1 is a model-only route until the `haiku` alias resolves to Haiku 5.5 — a model change that calls for a re-sweep.
- `/run-epic --parallel` dispatches E1/E2 tasks to the tier workers instead of `general-purpose` with a model only. Hard-floor tasks still go to `general-purpose` at the session model.
- `CONTRIBUTING.md`'s "Don't duplicate the harness" section notes that the Opus 5.5 guide keeps the Opus 5 prompting patterns in force. `run-epic/AUTONOMY.md` records why the Opus 5.5 unattended-run paragraph is not added: the existing block already covers the four early-stop shapes it names.

### Added

- **`agents/worker-e1.md` (`haiku` @ `low`) and `agents/worker-e2.md` (`sonnet` @ `medium`).** The Agent tool takes `model` only; effort comes from a named agent's frontmatter. Until now no agent carried `effort:`, so every routed dispatch ran at the session's effort.
- **`tests/wiring/test_skill_structure.py`** enforces the layout: Index near the top, size budget, `Use when` description ≤1,024 chars, contents list on long bundled files, no orphaned or dangling bundled files, one-level references, manifest ↔ skill dirs, no descriptions in the manifest, every manifest validator exists.
- **Eval runner sees what the agent did, not only what it said** (`scripts/forge/evals.py`). Runs record `claude -p --output-format stream-json`; new `tool_called` and `tool_order` checks assert on tool calls, and `fix-bug-reproduces-first` now fails a run that claims a reproduction but never ran a command before its first edit. Each run happens in a temp copy of a fixture project (`tests/evals/projects/login-apostrophe/`, a real SQL-interpolation bug) instead of the repo root, and `--runs N` gates on a pass rate. Billing stays API-key-only.

### Removed

- **`/ui-ux-pro-max`** — a 628 KB design catalog (CSV tables + search scripts) that no workflow used; `/frontend-design` and Anthropic's frontend-design plugin cover design direction. Listed in `cut-paths.txt`, so the next refresh removes it from consumers.
- The skills manifest no longer repeats each skill's description (the `SKILL.md` frontmatter is the one copy) and no longer names the `release_changelog.py` validator, which was deliberately removed in v4.0.0.

### Fixed

- `/preflight-ci`'s summary listed exit codes 0/2/3/4; the body also uses 5 (a self-skipped job). The core now lists all five.
- `/create-pr`'s steps ran 3, 3.6, 3.7, 3.8, 3.5; the documentation step is now 3.9.
- **`config-evals` nightly CI red since 2026-09-19:** the offline job never installed pytest. It now installs pytest and pyyaml, as `tests.yml` does.
- **`tests/preflight/test_preflight.sh` had three stale failures:** it expected the v1 hook sentinel (now v2), an old `CLAUDE.md` table layout, and flagged a code comment as a `git push` call. 17/17 now; the push guard still catches a real call.
- `CHEATSHEET.md` and `docs/USER-GUIDE.md` claimed 24 skills; the hard-coded counts are gone.

## [v4.7.9] — 2026-09-24

> Patch. Cuts the framework's always-on rules from 46 KB to 29 KB, and makes `forge doctor` report everything a session loads before its first prompt.

### Changed

- **Seven advisory rules now load only when Claude reads a matching file.** `testing`, `release-engineering`, `hooks`, `error-handling`, `observability`, `patterns` and `coding-style` carry `paths:` frontmatter (test files; changelog/version/store config; hook scripts and settings; source files), so a docs-only or planning session no longer pays for them: shipped always-on rules drop from 46.5 KB to 28.8 KB (~4k tokens a session). The hard floors — `agent-verification`, `security`, `migrations`, `privacy`, `dependencies`, `framework-vs-project-root` — and `git-workflow` stay unscoped: path-scoped rules fire on the Read tool only, and a session that reaches a migration through Bash would never see a scoped copy. `CLAUDE.md` names the seven so a session that reached their files through Bash still knows to read them, each scoped rule's header now says how it loads, and `tests/wiring/test_rules_budget.py` pins both lists, the frontmatter, and a separate 32 KB always-on budget.

### Added

- **`forge doctor` `startup-context` check.** Totals what loads before the first prompt that the framework and project control — root `CLAUDE.md`/`CLAUDE.local.md` with every `@import` expanded (four hops, code spans and fences excluded, as Claude Code does), always-on rules including sidecars, and the capped memory injection — and warns above 100 KB (~25k tokens), naming the four largest files. Each piece had its own check or none; nothing reported the sum. On the two consumers measured: 138 KB (warns, largest an `@AGENTS.md` import) and 77 KB.

## [v4.7.8] — 2026-09-24

> Patch. Upstreams a consumer's PR-template fix so the next refresh stops undoing it.

### Changed

- **`/create-pr` medium and large PR summaries lose their sentence counts** ("1-2 sentences", "2-3 sentences") and say who the summary is for instead — the same numeric-cap pattern v4.7.4 removed from the bullet lists. The small template keeps its one-line summary, which is a format, not a budget. From a consumer that had already made the change locally.

## [v4.7.7] — 2026-09-24

> Patch. Stops the `forge` shorthand failing under zsh.

### Fixed

- **`$FORGE task ls` fails under zsh — `forge` is now documented as a shell function.** Skills say `forge task ls`, but a Bash tool call has no alias (each call is a fresh non-interactive shell), so the model invented `FORGE="python3 .claude/scripts/forge/forge.py"; $FORGE …`. zsh does not word-split an unquoted parameter, so the whole string was looked up as one command name: `no such file or directory: python3 .claude/scripts/forge/forge.py`, 180 times across session logs. `CLAUDE.md` now gives `forge() { python3 .claude/scripts/forge/forge.py "$@"; }`, which takes its arguments as words in every shell. A wiring test pins the function and rejects the variable form in any shipped doc.

## [v4.7.6] — 2026-09-24

> Patch. Stops refresh re-adding permission rules a consumer removed, fixes `task ls --json` ordering, and lands a second prompt-audit pass.

### Fixed

- **`Write(.claude/**)`, `Write(docs/tasks/**)` and `Write(docs/project-memory/**)` are retired from the shipped `allow` set.** They error in the CLI, and the `Edit(...)` rule beside each already covers the same path. One consumer removed them by hand on 2026-09-15 and the union merge put them straight back on its next refresh — the same failure as `Bash(awk *)` in v4.7.4. Listed under `_retired_permissions.allow` so the merge removes them from consumers; a wiring test pins that none ships and that each keeps its `Edit(...)` twin.
- **`forge task ls --json` now returns the same (epic priority, task priority, id) order as the plain listing.** The sort ran after the `--json` branch had returned, so JSON callers — including `/run-epic`'s `.[0]` pick — got registry insertion order. Regression test in `tests/forge/test_task_ls_legacy_priority.py`.
- **`/audit-rules` no longer runs `find`** to list governance files; a glob lists the same flat `rules/` directory.

### Changed

- **Second prompt-audit pass.** Contradictions and dangling references fixed: `/run-epic` now names E99 as the one sanctioned place outside the current epic to file derived work, and logs each filing instead of filing "silently"; the review-bot mention is described as config-driven everywhere (six places still called `@codex` mandatory); `CLAUDE.md` says rules load at session start, matching the rule headers; pointers to a non-existent `CHECKS.md`, `.claude/security/`, `frontend-design/reference/` and "Concision rules" section now point at what exists. Dated scaffolding removed: v2/v3 migration asides, a step-count quota and two extra confirmation stops in `/new-feature`, an always-on TDD-guidance dispatch, an eight-item re-check of what `forge task complete` does atomically, and a scripted four-step assumption stress-test in the Algorithm (now the outcome it existed for). `rules/hooks.md`'s removal history moved to `CONTRIBUTING.md`. `audit-rules` and `reflect` descriptions rewritten as trigger text. No gate was relaxed.

## [v4.7.5] — 2026-09-24

> Patch. Upstreams a consumer's fix so the next refresh stops undoing it.

### Fixed

- **Task and ISA names broke every YAML reader except forge's own.** `templates/task.md` and `templates/isa.md` wrote `name: {{TASK_NAME}}` raw, so a colon or `#` made the frontmatter unparseable to any YAML tool; forge's regex reader coped, which is why it went unnoticed. A raw newline was worse — it split the line and the regex reader silently kept the first half — and names YAML types implicitly (`true`, `No`, `<<`, `=`) came back as the wrong type. The templates now take `{{TASK_NAME_YAML}}`; `_yaml_quote_if_needed` also quotes on control characters (C0, C1, NEL, LS/PS), YAML-typed starts and keywords, and escapes controls as `\n` / `\xNN`; `_yaml_unquote_scalar` decodes in one pass (sequential `replace()` re-read an escaped backslash followed by `n` as a newline); epic body files use the same encoder; the dashboard renderer carries a dependency-free twin of the decoder so it shows the name, not its escapes. One consumer had already re-quoted 24 task files — a refresh without this fix would have left its reader unable to decode them. 38 tests, 14 red before the fix.

## [v4.7.4] — 2026-09-24

> Patch. Publishes consumer-found fixes developed on a local branch as unpublished `v4.5.1`/`v4.6.0` (2026-09-07) and merged onto `v4.7.3` on 2026-09-13 — two of them patches a consumer had been re-applying by hand after every refresh, the third the installer behaviour that kept eating them — plus a prompt audit of the shipped skills and rules.

### Changed

- **Dated prompt patterns removed from shipped skills and rules.** An audit against the current model generation found nine: numeric word/bullet caps in the `/create-pr` PR templates that contradicted `report-format.md`'s substance-sets-length rule; one consumer project's epic and PR IDs baked into `/audit-task-status` as examples; an incident-history table in the always-loaded `rules/agent-verification.md` (compressed to one generic example — every rule bullet kept); the Algorithm's verbatim re-read step (now an every-ask completeness gate anchored to the OBSERVE restatement); a `CRITICAL PRINCIPLE` and a `MUST` rewritten at normal volume with their reasons; two dangling task-ID / incident-date references; and a "validate mentally" instruction replaced by a real render check. No gate was relaxed.

### Fixed

- **The installer deleted a consumer's own hook wiring on every refresh.** The settings merge did `pr_hooks[event] = entries` — the framework's list replaced the consumer's outright — so any project-added matcher in an event the framework also ships was deleted. One consumer's production guard, a `PreToolUse` hook, was silently disarmed by v4.2.0, v4.4.1 and v4.5.1 in turn; `install.sh` reported success every time, and a disarmed guard looks exactly like a guard with nothing to block. Each occurrence was caught only because that project kept its own test suite and a runbook telling someone to re-wire it by hand — the wrong shape, making a security control the consumer's chore on a schedule the framework sets. Framework wiring still wins over *framework* wiring (a consumer cannot pin a stale copy of a framework hook, which is what the whole-list replace was really protecting); the split is by command path, a hook running something under `.claude/hooks/` being framework territory. Six tests against the real merge block, three red beforehand, covering preservation, framework-wins, no duplication, the mixed-matcher case, idempotence, and an event the framework does not ship.
- **Ambient `.env` discovery is gated on the layer actually being read (T077).** The preflight generator sources every discovered `.env` with `set -a`, which exports into the process environment of *every* step — so the real consumers were npm lifecycle scripts and bundler plugins, not the named steps, and an ambient root `.env` handed `JWT_SECRET`, `SERVICE_ROLE_KEY`, `POSTGRES_PASSWORD` and `VAULT_ENC_KEY` to every generated job whether or not anything asked. `discover_env_files()` takes `explicit_only`, suppressing **ambient** discovery only — an explicit `[tool.forge.preflight] env_files` override still resolves, because an operator who named a layer asked for it. The consumer's load-bearing signal was too narrow to ship as-is: it reused a flag computed only inside the Compose-rewrite branch, so a project with no Compose file, or whose workflow already carries bash-style `${NAME:-}` refs, would have silently lost a layer its CI mirror needs. Replaced with `_env_layer_is_load_bearing(jobs)`, recognising both the pre-rewrite `${{ env.NAME }}` marker and a workflow-authored ref, scoped to `env:` values rather than `run:` bodies. Five tests, including one pinning the **call site** end to end — in the consumer the parameter and the argument were reverted independently, and a unit test alone stayed green.
- **`/audit-task-status` read one counter idiom and ticked the epics it could not read.** Epic files are human-authored prose and each project settles on its own phrasing, so the lone `N total … M completed` regex matched none of one consumer's epics — every one wrote `**Status:** in_progress — 23/50 tasks completed`. And with `claimed=None`, `stale` is False, so the flag printed a green tick beside an epic nothing had checked: section [3] passed vacuously for a whole repo while E01's counter had drifted to 23/50 against a registry saying 32/56. `parse_counter_claim()` now tries four idioms, header lines first so a progress-log sentence is not mistaken for the current claim, with the whole-text fallback preserving previous behaviour; an unparseable counter renders `– … (NOT CHECKED — no counter line found; verify by hand)`. Nine tests; the rendering half runs the real CLI against a fixture project and was verified to go red when the flag line alone is reverted — a parser that matches nothing must not be indistinguishable from a clean audit.
- **The project-memory index counted the template as a memory, and could not read a date it was looking straight at.** Two defects in `memory_index.parse_entries`, one reported by a consumer through `/intent`, one found while verifying that report across two consumers. (1) The shipped template's entry example lives in an HTML comment and the parser did not strip comments, so **every project on the current template** indexed `## <one-line symptom>` as a real entry — 3 phantoms in one consumer, whose `decisions.md` was 1 parsed entry and 0 real ones. (2) A consumer stamping dates in the heading (`## [2026-06-23] Title`) with no `**Date:**` field landed every entry in the undated bucket, so the documented "newest first" degraded silently to file order: 12 parsed, 0 dated, 9 of them scaffolding headings. Both failures are quiet — the index looks populated and plausible — on the one file the SessionStart hook injects, which is the surface v4.5.0 set out to fix. Now: HTML comments and fenced code are blanked before parsing (line positions preserved, so the date lookahead is unaffected); a leading `[YYYY-MM-DD]` in the heading is read as the date and stripped from the title, with the `**Date:**` field still winning where it exists; and `Format`/`Entries` section headings and placeholders (a `<bracketed>` title, or one still carrying the literal `YYYY-MM-DD`) are not entries. The heading-date shape is drift from the template, not a second blessed convention — it is supported because the index has to survive drift rather than silently mis-order it. Reproduced red on three new tests, then green; verified against both consumers (one goes 12 entries/0 dated → 3/3 dated, the other 68 → 65 with the phantoms gone).
- **`Bash(awk *)` is withdrawn from the shipped `allow` set.** awk executes shell (`awk 'BEGIN{system(...)}'`), writes files via `print > "f"` and pipes to `sh`, so as an *allow* rule it granted unprompted arbitrary command execution and outranked every `ask` rule beneath it — none of `rm`, `git push`, `git reset --hard` or `ssh` match a command whose first word is `awk`. One consumer removed it on 2026-08-31 for exactly this reason and the union merge put it straight back on the next refresh. It is listed under `_retired_permissions.allow` so the merge removes it from consumers instead. `sed`, `grep` and `python3` cover the text slicing it was added for; awk still runs, it just prompts like any other Bash command.
- **A task could be left in a state the CLI could not resume.** The consistency checker's stale-lock fix clears the lock and leaves the task `in_progress` "for session resume", but `task lock` only accepted `ready` or `continuation` — so the resume it named was impossible without a detour through `unlock`. Found by a consumer resuming a handover. `lock` now accepts an `in_progress` task **with no lock**; one that still holds a lock is refused, naming the session and time that own it.

### Note

- The old "16 concurrent / 1000-agent" Workflow numbers were unverifiable and are **deleted, not corrected**. A Workflow's size ceiling is a per-session guideline the user sets in `/config`, not a fixed number this framework can state.

## [v4.7.3] — 2026-09-12

> Patch. Takes another 2.4 KB out of the per-session rules budget by moving installer doctrine to where framework developers read it.

### Changed

- **`rules/framework-vs-project-root.md` 9 537 → 7 047 B.** Roughly 5 KB of it answered a question only a framework developer asks — what rsyncs into a consumer's `.claude/`, the gitignore/exclude cross-check, the public-repo filter, which test guards the resolvers — and every consumer session was loading it at startup to get that answer. Moved to `CONTRIBUTING.md` → "What ships into a consumer's `.claude/`", with a pointer left behind. The consumer-facing half stays in the rule: root resolution, the false-positive markers, the new-file rule, and the sidecar mechanism including precedence and the `SKILL.local.md` pointer-line requirement, which a project needs at the moment it writes a sidecar. Shipped `rules/` 48 848 → 46 404 B. Reported from a consumer install.

## [v4.7.2] — 2026-09-12

> Patch. Fixes a command shipped broken in 4.7.1: in a vendored install `evals.py list` printed nothing and exited 0.

### Fixed

- **`scripts/forge/evals.py` resolved its cases directory to `.claude/`.** `Path(__file__).parents[2]` is the repo root when the framework is self-hosted but `.claude/` when vendored, and `install.sh` excludes `tests` from every rsync — so a consumer's runner looked for `.claude/tests/evals/cases`, a path that never exists, found nothing, printed nothing and exited 0. A command that appears to work and does not. It now resolves to `<project>/docs/evals/cases` when vendored, since a project's own eval cases are project data rather than framework code (`rules/framework-vs-project-root.md`), and `list` exits non-zero naming the directory it searched instead of succeeding silently.

## [v4.7.1] — 2026-09-12

> Patch. Fixes a `forge doctor` check that reported a correct install as unhealthy, and corrects a header that fourteen rule files had been telling readers for months. Also lands two opt-in mechanisms (config-regression evals, the test lock) — new capability in a patch release, called out here because the version number does not say so.

### Fixed

- **`forge doctor` compared bytes against a character threshold.** `check_memory` measured `st_size` and tested it against the hook's 20 000-*character* injection cap. Bytes are never fewer than characters, so any non-ASCII memory file read as larger than the hook sees it: a 19 823-character `key-facts.md` is 59 427 bytes, injected whole, and reported as "everything past the cap is silently dropped" with a non-zero exit. It measures decoded length now and keeps bytes for the readable size. Found by an external review of the 4.7.0 refresh; the sibling `check_rules_budget` was already correct, because its thresholds are named `_BYTES` and were fed bytes.
- **Fourteen rule files claimed to be "discovered on-demand via the `rules/*.md` glob".** Claude Code loads every `.claude/rules/*.md` at launch — "Rules without `paths` frontmatter are loaded at launch with the same priority as `.claude/CLAUDE.md`". The header is why the directory was never budgeted: authors write at reference length when the reader is assumed to have opted in. One consumer reached 133 KB of always-on rules, 68% of its startup context. Headers now state the cost in one line, and the explanation lives once in `CONTRIBUTING.md` — putting it in each file, or in a `rules/README.md`, would be fourteen copies inside one context window, which is the failure being fixed. Shipped `rules/` 55 199 → 47 KB.
- **`verify.sh` now treats `.claude/tests/` as a stray copy.** `install.sh` excludes `tests` from every rsync, so a copy under `.claude/` did not come from an installer — it came from someone copying files by hand, and it rots against the framework it was copied from.

### Added

- **Config-regression evals** (`scripts/forge/evals.py`, `tests/evals/`). A skill, rule, hook or CLAUDE.md edit is a behaviour change with no test; the wiring suite proves the framework is wired, not that a gate still fires. Recorded prompts replay against the current config with deterministic checks. **It spawns `claude` and spends money**, so it refuses to start without `FORGE_EVALS_BILLING=api`, refuses again inside a hook or agent loop, and a test fails if anything under `hooks/` so much as mentions it. The `check` subcommand applies a case's assertions to a transcript you already have and costs nothing.
- **The test lock** (`skills/damage-control/cookbook/install_test_lock.md`). A PreToolUse hook denying writes to paths in `.claude/.test-lock`, closing the "make the test green by editing the test" escape during `/fix-bug`. Opt-in, because framework hooks stay advisory. Fails open by design: no lock, an empty lock, or an unreadable one blocks nothing.
- **`forge doctor` reports the `rules/` always-on budget**, thresholded above the shipped baseline — a check that is red on a clean install gets ignored, so the framework's own baseline is pinned by a test instead.

### Changed

- `/fix-bug` sets and clears the test lock where a project has installed it; `/triage-incident` step 6 now requires an eval when a root cause traces to agent behaviour.

## [v4.7.0] — 2026-09-12

> Minor. Memory files are paid for on every session, forever. This release fixes three ways the framework let that bill grow silently, and adds the skill that brings it back down. Measured on a real consumer: SessionStart injection fell from 67 115 to 23 835 bytes.

### Added

- **`/reconcile-memory`** — shrinks bloated memory files back to what earns its per-session cost, without losing knowledge. The rule it works by is that **shape is the test, not size**: a 6 KB `key-facts.md` of one-line facts is healthy, a 6 KB narrative is not, at any size. Entries are classified keep / relocate / delete / merge, the plan is shown before anything is written, and apply runs through to `forge memory reindex`. Two stores are in scope — `docs/project-memory/` and the harness auto-memory — and the skill **reconciles each inside itself and never moves content between them**: they have different audiences, and a hook that inspects Write/Edit sees a file write rather than a `git commit`, so a note naming a client can reach committed history with nothing to catch it.
- **A memory check in `forge doctor`** — reports the size of the two injected files and flags a project whose `key-facts.md` has crossed the injection cap, because past the cap the hook truncates mid-file and only a session that reads the marker ever learns about it.

### Fixed

- **`key-facts.md` was injected whole, uncapped, at every SessionStart** on the strength of a comment asserting it was small; one consumer's had reached 63 KB. It now carries the same 20 000-character cap `index.md` already had, and the truncation marker names the size and the fix rather than failing silently.
- **`key-facts.md` injection was gated on a `- **`-prefixed line** — bold being an artefact of the template's example bullets, required nowhere in `MEMORY-SCHEMA.md`, which asks only for single lines. A perfectly conformant file of plain bullets was therefore **never injected at all**, with no error and nothing to notice. The gate now tests for content: HTML comments stripped, headings and the explanatory blockquote ignored, anything left is a fact. The pristine template still correctly skips.

### Changed

- **`Write(daily/**)` is retired from the shipped permission set**, replaced by `Edit(daily/**)`. Nothing needed it — the daily logs are written by hooks through Python `open()`, which bypasses permissions entirely — while `Write` on an existing log errors until it has been read. It is listed under `_retired_permissions` so the union merge removes it from consumers rather than re-adding it forever.

## [v4.6.0] — 2026-09-12

> Minor. Aligns the framework with Anthropic's Claude Opus 5 and Claude Fable 5.1 prompting guides. The framework was first audited for the anti-patterns both guides name — anti-formatting rules, "hold all findings for the final response", self-re-verification scaffolding, subagent-to-verify — and found clean; nothing was removed. What follows is what the guides call for that the framework did not yet have.

### Added

- **A written preservation contract for continuity artifacts** (`skills/_shared/continuity-preservation.md`). `/reflect handoff` and the `## Continuation Context` are client-side compaction: a long session is discarded and a short artifact stands in for it, and what the artifact drops is gone — the next session does not know it is missing and re-derives it, wrongly or not at all. The contract binds the six categories from the Fable 5.1 guide's compaction-summary instruction on every handoff, continuation and session-end write, and **completeness on the six outranks every brevity budget in the framework**. The handoff schema grows 5 fields → 7: `Constraints & Decisions` (stated exactly, never paraphrased) and `Specifics` (hard-to-reconstruct detail, kept verbatim) existed nowhere before, and a category with nowhere to go is a category that gets dropped. Counts are now **re-derived from their probe, never copied forward** — write `39 ready (forge task ls --ready, 2026-09-12)`, never `39 ready`; a stale count carried across a boundary is the observed defect this exists to stop.
- **`AUTONOMY.md` for `/run-epic`** — the Fable 5.1 guide's "Finish the whole task" block, scoped to the framework's one genuinely unattended skill. Without it a drain iteration ends with "Shall I apply this?" and burns with nobody there to answer. **It is deliberately quarantined**: never `CLAUDE.md`, never `rules/`, never an interactive skill, because the guide states the block also makes the model less likely to ask about genuinely ambiguous requests — correct for a drain, wrong for pair work. The framework's escalation gates, hard floors and rate limiters are written into the block as its stop list, so it constrains the loop rather than loosening it. The guide's "Exception" paragraph is omitted on purpose, and the reason is recorded in the file: a `/run-epic` task *is* the standing request for the change, so a rule to report-and-stop on reading a problem description would stall every `/fix-bug` task in the epic.
- **A spawn budget for `/run-epic --parallel`** (GUARDRAILS.md §5). `--max-agents` caps a *batch*, never a *run*: the defaults alone project `3 × 50 = 150` spawns for one invocation, and nothing counted them, so a run that exhausted an environment's subagent budget discovered it mid-epic. The loop now projects and reports the number at init, clamps `--max-agents` to the environment's real concurrency cap, counts spawns across the run, and **degrades to serial rather than spawning into a refusal**.
- **"Don't duplicate the harness"** (`CONTRIBUTING.md`) — a table of what Claude Code already injects (scope discipline, the corrections limiter, subagent caps, the parallel-tool-call nudge) and must not be restated, plus the audit grep for vetting an incoming plugin or skill pack written for an older model. Re-stating an instruction the harness already gives makes behaviour worse, not better; the Opus 5 guide is explicit that such instructions compound and add cost without improving results.

### Changed

- **Routing is now a pair — model *and* effort — not a model alone** (`skills/_shared/model-routing.md`). Both guides put effort first as the primary cost/latency control, and a bigger model at low effort is frequently cheaper *and* better than a smaller model at default effort — the trade a model-only table cannot express. Dispatches now name tier, model and effort (`E2 → sonnet @ medium`). **Effort has no per-dispatch argument**: it comes from an agent definition's `effort:` frontmatter, so routing a tier below the session's effort requires a named agent rather than an ad-hoc `general-purpose` call — verified against the subagents and SDK references, and stated in the file so nobody writes an effort argument that is silently nothing. Hard floors now bind both halves: a floor task never goes to a down-routed agent definition.
- **The fan-out ceiling is documented as the environment's, not the framework's.** `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH` (default `3`), `CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS` (default `20`), and the SDK's `maxBudgetUsd` query option, each with its behaviour at the limit. Two caveats that change how you bound a run: an **`ultracode` session is never refused by the concurrency cap**, so the fan-out most worth bounding is the one that env var does not bound — use the Workflow size guideline and spend instead; and a per-session total cap is **not** in the documented set, so it is honoured where an environment sets it but no default is documented and no guardrail depends on it existing.
- **Written-document length calibration** (`skills/_shared/report-format.md`, carried by every `templates/` file that authors a document). A feedback level caps a *report* and says nothing about files written to disk, which current models make longer. The rule cuts **both ways**: a document trimmed below its substance fails it exactly as a padded one does, and fails harder where content is load-bearing — the six preservation categories, an ISA's verification evidence, a task's acceptance criteria.
- **The routing table's sweep is the consuming project's job**, and says so. A route is only as good as the task shapes it was measured on, so a sweep run in the framework repo does not transfer to a consumer at all. The table ships as a defensible default every project inherits; the "Sweep against" column names the challenger (Fable at `low`, per its guide's instruction to include it wherever you would otherwise run a smaller model at a higher effort level); results land in that project's `model-routing.local.md`, which overrides the row without waiting on a framework release.
## [v4.5.0] — 2026-09-05

> Minor. Borrowed from Anthropic's AI-native SDLC playbook (2026-09): three things it had that the framework did not; the rest it already does more strictly. Plus two consumer-found fixes from the refresh that followed — one crash, one months-old blindness.

### Added

- **`/intent`** — the non-engineer entry point to the artifact chain. An intent is **change-sized, not epic-sized**: promote links it to the task ids it filed (`promoted → T###, T### (E0X)`), and links an epic only when it created that epic — first consumer run filed a one-tab bug into a 35-task epic and the original `promoted → E0X` wording claimed far more than it described. `/intent "<problem>"` brainstorms into a committed `intent/<slug>.md` (problem, outcome, affected users, constraints, open questions; template at `templates/intent.md`). `/intent promote` turns an *accepted* intent into a forge epic + tasks through the CLI and stamps the intent `promoted → E0X`. Capture and promote are separate on purpose: acceptance is a status edit by someone with authority, not a merge.
- **`templates/CLAUDE.template.md` — "Verifying your work"** block: build, test, lint, and single-file commands with what healthy output looks like, and the instruction to run all three and paste output before reporting done. `/new-project` now fills it from detected scripts and runs each once to record the healthy line; anything it could not run stays bracketed. This is the concrete form of "no claim without a probe" for a consumer project.
- **`templates/CLAUDE.template.md` — "Session hygiene"** block: set model and effort once (mid-session changes bust the prompt cache), `/clear` between tasks, `/context` once per fresh session, and a compact-instructions paragraph naming what survives `/compact`.
- **"What to run when" routing table** in the framework `CLAUDE.md` — request shape → skill, one place, read every session. Skills already chain to each other; this is the missing front door, and it names the skip rule (engineer at the terminal with a small clear change: no intent, go straight to `/new-feature`).
- **The loop closes at the back.** `/triage-incident` and `/security-review` now route a follow-up larger than a bounded fix through `/intent` instead of filing it as a task, so redesigns re-enter through acceptance.
- **Intent travels with the task.** `/intent promote` writes `Intent: intent/<slug>.md` into each task body; `/run-epic` reads the intent's Proposed outcome as the inherited done-criterion, and `/create-pr`'s pre-flight review asks whether the diff delivers it (a correct diff that does not do what was asked is MUST-FIX).
### Fixed

- **Every session started blind in consumers upgraded from v2.** `docs/project-memory/index.md` was still the v2 compiler's output (a Summary table reading 0/0/0) beside real entries — 56 in one consumer, 4 in another. v4 removed the compiler and never replaced it; the installer only created a *missing* index, so the fossil survived every refresh; and the SessionStart warning told you to run `/remember`, which has no rebuild. Now: **`forge memory reindex`** regenerates the index deterministically from the entry headings (both v2 `**Date:**` and v4 `- **Date:**` shapes, v2 table-of-contents heading skipped, newest first, idempotent); `install.sh` runs it on every refresh that keeps existing memory; the hook warning names the real command; `/remember` step 5 calls it instead of hand-editing. Windows `install.ps1` not updated — run the command manually there.
- **`task ls` crashed on a registry with v3 word priorities.** Consumers upgraded in place carry `"critical"`/`"high"`/`None` alongside v4 ints, and v4.4.0's sort key compared them raw — `TypeError` on a registry with 181 word-valued tasks, found on the first refresh after this release. `registry_ops.priority_rank` is now the one comparison path (words map critical→1 … low→4, digit strings parse, None/unknown fall to the default); both compare sites use it. Reproduced red, then green, with a regression test.

### Added (continued)

- **E99 backlog** with two deferred tasks from the same source: T917 config-regression evals (with the no-LLM-in-loops constraint written into the body) and T918 an opt-in hook that locks a committed failing test during `/fix-bug`.

## [v4.4.1] — 2026-08-30

> Patch. A consumer install ran v4.4.0's intended workflow and filed a field report; five findings, four confirmed against the code. The headline one is a shipped bug that fired on the exact command the release's own triage rule tells people to paste.

### Fixed

- **A promoted backlog epic jumped the entire queue.** `add_epic` defaulted `priority=1` (lower = higher), so `epic add E99 --status backlog` — the copy-pasteable command in `skills/_shared/task-triage.md` — produced an epic that outranked every roadmap epic under v4.4.0's new `(epic priority, task priority, id)` sort. Invisible while parked; fired the moment anyone followed the promote advice, re-introducing the exact pathology v4.4.0 exists to prevent. A `backlog` epic now defaults to **priority 99**, and an explicit `--priority` still wins. Reproduced before fixing, regression-tested end to end.
- **`DONE_FOR_DEPS` was declared twice** — `registry_ops.py` and `check_consistency.py` — with a comment naming code review as the thing keeping them in sync. That is the one-rule-two-lists shape `rules/agent-verification.md` exists to prevent, and plan 007's helper consolidation had simply missed it. `check_consistency` now imports the constant; a test asserts they are the same object.
- The `active-task-deps-on-backlog` advisory told you to "drop the dependency" when no command could do that. It now names `forge task set-deps`.

### Added

- **`forge epic set-priority <id> <n>`** — v4.4.0 made epic priority the primary sort key for `task ls`, its first time being load-bearing, while leaving it with no mutator. Combined with the bug above, that meant the CLI created a wrong priority it could not then correct, and `CLAUDE.md` forbids hand-editing the registry.
- **`forge task set-deps <id> --deps ...`** — a task's dependencies were fixed at `task add` time, which made the triage rule's **Blocker** answer ("express it as a `--deps` edge") unreachable for anything already in the queue. Refuses cycles (with the offending path), unknown ids, locked tasks and terminal tasks. Reconciles status in both directions: an unmet dep returns a `ready` task to `pending`; removing the last unmet dep promotes `pending` to `ready`.
- **`/audit-task-status` epic-priority audit** — flags active epics that all share one priority, or whose priorities equal their id numbers. Either shape means the sort key was never chosen, and v4.4.0 made it decisive. Backlog epics are excluded; their 99 is deliberate.
- **`epic status ... in_progress` states its own semantics** — promotion makes work *eligible*, not *urgent*, and now says so, naming `set-priority` for when you want otherwise.

### Changed

- `DONE_FOR_DEPS`'s docstring now spells out a consequence that had never been written down: because `pr_pending` counts as satisfied, **every dependency gate releases when a PR is opened, not when it merges.**
- `skills/_shared/task-triage.md` documents the backlog as a **WIP cap**, not just a hardening bucket: park every epic you are not currently draining and `task ls --ready` becomes the next-task list, with the judgement moved from selection time to promotion time. Credit to the field report for the framing.

## [v4.4.0] — 2026-08-30

> Queue release. Derived work — bugs, review findings, hardening gaps — used to land in the same flat pile as planned work, and `task ls --ready` did not even sort it. Reactive work therefore crowded out the roadmap by default. It now defers by default instead, into a `backlog` epic the owner promotes on their own schedule.

### Added

- **Backlog epics** (`registry_ops.backlog_epic_ids`, `EPIC_BACKLOG_STATUS`) — a task is *deferred* iff its epic's status is `backlog`. Single source of truth: no new task field, no new task status, `LEGAL_TRANSITIONS` untouched. `list_tasks()` excludes deferred tasks by default; `include_backlog=True` opts a view back in, and naming an epic explicitly always shows it.
- **`forge epic status <id> pending|in_progress|backlog`** — parks or promotes a whole epic in one command. `completed` stays exclusive to `epic complete`, which keeps its all-tasks-terminal guard, and is terminal.
- **`forge task move <id> --epic <id>`** — reassigns a task's epic. Four mutations, all required: the `epic` field, both epics' `tasks` lists, the body file (moved into the target epic's dir), and the file's `epic:` frontmatter — `_discover_task_file` globs by epic dir and the consistency checker mirrors frontmatter, so any omission produces drift. Refuses a locked task. Mis-filed tasks were previously permanent.
- **Shared triage rule** (`skills/_shared/task-triage.md`) — one question, three answers: *what breaks if this ships later?* → **Blocker** (fold into the current task, or make it a `--deps` edge) · **Next** (active epic) · **Deferred** (`--epic E99`). Deferred is the default. Hard floors — schema, auth, money paths, security — are never deferred by default. Pointed at from all six sites that file derived tasks: `/fix-bug`, `/create-pr` deferrals, `/security-review`, `/triage-incident`, `/run-epic`, and ALGORITHM's phased hardening.
- **Deferred-work reporting, count-only** — `task ls` prints one advisory line per backlog epic (`— 12 deferred in E99-hardening, oldest 24d`), including when the queue is empty, which is when it matters most; `epic complete` reports the same and names the promote command; `/audit-task-status` gains a **Backlog health** section; the dashboard registry view gains a `deferred` chip. No thresholds, no nags — it reports, it never tells you when to act. Revisit after two or three epics have run, with observed numbers.
- **Advisory consistency finding `active-task-deps-on-backlog`** — an active task depending on a task in a parked epic can never become ready, and nothing else surfaced that. `SEV_INFO`, never blocking, never auto-fixed: the resolution is a human call.

### Changed

- **`forge task ls` now sorts** by (epic priority, task priority, id). It previously returned registry insertion order, which made `run-epic/LOOP.md`'s documented "highest-priority ready task wins" false — the loop takes `.[0]`, so that sentence is only now accurate. New `--all` flag includes backlog epics.
- `visualize` gives a `backlog` epic its own muted column.

### Fixed

- `move_task` with a recorded `file` that is not on disk now drops the stale path instead of leaving one pointing into the old epic's directory; `task reconcile-files --apply` regenerates it.

## [v4.3.0] — 2026-08-29

> Correctness release. Four defects that all failed *silently* — a permission tier that never reached any consumer, a generator that destroyed project files it promised to preserve, reflection learnings written where refresh overwrites them, and hook wiring left pointing at deleted scripts. Plus a token-weight pass that removes framework text explaining how to reason, keeping every verification gate.

### Added

- **Four-field report contract** (`skills/_shared/report-format.md`) — finished work reports as Problem/Task · Action · Result + evidence pointer · Recommends, at a `low`/`medium`/`high` feedback level set by `/fb` or a project `CLAUDE.md`. Levels cap prose and never evidence: the Result pointer is mandatory at every level, so the format cannot decay into assertion-without-proof. Applies to delegated and finished work only — questions and mid-work narration stay plain prose.
- **"No claim without a probe"** (`CLAUDE.md`) — the universal the eight scoped evidence rules were all instances of. Native mode with no ISA and no subagent was covered by none of them. Marked load-bearing: not removable on the grounds that a newer model does it natively.
- **Bash permission tiers** (`hooks/settings.json`) — `ask` on `rm`, `git push`, `git reset --hard`, `git clean`, `chmod -R`, `chown`, `npm publish`, `docker rm/rmi`, `kubectl delete`, `ssh`; `deny` on `rm -rf /`, `rm -rf ~`, bare `find`. `ask` is what makes "destructive needs approval" hold in permissive modes, where an unlisted command simply runs. Interpreters are deliberately absent from `allow`: patterns are prefix matches, so `Bash(python3 x.py *)` would also match `python3 x.py && rm -rf ~`.
- **One-rule-two-lists doctrine** (`rules/agent-verification.md`) — the failure shape neither caller-sweep nor sibling-sweep catches: one rule encoded as a list in two places, correct at every site, one list shorter. Three instances shipped in this release cycle.

### Fixed

- **The `ask` permission tier never reached a single consumer.** `install_settings` enumerated `allow` and `deny` by name and silently dropped every other tier. Now iterates the framework's own tiers, so a future tier ships by existing. Falsifiable gate added (`tests/wiring/test_settings_merge_tiers.py`).
- **`/preflight-ci --regenerate` destroyed project-local shims.** It copied the framework's `_local_shims.sh` over `<out_dir>/_local_shims.sh` unconditionally, on a code comment's false premise that out_dir "is generated and gitignored" — it is tracked, and it is the path the docs tell people to edit. Reported in one project, found armed in a second carrying 176 lines of real shims. Now: absent → seed, identical → no-op, different → keep the project's copy and say so.
- **`/reflect` wrote learnings into framework `SKILL.md` files**, which every refresh overwrites — the exact thing `CLAUDE.md` forbids. Learnings now go to the `SKILL.local.md` sidecar, which is refresh-proof.
- **Hook wiring the framework dropped was never pruned**, leaving entries pointing at scripts the cut-paths sweep had deleted. Pruning is scoped to missing paths under `.claude/hooks/`; a consumer's own hooks and deliberately-empty events (`PreCompact`, `Stop`) are never touched.
- **The cut-paths anti-clobber denylist was shorter than the rsync's excludes** — a manifest entry could delete what refresh was careful to preserve. Added `docs/epics`, `ISA.md`, `settings.local.json` and the preflight shim, plus a pattern guard for `*.local.md` / `*.local.json` / `*.local/` sidecars.
- **`docs/permission-profiles.md` documented a feature removed in v4** — `/permissions`, `templates/permission-profiles.json`, `.claude/permission-state.json`, none of which exist. Rewritten to describe the system that does.
- Project-memory index is repaired on refresh and never silently absent.
- The skills manifest's workflow order is restored.

### Changed

- **Model routing is binding on every subagent dispatch**, not just `/run-epic --parallel`. Ad-hoc `Agent` calls consulted nothing and defaulted to the session model. Tier and model are now named at the call site.
- **Model-obsolete scaffolding removed** (T916) — trigger-keyword lists from 10 skill descriptions (9,510 → 8,387 chars, ~280 tokens every session in every project), the `ui-ux-pro-max` WCAG/HIG tutorial (−2,396 chars, the searchable CSV catalog untouched), `create-pr`'s concision bullets and shell-injection persuasion (−1,808 chars, both binding rules kept), `security-boss`'s OWASP tutorial (−667 chars), and the ALGORITHM read-back rows the harness's `Edit`/`Write` error contract already guarantees. 16 ISCs verified, 4 of them anti-criteria protecting every gate.
- **Forge Flow's own development artifacts are no longer tracked** — `ISA.md` and `docs/code-map.md` are this repo self-hosting, never shipped to consumers. Only what a project needs for Forge Flow to work is in git.
- **Algorithm doctrine v1.1.0 → v1.2.0 history relocated here** from `ALGORITHM/v1.2.0.md`. A doctrine file read at the start of every Algorithm task was carrying ~450 tokens of changelog. Its one operative clause (the finished-work-report carve-out) moved into the Doctrine section. The removals it recorded, for the record:
  - Removed all output ceremony: emoji phase banners, the mandatory final summary format, fixed-word-count scaffolds. Telemetry showed they aggravated the failure modes the doctrine exists to prevent (premature completion claims, truncated answers). The *checks* survive as prose; the formats do not.
  - Removed ISC count floors and thinking floors — criterion count is judgment, not a quota.
  - Removed time budgets from effort tiers — tiers describe scope, not stopwatch targets.
  - Escalation default inverted: Algorithm mode fires on explicit signals, not "anything else".
  - Folded in phased hardening (formerly `rules/phased-hardening.md`) under Anti-criteria.
  - Unchanged: phase order, reproduce-first, inline verification mandate, live-probe rule, re-read gate, Background Agent Checkpoint Discipline, plan-means-stop, Tier-2 authority.


## [v4.2.0] — 2026-08-02

> Minor release, dominated by the preflight CI-mirror hardening. Eight rounds of adversarial review found the local mirror could transcribe destructive commands, report green on a failed step, and skip whole jobs it should have run. Also adds a pre-push review gate that moves the review-fix loop off GitHub Actions, and `/setup-review-bot` to configure it.

### Added

- **`/setup-review-bot`** — configures both reviewers (post-PR mention + pre-push CLI) and writes the `AGENTS.md` they read. Interviews for the four things a reviewer cannot infer from code: authoritative documents, what counts as MUST-FIX in this repo, what to skip and why, and conventions that differ from the obvious default. Verifies the reviewer CLI resolves before writing config — an absent binary otherwise turns the pre-push gate into a silent skip that reads as a pass.
- **Pre-push local review gate** (`create-pr` Step 3.8, `git config forge.localReview`) — runs the review bot locally before the branch is pushed, so its findings cost nothing instead of a full Actions matrix each. Runs detached to overlap the Step 3.7 specialist fan-out. Capped at 3 rounds, never unattended, never in a hook or `/loop`.
- **`AGENTS.md` seeding** — `install.sh` seeds a template into the project root when a reviewer is configured and the file is missing. Only-if-missing permanently; the file is project data and is never overwritten.
- **`SKILL.local.md` sidecars** — project overrides for framework skills that survive a refresh, mirroring the existing `rules/*.local.md` pattern.
- **`forge task set-scope`** — post-hoc scope mutation, previously only settable at task creation.

### Fixed

- **Destructive commands are refused at generation time** — a volume prune or a compose teardown that takes volumes with it is never written into a local mirror, and the whole job self-skips rather than running without its precondition. An in-workflow `if [ "$CI" = true ]` guard cannot do this: the generator exports the workflow's own `env:` above every step body, so the guard is armed by the file an untrusted PR may edit.
- **A failed command inside a tracked step no longer reports green** — a subshell on the LHS of `||` had errexit suppressed inside its body, so a multi-command step whose first command failed exited 0.
- **Denylist evasions closed** — flag position (`rm -r -f /`), global docker options (`docker --context prod volume prune`), shell quoting (`docker volume "prune"`), line continuations, attached option values (`-Htcp://host`), and the `volume remove` alias.
- **Command injection in the review gate** — the branch substituted into the reviewer command is shell-quoted; `git check-ref-format` permits `;`, `$(…)` and backticks in a branch name. Review-bot output now reaches `gh` through `--body-file` rather than an inline `--body` string.
- **`if: false` and locally-unevaluable steps** are no longer mirrored, and no longer cause the whole job to be refused.
- **Mirrors regenerate when the denylist changes** — a fingerprint of the patterns is recorded in the lockfile, so a widened pattern invalidates stale scripts on its own rather than depending on someone remembering to bump the contract.
- **Generated script headers are project-relative**, not whatever `--project-root` the caller happened to spell — no machine-specific home path in a committed artifact.
- **Pre-push hook is found in linked worktrees**, where `.git` is a file and the naive path never existed.
- **A fresh checkout's first preflight run works** instead of demanding a manual `--regenerate`, and the generated scripts get the portability shim they source.
- **Code map indexes `export default function`** — Next.js App Router pages, layouts and error boundaries previously indexed with no symbols.

### Changed

- `GENERATOR_CONTRACT` 3 → 8. Existing `.forge/preflight/*.sh` regenerate automatically on the next run; no user action required.
- Skills and agents tables removed from `CLAUDE.md` — both duplicated sources the file already names.

## [v4.1.0] — 2026-07-07

> Minor release: the skills catch up to the v4.0.1 `epic add` CLI (they still described the pre-`epic add` process), and autonomous runs gain model-routed subagent dispatch. Docs/skills only — no CLI or interface changes.

### Added

- **Model-routed subagent dispatch** — `skills/_shared/model-routing.md`: the shared policy mapping task effort tiers to subagent models (E1 → `haiku`, E2 → `sonnet`, E3 → inherit, E4 → main loop only), hard floors for gate domains (schema/auth/money paths never down-route), a single-escalation-on-failure rule, and guidance on Workflow ("ultracode") fan-out and opt-in external executors. Wired into `/run-epic --parallel` dispatch, `agents/README.md` (`model:` frontmatter knob), and the CLAUDE.md agents section. All mechanisms are generally-available Claude Code features — works with any session model.

### Fixed

- **Skills caught up to `forge epic add`** (v4.0.1 shipped the CLI; the skills still described the pre-`epic add` process): `/new-project` now seeds epics via `epic add` — the empty registry skeleton is the only remaining sanctioned hand-write, and `templates/epic-minimal.md` is deleted (the CLI owns the epic-body format); `/run-epic`'s auto-file command dropped the nonexistent `--type` flag (classification lives in the name prefix); `/reflect resume` creates the epic before offering `task add` (was guaranteed `EpicNotFound` in its own empty-registry scenario); `/audit-task-status` no longer attributes task body files to `--isa`.
- `.gitignore` now excludes `.superpowers/` — plugin session ledgers, not framework content.

## [v4.0.1] — 2026-07-07

> Patch release: closes a task-registry integrity gap (epics had no creation path and `task add` silently orphaned tasks under unknown epics) plus install/CI/rules fixes surfaced while driving v4 through real consumer projects. No interface removals; daily-spine tools unchanged.

### Added

- **`forge epic add`** — the sanctioned atomic path to create an epic (registry entry + `docs/epics/<id>-<slug>/` dir + body file), mirroring `task add`. Previously the CLI had no way to create an epic, so callers had to hand-edit `registry.json` — the one mutation the framework otherwise forbids. `add_epic()` / `create_epic_dir()` in `registry_ops.py`; `create_epic_dir` reuses an existing `-untitled` fallback dir rather than duplicating.

### Fixed

- **`task add` no longer silently orphans a task under a non-existent epic.** It raised no error and appended the task with no back-reference in `registry.epics`, leaving the epic unrepresented — a *blocking, non-auto-fixable* consistency finding surfaced only later. It now raises `EpicNotFound` with an actionable message; `--allow-missing-epic` is the deliberate escape hatch for staged imports / test fixtures. New `EpicNotFound` / `EpicAlreadyExists` exceptions. (8 tests in `tests/forge/test_registry_ops.py`; full forge suite green.)
- **`install.sh` non-interactive runs survive prompts under `set -e`.** Three `read` prompts (project-memory overwrite, backup collision, verify) hit EOF on `--yes`/non-tty runs and killed the installer silently mid-run, skipping the settings/MCP/root-import steps. Non-interactive defaults now: keep existing memory, rotate (never destroy) existing backups, always verify. Found upgrading a v1.8.6 consumer.
- **Dependency-hygiene rule is now reachable.** The 7-day cool-down + pin-exact + earn-its-place discipline in `rules/dependencies.md` existed but had no trigger in the always-loaded `CLAUDE.md` domain gates — a rule nobody is told to read. Adding/updating a dependency now routes to it.
- **CI: dropped the `pip` cache** in `tests.yml` — it required a root `requirements`/`pyproject` this repo intentionally lacks, breaking the workflow. Diagnosed from the run log, not retry-pushed (per `/diagnose-ci` doctrine).

### Changed

- `.gitignore` now excludes the root `memories/` tree — advisory `/vet-idea` reports written there can carry personal context and should not enter the public repo.

## [v4.0.0] — 2026-07-03

> The subtractive release. A full-framework audit (four independent deep-audit passes + field inspection of consumer installs) found ~70% of the skills prose was restating the base model, native Claude Code features, or other parts of the framework — and that output ceremony measurably aggravated the failure modes the framework exists to prevent. v4 cuts to the load-bearing spine and fills the production-lifecycle gaps. Interfaces of the daily-spine tools (forge CLI, /reflect, /create-pr, /run-epic, preflight-ci, ISA) are unchanged.

### Removed

- **`/implement-features`** — an entire second task system (SQLite features.db, own locks/parallel-groups/resume) duplicating the forge registry. The registry + `/run-epic` is the one task system.
- **Automatic memory pipeline** (`memory-capture.py`, `flush.py`, `compile.py`, FTS5 archive) — broken at capture stage in every field install, and its design spawned LLM subprocesses from hooks (now categorically forbidden). `/remember` is the capture path.
- **`security/` command-validation pipeline + `security-check.py`** — evaluated commands, then discarded its own verdict into a channel nothing read. `/damage-control` hooks are the one blocking security layer.
- **`claude-md-reflect.py`** Stop hook (spawned headless `claude`); rule reflection is `/audit-rules`, run by a human.
- **`/pdf`**, **`/permissions`** — native Claude Code covers both.
- **`/post-implementation-check`** — third copy of the review pass; `/create-pr` Step 3.7 gates every PR already.
- **`/visualize` slash-skill** — `forge dashboard` serves the same renderers (Tools/ retained as the dashboard engine).
- **Vendored `frontend-design` course** (~3,900 lines) — replaced by a native-plugin-aware routing card with a self-contained fallback.
- **All numeric floors** — ISC floors (E2=8/E3=16/E4=32), thinking floors, feature-count floors ("simple project: 50-100 features"), the ≥5-wired-skills test floor. Floors manufacture padding; the splitting test and quality gates are the real mechanism.
- **All output ceremony** — emoji phase banners, the mandatory `━━━ 📃 SUMMARY` final format, fixed-word-count scaffolds, English response-parser tables ("Yes/Proceed → next phase"), checkpoint banners.
- **Orphaned governance** — `reference/11` (1,175-line spec the code never read), `15`–`19`, `protocols/`, `pipelines.yaml`, `release_changelog.py`, the reference/00 §9 "machine-enforceable JSON" parsed by nothing, ALGORITHM v1.0.0/v1.1.0 (archived).
- Rules merged/cut: `performance.md` (hollow), `agents.md` (→ agents/README), `phased-hardening.md` (→ ALGORITHM Anti-criteria).

### Added

- **`/triage-incident`** — production incident → stabilize → reproduce → fix → verify-in-prod → postmortem + prevention tasks. The lifecycle no longer ends at the merge.
- **`rules/migrations.md`** — expand/contract, rollback pairing, backup-verified-before-apply, RLS-with-table, batch backfills; wired as Algorithm **Gate E** (fires on schema-in-scope).
- **`rules/release-engineering.md`** — rollback verified before deploy, staged rollout defaults, feature-flag inventory ("what dormant thing could this release wake"), named post-release health signal.
- **`rules/privacy.md`** — POPIA-first data inventory (special categories: children's, health), retention defaults, real deletion, subject access, breach basics; `/new-project` discovery asks the privacy question.
- **`templates/renovate.json` + `templates/dependency-scan.yml`** — dependency surveillance (grouped updates + weekly OSV/bun-audit scan), aligned with `rules/dependencies.md` cool-down policy.
- **Validator advice now reaches the model** — `BaseValidator` emits PostToolUse `hookSpecificOutput.additionalContext` instead of stderr that the harness discards.

### Changed

- **Mode default inverted** — Native by default; Algorithm on explicit signals (multi-file, debugging, schema/auth/money, `/e3`+). The old "bias toward Algorithm, anything-else escalates" classifier put 41/41 real sessions into full ceremony.
- **ALGORITHM v1.2.0** — the verification harness (reproduce-first, probe tables, forbidden language, re-read gate, checkpoint discipline) kept in full; 497 lines → 175.
- **`/create-pr`** — review-bot coupling is config-aware (`git config forge.reviewBot`) instead of hardcoding `@codex`; contradictory CHECKPOINTS.md deleted.
- **`/fix-bug`** self-contained for bare installs (superpowers plugin used when present, not required).
- **`/release`** gained the release-safety checklist; gates 6 → 2.
- **Installers** — memory-only mode removed; rsync excludes fixed (no more `.venv`/cache junk shipped to consumers).
- **`/build`** — 3,904-line deploy wizard → 41-line stack-routing card (EAS/Vercel/Supabase first; Docker when the target needs it).
- ISA at E2 is an inline criteria checklist; the ISA document is required at E3+.

> Cockpit + visualisation + code-map intelligence. See `RELEASES.md` for the full release narrative; this entry captures the `/preflight-ci` fixes (T494–T498) that shipped in the same cycle.

### Fixed — `/preflight-ci` Compose-stack hardening (T494–T504)

A series of fixes made the `/preflight-ci` local mirror match a dev's actual Compose stack instead of CI's service-container assumptions: Compose host-port introspection, password env-ref substitution, layered `.env` sourcing, `pyproject.toml` overrides, and protocol-suffix (`/tcp`) port parsing. The original symptom was DB/Redis auth failures because generated scripts used CI ports/credentials rather than the local stack's. Net: `scripts/preflight/compose_introspector.py` (new) + `script_generator.py`/`preflight.py` wire-through, covered by 103 preflight unit tests. (Full per-task detail lived in the development PRs; collapsed here for the public changelog.)

### Added — Framework-shipped `permissions.deny` rules for build + cache paths

Per the [claude.com large-codebases guidance](https://code.claude.com/docs/en/large-codebases), `Read` deny rules block explicit file opens (Read tool, `cat`/`head`/`grep` with a denied path) on paths that waste context. `.gitignored` paths are already excluded by Claude's built-in search, but build outputs and caches that get committed (or that show up in greps anyway) leak into the model's read budget. Framework template now ships 22 deny entries covering the common surfaces:

- Build outputs: `dist`, `build`, `.next`, `.nuxt`, `.turbo`, `.parcel-cache`, `.vite`, `.svelte-kit`, `.angular`
- Python caches: `__pycache__`, `.pytest_cache`, `.mypy_cache`, `.ruff_cache`, `.tox`, `.venv`, `venv`
- Coverage: `htmlcov`, `coverage`
- Generated / minified: `*.generated.*`, `*.min.js`, `*.min.css`, `*.map`

- **`hooks/settings.json`** — new `permissions.deny` block + `_deny_note` explaining the recursive-search caveat (deny only blocks explicit opens; `grep -r` still matches inside denied paths).
- **`scripts/install/install.sh`** — `install_settings` merge logic now unions `permissions.deny` (not just `permissions.allow`), so deny rules added to the framework template reach existing consumers via `refresh-v3`, not only fresh installs.

Verified against a consumer project: refresh merged 22 deny rules into the consumer's `.claude/settings.json` correctly.

### Fixed — Dashboard misread its root in vendored installs (architectural)

The dashboard's `project_root()` walker used `CLAUDE.md` as a marker file, which false-positive'd on `.claude/CLAUDE.md` (every vendored install has one). The `/visualize` generator's `_shared.py:project_root()` had the same shape with `docs/code-map.json` as the marker, false-positive'ing whenever `install.sh` had leaked the framework dev repo's own code-map into `.claude/docs/`. Result: dashboard read `.claude/docs/tasks/registry.json` (missing or empty) instead of `<project>/docs/tasks/registry.json`. Tasks tab returned 404 in clean installs, or — when a stale `tasks.html` from the framework dev repo had been rsynced in — silently served fixture data ("E01 Authentication / E02 Dashboard") to consumer dashboards. Framework dev-repo testing didn't catch this because in self-hosting mode `framework_root` and `project_root` coincide.

**Fix:** introduce `framework_root()` derived structurally from `__file__` (`Path(__file__).resolve().parents[N]`), and derive `project_root()` from it (if `framework_root.name == ".claude"`, project_root is `framework_root.parent`; else walk up for `.git` only — `CLAUDE.md` and `docs/code-map.json` are NEVER markers). Applied to both `scripts/forge/dashboard/server.py` and `skills/visualize/Tools/_shared.py`. `_render_via_generator` now writes to `project_root/docs/visualizations/`, not `framework_root` — visualizations are project artifacts. Confirmed end-to-end against a consumer project: all 8 dashboard routes HTTP 200, real 513-task registry rendering, zero fixture-string leaks.

- **`scripts/forge/dashboard/server.py`** — `framework_root()` + reworked `project_root()` + output landing fix.
- **`skills/visualize/Tools/_shared.py`** — same pattern, no marker-file walk.
- **`tests/dashboard/test_root_resolution.py`** — 6 tests synthesizing vendored installs and asserting both false-positive markers are ignored, including self-hosting case where the two roots legitimately coincide.
- **`tests/dashboard/test_tasks_smoke.py`** — end-to-end assertion that rendered HTML contains the project's real epic IDs and does NOT contain the fixture marker string `User authentication system`.

All 106 framework tests pass.

### Fixed — `install.sh` rsync was leaking framework `docs/` into consumer `.claude/`

The framework dev repo's `docs/` tree (self-documentation: code-map of the framework, planning history, debug audits, the framework's own task ISAs, orphan reference docs) was rsyncing into every consumer's `.claude/docs/`. None of it is referenced by framework runtime code, settings.json, templates, or `@`-imports. Pure pollution of consumer projects.

**Fix:** all three install modes (`fresh`, `refresh-framework`, `refresh-v3`) now exclude `docs/` entirely via `--exclude='docs'` + `--exclude='docs/**'`. Post-rsync cleanup adds `rm -rf <project>/.claude/docs/` + `<project>/.claude/daily/` + `<project>/.claude/scripts/memory/` to heal past leaks (these are all project_root data, never framework_root code).

### Removed — Framework-internal docs untracked from framework git

Prep for framework repo going public. Pure framework dev artifacts removed from git tracking (kept on disk for framework dev's own use, gitignored to prevent re-tracking):

- `docs/forge-flow/` (7 files: v2→v3 migration planning history)
- `docs/debug/create-pr-audit-2026-05-12.md` (dated dev audit)
- `docs/permission-profiles.md`, `docs/rules-system.md` (orphan reference docs)
- `docs/tasks/F-*/ISA.md` (5 files) and `docs/tasks/T001-heartbeat-commits/ISA.md` (framework's own task ISAs)

Only `docs/code-map.md` remains tracked under `docs/` in the framework's public face. 16 files git-rm'd, ~2,800 lines removed from public-facing history.

### Added — Doctrine: `rules/framework-vs-project-root.md`

Codifies the resolver distinction and the inclusion rule. Auto-loaded at every Forge Flow session start. Three sections: (1) two roots, two artifact classes — `.claude/` is framework_root (CODE), parent is project_root (DATA); (2) what ships into consumer `.claude/` — inclusion test is "required by framework runtime functionality," default is exclude; (3) public-repo discriminator for what stays tracked in framework git when the repo goes public.

### Added — `/visualize` skill (F-VISUALIZE)

Render structured Forge Flow artifacts as standalone interactive HTML in `docs/visualizations/`. Generators, not replacements — markdown and JSON remain source of truth.

- **`skills/visualize/SKILL.md`** — skill definition with invocation, design principles, dispatcher.
- **`skills/visualize/Tools/visualize.py`** — generator dispatcher; discovers generators by scanning `Tools/generators/*.py` for a module-level `register()` function. Adding a generator = one file, no dispatcher edit.
- **`skills/visualize/Tools/generators/code_map.py`** + **`templates/code-map.html`** — three-layer drill-down (modules → files → symbols) over `docs/code-map.json`. Cytoscape.js + dagre vendored inline (~654 KB). Symbol-level "lineage mode" showing which files import each class/function via import-linkage. Role filter sidebar with counts; meta-line summary; small-node label fix (labels outside circles).
- **`skills/visualize/Tools/generators/tasks.py`** + **`templates/tasks.html`** — two-layer kanban: epic-level board → per-epic task-level board with detail drawer. Columns are viewport-height fixed (`flex: 1 1 0; min-width: 0`), with internal lane scrolling for overflow. State-color coding (pending / ready / in_progress / continuation / pr_pending / completed / blocked). Replaced the original force-directed DAG view, which was rejected during VERIFY for being chaotic and non-stable under drag (D-V8 in F-VISUALIZE ISA).
- **`docs/tasks/F-VISUALIZE/ISA.md`** — feature ISA with the design pivot from DAG → kanban documented.

### Added — `forge dashboard` (F-DASHBOARD)

A local read-only HTTP cockpit serving every Forge Flow artifact under one URL with SSE live-reload. Read-only by design — mutation continues to flow through the forge CLI per CLAUDE.md.

- **`scripts/forge/forge.py`** — new `dashboard` subcommand parser with `--host`, `--port`, `--no-open`, `--once` flags. Lazy-imports the dashboard module so `forge --help` doesn't pull it in.
- **`scripts/forge/dashboard/__init__.py`** — `DEFAULT_PORT = 4847`, `DEFAULT_HOST = "127.0.0.1"`.
- **`scripts/forge/dashboard/server.py`** — `ThreadingHTTPServer` + handler with routes `/`, `/tasks`, `/code-map`, `/isas`, `/isa/<feature>`, `/memory`, `/daily`, `/registry`, `/burndown`, `/events` (SSE), `/static/<file>`. Friendly EADDRINUSE / EACCES error pages with `forge dashboard --port <n>` hint and exit code 2 (no Python traceback). Generator routes lazy-load via `importlib.util.spec_from_file_location` so adding a new generator under `skills/visualize/Tools/generators/` exposes it automatically.
- **`scripts/forge/dashboard/watcher.py`** — singleton mtime-poll watcher with subscribe / unsubscribe / start / stop API. Background daemon thread polls `DEFAULT_WATCH` every 2 s, broadcasts changed paths to all subscriber queues. Drop-oldest on `Queue.Full` so a stuck subscriber never wedges the broadcaster. Stdlib-only (`threading + queue`); no `watchdog` / `pyinotify` / fsevents.
- **`scripts/forge/dashboard/render/`** — per-tab renderers: `index.py` (tab bar shell + inline SSE client + RELOAD_MAP), `isas.py`, `memory.py`, `daily.py`, `registry_view.py` (collapsible JSON tree), `burndown.py` (git-derived SVG chart with `.forge/cache/burndown.json` cache), `markdown.py` (stdlib Markdown → HTML mini-renderer with YAML-frontmatter stripping — fixes infinite-loop bug on `---` separators inside docs).
- **`scripts/forge/dashboard/static/`** — `dashboard.css` (chrome + live-indicator with color states + pulse animation), `content.css` (typography for ISA list, memory feeds, daily timeline, empty-state cards), `registry.css` (JSON tree + summary chips), `burndown.css` (chart panel + SVG element styles + delta color coding).
- **`scripts/forge/dashboard/README.md`** — dedicated reference doc covering invocation, all seven tabs, the SSE / watcher architecture, route table, file map, troubleshooting, and how to add a tab.
- **`docs/tasks/F-DASHBOARD/ISA.md`** — feature ISA with 12 ISCs all verified ✅ (probe results + dates filled in the Verification table). Phase set to `verified`.

### Updated — documentation

- **`CLAUDE.md`** (top-level + as-installed) — new row in the skills/CLI table for `forge dashboard` describing the seven tabs, default URL, SSE live-reload, read-only semantics, and flag set.
- **`README.md`** — `/visualize` and `forge dashboard` added to the "What Forge Flow gives you" primitives table and to Core Commands; `scripts/forge/` line updated to mention the dashboard server; Documentation table cross-references both new feature READMEs and ISAs.
- **`CHEATSHEET.md`** — `/visualize` added to v3.1+ deferred commands table; new Dashboard section with tab-by-tab source map; full CLI invocation block for `python3 .claude/scripts/forge/forge.py dashboard …`.
- **`skills/visualize/SKILL.md`** — Invocation section now cross-references `forge dashboard` as the unified single-URL entry point.

### Verified

All 13 ISCs across F-VISUALIZE (1) and F-DASHBOARD (12) pass under curl + Playwright probes. SSE end-to-end verified (`event: file-changed\ndata: docs/tasks/registry.json` emitted within 2–3 s of `touch`). Read-only invariant verified by mtime probe before/after an 8-route tab tour: no source files modified. Zero external Python deps verified by clean stdlib-only import.

## [v3.1.2] — 2026-05-12

### Fixed — Session Protocol First rule is now actually enforced

Previously, `skills/reflect/SKILL.md` carried a "Session Protocol First — always start with the session protocol" rule that was aspirational only. Nothing in the framework created a session file at SessionStart; the rule only fired when the user explicitly invoked `/reflect`. A long Forge Flow session could run end-to-end with an empty `active/` directory and the rule never tripped.

**Behavior change:** `hooks/session/session-context.py` now auto-creates a minimal session file when `active/` is empty, at every SessionStart (startup / resume / compact matchers). The session ID format and storage path match the doctrine in `reference/12-session-protocol.md`.

- **`hooks/session/session-context.py`** — new `_auto_create_session_file()` runs before `find_active_session()`. Creates `active/session-{YYYYMMDD-HHMMSS}-{4-random}.md` with scope intentionally empty (filled in by the agent or `/reflect resume` when work begins), Conflict Check deferred, Active Skill / Active Agent tables set to `none`/`-`. Race-safe (re-checks inside the create path) and never blocks SessionStart on filesystem errors — falls back silently to the pre-auto-create `S:NONE` behavior.
- **`skills/reflect/SKILL.md`** — Session Start Protocol section rewritten to reflect that Steps 1–2 are now framework-owned. "Session Protocol First" key rule rephrased: "A session file always exists — the SessionStart hook auto-creates one if `active/` is empty."
- **`reference/12-session-protocol.md`** — Steps 1 and 2 marked *(auto)* with a callout explaining that the framework now owns file existence at the hook layer; the remaining steps describe enrichment when real work begins.
- **`tests/wiring/test_session_auto_create.py`** (new) — 5 pytest cases: auto-create on empty active/, file shape (required scaffolding sections + downstream-parsable tables), idempotency on re-run, `S:<id>` in stdout, and active-dir creation when missing. All 5 pass.

### Migration notes

Existing consumer projects already have populated `active/` directories. The change is a no-op for them: if a session file is present, the hook leaves it alone (existing find-active-session logic still wins). Refreshing via `install.sh --mode refresh-v3` picks up the new hook on the next SessionStart and the next empty-active/ event auto-creates.

### Verified

- 5/5 new tests pass; 29/29 wiring tests pass (no regression).
- Manual smoke tested against fresh tmp project (consumer layout): hook creates `session-{id}.md`, reports `S:<id>` instead of `S:NONE`, re-run is idempotent.
- The doctrine line in `skills/reflect/SKILL.md` now describes real behavior rather than aspirational behavior.

## [v3.1.1] — 2026-05-12

### Added — `/create-pr` invocation doctrine across code-shipping skills

Audit + patch of every Forge Flow skill that ships code, ensuring each one explicitly routes its PR wrap-up through `Skill("create-pr")` instead of leaving the agent to improvise (which historically led to raw `gh pr create` slips observed in a consumer project on 2026-05-12). The doctrine guard is a grep-based pytest that fails loud if any new skill is added with raw `gh pr create`.

**Patched skills** (GAP-implicit → explicit `/create-pr` handoff):

- `skills/new-feature/SKILL.md` — phases now end in `Commit → PR (/create-pr)`; new Step 4 invokes `Skill("create-pr")`; "Skills I invoke" list added.
- `skills/fix-bug/SKILL.md` — new Step 5 invokes `Skill("create-pr")` after Step 4 Commit; calls out `silent-failure-hunter` pre-flight; "Skills I invoke" list added.
- `skills/refactor/SKILL.md` — new Step 7 invokes `Skill("create-pr")` after Step 6 Commit; calls out `code-reviewer` and `type-design-analyzer` pre-flight; "Skills I invoke" list added; Principles get a `never raw gh pr create` rule.
- `skills/implement-features/SKILL.md` — Phase 3 (Checkpoint) now offers batched PR via `Skill("create-pr")`; Phase 4 (Session End) mandates the final PR; PR-granularity note explains per-checkpoint cadence is the default; "Skills I invoke" + See Also updated.
- `skills/release/SKILL.md` — new "PR-first option" section invokes `Skill("create-pr")` BEFORE tag for projects that review release-prep commits; non-breaking (default behavior unchanged); honors `.release-config.json` `prFirst` flag when present.

**Doctrine handoff** (`/reflect` is N-A but needed clarification):

- `skills/reflect/flows/resume.md` — new "Wrap-up Handoff to `/create-pr`" section explicitly tells the resuming agent that when the resumed task ships code, `Skill("create-pr")` is mandatory at Step 7.5 (between Commit and Verification). The mandatory checklist includes the PR-via-create-pr check for code-shipping tasks. `/reflect` itself still does NOT invoke `/create-pr` (category error).

**Doctrine guard test** (new):

- `tests/wiring/test_no_raw_gh_pr_create.py` — pytest that greps every skill markdown for `gh pr create` and fails if anything outside `skills/create-pr/SKILL.md` invokes it. Doctrine-prose whitelist allows lines that DISCUSS the command (e.g. "never use raw `gh pr create`") via co-occurrence with `Skill("create-pr")`, `/create-pr`, `never`, `bypass`, etc. Negative-tested by inserting a fake violation and confirming the test catches it.

### Migration notes

Running `install.sh --mode refresh-v3` in any Forge-installed project picks up the patched skill workflow files and the doctrine guard test. The change is non-breaking: skills that haven't refreshed continue to work, just without the explicit `/create-pr` handoff in their workflow text. After refresh, the agent driving each skill sees the explicit `Skill("create-pr")` call at the wrap-up phase.

**Project-level overrides:** if a project ships its own override of any patched skill (e.g. a project-specific `/new-feature` at `.claude/skills/new-feature/SKILL.md` that supersedes the framework version), the override is preserved — `install.sh` only replaces framework-shipped skill files, not project-specific overrides. Whether the override carries the `/create-pr` handoff is the project's call.

> **Correction (2026-08-29):** the paragraph above is wrong and was wrong when written. A consumer skill directory whose name collides with a framework skill **is** overwritten by refresh — `install.sh` warns exactly this at the collision check. Only `skills/<name>.local/` and `skills/<name>/SKILL.local.md` survive. Left in place rather than rewritten, since the changelog records what was claimed at the time.

### Not changed

- `/create-pr` itself — only callers were updated.
- `pr-review-toolkit` specialist agents — out of scope.
- Codex-exec integration — out of scope.
- No "dog-food PR" on the Forge framework repo — framework changes ship via direct push to main per `feedback_claude_forge_no_prs`.

### Verified

- All 5 GAP-implicit findings patched. `Read`/`grep` confirms each skill SKILL.md now contains `Skill("create-pr")` or the equivalent invocation at the wrap-up phase.
- `/reflect`'s `resume.md` contains the "Wrap-up Handoff to `/create-pr`" section and the Step 7.5 PR step.
- `tests/wiring/test_no_raw_gh_pr_create.py` — 2/2 tests pass against current tree; negative test (synthetic violation inserted under `skills/fix-bug/_test_violation.md`) caught the violation correctly; removed.

## [v3.1.0] — 2026-05-12

### Added — Background Agent Checkpoint Discipline

A heartbeat-commits / progress-checkpoint contract for background agents working in git worktrees. Motivated by a real consumer-project incident (2026-05-12) where a 14-minute background `Engineer` run produced two novel triage findings that never landed in git because the worktree was reaped mid-`vitest`.

- **Algorithm doctrine v1.1.0** (`ALGORITHM/v1.1.0.md`): new "Background Agent Checkpoint Discipline" section covering periodic checkpoint commits (~5 min / ~10 actions), `checkpoint-before-stuck-operation`, parent-side heartbeat reads, and no-commit-no-reap safety. New OBSERVE Gate D fires on background-agent context. `ALGORITHM/LATEST` bumped from `1.0.0` → `1.1.0`.
- **Framework-agent contract** (`agents/architect.md`, `agents/devops.md`, `agents/project-manager.md`, `agents/quality-engineer.md`, `agents/security-boss.md`): each agent now ships a "Checkpoint Discipline" section binding it to the contract when run as a background agent. `agents/README.md` documents the inherited contract for specialists.
- **`forge agent heartbeat <branch>`** (`scripts/forge/forge.py`): new CLI subcommand that returns the freshest commit + age + STALE flag + freshest `wip:`/`checkpoint:` commit for a given branch. JSON via `--json`. Replaces transcript-tailing as the canonical way to read background-agent progress.
- **`scripts/forge/worktree_safe_cleanup.py`**: new helper that refuses to delete a worktree with uncommitted changes; with `--force-promote`, commits the dirty state as `wip(reaped): final state at cleanup` and prints the SHA. For Forge-owned cleanup paths only.
- **`hooks/forge/checkpoint-nudge.py`** (PostToolUse advisory): emits a non-blocking advisory after N tool actions (default 10) without a new commit, only when running in background-agent context (`WORKTREE_AGENT_ID` env set OR branch starts with `wip-`). Wired into `hooks/settings.json` PostToolUse with `matcher: ""` so it fires on every tool action. Tunable via `CHECKPOINT_NUDGE_THRESHOLD` env; silenceable via `CHECKPOINT_NUDGE_DISABLED=1`.
- **Protocol doc** (`reference/protocols/background-agent-checkpoints.md`): worked-example version of the contract with end-to-end recovery walkthrough from the consumer-project incident.

### Migration notes

Running `install.sh --mode refresh-v3` in any Forge-installed project picks up:
- The new doctrine file and the bumped `ALGORITHM/LATEST` pointer
- The new `agents/*.md` Checkpoint Discipline sections
- The new `scripts/forge/worktree_safe_cleanup.py` + `forge agent heartbeat` subcommand
- The new `hooks/forge/checkpoint-nudge.py` + the `hooks/settings.json` PostToolUse entry
- The new protocol doc

**PAI-side follow-up (out of scope for this release):** the PAI-shipped `Engineer`, `Forge`, and `Anvil` agents live at `~/.claude/agents/` (not in this repo) and require a parallel update with the same Checkpoint Discipline section. That work must be done from a PAI session — this Forge release does NOT touch sibling projects.

### Not changed

- The Claude Code `Agent` tool itself (out of scope per upstream / harness ownership)
- No new long-running daemon process; the nudge rides on the existing PostToolUse hook surface
- No nested watchdog inside agents — agents are responsible for their own checkpoint cadence
- Existing tasks, registry, custom specialist agents, project-memory all unchanged

### Verified

- Doctrine + `LATEST` pointer present (`Read`, `cat`).
- Each framework agent contains "Checkpoint Discipline" section (`Grep`).
- `worktree_safe_cleanup.py`: refuses on dirty worktree (positive test); promotes + deletes with `--force-promote` (`git log` confirms `wip(reaped):` commit).
- `forge agent heartbeat`: returns expected JSON shape; STALE flag correct under `--stale-threshold 1`; surfaces `latest_checkpoint` separately from head on a multi-commit branch.
- `checkpoint-nudge.py`: silent outside background context; fires at threshold inside; state file persists per-branch; counter resets when head SHA changes.
- `hooks/settings.json` PostToolUse contains the new hook entry.
