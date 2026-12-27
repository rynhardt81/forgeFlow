---
name: damage-control
description: Install, configure, and manage Claude Code security hooks. Blocks dangerous commands, protects sensitive files, and provides defense-in-depth protection via PreToolUse hooks. Use when installing, modifying, testing or listing Claude Code security hooks (damage control, protected paths, blocked commands), or installing the /fix-bug test lock.
---

# Damage Control Skill

Defense-in-depth protection system for Claude Code. Combines Claude Forge's allowlist approach with pattern-based blocking and path protection via PreToolUse hooks.

> **Attribution:** Based on [claude-code-damage-control](https://github.com/disler/claude-code-damage-control) by [IndyDevDan](https://github.com/disler). Adapted and integrated with Claude Forge's security model.

## Index

| File or section | Read when… |
|---|---|
| Cookbook (below) | Every invocation — routes the request to one workflow |
| `cookbook/install_damage_control.md` | Installing the hooks (project or global) |
| `cookbook/modify_damage_control.md` | Adding/changing protected paths, blocked or ask patterns, allowed commands |
| `cookbook/test_damage_control.md` | Verifying the hooks block what they should |
| `cookbook/install_test_lock.md` | Installing the `/fix-bug` test lock |
| `cookbook/list_damage_controls.md` | Showing the current configuration |
| `ARCHITECTURE.md` | Explaining how a hook decides to block, debugging an unexpected block/allow, or locating installed hook files |
| Quick Reference (below) | Path protection levels, exit codes, runtime |
| `patterns.yaml` | The security patterns — single source of truth |
| `hooks/damage-control-python/` | The hook implementations that get installed (copied, not run in place) |

## Overview

This skill helps deploy and manage the Damage Control security system, which provides:

- **Allowlist Enforcement**: Only explicitly permitted commands can run (deny by default)
- **Pattern Blocking**: Regex patterns block dangerous commands even if base command is allowed
- **Ask Patterns**: Triggers confirmation dialog for risky-but-valid operations (`ask: true`)
- **Path Protection Levels**: zero-access, read-only, no-delete (table: Quick Reference)

---

## Cookbook

This section defines the decision tree for handling user requests.

### Installation Pathway

**Trigger phrases**: "install damage control", "setup security hooks", "deploy damage control", "add protection", "/damage-control install"

**Workflow**: Read and execute [cookbook/install_damage_control.md](cookbook/install_damage_control.md)

### Modification Pathway

**Trigger phrases**: "help me modify damage control", "update protection", "change blocked paths", "add restricted directory"

**Workflow**: Read and execute [cookbook/modify_damage_control.md](cookbook/modify_damage_control.md)

### Testing Pathway

**Trigger phrases**: "test damage control", "run damage control tests", "verify hooks are working"

**Workflow**: Read and execute [cookbook/test_damage_control.md](cookbook/test_damage_control.md)

### Test Lock Pathway

**Trigger phrases**: "install the test lock", "stop the agent editing the failing test", "lock the regression test", "block test edits during fix-bug"

**Workflow**: Read and execute [cookbook/install_test_lock.md](cookbook/install_test_lock.md)

### Approve Routine Asks Pathway (T1008)

**Trigger phrases**: "what did damage control ask about", "approve the routine asks", "stop asking about this command"

**Workflow**: Every ask is logged by shape (values replaced by placeholders) to `.claude/damage-control/asks.jsonl`. Tell the user to run, **in their own terminal** (approve refuses without one, so an agent cannot approve its own asks):

```bash
python3 .claude/scripts/forge/forge.py damage-control review
python3 .claude/scripts/forge/forge.py damage-control approve <#> [<#> …]
```

`review` lists each shape with its count and reason; `approve` (or `--all`) writes the chosen shapes to `.claude/hooks/damage-control/approved.local.json` after the user types `yes`. Each approved shape then runs without asking when it asks for the same reason it was approved for. It never lifts a block, and a pipe into a shell or runner, a sed script that can run, write or read a file, `find -exec`, a delete outside the project, `~/.ssh`, a `.env` file or hidden code always asks. A refresh keeps the file; delete a line to withdraw a rule.

### Categories Pathway (T1055)

**Trigger phrases**: "damage-control asks too much", "let tests run without asking", "which categories are on"

**Workflow**: Each ask belongs to a category (read, write, tests, tools, git, network); destructive commands and what the hook cannot see always ask or block. Show the choice with `python3 .claude/scripts/forge/forge.py damage-control categories`. Setting it is the owner's step: letting a category run (`… categories --recommended` or `--set read=allow …`) refuses without a terminal and asks for a typed `yes`, so tell the owner to run it in their own terminal (once the hooks are wired, the hook refuses any `--set` to the agent too). ARCHITECTURE.md → Categories has what each one covers.

### List Configuration Pathway

**Trigger phrases**: "list damage control settings", "show protected paths", "what commands are blocked"

**Workflow**: Read and execute [cookbook/list_damage_controls.md](cookbook/list_damage_controls.md)

### Direct Command Pathway

**Trigger phrases**: "add ~/.secrets to zero access paths", "block command Y", "update allowlist"

**Action**: Execute immediately without prompts - the user knows the system.

---

## Quick Reference

### Path Protection Levels

| Type              | Read | Write | Edit | Delete | Use Case                |
| ----------------- | ---- | ----- | ---- | ------ | ----------------------- |
| `zeroAccessPaths` | No   | No    | No   | No     | Secrets, credentials    |
| `readOnlyPaths`   | Yes  | No    | No   | No     | System configs, locks   |
| `noDeletePaths`   | Yes  | Yes   | Yes  | No     | Important project files |

### Exit Codes

| Code | Meaning                              |
| ---- | ------------------------------------ |
| 0    | Allow operation                      |
| 0    | Ask (JSON output triggers dialog)    |
| 2    | Block operation (the bash hook also exits 2 if it crashes) |
| other / timeout | Blocked — the settings set `"onFailure": "block"` (Claude Code ≥ 2.1.295); without it Claude Code lets the operation through |

Only exit 2 blocks. Exit 1, 3 or any other code is a *non-blocking* error to Claude Code — never use one to mean "deny".

### Runtime Requirements

| Implementation | Runtime     | Install Command                                    |
| -------------- | ----------- | -------------------------------------------------- |
| Python         | UV (Astral) | `brew install uv` (see cookbook for non-brew hosts)  |

---

## See Also

- [hooks/damage-control-python/](hooks/damage-control-python/) - Python implementation
- [reference/08-security-model.template.md](../../reference/08-security-model.template.md) - Security architecture
- [security/README.md](../../security/README.md) - Security model overview
- [security/allowed-commands.md](../../security/allowed-commands.md) - Allowlist
- [security/command-validators.md](../../security/command-validators.md) - Validators
- [rules/security.md](../../rules/security.md) - Security rules

---

**Project-specific overrides:** if `SKILL.local.md` exists in this directory, read it — it is consumer-owned, survives framework refresh, and **wins on conflict**. A sidecar that relaxes a gate defined above must state how to prove the gate is wrong in that case. Doctrine: `rules/framework-vs-project-root.md`.
