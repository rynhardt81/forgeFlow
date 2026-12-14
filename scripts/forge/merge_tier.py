"""Merge tier: who merges a change, from how hard it is to undo.

The rules are written once, in skills/create-pr/GATES.md → Merge tier; this
is the function `forge merge-tier` runs so the tier comes from the changed
paths and the ticket, not from a judgement made per PR. It fails closed:
tier 3 is checked first, tier 1 is an allowlist (docs, tests, one plain
source file), and anything else is tier 2.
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
_CONTROL = re.compile(
    r"^hooks(/|$)|(^|/)\.(husky|githooks)(/|$)"
    r"|(^|/)(\.github|\.gitlab|\.circleci|\.claude|infra|terraform|deploy|k8s|helm)(/|$)"
    r"|(^|/)(Dockerfile[^/]*|docker-compose[^/]*|Jenkinsfile|CODEOWNERS|Makefile|Procfile"
    r"|package\.json|pyproject\.toml|setup\.(py|cfg)|requirements[^/]*\.txt|go\.(mod|sum)"
    r"|Cargo\.toml|Gemfile|[^/]*\.lock|[^/]*-lock\.(json|yaml)|vercel\.json|netlify\.toml"
    r"|\.env[^/]*|[^/]*\.tf|\.gitlab-ci\.ya?ml|azure-pipelines\.ya?ml|bitbucket-pipelines\.ya?ml"
    r"|pom\.xml|(build|settings)\.gradle[^/]*|composer\.json|Pipfile|\.npmrc|\.yarnrc[^/]*"
    r"|\.pre-commit-config\.ya?ml|tox\.ini|noxfile\.py|conftest\.py"
    # build and app config that runs, and agent instructions that steer the build
    r"|[^/]*\.config\.[cm]?[jt]s|\.(eslint|babel|prettier|stylelint)rc[^/]*|settings\.py|conf\.py"
    r"|CLAUDE\.md|AGENTS\.md|GEMINI\.md|\.cursorrules|copilot-instructions\.md)$"
    r"|(^|/)(scripts|bin)/",
    re.IGNORECASE,
)
# Tier 1's one-file case is an allowlist: plain source code, nothing that configures.
_SOURCE = re.compile(r"\.(tsx?|jsx?|mjs|cjs|py|go|rs|rb|java|kts?|swift|cs|php|vue|svelte|"
                     r"css|scss|html|ex|exs|dart|c|cc|cpp|h|hpp)$", re.IGNORECASE)
# Docs by extension only: `.mdx` renders as app code, `README.py` runs.
_DOC = re.compile(r"\.(md|rst|adoc)$", re.IGNORECASE)
_TEST = re.compile(r"(^|/)(tests?|__tests__|spec|e2e)/|(^|/)test_[^/]+$|[._-](test|spec)\.[^/]+$",
                   re.IGNORECASE)


def _tokens(text: str) -> set[str]:
    words = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+", text)
    return {w.lower().rstrip("s") or w.lower() for w in words}


_SHARED = {"lib", "libs", "shared", "common", "core", "util", "utils", "packages", "pkg"}
MERGE = {
    1: "merge on green once the two reviewers are resolved",
    2: "second full review pass, then merge on green",
    3: "wait for a person: never self-merged",
}


def merge_tier(paths: list[str], *, category: str = "", name: str = "") -> tuple[int, str]:
    """(tier, reason) for a change touching `paths` from a ticket with this
    category and name. See skills/create-pr/GATES.md → Merge tier."""
    for p in paths:
        if _CONTROL.search(p):
            return 3, f"CI, dependencies, deploy or framework config: {p}"
    # Tier-3 words count in every path, tests and docs included: a test-looking
    # name (`0005_add_test.sql`, `auth/test_utils.py`) never hides a hard floor.
    ticket = _tokens(f"{category} {name}")
    for reason, (words, stems) in TIER3.items():
        words = {w.rstrip("s") for w in words}

        def hit(tokens: set[str]) -> bool:
            return bool(tokens & words) or any(t.startswith(stems) for t in tokens)

        for p in paths:
            migration = reason.startswith("migration") and any(h in p.lower() for h in MIGRATION_HINTS)
            if migration or hit(_tokens(p)):
                return 3, f"{reason}: {p}"
        if hit(ticket):
            return 3, f"{reason}: the ticket's category or name"
    source = [p for p in paths if not _DOC.search(p) and not _TEST.search(p)]
    if not source:
        return 1, "docs and tests only"
    if len(source) > 1:
        return 2, f"{len(source)} source files"
    if _SHARED & set(source[0].lower().split("/")[:-1]):
        return 2, f"shared code: {source[0]}"
    if not _SOURCE.search(source[0]):
        return 2, f"one file that is not plain source code: {source[0]}"
    return 1, f"one source file: {source[0]}"
