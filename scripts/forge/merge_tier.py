"""Merge tier: who merges a change, from how hard it is to undo.

The rules are written once, in skills/create-pr/GATES.md → Merge tier; this
is the function `forge merge-tier` runs so the tier comes from the changed
paths and the ticket, not from a judgement made per PR. It fails closed:
tier 3 is checked first, tier 1 is docs and tests only, and any source
change is at least tier 2 (a word list can never name every risky file, so
no source file merges on green alone). In a project the owner marked
`greenfield` (STAGE_FILE), the TIER3 word reasons and the project's
CLAUDE.md / AGENTS.md are tier 2 instead.
"""

from __future__ import annotations

import re

from registry_ops import MIGRATION_HINTS

# What puts a change in tier 3, by reason: whole tokens (a path split on
# / . _ - and camelCase; ticket words; a trailing "s" ignored) and stems that
# match the start of a token ("authoriz" → isAuthorized, "session" → sessions).
TIER3 = {
    "migration or schema": (
        ("migrate", "migration", "alembic", "drizzle", "flyway", "liquibase", "schema", "prisma",
         "ddl", "sql", "rls"), ()),
    "auth, permissions or security": (
        ("auth", "authn", "authz", "nextauth", "rbac", "acl", "policy", "policie", "guard", "login",
         "logout", "password", "credential", "oauth", "oidc", "saml", "sso", "jwt", "mfa", "totp",
         "middleware", "security", "secret", "token", "role", "csrf", "cors", "csp", "hmac",
         "signature", "nonce", "cipher", "key", "apikey", "access", "admin", "upload"),
        ("authent", "authoriz", "authoris", "unauthor", "session", "tenant", "permission",
         "crypt", "encrypt", "decrypt")),
    "money": (
        ("payment", "billing", "invoice", "payout", "refund", "stripe", "charge", "checkout",
         "payroll", "subscription"), ("payment", "invoic")),
    "outbound messages": (
        ("email", "mail", "mailer", "smtp", "sms", "whatsapp", "webhook", "nodemailer", "sendgrid",
         "twilio", "postmark"), ("notif", "mailing")),
    "data deletion": (
        ("purge", "erase", "destroy", "truncate", "gdpr", "retention", "anonymise", "anonymize"),
        ("delet",)),
}
# Control plane and supply chain: what builds, ships or gates the project.
# Git hook folders are named exactly; `src/hooks/` (React hooks) is ordinary code.
# T993: a root skill's own hooks (skills/damage-control/hooks/) are security
# gates too; in a consumer they sit under .claude/, which is already here.
_CONTROL = re.compile(
    r"^hooks(/|$)|^skills/[^/]+/hooks(/|$)|(^|/)\.(husky|githooks)(/|$)"
    r"|(^|/)(\.github|\.gitlab|\.circleci|\.claude|infra|terraform|deploy|k8s|helm)(/|$)"
    r"|(^|/)(Dockerfile[^/]*|docker-compose[^/]*|Jenkinsfile|CODEOWNERS|Makefile|Procfile"
    r"|package\.json|pyproject\.toml|setup\.(py|cfg)|requirements[^/]*\.txt|go\.(mod|sum)"
    r"|Cargo\.toml|Gemfile|[^/]*\.lock|[^/]*-lock\.(json|yaml)|vercel\.json|netlify\.toml"
    r"|\.env[^/]*|[^/]*\.tf|\.gitlab-ci\.ya?ml|azure-pipelines\.ya?ml|bitbucket-pipelines\.ya?ml"
    r"|pom\.xml|(build|settings)\.gradle[^/]*|composer\.json|Pipfile|\.npmrc|\.yarnrc[^/]*"
    r"|\.pre-commit-config\.ya?ml|tox\.ini|noxfile\.py|conftest\.py"
    # build and app config that runs, and agent instructions that steer the build
    # (CLAUDE.md and AGENTS.md are _AGENT_DOCS below: tier 2 in a greenfield project)
    r"|[^/]*\.config\.[cm]?[jt]s|\.(eslint|babel|prettier|stylelint)rc[^/]*|settings\.py|conf\.py"
    r"|GEMINI[^/]*\.md|CONVENTIONS\.md|\.cursorrules|\.clinerules"
    r"|copilot-instructions\.md|compose\.ya?ml|Containerfile[^/]*|[^/]*\.lockb|fly\.toml|wrangler\.toml"
    r"|pnpm-workspace\.yaml|Chart\.yaml|flake\.nix|renovate\.json5?|\.gitmodules)$"
    r"|(^|/)requirements/[^/]*\.txt$|(^|/)db/changelog/"
    # any dot-directory (.cursor/, .yarn/releases, .mvn/wrapper), scripts and vendored code
    r"|(^|/)\.[^/]+/|(^|/)(scripts|bin|vendor|third_party)/",
    re.IGNORECASE,
)
# The project's agent instructions: tier 3 in a live project, tier 2 in a
# greenfield one (inside .claude/ or scripts/ they are _CONTROL, tier 3 always).
_AGENT_DOCS = re.compile(r"(^|/)(CLAUDE|AGENTS)[^/]*\.md$", re.IGNORECASE)

