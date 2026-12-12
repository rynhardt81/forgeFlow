"""S4: every list interpolated into dashboard HTML is escaped item by item.

`blockedBy.join(", ")` inserted task IDs into the page unescaped. Task IDs are
not format-checked on `forge task add`, so a crafted registry (for example from
a pull request) could run script in the tasks view. Static check: it reads the
template, it does not execute it.
"""

from __future__ import annotations

import re
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parents[2] / "skills" / "visualize" / "Tools" / "templates"
JOIN_IN_TEMPLATE = re.compile(r"\$\{\s*([^}]*?)\.join\(")


def test_no_unescaped_join_in_template_literals():
    offenders = []
    for f in sorted(TEMPLATES.glob("*.html")):
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            for m in JOIN_IN_TEMPLATE.finditer(line):
                if "escapeHtml" not in m.group(1) and "escapeAttr" not in m.group(1):
                    offenders.append(f"{f.name}:{n}: {m.group(0)}")
    assert not offenders, offenders
