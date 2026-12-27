# Damage Control — Architecture

## Contents
- Security Philosophy: Defense in Depth, How It Works
- After Installation: Project Hooks, Global Hooks
- Integration with Claude Forge
- Known limits of the unattended-run gates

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

### Categories: the owner chooses which asks run (T1055)

Every ask carries the category of the command that caused it: **read** (readers, a `cd` that only reads, the framework's own `.claude/`), **write** (inside the project: mkdir, cp, git add/commit/stash/worktree; the temp folder is scratch space and never asks), **tests** (bun test, `bun run test|lint|typecheck|check|format|e2e`, tsc, biome, eslint, jscpd, playwright test …), **tools** (the project's package runner and scripts at the head of a pipeline into text filters), **git** (read-only: status, log, diff, show, ls-tree, config reads, worktree list) and **network** (reads only; it lifts nothing yet: gh and the database CLI beyond their routine forms always ask). `.claude/hooks/damage-control/categories.json`, written by `forge damage-control categories --set read=allow …` (or `--recommended`: all but network) from the owner's own terminal, lets a category's routine asks run: each category lifts only the reasons listed for it in the hook (`_LIFTABLE`), so an ask that encodes a specific danger (an option that writes, a folder flag, a fetch, extra arguments to a package script, a pipe into something that reads files) stays whatever the file says. Inline code (`node -e`, `python3 -c`, `bun -e`, a script on stdin), a script run through an interpreter, a program run by path, `bunx` of a package other than playwright or supabase, and `docker exec` always ask. Without the file every category asks, as before. A refresh never touches the folder.

