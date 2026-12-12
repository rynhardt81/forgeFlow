# Damage Control — Architecture

## Contents
- Security Philosophy: Defense in Depth, How It Works
- After Installation: Project Hooks, Global Hooks
- Integration with Claude Forge

## Security Philosophy

### Defense in Depth

```
Layer 1: Command Allowlist
         ↓ (only allowed commands pass)
Layer 2: Pattern Blocking (bashToolPatterns)
         ↓ (dangerous patterns blocked)
Layer 3: Path Protection
         ↓ (zeroAccess, readOnly, noDelete)
Layer 4: Special Validators
         ↓ (pkill, chmod, rm, curl, git)
Layer 5: Claude Code Sandbox
```

### What the allowlist checks, and what it cannot

Layer 1 checks **every command that would run**, not only the first word of each `;` part: commands after newlines, `&&`, `||` and pipes; inside `$(…)`, backticks, `<(…)`, subshells and unquoted heredoc bodies; the command string of `sh -c` / `bash -c` (recursively); and the command `find -exec` runs. Runners are unwrapped and the wrapped command checked the same way: `npx`/`bunx`, `npm exec`/`x`, `pnpm exec`/`dlx`, `bun x`, `uv run`, `uv tool run`, `poetry run`. It **asks** instead of allowing when it cannot see the code: inline interpreter code (`python -c`, combined flags like `-Ic`, `node -e`/`-p`/`--eval=`), an interpreter or shell with no script (stdin, a pipe, a heredoc), shell options it does not validate (`-s`, `-o`, `+O`, …), `find -delete`, `git -c` with a key that can run a program (`alias.*`, `core.pager`, `*.helper`, …, found past `-C`/`--git-dir` values), `git --exec-path`, an assignment to `GIT_*`, `PAGER`, `EDITOR`, `BASH_ENV`, `LD_PRELOAD`, `PATH` and similar, ANSI-C `$'…'` quoting, and a runner target not on the allowlist. `$((…))` counts as arithmetic only when plainly arithmetic; otherwise it is scanned as a command substitution. A string it cannot parse is blocked. Design rule: where the scanner cannot be sure, it fails closed (ask or block) rather than learning another case; no shell-parser dependency is added.

It cannot see inside files: a script run by path (`bash build.sh`, `python3 tool.py`), a `make` target, an npm script, or a package an allowed `npx` runs. Those run with whatever the file says. Keep the allowlist to tools you would let run any file in the repo, and rely on Layer 5 (the sandbox) for the rest.

### How It Works

```
┌─────────────────────────────────────────────────────────────────────┐
│                   Claude Code Tool Call                              │
└─────────────────────────────────────────────────────────────────────┘
                                │
          ┌─────────────────────┼─────────────────────┐
          ▼                     ▼                     ▼
    ┌───────────┐         ┌───────────┐         ┌───────────┐
    │   Bash    │         │   Edit    │         │   Write   │
    │   Tool    │         │   Tool    │         │   Tool    │
    └─────┬─────┘         └─────┬─────┘         └─────┬─────┘
          │                     │                     │
          ▼                     ▼                     ▼
┌─────────────────┐   ┌─────────────────┐   ┌─────────────────┐
│ bash-tool-      │   │ edit-tool-      │   │ write-tool-     │
│ damage-control  │   │ damage-control  │   │ damage-control  │
│                 │   │                 │   │                 │
│ • Allowlist     │   │ • zeroAccess-   │   │ • zeroAccess-   │
│ • bashTool-     │   │   Paths         │   │   Paths         │
│   Patterns      │   │ • readOnlyPaths │   │ • readOnlyPaths │
│ • zeroAccess-   │   │                 │   │                 │
│   Paths         │   │                 │   │                 │
│ • readOnlyPaths │   │                 │   │                 │
│ • noDeletePaths │   │                 │   │                 │
│ • Validators    │   │                 │   │                 │
└────────┬────────┘   └────────┬────────┘   └────────┬────────┘
         │                     │                     │
         ▼                     ▼                     ▼
   exit 0 = allow        exit 0 = allow        exit 0 = allow
   exit 2 = BLOCK        exit 2 = BLOCK        exit 2 = BLOCK
   JSON   = ASK
```

## After Installation

### Project Hooks (Recommended)
```
<project-root>/
└── .claude/
    ├── settings.json            # Hook configuration (shared with team)
    └── hooks/
        └── damage-control/
            ├── patterns.yaml
            ├── bash-tool-damage-control.py
            ├── edit-tool-damage-control.py
            └── write-tool-damage-control.py
```

### Global Hooks (All Projects)
```
~/.claude/
├── settings.json                # Hook configuration
└── hooks/
    └── damage-control/
        ├── patterns.yaml
        ├── bash-tool-damage-control.py
        ├── edit-tool-damage-control.py
        └── write-tool-damage-control.py
```

## Integration with Claude Forge

### Complements Existing Security

This skill extends Claude Forge's existing security model:

- **`security/python/security.py`** - SDK-based allowlist (async Python)
- **`security/allowed-commands.md`** - Command allowlist documentation
- **`security/command-validators.md`** - Validator rules documentation
- **`rules/security.md`** - Quick reference rules

Damage Control adds:
- **PreToolUse hooks** - Real-time enforcement before tool execution
- **Pattern-based blocking** - Catch dangerous patterns within allowed commands
- **Path protection** - File-level access control

### Claude Forge-Specific Protections

The patterns.yaml includes protection for:
- `.claude/` directory (framework configuration)
- `docs/tasks/` and `docs/epics/` (task management)
- Session files and progress notes
- `registry.json` (task registry)
