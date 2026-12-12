---
name: tdd
description: Test-driven development — the red → green loop and what makes its tests worth keeping. Use when building a feature or fixing a bug test-first, when the user says "TDD" / "red-green" / "test first", before writing the first test of a task, or when unsure where a test belongs. Holds the loop rules and mock drift; points at rules/testing.md for the full testing doctrine.
metadata:
  credits:
    skill: tdd
    author: Matt Pocock
    url: "https://github.com/mattpocock/skills"
    license: MIT
---

# Test-Driven Development

TDD is the red → green loop. This skill exists so the loop is available **when test-first work starts**, before any test file is open: `rules/testing.md` is path-scoped and only loads once a matching file is read or written, which is too late to shape the first test.

## Index

| File or section | Read when… |
|---|---|
| Rules of the loop | Every cycle |
| Seams | Before the first test of a task |
| Anti-patterns | Writing or reviewing any test |
| `tests.md` | Examples of good and bad tests |
| `mocking.md` | A test needs a fake for something outside the code you own |
| `_shared/implementer-rules.md` | Implementing a task — mutation proof for money/security/integrity rules, table-driven tests |

The full doctrine (adversarial floor, coverage priorities, organisation) is the path-scoped testing rule (rules/testing.md). Read the project glossary when it exists, so test names use the project's domain words.

## Rules of the loop

- **Red before green.** Write the failing test first and run it: watch it fail for the reason you expect. Then write only enough code to pass it. Don't anticipate future tests or add speculative features.
- **One slice at a time.** One seam, one test, one minimal implementation per cycle. Each test is a tracer bullet that responds to what the last cycle taught you.
- **Prove rule tests fail.** For a money, security or data-integrity rule, break the code once on purpose and confirm a test goes red (`_shared/implementer-rules.md` §3).
- **Refactoring is not part of the loop.** It belongs to review and the `/simplify` pass, not the red → green cycle.

## Seams

A **seam** is the public boundary you test at: the interface where you observe behaviour without reaching inside (`/codebase-design` holds the vocabulary). Write down the seams under test before the first test, each with a one-line note on what it catches and what it misses, and confirm them with the user or record them in the task ISA. Prefer existing seams, and the highest one that works.

## Anti-patterns

- **Implementation-coupled**: mocks internal collaborators, tests private methods, or verifies through a side channel. The tell: it breaks on a refactor that didn't change behaviour.
- **Tautological**: the expected value is recomputed the way the code computes it, so the test can never disagree with the code. Expected values come from an independent source: a known literal, a worked example, the spec.
- **Mock drift**: a boundary mock returns, raises or writes something the real dependency never would, so the test passes against behaviour that doesn't exist. Take the mock's behaviour from an independent source too: a recorded response, the dependency's docs or types, a contract test.
- **Horizontal slicing**: all tests first, then all code. Bulk tests verify imagined behaviour and commit to test structure before you understand the problem. Work in vertical slices.
- **Near-copies**: many tests differing in one value. Use one table-driven or exhaustive test instead.

---

**Project-specific overrides:** if `SKILL.local.md` exists in this directory, read it — it is consumer-owned, survives framework refresh, and **wins on conflict**. A sidecar that relaxes a gate defined above must state how to prove the gate is wrong in that case. Doctrine: `rules/framework-vs-project-root.md`.
