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

### What the allowlist auto-allows

Layer 1 auto-allows only **simple commands**: every command in the string (after newlines, `;`, `&&`, `||`, pipes and inside subshells) is on the allowlist, and none can run code the hook cannot see. Anything else **asks**, or blocks where a rule already blocks:

- `$(…)`, backticks, `$'…'`, `<(…)`, `>(…)` or a newline anywhere in the string (comments and heredoc delimiters can desync any scanner from bash);
- a command named by path (`./ls`), or `bun` with anything but a package or test subcommand (`bun file.ts`);
- `docker run`/`exec`; any `git` subcommand outside a short safe list (so aliases, `config`, `bisect`, `submodule`, `difftool` ask), and git options that run a program or write a file: `-x`/`--exec`, `--upload-pack`/`-u`, `--receive-pack`, `--extcmd`, `-O`, `--template`, `--config`, `--output`;
- `npm`, `pnpm` and `pip` subcommands outside a read-only list (`install`, `ci`, `run`, `test`, `start` run scripts); `make`;
- `rg --pre`/`--pre-glob`/`-z`/`--search-zip`/`--hostname-bin`; `fd -x`/`-X`/`--exec`/`--exec-batch`;
- a shell, interpreter or package runner as the command, whatever its arguments: `sh`, `bash`, `zsh`, `python`, `python3`, `node`, `tsx`, `ts-node`, `npx`, `bunx`; and the runner subcommands in any argument position: `npm exec`/`x`, `pnpm exec`/`dlx`, `bun x`/`run`/`-e`, `uv run`/`tool`, `poetry run`;
- `find -exec`/`-execdir`/`-ok`/`-delete`; `git -c`, `--config-env`, `--exec-path`. Long options match abbreviated and `=value` forms, short letters match inside bundles (`-inz`);
- a leading environment assignment outside `NODE_ENV`, `CI`, `FORCE_COLOR`, `NO_COLOR`, `TZ`, `LANG`, `LC_*`.

A string it cannot parse is blocked. The hook deliberately does not model launchers, interpreter options, arithmetic or quoting tricks: two review rounds found a dozen bypasses in a parser that tried. Where it is unsure it asks.

**What this costs:** common dev commands now ask once per call — any multi-line command (including the heredoc commit form), `uv run …`, `python3 …` (so the forge CLI and preflight), `bash script.sh`, `npx …`, `docker run`/`exec`, `git -c user.name=…`, `npm install`/`test`/`run`, `make`. A project that runs one constantly can allow that exact form in Claude Code's own permission rules; the hook never allows it by default.

It cannot see inside files that allowed tools run (a test file under `bun test`, a git hook on commit). Keep the allowlist to tools you would let run any file in the repo, and rely on Layer 5 (the sandbox) for the rest.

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
