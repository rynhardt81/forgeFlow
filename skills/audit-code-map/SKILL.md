---
name: audit-code-map
description: Generate or refresh `docs/code-map.md` — a structural map of the project's classes, top-level functions, and import graph across Python, TypeScript/JavaScript, Go, and Rust. Use when the user wants a code map, structure overview, dependency graph, module inventory, "show me how everything is wired", DRY hotspot scout, or a refreshable architecture summary.
---

# audit-code-map

Generates `docs/code-map.md` — file inventory, per-file class/function lists, import graph — for Python (full AST), TS/JS, Go and Rust (regex), with Python 3.8+ stdlib only. With `--emit-json` it also writes `docs/code-map.json`, the structured artifact consumed by the `forge-code-map` MCP server at `mcp-servers/code-map/`.

## Index

| File or section | Read when… |
|---|---|
| Steps 1–4 (below) | Every invocation |
| `Tools/code_map.py` | **Run** it (step 1) — the analyzer |
| Flags (below) | Choosing options |
| Integration with the framework (below) | Checking which hook, agent or skill reads the map before changing its format |
| `PHASES.md` | Extending the analyzer (skill maintainers) |

---

## Invocation

User runs:

`/audit-code-map [flags]` — generate or refresh `docs/code-map.md`. Flags: the table below; `Tools/code_map.py --help` is the source of truth.

---

## Step 1: Detect

Run the analyzer:

```bash
python3 .claude/skills/audit-code-map/Tools/code_map.py [args]
```

The script:

1. Walks the repo (uses `git ls-files` when available so `.gitignore` is honored; falls back to `Path.rglob` with a sensible exclude set).
2. Identifies language by extension. Languages NOT in `{python, ts, tsx, js, jsx, mjs, cjs, go, rs}` are skipped silently.
3. Detects stack manifests at the root (`package.json`, `pyproject.toml`, `requirements.txt`, `go.mod`, `Cargo.toml`, etc.).

## Step 2: Parse

Per file, extract top-level symbols:

| Language | Strategy | Extracts |
|----------|----------|----------|
| Python | stdlib `ast` (full parse) | classes, top-level functions, `import` + `from … import` |
| TypeScript / JavaScript | regex | `class X`, `function X`, `export const X = (` arrow functions, `import … from '…'` |
| Go | regex | `type X struct/interface`, `func X(` (incl. methods), `import "…"` (single + grouped) |
| Rust | regex | `pub struct/enum/trait`, `pub fn`/`async fn`, `use` |

Regex parsing is best-effort — multi-line declarations and unusual formatting may be missed. The Python AST path is exact.

## Step 3: Render

Produces `docs/code-map.md` with these sections:

1. **Generated metadata** — timestamp (UTC), root path, total files, total LOC.
2. **Stack** — detected manifests + per-language file/LOC table sorted by LOC.
3. **Largest files (top 20)** — file path, lang, LOC, class count, function count.
4. **DRY hotspots** — symbols declared in 3+ files of the same language (cheap duplication signal).
5. **Directories needing context files** — directories over ~20k estimated tokens (bytes ÷ 4, by immediate parent dir) that lack a nested `CLAUDE.md`/`AGENTS.md`. The "Intent Layer" heuristic — a context file here points the model at the right files instead of re-discovering structure each session. **Advisory only**: candidates, never auto-created.
6. **Module symbols** — per-file listing of top-level classes and functions, capped at `--max-symbols-per-file` (default 15) with `…` overflow indicator.
7. **Import graph** — directory-level (first-path-segment) Mermaid `flowchart LR`, edge labels = import frequency, capped at top-100 edges.

## Step 4: Commit (when running inside an Algorithm phase)

If the skill was fired by another skill or by the Algorithm BUILD phase, commit the regenerated map:

```bash
git add docs/code-map.md
git commit -m "docs(code-map): regenerate"
```

Standalone invocations leave the file unstaged so the user can review the diff.

---

## Flags

| Flag | Default | Effect |
|------|---------|--------|
| `--root PATH` | `cwd` | Project root to analyze |
| `--output PATH` | `<root>/docs/code-map.md` | Where to write the map |
| `--no-mermaid` | off | Skip the Mermaid import-graph section (faster, smaller file) |
| `--include-tests` | off | Include `tests/`, `*.test.*`, `*.spec.*`, `*_test.*` files |
| `--max-symbols-per-file N` | 15 | Cap per-file symbol listings |
| `--emit-json` | off | Also write `docs/code-map.json` — structured artifact for the `forge-code-map` MCP server |
| `--json-output PATH` | `<root>/docs/code-map.json` | Custom JSON output path. Implies `--emit-json`. |

## When to use

- Onboarding into a new or unfamiliar codebase — quick structural overview
- Pre-refactor scout — identify largest files, complex modules, cross-cutting imports
- After a feature lands — regenerate the map so newcomers see the new shape
- Light DRY check — the largest-files table surfaces obvious extraction candidates
- Algorithm OBSERVE phase, when scoping a refactor or large change

## Integration with the framework

On demand only: nothing regenerates the map at session start, and no skill gates on it. Built-in search (`rg`, Glob, the Explore agent) covers everyday navigation. The optional `forge-code-map` MCP server (`mcp-servers/code-map/`) reads `docs/code-map.json` when you have generated it with `--emit-json`; regenerate after structural changes so it is not stale.

## Limitations (known)

- Polyglot regex parsers can miss exotic syntax (computed class names, dynamically-named functions, decorators-as-classes). The Python AST path is exact.
- The import graph collapses to first-path-segment nodes (`src/api/users.ts → src/api`); file-to-file edges would explode and become unreadable.
- C, C++, Java, Ruby, PHP, Swift, Kotlin, etc. — not yet supported. Files in these languages are silently skipped.

## Prerequisites

- Python 3.8+ (uses `Path` type hints, `dataclasses`, `subprocess.run(timeout=...)`)
- Git installed (optional — falls back to filesystem walk if absent)

## See also

- `skills/audit-code-map/PHASES.md` — phase walkthrough for skill maintainers
- `skills/audit-code-map/Tools/code_map.py` — the analyzer

---

**Project-specific overrides:** if `SKILL.local.md` exists in this directory, read it — it is consumer-owned, survives framework refresh, and **wins on conflict**. A sidecar that relaxes a gate defined above must state how to prove the gate is wrong in that case. Doctrine: `rules/framework-vs-project-root.md`.
