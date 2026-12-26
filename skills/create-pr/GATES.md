# Create PR — Pre-push Gate Mechanics

Commands, rationale and details behind the review-bot config and the Step 3.7 / Step 3.8 gates. The gates themselves — what blocks and when — are stated in SKILL.md.

## Contents

- Review bot configuration
- Step 3.7: Two-axis review — review set (axes, security reviewer, one-way second pass), review reuse, intent compliance, dispatch
- Merge tier — who merges: 1 on green, 2 after a second review pass, 3 a person (`forge merge-tier`)
- Step 3.8: Local review-bot gate — rationale, prompt-argument quirk, AGENTS.md, resolve-then-invoke, quoting, background execution, triage, round cap, what it does not change, feedback signal

---

## Review bot configuration

```bash
git config forge.reviewBot    # e.g. "cc @codex — please review."  (post-PR mention)
git config forge.localReview  # e.g. "codex review --base {base}"  (pre-push gate, Step 3.8)
```

The two are independent: `localReview` runs the reviewer on your machine before the push, `reviewBot` mentions it on the PR afterwards. The local pass is **opt-in per PR** (`/create-pr --local-review`): it is a third reviewer on top of the two-axis review, so it is off the default and `/run-epic` per-task path. Use it on PRs where the bot's post-PR rounds have been expensive.

To enable on a repo with a Codex-style reviewer installed: `git config forge.reviewBot "cc @codex — please review."`

---

## Step 3.7: Two-axis review

Catches review-class issues *before* the push instead of burning CI minutes on fix-and-retry. **CI remains the gate of record** — this is additive.

**Why two axes, not a reviewer per concern.** A head-to-head trial (Dec 2026) ran nine reviewers, usually twice, on every task: about eighteen review runs per task. It did not change the result. The defects a blind reviewer later found (a lock date that could be cleared, configuration swappable after first use, duplicated helpers) survived every run, while a two-reviewer setup caught comparable real defects at a fraction of the time and tokens. Review effort now goes into two focused readers plus a security reviewer where the stakes justify one; exact copies are left to the CI duplication check (`templates/ci.yml`).

**Review set** — decide it from the diff before dispatching. The door is the one the PR body's Merge Danger section states, so the review and the description cannot disagree.

- **One-way door** when the diff does anything hard to walk back: a schema migration on a database that is deployed or holds real data, data deletion or a destructive script, a published release or version bump, a release gate, an external send (email, webhook, payment), a removed or renamed public API, route, CLI flag or config key. A **hard-floor domain** (auth, permissions, real payments, security, and schema once a database is deployed) is always one-way, whatever the diff looks like — in a live project (a greenfield one: below).
- **Schema before first deployment is two-way.** While no migration has run anywhere but a developer machine and no real data exists, a schema change can be dropped and rebuilt, so it takes the default set. Deployed means the spec, project memory or repo names an environment the migrations run against (staging, production, a customer install). When unsure, treat it as deployed. This changes only the review set: schema work still runs at the session model and is never auto-proceeded.
- **A greenfield project is two-way for the hard floors.** When `forge merge-tier`'s reason ends `(greenfield project: tier 2)` — the target branch's `.claude/project-stage` holds the one line `greenfield`, the owner's call: never deployed, no real data — schema, auth, permissions, money, outbound messages and deletion are two-way doors: write `**Door:** two-way` for them. The review set is unchanged — the security reviewer still runs on a security-sensitive diff, and merge tier 2 gets the second full pass. Any other one-way door (a published release, a removed public API) is still `**Door:** one-way`, which makes `forge merge` refuse in every stage.
- **Security-sensitive** only when the diff touches **auth** (login, sessions, tokens, secrets), **permissions** (roles, access checks, tenancy), **personal data** (collecting, storing, exposing or deleting it), or **real payments** (a call that moves real money through a provider or bank). Internal arithmetic — ledger postings, journals, totals, VAT, rounding, lock dates — is not security-sensitive: the Spec axis and the mutation proof cover it.

| Change | Review set | After fixes |
|--------|------------|-------------|
| **Docs and tests only** (merge tier 1: `forge merge-tier` prints `Review set: light`) | the **Spec** axis alone (T1033: no code ships, and the CI duplication check covers copies) | one re-review over the fix diff when the fix changed a test |
| Default | **Spec** + **Standards** axes | one re-review over the fix diff, by the axis that raised the MUST-FIX, only when the fix changed code |
| **One-way** | the two axes | a **second full pass over the whole diff** by both axes before the push |
| **Security-sensitive** | the two axes + **security reviewer** (subagent_type `security-boss`, given the diff and asked for business-logic flaws — IDOR, races, tampering, skipped steps — as well as OWASP; it is the one security review per change) | as the row above that applies, plus `security-boss` on the fix diff when it raised the finding |

