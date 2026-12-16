---
name: create-pr
description: "Opens a pull request behind pre-push gates — checks, the two-axis (spec / standards) review plus security when needed, a size-matched description — then triages review feedback. Use when shipping a branch as a PR, triaging review feedback (`review`), ordering several PRs (`merge-order`), or reviewing a branch without a PR (`review-since <ref>`)."
hooks:
  Stop:
    - hooks:
        - type: command
          command: "python3 $CLAUDE_PROJECT_DIR/.claude/hooks/validators/skills/create_pr_format.py --final"
---

# Create PR Workflow

Opens a PR behind pre-push gates, then triages review feedback. Flow: Analyze → Target → Checks → **Pre-push gates** → Docs → Description → Create → Monitor → Merge-order.

## Index

| File or section | Read when… |
|-----------------|------------|
| `TEMPLATES.md` | Step 4 — PR body templates, size thresholds, Pre-flight notes |
| `GATES.md` | Review-bot setup; Step 3.7 review set, task-review reuse, dispatch; Step 3.8 mechanics and rationale |
| `TWO-AXIS.md` | Step 3.7 and `review-since` — Standards + Spec axes, smell baseline, dispatches, bucketing |
| `REVIEW.md` | Steps 6–7 — fetch commands, Codex endpoints, security re-review, merge order |
| `_shared/task-triage.md` | Deferring a finding as a follow-up task |
| `_shared/domain-docs.md` | PR wording: glossary terms |

## Review bot configuration

`git config forge.reviewBot` (post-PR mention line) and `forge.localReview` (the opt-in Step 3.8 command) (GATES.md).

- **Set** — append the exact line to **every** PR body (draft or final) just before the Claude Code attribution; Step 6 reviews against that bot.
- **Unset** — no mention (never invent one); Step 6 triages human reviews + CI with the same buckets.

## Output rules

- **PR body** — shortest template that fits the size (TEMPLATES.md).
- **Chat output** — only the PR URL, title and Step 5 hints; never the body.

## Untrusted values (every command)

Branch names (`git check-ref-format` permits `;`, `$(…)`, `&&`), commit topics, review findings and the `forge.reviewBot` line may hold shell metacharacters. **Never interpolate them into a command string.**

- **Pass values as separate arguments** (`gh pr view "$n" --json body`), never concatenated into one command string.
- **Prose goes through a file** (`--body-file /tmp/<name>.md`), never `--body "…<finding>…"` — it makes bot output inert and keeps @-mentions intact.

## Invocation

`/create-pr` (final PR, full checks) · `--draft` · `--preflight` (adds Step 3.6) · `--local-review` (adds Step 3.8) · `review [PR#]` (triage review feedback, Step 6) · `merge-order` (merge sequence, Step 7) · `review-since <ref>` (two-axis review of the branch, TWO-AXIS.md). `review`, `merge-order` and `review-since` do NOT create PRs.

## Step 1: Analyze

Branch, commits since base, diff stats; PR type (`--draft`, or `wip`/`draft`/`poc` in branch/commits → suggest draft); size Small/Medium/Large (TEMPLATES.md; conflicting signals → larger). Present for confirmation.

## Step 2: Determine Target

Infer the target and **confirm with the user**: `hotfix/*` → latest `release/*` if any, else `main`; everything else → `main`.

Title `<type>: <description>` and issue links: TEMPLATES.md.

## Step 3: Run Checks

| PR type | Tests | Types | Lint | On fail |
|---------|-------|-------|------|---------|
| Draft | run | skip | skip | proceed with warning, list failures in body |
| Final | must pass | must pass | must pass | **no PR** — fix, downgrade to draft, or abort |

Detect commands from project config; ask if unclear. Tests → types → lint, fail fast for final PRs. **Reuse:** a green full run (tests, types, lint) whose output was printed in this conversation at the current `HEAD` (only `docs/tasks/` changed since) stands — `/run-epic` runs the suite at task end, so this step does not run it again; CI runs next. `--skip-checks` needs explicit confirmation and adds a "created without running checks" note.

## Step 3.6: Preflight CI mirror (when `--preflight`)

Runs the exact `run:` blocks of the PR-trigger jobs in `.github/workflows/*.yml` (`/preflight-ci`).

```bash
python3 .claude/scripts/preflight/preflight.py --project-root . --regenerate
```

| Exit | Behaviour |
|------|-----------|
| 0 (green) | Continue |
| 2 (drift) | Exit with `error: workflow drift — run /preflight-ci --regenerate first` |
| 3 (red) | **Block PR creation.** Per-job summary, diagnose inline (`/diagnose-ci` Step 2 table); user fixes or passes `--skip-checks` |
| 4 (degraded) | Warn `preflight degraded — continuing without local mirror`, continue |
| 5 (incomplete) | **Block PR creation.** Coverage did not run: `jobs_skipped` (infra absent → `docker compose up -d`, re-run) or `jobs_incomplete` (a gating `uses:` step — user decides). `--skip-checks` overrides. |

## Step 3.7: Two-axis review (pre-flight)

Run `forge merge-tier` first (GATES.md; CI stays the gate of record). **Review set**: **Spec** + **Standards** axes (TWO-AXIS.md) always; plus **security reviewer** (`security-boss`) only when the diff touches auth, permissions, personal data or real payments — not ledger arithmetic. Dispatch in one message, or reuse a clean review already run in this conversation with no code change since. One pass, one fix pass, at most one re-review of the fix diff (full second pass: one-way, tier 2–3). Missing or wrong requirement (task, intent) or a duplicated helper → `MUST-FIX`; a smell never blocks alone.

