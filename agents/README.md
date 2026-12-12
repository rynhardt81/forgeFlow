# Agents

Work runs inline in the main conversation (`skills/_shared/orchestrated-development.md` → the three questions). The framework ships three agents for the subagents that remain:

| Agent | Used for |
|---|---|
| `security-boss` | The conditional security reviewer in `/create-pr` Step 3.7 (auth, permissions, personal data, real payments). Binds `hooks/validators/agents/security_secrets.py`. |
| `worker-e2` | The Spec and Standards review subagents (sonnet @ medium, `skills/_shared/model-routing.md`). |
| `worker-e1` | E1 route (haiku @ low) for `--parallel` or `--orchestrate` dispatch of trivial tasks. |

Framework agents are replaced on refresh. Project agents go in `specialists/` (never touched; scaffold with `forge specialist add <name> --domain "..."`, contract in `specialists/README.md`).
