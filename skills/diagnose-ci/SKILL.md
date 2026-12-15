---
name: diagnose-ci
description: Diagnoses a failed GitHub Actions run locally, inline — reads the failed logs, classifies the failure, finds the root cause in the diff, and proposes a fix plan before any change or re-run. Diagnosis only; the user authorises the next push. Use when a GitHub Actions run has failed and the cause needs diagnosing before another push. NOT FOR pre-push CI mirroring (/preflight-ci) or production incidents (/fix-bug).
hooks:
  Stop:
    - hooks:
        - type: command
          command: "python3 $CLAUDE_PROJECT_DIR/.claude/hooks/validators/skills/diagnose_ci_format.py --final"
---

# Diagnose CI

Every blind fix-and-retry burns a full Actions run. This reads the failed logs, finds the cause and proposes a fix **before** any code change. It runs in this conversation: failed-run logs are short enough to read directly, so no subagent (`_shared/orchestrated-development.md` → the three questions).

## Index

| File or section | Read when… |
|---|---|
| Steps 1–4 (below) | Every run |
| Classify (Step 2) | Matching the failure to where to look |

## Step 1: Fetch the failed logs

`/diagnose-ci [<run-id>]`. Without an id:

```bash
git branch --show-current
gh run list --branch <branch> --status failure --limit 1 --json databaseId,name,headSha
gh run view <run-id> --log-failed
```

Read the branch name from the first call and put it in the second: a `$(…)` inside the command makes `/damage-control` ask.

No failed run → print `No failed runs to diagnose on <branch>` and stop. Over ~500 lines (matrix builds): read head, tail and a grep for the failure marker.

## Step 2: Classify

| Log shows | Look at |
|---|---|
| `eslint`, `ruff`, `flake8`, `golangci-lint` | the lint rule and the changed lines it names |
| `FAIL`, `pytest`, `vitest`, `jest`, `cargo test` | the failing test's assertion vs the diff; run that one test file locally |
| `error TS`, `mypy:`, `tsc` | the type at the reported line and the interface the diff changed |
| install or dependency resolution | lockfile drift, a new dependency (`rules/dependencies.md`) |
| uncaught or swallowed error | `rules/error-handling.md` |
| passes locally, fails in CI | environment: versions, missing services, secrets, OS differences |

## Step 3: Root cause

Read the diff (`git diff <base>...HEAD`) against the failure. Reproduce locally with the same command the job runs (`/preflight-ci` mirrors each job). State the root cause in one sentence, the minimal fix (`file:line`), and whether it points to a wider issue.

## Step 4: Proposed fix plan, then stop

```markdown
### Diagnosis — run <run-id>
**Failure class:** <class>
#### Root cause
<one sentence>
#### Proposed fix
- `<path>:<line>` — <change>
- Wider issue: <yes/no + why>
#### Next step
Apply, run the local check that mirrors the job, then push.
```

The skill never commits, pushes, edits the PR or re-runs CI (`diagnose_ci_format.py` checks this on Stop). The user decides: apply (often via `/fix-bug`), defer, or redirect.

---

**Project-specific overrides:** if `SKILL.local.md` exists in this directory, read it — it is consumer-owned, survives framework refresh, and **wins on conflict**. A sidecar that relaxes a gate defined above must state how to prove the gate is wrong in that case. Doctrine: `rules/framework-vs-project-root.md`.