**The set is computed** (T1033): `forge merge-tier` prints `Review set: light | standard | full` from the same signal as the merge tier. Light is tier 1; full is tier 3 and every hard-floor reason in a greenfield project (its tier is 2, its review set is not lowered). Take the printed set, or a larger one by the rules above (a one-way door, a security-sensitive diff); never a smaller one. Extra reviewers a project adds in its sidecar (specialists, a review bot) belong on the full set, where the stakes justify them.

One review pass, one fix pass, at most one re-review. **Count dispatches: at most two per task** — the first pass, then either the re-review or the second full pass (one-way, or merge tier 2–3). No third: rule on what is left yourself and record the ruling in the task file's Notes, or halt the task. A finding that only widens the threat model (a bypass through a setting or path the spec never covers) is a question for the user about the spec, not a MUST-FIX. Name the set and the signal that chose it in Pre-flight notes (`Review set: full, one-way — migration 021`; `Review set: light — docs and tests only`). When unsure whether the diff is security-sensitive by the list above, take the larger set. A user can drop the security reviewer only with a stated reason, recorded in Pre-flight notes; the one-way second full pass is a hard floor and is never dropped.

**Reuse a review already run.** When this conversation already ran the review set clean at `<head7>` over the same BASE (the merge-base with the target), and `git diff --stat <head7> HEAD -- . ':!docs/tasks/'` is empty, Step 3.7 reuses that verdict and dispatches nothing new; say so in Pre-flight notes (`Review set: reused`) and still write the evidence line below for the head you push — the code diff since the reviewed commit is empty, so the review covers it. After a session break, record it in the task file's Notes (`review clean at <sha7>`) so a resumed session can reuse it. Any later code change, or a PR spanning several tasks, gets a fresh Step 3.7 over the whole diff.

**Intent compliance** is the Spec axis's job: the intent's **Proposed outcome** and **Constraints** are part of the spec it reviews against, alongside the task body and ISA. A diff that is correct but does not do what was asked is `MUST-FIX`. With no spec at all, the Spec axis reviews the diff against its commit messages and hunts correctness bugs (the two-axis file's Spec source).

**Dispatch:** single message, one Task tool use per reviewer in the set. Each gets the diff + changed-file list and returns findings as `MUST-FIX` (bug, security, broken test, regression, missed requirement, duplicated helper) / `NICE-TO-HAVE` (style, naming, small refactor) / `NO-ACTION`. Aggregate into a compact per-reviewer count table + MUST-FIX detail lines.

---

## Merge tier

Who merges a PR follows how hard the change is to undo, so the owner reads only the risky diffs. **Step 3.7 runs it first, before the review and the push:** `python3 .claude/scripts/forge/forge.py merge-tier --base <target> --task <T###>`, which reads the changed paths (a rename counts as both names) and the ticket's category and name (`scripts/forge/merge_tier.py`). The ticket's words count from the registry committed on the target branch and on the PR's head as well as the local one, so renaming a ticket the target branch already holds never lowers the tier (T1070). To correct a wrong name, change it on the target branch, then bring that into the PR's branch. It fails closed: tier 3 is checked first, tier 1 is a short allowlist, anything else is tier 2; a non-zero exit means tier 3, and so does a base that is not a branch or a diff with no paths.

- **Tier 3 — a person merges; never self-merged:** migrations and schema, auth, permissions or security (sessions, tokens, roles, tenancy, keys, crypto, CORS/CSP, admin, uploads), money, outbound messages (email, SMS, WhatsApp, webhooks, notifications), data deletion — matched on the words and word stems of every changed path but docs (tests included) and the ticket — plus CI, dependency, deploy, build and app config (`.github/`, lockfiles, `package.json`, `Dockerfile`, `*.config.js`, `settings.py`, `scripts/`, `.claude/`, …) any dot-directory (`.yarn/`, `.cursor/`), `vendor/`, and agent instructions (`CLAUDE*.md`, `AGENTS*.md`, `CONVENTIONS.md`), and any change the Review set calls one-way or hard-floor, whatever the paths say. Ledger arithmetic is not money movement here either.
- **Greenfield projects (the stage):** when the target branch's `.claude/project-stage` holds the one line `greenfield`, the migration, auth, money, outbound-message and deletion reasons and `CLAUDE*.md` / `AGENTS*.md` are **tier 2**, and the Review set writes those areas as two-way doors (above); a `**Door:** one-way` line still makes `forge merge` refuse. Everything else above stays tier 3 in every stage: `.claude/` (the stage file included), hooks, CI, dependency, deploy and build config. Without the file, or with any other content, the project is `live`. **Only the owner sets the stage**, in a commit of their own on the target branch: the shipped settings deny the edit tools on the file, a PR that touches it is tier 3, and the stage is read from the target branch's commit, never the working tree, so an agent's local edit changes nothing.
- **Tier 2 — second full review pass, then merge on green:** any other source or config change. A word list can never name every risky file (`pay.ts`, `cleanup.ts`), so no source file merges on green alone.
- **Tier 1 — merge on green once the reviewer is resolved:** docs (`.md`, `.rst`, `.adoc` under `docs/`, not `docs/project-memory/`, or a README/CHANGELOG/CONTRIBUTING) and tests (a test-named file — `test_x.py`, `x.test.ts`, `x_test.go` — inside a `tests/`, `__tests__/` or `e2e/` folder, not under `pages/`) only, with no tier-3 word in a test path. Setup, fixture and helper files run code and are tier 2. Known limit: a docs site that renders `.md` as MDX (Docusaurus) runs code from `docs/` at tier 1. Any other markdown (`SKILL.md`, `rules/`, `agents/`) steers an agent and is at least tier 2.

Tiers 2 and 3 get the one-way row's second full pass over the whole diff before the push (it is the task's second dispatch). **Record the reviews in the PR body's Pre-flight notes** as `Review: clean at <sha7>` (the review set, clean at that commit) and, for tier 2–3, `Second review: clean at <sha7>`, with the commit the review read — the head you push. These two are the only lines `forge merge` reads: write them exactly so, plain text at the start of a line (a `- ` bullet is fine, backticks are not). A fix after a review moves the head, so the line moves only after its re-review is clean. **The ticket ID must be in the PR title or branch name** (`(T123)` at the end of the title does it): `forge merge` takes the ticket from there and refuses one the PR does not name. **A run's closing PR** (T1064: task records, agent instructions and docs, no ticket) goes on a `chore/run-close` (or `chore/run-close-<word>`) branch and merges with `forge merge <N> --closing --base <target>`: the same tier, review and check rules, with the tier from its diff alone; `--closing` refuses any other branch and any file but docs, agent instructions and the task registry (tests included), and it marks no ticket complete, and without it a PR that names no ticket is refused.