**Push gate:** unresolved MUST-FIX blocks PR creation. Fix (re-run checks + 3.7), defer (`forge task add` after applying `_shared/task-triage.md` — default `--epic E99`; schema/auth/money/security never deferred), or `--proceed-anyway` (reason in Pre-flight notes). NICE-TO-HAVE → Pre-flight notes, no gate.

## Step 3.8: Local review-bot gate (pre-push)

**Opt-in: only with `--local-review`**, never on the default or `/run-epic` path. Runs `forge.localReview` (e.g. `codex review --base {base}`) pre-push. **Unset → skip silently.** Mechanics: GATES.md.

- **Presence:** binary not on PATH (`command -v`) → emit `Local review skipped (<binary> not on PATH)`, continue. **Never block on a missing reviewer.**
- **No prompt argument:** `--base` cannot be used with a `[PROMPT]` argument (codex-cli 0.144.1); put review guidance in `AGENTS.md` at the repo root instead.
- **Resolve, then invoke — two steps, never one pipeline:** read `git config forge.localReview`; substitute `{base}` with the Step 2 target branch, **shell-quoted** (`git check-ref-format` permits `;`, `$(…)`, `&&` in branch names); show it, then run it as its own invocation — never piped to a shell or `eval`.
- **Run it in the background** (`run_in_background`) alongside 3.7, with a deadline (15 minutes): past it, check that output is still growing; stuck → kill it and report it as a failed gate (`_shared/implementer-rules.md` §6). No polling loop. **Do not edit files while a review is in flight** — kill and re-run instead.
- Triage as in 3.7; ambiguous severity → MUST-FIX.
- **Push gate:** unresolved MUST-FIX blocks PR creation, exactly as in 3.7. Fix → re-run Step 3 checks → re-run this step. Background execution does **not** relax this: never create the PR while a review is still running.
- **Round cap:** stop after **3** local review rounds and hand back to the user. Never run it unattended, in a hook, or in a `/loop`.

## Step 3.9: Documentation Verification (final PRs only)

Invoke `/refresh-project-context` (README, API docs, CHANGELOG Unreleased, doc examples); issues → offer to fix. **Skipped under `/run-epic`**, which runs it once at epic close.

## Step 4: Generate Description

Size-matched template from TEMPLATES.md; see Output rules.

## Step 5: Create PR

One call, from the project root on the ticket branch (T1024). It pushes the branch if origin lacks its head, checks origin holds it, opens the PR (or finds the open one, so a review fix reruns it), records `forge task pr` and prints the PR URL, number and head. A hand-written `gh pr create`, or a push chained with other commands, is denied by the push gate; if this command fails, stop and tell the owner:

```bash
python3 .claude/scripts/forge/forge.py pr open <T###> --base <target> --title "<title>" --body-file /tmp/<name>.md
```

1. **`forge.reviewBot` set:** the body ends with its line before the attribution; verify `gh pr view <N> --json body --jq .body | tail -8` shows it (no `$(…)`: damage-control asks on it). Missing → `gh pr edit --body-file`.
2. **Unset:** no bot mention.
3. Present the PR URL + the `/create-pr review <N>` and `/steward` hints (REVIEW.md).

## Step 6: Review Loop (`/create-pr review [PR#]`)

1. **Targets:** `<PR#>`, else all the user's open PRs; fetch reviews, comments, CI (REVIEW.md).
2. **Triage:** **MUST-FIX** (bug, security, broken test, regression) / **NICE-TO-HAVE** (style, small refactor) / **NO-ACTION**.
3. **Each MUST-FIX:** `gh pr checkout <N>` → fix → Step 3 checks → **re-run the Step 3.7 review set on the fix diff** (skip only for a pure revert/typo) → commit `fix(review): address review feedback on <topic> (PR #<N>)` → push. **Same PR — never close-and-recreate.** Comment via `gh pr comment <N> --body-file <file>` (`Addressed in <sha>:` per finding, then the bot line); **never `--body "…"`**. Security finding → `security-boss` re-review first (REVIEW.md).
4. **NICE-TO-HAVE:** apply if cheap, else defer and note it in a PR comment.
5. **Status report:** always emit, one line per PR, no prose; verdict `safe-to-merge` / `re-review-pending` / `blocked` (format: REVIEW.md).
6. **Wait condition:** nothing to triage → suggest `/steward` (REVIEW.md).

## Step 7: Multi-PR Merge Order (`/create-pr merge-order`)

Order `safe-to-merge` PRs by file overlap, risk and size (REVIEW.md). **Never auto-merge.**

## Key Rules

- Always confirm target branch before creating.
- Never create a final PR with failing checks (offer draft instead).
- Review fixes go to the SAME PR; re-mention the bot to retrigger review.
- Always include the Claude Code attribution.

---

**Project-specific overrides:** if `SKILL.local.md` exists in this directory, read it — it is consumer-owned, survives framework refresh, and **wins on conflict**. A sidecar that relaxes a gate defined above must state how to prove the gate is wrong in that case. Doctrine: `rules/framework-vs-project-root.md`.
