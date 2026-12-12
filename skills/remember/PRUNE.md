# `/remember prune` — shrink memory to what earns its place

`key-facts.md`, `index.md` and the harness `MEMORY.md` load at every session start. A fact that saves ten minutes a month is worth a line; the same fact in four paragraphs is a standing cost. An empty memory is also a failure: a session re-derives what someone already learned. Prune decides, entry by entry, where knowledge lives.

## Two stores — reconcile each inside itself

| Store | Path | Injected | Committed |
|---|---|---|---|
| Project memory | `docs/project-memory/` | `index.md` + `key-facts.md` | yes |
| Harness auto-memory | `~/.claude/projects/<slug>/memory/` (locate with `ls -d ~/.claude/projects/*"$(basename "$PWD")"`) | `MEMORY.md` | no |

Never move content between them: a hook that guards file writes does not see a later commit, so moving auto-memory into the repo can commit a note that names a client. If a fact belongs in the other store, say so and let the user re-capture it.

## 1. Measure

```bash
wc -c docs/project-memory/*.md
echo '{}' | python3 .claude/hooks/session/session-context.py | wc -c   # the number that matters
```

The SessionStart output has a 9,500-char budget; over it, `index.md` is cut first, then `key-facts.md`, and the tail never reaches sessions.

## 2. Decide whether to act

A store of current one-line facts, under budget, with an index that matches its files, is finished: say so and stop. Act only on a nameable defect: over budget, narrative in an injected file, index out of sync, entries the current code falsifies, two entries for one fact, or a caution whose reason no longer holds (rewrite an absolute rule with its scope and reason, or delete it).

## 3. Classify every entry

- **Keep** a one-line fact that is current, specific and costly to rediscover.
- **Relocate** anything multi-line, over ~200 characters, or narrating how something came to be: single entries to `decisions.md` / `bugs.md` / `patterns.md` (each costs ~100 B of index per session); a whole coherent section **verbatim** to `docs/project-memory/reference/<topic>.md` (not indexed, costs nothing per session), leaving one pointer line in `key-facts.md`. Architecture truth belongs in project docs: propose that move, do not make it.
- **Delete** anything the current code falsifies, or a state snapshot that has moved on. Keep one dated line only when the supersession is itself worth knowing.
- **Merge** near-duplicates.

Check the code when an entry's fate depends on it; "6 of its 9 claims no longer match the tree" is a finding, "looked stale" is a guess.

## 4. Plan, then apply on approval

```
docs/project-memory/key-facts.md — 63,618 B, over budget (tail cut)
  KEEP      12 entries  (1,403 B)
  RELOCATE   8 entries  (26,846 B) -> decisions.md (decisions of record)
  DELETE     1 section  (34,746 B) -> 2026-07 repo snapshot; 6/9 claims false
  RESULT    ~4 KB, fully injected
```

On approval: relocate first, delete second, then `python3 .claude/scripts/forge/forge.py memory reindex`. `MEMORY.md` is hand-maintained: one line per file, `- [Title](file.md) — hook`; drop lines for missing files, add lines for unlisted ones.

## 5. Verify

Re-run step 1. Report the hook-output size before and after as the headline, plus anything deleted that someone might miss and any store left alone because it was healthy.
