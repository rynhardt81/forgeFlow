"""Merge tier: how hard a change is to undo decides who merges it.

The rules are written in skills/create-pr/GATES.md → Merge tier; this is the
function the run's merge step calls (`forge merge-tier`), so the tier comes
from the changed paths and the ticket, not from a judgement made per PR.

  3 — waits for a person, never self-merged: migrations, auth/permissions,
      money, outbound messages, data deletion (the hard floors)
  2 — a second full review pass, then merge on green: shared code, wide
      changes, anything not tier 1
  1 — merge on green once the two reviewers are resolved: docs, tests, one
      source file
"""

from __future__ import annotations

import re

from registry_ops import MIGRATION_HINTS

# Path parts and ticket words that put a change in tier 3, by the reason given.
TIER3 = {
    "migration": MIGRATION_HINTS,
    "auth or permissions": ("auth", "permission", "rbac", "acl", "role", "session", "login",
                            "password", "token", "security", "tenant"),
    "money": ("payment", "billing", "invoice", "payout", "refund", "stripe", "ledger", "payroll"),
    "outbound messages": ("email", "mailer", "smtp", "sms", "whatsapp", "notification",
                          "webhook", "push-notif"),
    "data deletion": ("delete", "deletion", "purge", "erase", "destroy", "truncate", "drop"),
}
SHARED_DIRS = {"lib", "libs", "shared", "common", "core", "utils", "util", "packages", "pkg"}
DOC_SUFFIXES = (".md", ".mdx", ".txt", ".rst")
_TEST = re.compile(r"(^|/)(tests?|__tests__|spec|e2e)/|(^|/)test_[^/]+$|[._-](test|spec)\.[^/]+$")


def _is_doc(p: str) -> bool:
    return p.lower().endswith(DOC_SUFFIXES) or p.startswith("docs/")


def _is_test(p: str) -> bool:
    return bool(_TEST.search(p.lower()))


def merge_tier(paths: list[str], *, category: str = "", name: str = "") -> tuple[int, str]:
    """(tier, reason) for a change touching `paths`, from a ticket with this
    category and name. A word hit counts on whole path parts and whole words."""
    ticket_words = set(re.findall(r"[a-z]+", f"{category} {name}".lower()))
    for reason, hints in TIER3.items():
        for p in paths:
            parts = re.split(r"[/._-]+", p.lower())
            if any(h in part for part in parts for h in hints if len(h) > 3) or \
               any(h == part for part in parts for h in hints if len(h) <= 3):
                return 3, f"{reason}: {p}"
        if any(w.startswith(h) for w in ticket_words for h in hints if len(h) > 3) or \
           any(h in ticket_words for h in hints if len(h) <= 3):
            return 3, f"{reason}: the ticket's category or name"
    source = [p for p in paths if not _is_doc(p) and not _is_test(p)]
    if not source:
        return 1, "docs and tests only"
    shared = [p for p in source if SHARED_DIRS & set(p.lower().split("/")[:-1])]
    if shared:
        return 2, f"shared code: {shared[0]}"
    if len(source) == 1:
        return 1, f"one source file: {source[0]}"
    return 2, f"{len(source)} source files"


MERGE = {
    1: "merge on green once the two reviewers are resolved",
    2: "second full review pass, then merge on green",
    3: "wait for a person: never self-merged",
}