**Merging is `forge merge`**, never `gh pr merge` (the push gate denies it, T1027; a PR a person merges is the owner's, with the one command the waiting line prints: `gh pr checks <N> --watch && gh pr merge <N> --squash --match-head-commit <full head>`, filled in from GitHub): `python3 .claude/scripts/forge/forge.py merge <N> --task <T###> --base <target>`. It trusts nothing it is told — it recomputes the tier from the diff between the base and head commits GitHub reports (the same code as `merge-tier`; a moved local branch changes nothing), for every ticket the title or branch names, refuses tier 3 ("a person merges"), refuses a PR whose body records a one-way door or `**Merge tier:** 3`, and merges tier 1 or 2 only when the PR is open, ready and on `<target>`, every check GitHub reports for its head passed (or was skipped), the body records `Review: clean at` that head (tier 2 also `Second review: clean at` it), and no `--proceed-anyway` override; then a merge by the project's method (`git config forge.mergeMethod`: `squash`, the default, with the PR's own title as the subject; `merge` or `rebase`; any other value refuses, T1030), pinned to that head (`--match-head-commit`), and, once GitHub reports the PR merged (a merge queue only queues it: T1031, announced as waiting, not restacked), `forge restack` (T1024: the PRs stacked on the branch are retargeted before the branch is deleted, then rebased). Any refusal or `gh` error leaves the PR for the owner. The PR body's Merge Danger section states the tier and its reason, so a tier-3 PR carries its request for the owner from the start — no comment is needed. The higher of the computed tier and the Review set's door wins; an unresolved MUST-FIX or a `--proceed-anyway` override is never merged by the loop, at any tier. Matching errs upward: a false tier 3 costs the owner a look; a missed one is why the Review set's door still counts.

---

## Step 3.8: Local review-bot gate (opt-in, `--local-review`)

Same idea as 3.7, aimed at the one reviewer that otherwise costs CI minutes to consult. The configured review bot only ever sees the code **after** the PR exists, so every finding it raises is paid for with a full Actions run: fix → push → the whole matrix re-runs → the bot re-scans → repeat. A PR that takes 19 review rounds burns 19 matrices. Running the same reviewer locally, before the branch is pushed, moves that loop off Actions entirely.

**Config (per repo, mirrors `forge.reviewBot`):**

```bash
git config forge.localReview 'codex review --base {base}'
```

`{base}` is substituted with the Step 2 target branch. The value is a full command, so any reviewer CLI works — nothing here is specific to one vendor.

**Do not append review instructions to the command.** In codex-cli 0.144.1 a base-branch diff and a prompt argument are mutually exclusive:

```
error: the argument '--base <BRANCH>' cannot be used with '[PROMPT]'
Usage: codex review --base <BRANCH> [PROMPT]
```

The usage line printed with that error advertises the exact combination it just refused, so anyone who hits this will reasonably conclude they got the syntax wrong and keep trying variants. They didn't. The two are exclusive, and the base-branch diff is the half worth keeping — a prompt-only review has no defined scope.

**Guidance belongs in `AGENTS.md`, not in the invocation.** Codex reads `AGENTS.md` from the repo root automatically, so review direction placed there applies with no prompt argument and no arg conflict. Three reasons this is the better home regardless of the constraint:

- It is versioned and reviewed with the code, rather than living in one developer's shell history or a `git config` value nobody else has.
- The same file steers the **cloud** review, which sees the assembled PR and is where the more expensive findings tend to come from. One file improves both passes.
- It survives a framework refresh — it is project data at the repo root, not framework code under `.claude/`.

Put what the reviewer should weight there: which documents are authoritative, what counts as MUST-FIX in this repo, and any area it should not spend attention on.

**Quote the branch — this string is executed.** `git check-ref-format` permits
`;`, `$(…)`, backticks, `&&` and `|` in a branch name, so `release/foo;id` is a
legal branch, and substituting it raw appends a second command to whatever the
reviewer was supposed to run. Verified: a branch named `release/foo;touch PWNED`
creates the file when substituted bare, and does not when quoted.

```
--base 'release/foo;touch PWNED'      # inert: one argument
--base release/foo;touch PWNED        # two commands
```

Most branch names need no quoting, which is exactly why this is easy to miss —
you cannot tell by looking at the usual case. Quote unconditionally.

Piping the config value straight into a shell interpreter is the wrong shape and will be blocked outright on any machine running a defensive hook — it is the same pattern as the notorious download-and-execute one-liner, and the text being piped comes from config. `eval` is no better. Resolving first also means the exact command is visible in the transcript before it executes, which is what you want from something whose contents come out of config rather than out of this file.

**Run it in the background.** A review over a real diff takes long enough that a blocking call is a frozen turn of unknown length. Launch it detached (`run_in_background`) and let the harness re-invoke you when it exits — do **not** sit in a polling loop, which burns turns to learn nothing the completion notification would have told you.

The point of running it detached is that it overlaps **Step 3.7**: the Step 3.7 reviewers and this review read the same diff and do not depend on each other, so both proceed at once and the gate waits for the pair. That is the whole of the concurrency.

**Do not edit files while a review is in flight.** The reviewer reads the working tree. Editing underneath it means it reviews a mix of old and new state and reports findings against code that no longer exists — a phantom MUST-FIX that costs more to disprove than the review saved. If a fix cannot wait, kill the review and re-run it after the edit.

Triage the output into the same three buckets as 3.7 and Step 6: **MUST-FIX** / **NICE-TO-HAVE** / **NO-ACTION**. The reviewer emits prose, not structured findings, so this is a judgement call on free text — when a finding's severity is genuinely ambiguous, treat it as MUST-FIX and let the fix or the explicit deferral be the record.

Background execution does **not** relax the push gate. Step 5 must never create the PR while a review is still running — that defeats the gate entirely and leaves you paying for the post-PR rounds this step exists to remove. The concurrency is with 3.7 only; everything after the gate waits.

**Round cap — read this before looping.** Stop after **3** local review rounds and hand back to the user with what is still outstanding. Do not run the reviewer in an unattended loop, and never wire it into a hook or a `/loop`. This is the same failure shape as any LLM CLI invoked in a loop: a subscription meant for interactive use, billed by a process that never gets tired. Three rounds catches the ordinary case; a fourth means the change needs a human read, not another review pass.

**What this does not change:** the `forge.reviewBot` mention still goes in the PR body (Step 5) and Step 6 still runs. The bot gets a second pass over the assembled PR with full context, which the local diff review does not have. The difference is that it should now come back `NO-ACTION` or close to it — one Actions run instead of nineteen.

**Feedback signal:** if Step 6 surfaces a MUST-FIX that this step could have caught on the same diff, say so in the status report. Either the local invocation needs different instructions, or that finding class genuinely needs full-PR context — both worth knowing, and neither is visible unless it is named.
