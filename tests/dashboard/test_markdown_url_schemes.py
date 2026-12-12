"""S5: markdown links and images may only use safe URL schemes.

The URL was HTML-escaped but its scheme was not checked, so
`[x](javascript:alert(1))` rendered a clickable script link.
"""

from __future__ import annotations

import pytest

from dashboard.render.markdown import render

BAD = ["javascript:alert(1)", "JaVaScRiPt:alert(1)", " javascript:alert(1)",
       "java\tscript:alert(1)", "data:text/html;base64,PHNjcmlwdD4=", "vbscript:x", "file:///etc/passwd"]
GOOD = ["https://example.com/a", "http://x.y", "mailto:a@b.c", "docs/tasks/T1.md", "#section", "/abs/path", "../up.md"]


@pytest.mark.parametrize("url", BAD)
def test_unsafe_link_and_image_urls_are_neutralised(url):
    out = render(f"[x]({url}) ![i]({url})").lower()
    for word in ("javascript", "vbscript", "data:", "file:"):
        assert f'href="{word}' not in out.replace("\t", "").replace(" ", "")
        assert f'src="{word}' not in out.replace("\t", "").replace(" ", "")
    assert 'href="#"' in out and 'src="#"' in out


@pytest.mark.parametrize("url", GOOD)
def test_safe_urls_pass_through(url):
    out = render(f"[x]({url})")
    assert f'href="{url}"' in out
