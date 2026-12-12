"""S3: the dashboard must serve only its own static files, only to localhost.

`/static//etc/hosts` used to read any file: joining an absolute path onto the
static root replaces the root, and the guard only looked for `..` parts. With
no Host check, a DNS-rebinding page could read the dashboard (project data).
"""

from __future__ import annotations

import http.client
import threading

import pytest

from dashboard import server as srv


@pytest.fixture
def base():
    httpd = srv._Server(("127.0.0.1", 0), srv.Handler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    yield httpd.server_address[1]
    httpd.shutdown()
    httpd.server_close()


def get(port: int, path: str, host: str | None = None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    headers = {"Host": host} if host else {}
    conn.request("GET", path, headers=headers)
    resp = conn.getresponse()
    return resp.status, resp.read().decode("utf-8", "replace")


@pytest.mark.parametrize("path", ["/static//etc/hosts", "/static/../server.py",
                                  "/static//etc/passwd", "/static/%2e%2e/server.py"])
def test_static_never_leaves_its_root(base, path):
    status, body = get(base, path)
    assert status in (403, 404), (path, status)
    assert "localhost" not in body and "def run(" not in body


def test_own_static_files_still_served(base):
    status, body = get(base, "/static/dashboard.css")
    assert status == 200 and body


@pytest.mark.parametrize("host", ["evil.example", "evil.example:4847", "127.0.0.1.evil.example"])
def test_foreign_host_header_is_refused(base, host):
    status, _ = get(base, "/static/dashboard.css", host=host)
    assert status == 403


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1:4847", "localhost:9", "[::1]:4847"])
def test_loopback_host_headers_allowed(base, host):
    status, _ = get(base, "/static/dashboard.css", host=host)
    assert status == 200


@pytest.mark.parametrize("path", ["/<script>alert(1)</script>", "/static/<img/src=x/onerror=alert(1)>.css",
                                  "/isa/<svg/onload=alert(1)>", "/isa/<b>x</b>"])
def test_error_pages_escape_the_requested_path(base, path):
    status, body = get(base, path)
    assert status in (403, 404)
    assert "<script>" not in body and "<img" not in body and "<svg" not in body and "<b>" not in body