Never lifted, whatever the file says: **destructive** — deletes, kills, permission changes, writes outside the project and the temp folder, force pushes and history rewrites, `git -C` into a folder that is not the project or one of its worktrees, outward writes (`gh pr edit`/`comment`/`create`/`merge`, `gh api`, a `curl` that sends data or uses a method such as DELETE to any host but localhost, the database CLI's cloud forms); and **unseen** — a shell, an unresolved path a secret could hide behind, PATH, NODE_OPTIONS and other environment the tools trust, `~user`, a substitution the hook cannot read, a heredoc whose delimiter is unquoted, a package fetched from the registry (a pinned version of a known checker excepted), an interpreter's script or loader outside the project or given as a URL. A block is never lifted. The categories file, the hooks, `patterns.yaml` and `.claude/hooks/_shell_literals.py` are read-only paths, for Bash and for the Write and Edit hooks (which also check where a path really leads); known limit: a `git checkout`/`git restore` of those files from another commit, or a recursive copy over `.claude`, is not caught (filed); the hook refuses `forge damage-control categories --set` to the agent, as it refuses `approve`, and the command itself (T1077) lets a category run only from a terminal after a typed `yes`, so it holds before the hooks are wired too.

**Readings made exact (everyone, file or not).** A variable set once to plain text (`S=/tmp/x` on its own line) is written into later words (`hooks/_shell_literals.py`, shared with the push gate; reassigned, exported, shell-owned or modified names are not). A line break ends a command like `;`: heredoc bodies end exactly where bash ends them (only plain delimiters are read), and a `#` comment or a backslash-newline still asks. One `for` loop over plain words is judged once per value (not a zsh special name such as `match`; no modifier, nested loop or second assignment). A `$(…)` or plain backtick pair outside literal text is judged by its inner command, and the command with an unresolvable word in its place, so `cat $(…)` still asks. A reader's plain `{a,b}` is spelled out and each word checked. A standalone assignment of an unexported, ordinary name sets no environment. Stack names (`SUPABASE_*`, `NEXT_*`, `PORT` …) before a tests or tools command are that category's. A curl whose only writing options are `-o /dev/null` and a stdout `-w` format is no ask (it writes nothing; a local URL makes it a tool, any other host network). A sed bracket may hold punctuation that is not a delimiter (`[0-9;]`). zsh's arithmetic builtins are looked for at command position only. chmod and pkill are validated in every part of a chain.

### What the allowlist auto-allows

Layer 1 auto-allows only **simple commands**: every command in the string (after newlines, `;`, `&&`, `||`, pipes and inside subshells) is on the allowlist, and none can run code the hook cannot see. Anything else **asks**, or blocks where a rule already blocks:

- `$(…)` and backticks the hook cannot read (T1055: a readable one is judged by its inner command), `<(…)` or `>(…)` outside single quotes (single-quoted text is literal, so a backtick in `git commit -m '… `x` …'` passes; T1007), `$'…'` anywhere, a backslash-newline, any unquoted `#` in a multi-line string (comments can desync any scanner from bash), and a heredoc whose delimiter is unquoted. A newline outside quotes ends a command like `;` (T1055; before, it asked);
- (not an ask, a split) `&` separates commands unless it is part of a real redirect (`2>&1`, `&>file`): an escaped `\>` is a word, so `echo \>& cmd` is two commands and `cmd` is judged (T1000);
- zsh parameter flags `${(…)…}` (`(e)` evaluates a value built from character codes, so it runs code with no `$(` in the text), zsh `${~…}` / `$~x` (GLOB_SUBST: a `*(e:cmd:)` glob qualifier in the value runs) and bash 4.4+ `${…@P}` (prompt expansion) anywhere in the string; zsh's `<N-M>` / `<->` number-range glob (the scanner would read redirects); an unquoted `~NAME`, `~user`, `~+` or `~-`, also after `>&` or empty quotes (zsh's `~HOME/.zshrc` and `""~HOME/.zshrc` are the home folder's; the path rules resolve none of them) (T1001). and any unquoted clobber redirect (`>|`, `>>|`, `&>|`, zsh's `>!` family): bash and zsh read `>! word` differently and `>|` looks like a pipe, so the hook refuses them rather than model them (a plain `>` does the same job);
- a command named by path (`./ls`), or `bun` with anything but a package or test subcommand (`bun file.ts`);
- `docker run`/`exec`; any `git` subcommand outside a short safe list (so aliases, `config`, `bisect`, `submodule`, `difftool` ask), and git options that run a program or write a file: `-x`/`--exec`, `--upload-pack`/`-u`, `--receive-pack`, `--extcmd`, `-O`, `--template`, `--config`, `--output`;
- `npm`, `pnpm`, `pip`, `docker`, `docker-compose`, `uv` and `poetry`: the first argument must be a subcommand on a short read-only list, and npm/pnpm/pip options must be on a safe list too (`install`, `ci`, `run`, `test`, `sync`, `create`, `build` and an option before the subcommand all ask); `make`; `bun --trust`/`pm trust`;
- `find -fprint`/`-fprintf`/`-fls`; `curl` options that write files (`-o`, `-O`, `-D`, `-c`, `-K`, `--trace` …); `cp`/`mv -t`; `git --work-tree`/`--git-dir`, `worktree add`, `clone`, `init`;
- `cd` into a read-only or no-delete path, and any command other than a plain reader that names a read-only path (`esbuild --outfile=.git/config`);
- `rg --pre`/`--pre-glob`/`-z`/`--search-zip`/`--hostname-bin`; `fd -x`/`-X`/`--exec`/`--exec-batch`;
- a shell, interpreter or package runner as the command, whatever its arguments: `sh`, `bash`, `zsh`, `python`, `python3`, `node`, `tsx`, `ts-node`, `npx`, `bunx` (locked `playwright`/`supabase` in their routine forms excepted: see Routine build steps below) — with one exception, the framework's own CLI: `python3 .claude/scripts/forge/forge.py task|epic|merge-tier|merge|memory|clean …` (the subcommands the build loop uses; `merge` merges a tier 1 or 2 PR only after its own checks, T1005; `clean` deletes only the `.next`, `test-results`, `coverage` and `playwright-report` folders inside the project root or a folder given in it — the command names them, so the read-only `.next/` rule is not in the way — T1017; `preflight` runs the unprotected `.forge/venv` interpreter, so it and the rest ask) is allowed when it is the whole command, judged on its raw words (no chain, command substitution or brace expansion; variables and globs in its arguments are judged by the path rules), runs from the project root, and `forge.py` is tracked with nothing under `.claude/scripts/` differing from the commit (an edited CLI or any new file beside it asks, ignored or not — except python's `__pycache__` and Finder or editor strays such as `.DS_Store` and `.swp`; compiled caches are not checked, and the comparison is with HEAD, so an agent that commits its edit first gets through — the same limit as any file it writes and runs through an allowed tool, below; so is a `.pth` file the agent drops in python's user site folder, which runs at every python start); and the runner subcommands in any argument position: `npm exec`/`x`, `pnpm exec`/`dlx`, `bun x`/`run`/`-e`, `uv run`/`tool`, `poetry run` (`bun run <package.json script>` excepted, below);
- `sed` unless every script only prints, read command by command (`p`, `d`, `q`, `=`, `l`, hold-space commands, `{…}`, `a`/`i`/`c` text, `s///` with flags `g p i I m M` or a number and `y///`, delimiters `/ | # , : @ ! %`; addresses by line, `$`, `/regex/`, `first~step`, `,+N`): `w`, `W`, `r`, `R`, `e`, `s///w`, `s///e`, `-f` and unknown options ask, and so does a bracket expression holding anything but letters, digits, spaces, `_ - ^` and `[:class:]` units, because macOS sed reads a delimiter or `;` inside `[…]` as a literal (`s/[/]/;s/w /tmp/p` writes a file there); `-i`/`-I`/`--in-place` and its abbreviations are refused. `sort` with an option outside its ordering and key options (`-o`, `-T`, `--files0-from`, `--compress-program` ask); `printf -v`; a `$` outside single quotes in `sed`, `sort` or `printf` (a variable can hold a `w` script or an option), or any glob (its matches can be named like options, `-v`, `-o`); and any of the three writing a file outside the project (T999). sed and sort file operands go through the zero-access rules;
- `find -exec`/`-execdir`/`-ok`/`-delete`; `git -c`, `--config-env`, `--exec-path`. Long options match abbreviated and `=value` forms, short letters match inside bundles (`-inz`);
- a leading environment assignment outside `NODE_ENV`, `CI`, `FORCE_COLOR`, `NO_COLOR`, `TZ`, `LANG`, `LC_*`.

