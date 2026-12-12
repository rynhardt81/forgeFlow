---
name: remember
description: Saves, retrieves and prunes project knowledge that persists across sessions — bug patterns, technical decisions, key facts, code patterns. Use when the user wants to record a lesson, document a choice, search past memories, or shrink memory files that have grown expensive (`prune`; also when `forge doctor` warns about memory size).
---

# Remember

**`/remember` is the capture path** for project memory — capture is manual and intentional. (v4 removed the automatic session-end/pre-compact extraction pipeline; nothing captures for you.) Schema of record: `MEMORY-SCHEMA.md` at the framework root.

## Index

| File or section | Read when… |
|---|---|
| Types | Choosing the target file — and what is never memory |
| Commands | Picking add, search, show, or archive |
| Adding an entry | Writing an entry — dedup, format, confirm, reindex |
| Searching / Archiving | Retrieving entries or moving stale ones out |
| `PRUNE.md` | `/remember prune` — memory files have grown expensive or disorganised |
| Read path | Knowing which files load at SessionStart vs on demand |

## Types

Four types, four target files under `docs/project-memory/` (committed, shared with the team):

| Type | Target | Belongs there |
|------|--------|---------------|
| `bug` | `bugs.md` | "This bit us once, root cause was X" |
| `decision` | `decisions.md` | "We chose X over Y because Z" (mirror significant ones to `reference/06-architecture-decisions.md` as ADRs) |
| `pattern` | `patterns.md` | "This codebase always does X this way" |
| `fact` | `key-facts.md` | "The staging URL / account / magic value is X" — single lines only; always loaded at SessionStart |

Not memory: architecture truth (Tier 2 `reference/02` wins) and **never secrets/tokens/credentials** — these files are committed to git.

## Commands

| Command | Purpose |
|---------|---------|
| `/remember bug\|decision\|pattern\|fact "description"` | Add an entry |
| `/remember search "query"` (`--archive` to include archived) | Search memories |
| `/remember show [category]` | Show a file's entries |
| `/remember archive [--before YYYY-MM-DD] [--dry-run]` | Move stale entries to `archive.md` |
| `/remember prune` | Shrink injected memory to what earns its per-session cost (`PRUNE.md`) |

## Adding an entry

1. **Extract from conversation context** — don't interrogate the user field-by-field. For bugs: symptoms, root cause, solution. For decisions: context, options, choice, rationale.
2. **Dedup before adding** — grep the target file for an existing entry covering the same fact. On a near-match, show it and ask: update it or add new?
3. **Format** per `MEMORY-SCHEMA.md` — atomic, one fact per entry:

```markdown
## <one-line title>
- **Date:** YYYY-MM-DD
- **Context:** <one sentence — when does this matter>
- <the fact / decision / pattern, stated plainly>
```

Bugs also carry root cause + solution lines; decisions also carry the rejected option + why. `key-facts.md` entries are single bullet lines — if it needs a paragraph, it belongs in `decisions.md` with a one-line pointer in key-facts.

4. **Present the draft** for confirmation before writing.
5. **Append** to the target file, then run `python3 .claude/scripts/forge/forge.py memory reindex` — it regenerates `docs/project-memory/index.md` from the entry headings (deterministic, idempotent), first writing a `- **Date:**` line into any entry that lacks one (its first git appearance, else today) — every entry must carry a date. Never hand-edit the index; an entry missing from it is invisible to future sessions. The SessionStart hook warns when entries exist but the index is empty or a v2 fossil; the same command fixes that.

## Searching

Read `index.md` first (the catalog), match the query against titles/context there, then open only the matching target file(s). With `--archive`, also search `archive.md`.

## Archiving

When active files grow stale: entries older than the cutoff (prompted, or `--before`) move to `archive.md` with an `**Archived:** <date>` line, grouped by category. Confirm counts with the user first; `--dry-run` previews. Update `index.md` after. **`key-facts.md` is never archived** — it's current state; outdated facts get updated or deleted, not archived.

## Read path (for reference)

`hooks/session/session-context.py` injects `index.md` + `key-facts.md` at every SessionStart; `bugs.md`/`decisions.md`/`patterns.md` are read on demand — `/fix-bug` greps `bugs.md` before investigating, and Algorithm LEARN routes `knowledge`-type insights here through this skill.

---

**Project-specific overrides:** if `SKILL.local.md` exists in this directory, read it — it is consumer-owned, survives framework refresh, and **wins on conflict**. A sidecar that relaxes a gate defined above must state how to prove the gate is wrong in that case. Doctrine: `rules/framework-vs-project-root.md`.