# The project stage, set by the owner in a commit on the target branch: the
# one line `greenfield` (never deployed, no real data) lowers the TIER3 reasons
# and _AGENT_DOCS to tier 2; anything else, or no file, is `live`. Under
# .claude/, so a change to it is _CONTROL (tier 3 in every stage), and the
# shipped settings deny the edit tools on it. forge.py reads it from the base
# commit, never the working tree, so a local write changes nothing.
STAGE_FILE = ".claude/project-stage"


def stage_of(text: "str | None") -> str:
    """`greenfield` only for exactly that word (surrounding white space
    ignored); anything else, unreadable or absent is `live`."""
    return "greenfield" if text is not None and text.strip() == "greenfield" else "live"
# Tier 1 is an allowlist. Docs: .md/.rst/.adoc under docs/ (not agent memory,
# which loads into every session) or a README/CHANGELOG/CONTRIBUTING anywhere;
# `.mdx` renders as app code, `README.py` runs, `skills/x/SKILL.md` steers an
# agent. Tests: a test-named file (`test_x.py`, `x.test.ts`, `x_test.go`)
# inside a tests/, __tests__/ or e2e/ folder, and not under pages/ (the pages
# router serves every file). Java/Kotlin/PHP/C# test classes are tier 2: under
# public/ or src/main/ they are served or built. Either alone ships or runs: `ab-test.ts`,
# `test_mode.py`, `app/tests/page.tsx`, `tests/foo.go`, `tests/vitest.setup.ts`.
_DOC = re.compile(r"((^|/)docs/(?!project-memory/)[^\n]*|(^|/)(README|CHANGELOG|CONTRIBUTING)[^/]*)"
                  r"\.(md|rst|adoc)$", re.IGNORECASE)
_TEST = re.compile(
    r"^(?!(.*/)?pages/)(.*/)?(tests|__tests__|e2e)/(.*/)?"
    r"(test_[^/]*\.py|[^/]*_test\.(py|go|rb)|[^/]*_spec\.rb|[^/]*\.(test|spec)\.[cm]?[jt]sx?)$",
    re.IGNORECASE)


def _tokens(text: str) -> set[str]:
    words = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+", text)
    return {w.lower().rstrip("s") or w.lower() for w in words}


MERGE = {
    1: "merge on green once the reviewer is resolved",
    2: "second full review pass, then merge on green",
    3: "wait for a person: never self-merged",
}


# T1033: the Step 3.7 review set, from the same signal (create-pr/GATES.md).
# A greenfield project's hard-floor reasons are tier 2 but keep the full set:
# the stage lowers who merges, never how closely a hard floor is read.
_GREENFIELD = " (greenfield project: tier 2)"
REVIEW = {
    1: "light: the Spec axis alone (docs and tests only)",
    2: "standard: the Spec + Standards axes; security-boss too when the diff is security-sensitive",
    3: "full: the Spec + Standards axes, security-boss when security-sensitive, a second full pass; "
       "never reduced",
}


def review_set(tier: int, reason: str) -> str:
    """The review set for a change of this tier and reason (fails closed to full)."""
    return REVIEW[3] if tier not in (1, 2) or reason.endswith(_GREENFIELD) else REVIEW[tier]


def merge_tier(paths: list[str], *, category: str = "", name: str = "",
               stage: str = "live") -> tuple[int, str]:
    """(tier, reason) for a change touching `paths` from a ticket with this
    category and name, in a project at this stage (`live` unless exactly
    `greenfield`). See skills/create-pr/GATES.md → Merge tier."""
    if not paths:  # nothing read (a bad base, an empty diff): fail closed
        return 3, "no changed paths were read"
    for p in paths:
        if _CONTROL.search(p):
            return 3, f"CI, dependencies, deploy or framework config: {p}"
    # In a greenfield project these reasons are tier 2, never lower: the first
    # one found is kept as the reason.
    found = [f"agent instructions: {p}" for p in paths if _AGENT_DOCS.search(p)]
    # Tier-3 words count in every path but docs, tests included: a test-looking
    # name (`0005_add_test.sql`, `auth/test_utils.py`) never hides a hard floor.
    # (Docs are exempt: `key-facts.md` is not a key.)
    ticket = _tokens(f"{category} {name}")
    for reason, (words, stems) in TIER3.items():
        words = {w.rstrip("s") for w in words}

        def hit(tokens: set[str]) -> bool:
            return bool(tokens & words) or any(t.startswith(stems) for t in tokens)

        for p in (p for p in paths if not _DOC.search(p)):
            migration = reason.startswith("migration") and any(h in p.lower() for h in MIGRATION_HINTS)
            if migration or hit(_tokens(p)):
                found.append(f"{reason}: {p}")
        if hit(ticket):
            found.append(f"{reason}: the ticket's category or name")
    if found:
        if stage != "greenfield":
            return 3, found[0]
        return 2, f"{found[0]}{_GREENFIELD}"
    source = [p for p in paths if not _DOC.search(p) and not _TEST.search(p)]
    if not source:
        return 1, "docs and tests only"
    return 2, f"source code: {len(source)} file(s), first {source[0]}"


# T1064: what a run's closing PR may hold (forge merge --closing): the run's
# records, never source, config or anything else the merge tier reads.
_REGISTRY = re.compile(r"^docs/tasks/registry\.json$")


def closing_path(path: str) -> bool:
    return bool(_DOC.search(path) or _TEST.search(path) or _AGENT_DOCS.search(path) or _REGISTRY.search(path))

