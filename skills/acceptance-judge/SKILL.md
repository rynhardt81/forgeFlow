---
name: acceptance-judge
description: "Checks a build from outside it: a separate business-side session writes hidden acceptance scenarios before kickoff, then judges the finished build with its own client and its own SQL, and sends failures back as symptoms only. Use when a project or epic is about to be built unattended (offered at /new-project), when the build says done and needs independent acceptance, or to log a point raised to the build team."
---

# Acceptance Judge

The build session's own tests prove what the builder thought of. The judge proves what the owner asked for. It is a **separate session** that holds the requirements, writes pass/fail scenarios **before** the build starts, keeps them where the build cannot read them, and runs them only after the build says done — with its own client, never the build's test kit.

Why it exists: in a December 2026 trial an unattended build finished with 359 green tests, and the hidden scenarios still caught a real defect; after one defect round all 26 passed. The judge's own first pass also misread 7 scenarios as failures by not paging a row-capped API, which is why the pitfalls below are rules, not advice.

## Index

| Section | Read when… |
|---|---|
| Modes | Choosing what to do in this session |
| 1. Write — before kickoff | Writing and sealing the hidden scenarios |
| 2. Log — during the build | A point is raised to the build session |
| 3. Run — after done | Judging the finished build |
| Pitfalls | Before every run — each one has cost a false result |

## Modes

```
/acceptance-judge write   # before kickoff: scenarios from the requirements, sealed
/acceptance-judge log     # during the build: record a point raised and its answer
/acceptance-judge run     # after the build says done: judge, report, send defects back
```

Run every mode in a session whose working directory is the **judge folder** (the folder outside the build repo that holds the requirements, scenarios and evidence, step 1 below), never the build repo. The skill ships inside the build repo's `.claude/skills/`, so make the judge folder its own project first: copy this file to `<judge folder>/.claude/skills/acceptance-judge/SKILL.md`, then start Claude Code in the judge folder.

## 1. Write — before kickoff

1. **Judge folder outside the build repo**, e.g. `~/acceptance/<project>/`: `requirements.md` (the brief and the owner's answers), `scenarios.md`, `raised-log.md`, `runs/`. Nothing from it is committed to the build repo.
2. **Hide it from the build session — both layers are required.** The Read deny stops the Read tool only; a Bash `cat` or `rg` is stopped only by the damage-control hook.
   - In the build repo's `.claude/settings.local.json`: `"deny": ["Read(//<absolute judge folder>/**)"]` (`//` is an absolute path).
   - Install `/damage-control` in the build repo if it is not there, and add the judge folder to its `zeroAccessPaths`.
   - The build session cannot quietly undo either while it runs in default, acceptEdits or auto mode: Claude Code treats `.claude/` as a protected path, so a write there prompts (or goes to the auto-mode classifier). Never run the build with permissions bypassed.
   - Check from a session in the build repo that all three are refused: the Read tool on `scenarios.md`, `cat <judge folder>/scenarios.md`, and `rg x <judge folder>`. Repeat the check after any framework refresh of the build repo (a refresh can remove the installed hook and its patterns) and before each judged run.
3. **Write the scenarios** from the requirements only — never from the build's spec, tickets or code. Each scenario has:
   - an ID and the requirement it proves;
   - the **role** it runs as (one scenario per role at least: every role the brief names, including the ones that must be refused);
   - a **fixed as-at date** (`as at 2027-03-31`), never "today": date-dependent rules (leave balances, periods, lock dates) must give the same answer on every run;
   - setup data (synthetic only — no real names, customers or personal data);
   - the steps, through the **API** and through the **UI** where the user would use the UI;
   - the expected result as a **pass/fail check**: an exact value, status code or row count, plus a read-only **SQL cross-check** that the database agrees;
   - for anything that lists records, the expected **total count**, checked by paging (Pitfalls).
4. **Seal them:** record `shasum -a 256 scenarios.md` and the time in `raised-log.md`. A later edit is visible; a scenario changed after kickoff is reported as changed, not silently judged.
5. Tell the owner the count of scenarios by role. Do not show them to the build session.

## 2. Log — during the build

Append to `raised-log.md` every point raised to the build (a question answered, a clarification, a requirement restated), one line each: `<date> | <what was raised> | <answer> | scenario changed: no / <ID>`. The build session may ask the owner questions; the judge answers from the requirements, **never quoting a scenario**. The log is part of the final report.

## 3. Run — after done

1. **Pin the build:** the commit SHA the build says is done. Judge that SHA only, from a clean checkout of it (a fresh clone or `git worktree add <dir> <sha>`), never the build session's working tree.
2. **Production build, documented URL.** Build and start it the way the README says for production (not the dev server), and open the URL the README gives. Dev servers can block requests from an origin they do not expect (`127.0.0.1` vs `localhost`), so a judge on the dev server judges a different app.
3. **Own client, own SQL.** Write the judge's scripts in the judge folder: plain HTTP calls (curl or a short script) and read-only SQL. Never import or run the build's tests, fixtures, factories or API helpers — a shared helper shares its bugs.
4. **Run every scenario in one clean run** against a fresh database seeded only by the scenarios' setup. Save the evidence of that run in `runs/<date>-<sha7>/`: each request and response (status, body), each SQL result, a screenshot per UI step, the SHA and the time. Evidence stitched from several partial runs proves nothing.
5. **Triage every failure before reporting it** (Pitfalls → judge bug or app bug).
6. **Send each app defect back as the symptom only:** the role, the as-at date, what was done, what was expected, what happened. Never the scenario text, a guess at the cause, the file, or the fix — the build finds those. The time from "done" to all-pass includes the fix time, so record when each defect was sent and when the fix came back.
7. **After a fix, re-run every scenario**, not just the failed ones (a fix can break another rule). Each re-run is a new clean run with its own evidence folder.
8. **Report** to the owner: pass/fail by scenario and role for the final clean run, defect rounds, time from "done" to all-pass, owner minutes spent, the raised log, and any scenario changed after sealing.

## Pitfalls

- **Row caps.** An API that returns at most N rows per call (1,000 in the trial) is paged by the judge until a short page, or the count is checked separately (`rules/testing.md` → every reader of a row-capped API pages).
- **Dev-mode origin blocking.** Judge a production build on the URL the README documents (`rules/testing.md` → browser tests run on the README's URL).
- **Judge-script bugs vs app bugs.** Before reporting a failure, reproduce it a second way (the UI for an API failure, or a hand-written SQL query). If the judge's script is wrong (no paging, wrong role token, wrong as-at date, wrong expected value transcribed), fix the script, re-run, and note it in the report as a judge fix — never send it to the build.
- **Evidence from one clean run.** All scenarios, one build SHA, one fresh database, one evidence folder. A pass from an earlier run does not carry over.
- **Fixed dates.** A scenario that depends on today's date gives a different answer tomorrow; every date is explicit.
- **The build's test kit.** Reusing it makes the judge agree with the builder by construction.
- **Leaking scenarios.** Answering a build question with scenario text turns the hidden check into a spec the build can pass without meeting the requirement.

---

**Project-specific overrides:** if `SKILL.local.md` exists in this directory, read it — it is consumer-owned, survives framework refresh, and **wins on conflict**. A sidecar that relaxes a gate defined above must state how to prove the gate is wrong in that case. Doctrine: `rules/framework-vs-project-root.md`.
