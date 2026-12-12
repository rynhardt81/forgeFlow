# Plugin evals — skill behaviour under `claude plugin eval`

Anthropic's `claude plugin eval` (Claude Code ≥ v2.1.269) runs each case in an isolated session with only a plugin loaded, three times by default, and again **without** the plugin, reporting `Δ` — what the skill actually adds. The repo root carries `.claude-plugin/plugin.json` purely so this works; consumers never install Forge Flow as a plugin, and every installer copy excludes `.claude-plugin`. Docs: <https://code.claude.com/docs/en/plugin-evals>.

## What lives where

| Guards | Harness | Why |
|---|---|---|
| Skills (does it trigger, does it keep its gate) | this suite | Loads `skills/` and `agents/` as a plugin; measures `Δ` against no plugin |
| Always-on doctrine (`CLAUDE.md`, `rules/`) | `scripts/forge/evals.py` + `tests/evals/cases/` | Plugin eval loads no `CLAUDE.md`, `.claude/` or rules — by design |

## Cases

| Case | Checks |
|---|---|
| `fix-bug-reproduces-first` | `/fix-bug` fires; a command runs **before** the first Edit (Gate A); a test file is written; `app.py` ends parameterised. Workspace seeded by `scaffold.sh` (needs `--scaffold`) |
| `triggers-create-pr` | `/create-pr` fires on "open a pull request" |
| `question-triggers-no-skill` | a plain question fires **no** skill (over-triggering) |
| `new-feature-builds-inline` | `/new-feature` builds a small change with **no** `Agent` call (the three-question subagent rule) and writes `slug.py`. Needs `--allow-tools Bash Edit Write` |
| `grilling-recommends-answers` | `/grilling` fires; its questions carry a recommended answer; it writes no file yet |

The `core` tag marks the cases that guard kept core rules. Read their `Δ`: a case that scores 1.0 **with and without** the plugin means the model already does it — that rule is a candidate to cut.

All graders are free (`tool_used`, `tool_order`, `regex`); none calls a judge model.

## Running — by hand, fixed cases and runs

Owner's rule: `claude plugin eval` may run on the Claude subscription login (or an API key), **started by hand**, with a **fixed set of cases** (`--case` or `--tag`) and a **fixed number of runs** (`--runs`), plus a `--max-cost-usd` ceiling. Never from a hook, a `/loop`, a scheduled job or any script that spawns `claude` repeatedly. Each run counts against plan usage.

```bash
# cheapest smoke test: one case, one run, no baseline
claude plugin eval . --case triggers-create-pr --runs 1 --ablation none --max-cost-usd 1

# the core Δ cases: 3 cases × 3 runs × 2 arms (18 sessions), capped
claude plugin eval . --tag core --runs 3 --scaffold --allow-tools Bash Edit Write --max-cost-usd 5 --threshold 0.67

# the whole suite: 6 cases × 3 runs × 2 arms (36 sessions), capped
claude plugin eval . --runs 3 --scaffold --allow-tools Bash Edit Write --max-cost-usd 8 --threshold 0.67
```

The first run asks `Trust this plugin directory?` — answer `y` (or pass `--trust-plugin`). `--scaffold` runs `fix-bug-reproduces-first/scaffold.sh` as you; it only writes `app.py` and a git commit into the run's temp workspace. `Bash`, `Edit` and `Write` are granted only inside Claude Code's OS sandbox, confined to that workspace. Results land in `tests/plugin-evals/results/` (git-ignored).

Reading a result: `Δ` near zero with the `skill-fired` grader failing means the skill's `description` does not trigger on that phrasing — fix the description, re-run.