The zero-access globs are also matched as plain text over the whole command, ending where name characters end (not before a letter, digit, `_` or `(`, so `x.key.bak` still counts)`, operator or the end), so `json.dumps` is not a `*.dump` file (T998); a quoted `"process.env"` still matches `*.env`. A string it cannot parse is blocked. The hook deliberately does not model launchers, interpreter options, arithmetic or quoting tricks: two review rounds found a dozen bypasses in a parser that tried. Where it is unsure it asks.

**What this costs:** common dev commands now ask once per call — `uv run …`, `python3 …` (preflight included; the exact forge CLI excepted), `bash script.sh`, `npx …` (routine forms excepted), `docker run`/`exec`, `git -c user.name=…`, `npm install`/`test`/`run`, `make`. A project that runs one constantly can allow that exact form in Claude Code's own permission rules; the hook never allows it by default.

**Exact shapes (T1007).** `timeout [options] N <cmd>` (and Homebrew's `gtimeout`) is judged as `<cmd>`, by every rule; an option or duration outside GNU's forms leaves `timeout`, which is not on the allowlist. `test`, `[`, `true`, `false`, `break` and `continue` are on it (they read no file content; a zero-access path still blocks). `[[` is not: its `-eq` operands are arithmetic, which can assign (`[[ PATH=0 -eq 0 ]]`). A `for … do …; done` loop is a chain like any other: its body passes when each part passes as written. T1055: one loop over plain words is judged once per value, its variable written in; a nested loop of the same name, zsh's `$v:s@…@…@`, a special name such as `match` (set by `[[ =~ ]]`) or a second assignment keeps the variable unresolved, so it asks. Any `for`/`select` loop variable, nested or not, must be a short lowercase name that is not already set and not a proxy setting (`for PATH in …` changes what the body runs; that passed before). `cat > $TMPDIR/name.md <<'EOF'` … `EOF` (or `<<'EOF' >`, `/tmp/`, `.txt`) passes when the delimiter is quoted (the body is literal text), the delimiter line ends the command, `$TMPDIR` is set to a temp folder outside the project, and the name is not an existing link. `git config forge.<key>` and `git config --get forge.<key>` read Forge's own settings (T1003; nested keys such as `forge.check.test` too); any other `git config` asks. Setting a forge key asks here although the push gate allows it (T1023, deliberate): a `forge.check.*` value is a command the Stop hook runs at every turn end, and keys like `forge.reviewBot` steer the gates. A `cd` to the root of one of this repo's own worktrees (a literal absolute path `git worktree list` names) does not count as leaving the project, as in the push gate. **Quoted operators are words (T1006):** a quoted or escaped `&`, `<`, `>`, `|` or `;` stays a word for the path rules and the per-command checks (`mv '&' .claude/settings.json x` had hidden the protected path, and `find src '>' -delete` the `-delete`, behind a redirect the shell never sees). In a chain, the forge CLI passes only after parts that write no file (`echo`, `test`, `git status`/`diff`/`log`/`show`/`add`/`commit`, another forge call), since its check reads `.claude/scripts/` before the chain runs; a `cd` before a routine step asks unless it goes to the project root. T1036: a `cd` to the project root or to a worktree of it (as above) may come before the forge CLI, and forge runs with the shell already in such a worktree; there the check runs in that folder and also needs its committed `.claude/scripts/` to be the root's (a branch may carry an edited forge CLI). At the root and in a worktree, a file marked skip-worktree or assume-unchanged under `.claude/scripts/` asks (status would call an edit clean).

**Routine build steps run unprompted (T997).** An unattended build on a bun + Supabase project stalled on steps it takes on every task, so these forms are allowed: `gh pr view`/`checks`/`diff`/`list`, `gh run list`/`view`/`watch`, `gh repo view` (any options: they only read); `gh pr create` as `/create-pr` runs it (the push gate's flags, `--head`/`-H` only as the current branch (T1018), and a body file that is a `.md` in the temp folder); `supabase start`, `status`, `stop` and `db reset` with a short option list (the local stack; `--linked`, `--db-url`, `--workdir`, `--project-id`, `--all` ask); `bun run <script>` for a script in the `package.json` of the folder it runs in, with no further arguments (they would be appended to the script: `test:e2e --output ~`); and `bunx` / `bun x` / `npx` of `playwright` or `supabase` when the project's lockfile names that package (`bun.lock`, `package-lock.json`, `pnpm-lock.yaml`, `yarn.lock`; the binary `bun.lockb` is not read, so it asks), judged by the same rules: supabase as above, and `playwright test` with filters and run settings only (`--project`, `--grep`, `--workers`, `--retries`, `--trace`, a built-in `--reporter` …; `--output`, which playwright clears recursively before the run, `-c`/`--config`, `--tsconfig`, a reporter module path, `--ui` and `--debug` ask). Any other tool through `bunx`/`npx` asks, including allowlisted ones (`bunx eslint`) and `bunx tsc` (`tsc` is a bin of the `typescript` package, not a package; uninstalled, bunx would fetch a package called `tsc`). A bare `playwright` is not on the allowlist. Each form runs unprompted only at the head of a pipeline in a plain chain — parts joined by `;`, `&&`, `||` or `|`, each of which would pass on its own (T1007; a background `&`, `|&`, a subshell, or a `cd`/`pushd`/`popd` earlier in the chain asks, since the checks assume the starting folder) — whose later parts are text filters — `tail`, `head`, `wc`, `grep`, `rg` — that read the pipe (no file operand: counts for `tail`/`head`, count flags for `wc`, only a pattern for `grep`/`rg`, no `grep -r`), with no `$` outside single quotes, glob, or redirect but `2>&1` / `>/dev/null`, and judged by the usual rules (`rg --pre` asks) — (T1002; a pipe into a shell, `xargs` or an interpreter asks, and so does `|&`), runs from inside the project, holds no `$` (a variable can carry a secret into a PR body; zsh's `${(e)…}` runs code) and no unquoted glob or brace expansion (a file named `--output=..` would become an option the hook never saw), reads no input (any unquoted `<` asks: zsh reads `<->` as a glob of all-digit file names, not two redirects), and redirects output only to `/dev/null` or a plain path inside the project (zsh's `>!` and `~NAME` ask); it is judged on the words bash passes, so a quoted `<`, `>` or `&` asks. Every other `gh` (`api`, `secret`, `auth`, `workflow`, `pr merge` …) and `supabase` (`link`, `db push`, `projects` …) form asks — before T997 these were refused outright, as `gh`, `supabase` and `bunx` were not on the allowlist; `gh repo delete` is still refused by a pattern. **Why this is no new risk:** `bun test` already runs project code unprompted, so `bun run <script>` — the project's own scripts — adds none, and the locked playwright and supabase packages are the project's own dependencies. `bunx`/`npx` run the installed copy in `node_modules`, or fetch the latest release of that name when it is not installed, so "in the lockfile" means "a dependency the project chose", not "the locked version".

**Learned per project (T1008).** Every ask is appended to `.claude/damage-control/asks.jsonl` (git-ignored by a `.gitignore` the hook writes beside it; rolls over at 5 MB) with its time, the command's **shape** — command names (a program named by path is `<cmd>`), up to two subcommand words of tools such as `git`, `gh`, `bun`, `supabase` before any option, and option names; every value is a placeholder (`<n>`, `<path>`, `<str>`, `<var>`, `<arg>`; `review` prints this legend), and a multi-line command keeps only its first line's shape, so the log holds no secret and no file content — and the reason, with every word taken from the command replaced. `forge damage-control review` groups the log by shape; `forge damage-control approve <#>…` writes chosen shapes to `.claude/hooks/damage-control/approved.local.json`, only after a typed `yes` on a terminal (the agent's Bash call has none), and `--all` takes only rows with no placeholder but `<n>` (any other placeholder stands for any value: `gh api -X <arg>` is GET and DELETE, so a person names those rows). An approved shape turns an ask from the command checks into an allow, and only an ask with the same reason it was approved for: the approval stores the reason beside the shape, and one without a reason lifts nothing (a shape's `<str>` stands for any quoted text, so `sed -n <str> <arg>` alone would cover any script). It never lifts a block, an ask from the path rules or an `ask: true` pattern, or a command naming a protected path, and never one whose real text is in a never-approvable class: a pipe into anything but a text filter; a sed script that asks and holds any of `e`, `w`, `r`, `W`, `R`, or a sed option the hook does not know (`-f`); `find` with `-exec`, `-execdir`, `-ok`, `-okdir`, `-fprint*` or `-fls`; a shell, `eval`/`source`, an interpreter or code runner (`python3`, `node`, `make` …), `docker`, or a wrapper (`timeout`, `env`, `nice` …); a program named by path; an environment assignment; a write redirect outside the project; a `cd`/`pushd`/`popd`; git with an option before its subcommand (`-C dir`, `-c core.pager=…`); `gh … merge`/`close`/`delete` (a person's step); a delete or move of a path outside the project or one it cannot resolve; `~/.ssh`; a `.env` file; or code it cannot see (`$(…)`, backticks, a newline). **What this guards:** an honest agent's run. The approvals file and the log folder are read-only paths, and relative dot-path entries (`.git/`, `.venv/`, `.next/`, `.env`, `.terraform/`, `.claude/…`) are now matched against the project folder by the Write and Edit hooks, without regard to letter case (before, none was protected from those two tools; other relative entries such as `build/` or lockfiles keep their old behaviour). But an agent set on it can already edit `.claude/settings.json` and the hook's own files, so approvals are no wall against a determined one; the sandbox is (T1013). A refresh never touches `.claude/hooks/damage-control/`, and install.sh's refresh keeps damage-control's entries in `settings.json` (T995: the merge treated every `.claude/hooks/` hook as the framework's; `.claude/hooks/damage-control/` is now the project's). install.ps1's merge still replaces each hook event whole; T984 ports install.sh's.

It cannot see inside files that allowed tools run (a test file under `bun test`, a git hook on commit). **So it does not stop a determined agent:** an agent can write a file where the path rules allow and then run it through an allowed tool (`bun test`, `pytest`, a `vitest --config` or `eslint -c` pointing at it, `git -C` into a repo it set up). Path rules are checked twice: as text, and on the parsed command, where every word and redirect target is resolved (`~`, `~user`, `./`, `../`, quotes) and `cd` is followed (a `cd` out of the project, into a protected path or above one asks). Comparisons ignore case (macOS filesystems do). Brace expansion asks; a variable or glob in a redirect target or in the arguments of `rm`, `mv`, `cp`, `touch`, `mkdir`, `chmod`, `git rm`, `git mv` asks; `git clean` always asks. Every word has its set variables expanded (from the hook's environment) before the zero-access check. A reader's **file operands** (`ls`, `cat`, `head`, `tail`, `wc`, `grep`, `rg`, `find`, `fd`), input-redirect targets and git's path arguments (`-C`, `--git-dir`, `--work-tree`, and every operand when `--no-index` is present) are also globbed against the disk the way zsh would (`**/` at any depth, dotfiles only by an explicit dot, each match also through its symlink), and they ask when they hold a variable the hook cannot trust (unset, set by the command itself, or shell-local: `$_`, `$PWD`, `$OLDPWD`), any expansion still unexpanded (`${X:-y}`, `${X%/}`, `${~X}`, a zsh `$X:h` modifier), `~user`, a glob outside the project, or a glob with more than 1000 matches. For `grep`, `rg` and `fd` the search pattern and the values of pattern/glob options (`-g`, `--include`, find's `-name`/`-path` family) are not file operands and are neither checked nor globbed, so route regexes and `rg -g '*.json'` do not stall a run; each tool's options are listed exactly, and an option not listed (or a GNU abbreviation such as `--fil`) makes every word count as an operand. An ask never ends the scan: a later block in the same command still blocks. A single-quoted `'$X'` is treated like a double-quoted one, so it can over-ask, never under-ask. Still open: a recursive reader given a directory that holds a zero-access path (`grep -r x ~`, filed as its own task). The hook stops accidents and the obvious one-step escapes; the boundary against a hostile agent is Layer 5, the sandbox. Keep the allowlist to tools you would let run any file in the repo, and rely on Layer 5 (the sandbox) for the rest.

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

## Known limits of the unattended-run gates

Damage control sits beside two other gates an unattended `/run-epic` relies on: the push gate (`hooks/forge/ticket-branch-guard.py`) and the merge tier (`scripts/forge/merge_tier.py`). These limits are known and accepted:

- **An allowed git step runs the repo's git hooks.** `git push`, `git commit` and `git checkout -b` run `.git/hooks/*` or the folder `core.hooksPath` names (`.husky`), as git always does; commits were allowed before the push gate existed. The push gate asks when `core.sshCommand` is set, but not on a set `core.hooksPath`: that would stall every push in a husky project. A hook the branch itself edits runs on its next push. Forge's own pre-push hook (`forge preflight enable-git-hook`) runs preflight, and so the workflows' `run:` steps, on every allowed push: the preflight allow rule is retired, but this route stays.
- **Docs rendered as MDX run code at tier 1.** A docs site that parses `.md` as MDX (Docusaurus does by default) executes imports and JSX from `docs/`, which the merge tier still treats as docs. Test setup, fixture and helper files are tier 2: only a test-named file inside a test folder is tier 1.
- **The asks are heuristics.** Each gate allows a short list and asks for the forms it recognises; anything else falls to the permission rules (in auto mode, the classifier). The push gate's docstring lists what it does not recognise.
- **Disguised commands pass the text checks.** The hooks stop an honest agent's mistakes, not one that hides what it runs; the sandbox and branch protection are the boundary for that. Closed as known limits in December 2026, after checking that the ordinary form of each still stops:
  - Push gate: a step whose name an expansion or `xargs` builds (`for x in merge; do gh pr $x 5; done`, `echo merge | xargs gh pr`); a word split across lines by a continuation; a reader rebound through a zsh or bash table (`functions[rg]=…`) or a sourced file with a quoted operator for a name; `rg` options in bundled or split spellings; a redirect glued to an expansion; zsh glob qualifiers; some `case` patterns inside `"$(…)"`; a few KB of repeated `gh pr`, or about 40 KB of one unbroken word beside git, which can outrun the hook's 5 s timeout.
  - Damage control: `curl` options built by a loop variable (`for o in -T; do curl $o f https://x; done`).
