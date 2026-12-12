# Agent-Output & Fix-Completeness Rules

> **Loaded at every session start.** Binding.
>
> A delegated conclusion and a green focus-test are inputs to verification, never substitutes for it.

Delegation and a passing test both feel like done. A subagent returns a confident verdict from a partial view; a focus-test proves the line you changed, not the callers that share its path.

## Verify agent output

When you dispatch any subagent (Agent tool, `/run-epic --parallel`, any delegated task):

- **Its final message is a claim, not a fact.** Before acting on it or relaying it, confirm it against ground truth you can see: the file, the test output, the command result.
- **Check the blast radius it actually touched**, not the one it reported: read the diff. Agents edit siblings, half-apply changes, and report success on paths they never ran.
- **A NO-ACTION / "already correct" verdict gets MORE scrutiny**: it is the one that lets you skip work. Check what it costs if wrong, and confirm the thing is in fact correct.
- Agents disagreeing, or a claim conflicting with what you saw, is a signal to dig, not to pick the convenient one.

## A fix is done when every path through it is covered

- **Grep every caller** of the function, script or path you changed. A patch on the named path leaves sibling entry points broken.
- **Trace every script and test touching the same path**, including ones the ticket didn't mention: second entry points and duplicate implementations are what a focus-only fix misses.
- **A passing focus-test is not completeness evidence.** Run the sibling paths or the broader suite before claiming done.
- Prefer the root-cause fix at the shared choke point over a guard at each caller: smaller, and it can't leave a sibling behind.

## Callers find the entry points; siblings find the class

A bug is usually the author's mental model applied uniformly, so the same flaw sits in every sibling written with that assumption — and no caller of `deactivate` ever exercises `delete`.

- **Enumerate the siblings**: the other methods on the same class or module that touch the same state or invariant (fixed `deactivate` → check `activate`, `delete`, `get`, `update`).
- **Ask of each: does this bug exist here too?** Missing self-deactivation guard → every state transition? Missing tombstone check on `get` → `list`, `count`, `exists`? A clobber on one writer → every writer?

Caller-sweep and sibling-sweep are orthogonal; both are required.

## One rule, two lists: the lists drift

The third shape: **one rule encoded as a list in more than one place.** Each site looks right; one list is just shorter, and nothing tests the missing item. (A permissions merge naming `allow` and `deny` while the config also has `ask` — every `ask` rule silently reaches no one.)

- **Find every list that encodes the rule**: grep the rule's subject (`permissions`, `exclude`, the filename), not the code you changed.
- **Ask what happens when someone adds an item.** "Remember to add it in two places" means the design is the bug: iterate the source of truth so a new item ships by existing.
- **Check for a second writer**: an exclude list binds only its own writer; a generator or template copy can overwrite what it protects.
- **Distrust a comment that justifies an exception.** Verify the premise, not the conclusion.

## The check

Ground-truth the claim → read the real diff → grep every caller → sweep every sibling → find every list encoding the rule → run the sibling paths → *then* declare. Skip a step and "done" is a guess.
