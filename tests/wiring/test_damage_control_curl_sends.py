"""T1066: a curl that sends data to, or changes something on, another computer asks.

Literal data (`-d a=1`), a form, `--json` and `-X DELETE` ran unprompted to any
host; only uploads from a file were refused. Requests to this computer stay free.
"""

from __future__ import annotations

import pytest

from test_damage_control_uniq_output import dc, repo, verdict  # noqa: F401  (repo is a fixture)

FAR, HERE = "https://example.com/x", "http://localhost:3000/x"
SENDS = [
    "-d a=1", "-da=1", "-sSd a=1", "--data a=1", "--data=a=1", "--data-raw a", "--data-binary a", "--data-ascii a",
    "--data-urlencode a=b", "--json '{}'", "--json={}", "-F a=b", "-sFa=b", "--form a=b", "--form-string a=b",
    "-X DELETE", "-XPUT", "-sX PATCH", "-X post", "--request POST", "--request=DELETE", "-X POST -H 'A: b' -d '{\"a\": 1}'",
    "-X GET -d a=1", "-X GET -X DELETE", "-G -d q=1",
]


@pytest.mark.parametrize("opts", SENDS)
def test_a_request_that_sends_or_changes_asks_unless_it_is_local(repo, opts):  # noqa: F811
    assert verdict(f"curl {opts} {FAR}") == "ask"
    assert verdict(f"curl {FAR} {opts}") == "ask"
    assert verdict(f"curl {opts} {HERE}") == "allow"
    assert verdict(f"curl {HERE} {opts}") == "allow"


@pytest.mark.parametrize("cmd", [
    # any address that is not this computer, however it is written
    "curl -Q 'DELE f' ftp://example.com/", "curl --quote 'DELE f' sftp://example.com/",
    "curl -d a example.com", "curl -d a localhost.example.com", "curl -d a http://localhost:80@example.com/", "curl -d a http://localhost@example.com/",
    f"curl -d a {HERE} {FAR}", "curl -d a http://localhost:3000/ example.com", f"curl -d a --url {FAR}", f"curl -d a --url={FAR} {HERE}",
    f"curl -d a {HERE} --next -d b {FAR}", "curl -d a", "curl -d a ftp://localhost/x", "curl -d a 'http://{localhost,example.com}/'",
    # a spelling the hook does not know, even to this computer
    f"curl --dat a=1 {FAR}", f"curl --expand-data a {FAR}", f"curl --reque DELETE {FAR}", f"curl --expand-data a {HERE}",
    # a value is not the address
    "curl -d http://localhost:3000/ example.com", "curl -H http://localhost:3000/ -d a example.com", "curl -d -H example.com",
    # sent through, or resolved to, another computer
    f"curl -x example.com -d a {HERE}", f"curl -sx example.com -d a {HERE}", f"curl --proxy example.com -d a {HERE}", f"curl --proxy=example.com -d a {HERE}",
    f"curl --resolve localhost:3000:192.0.2.1 -d a {HERE}", f"curl --connect-to ::example.com:80 -d a {HERE}",
    f"curl --connect-to -H example.com -d a {HERE}",
    f"cd . && curl -d a {FAR}", f"curl -d a {FAR} | head -5", f"echo $(curl -d a {FAR})", f"\\curl -d a {FAR}",
    f"for m in GET DELETE; do curl -X $m {FAR}; done",
])
def test_other_forms_ask(repo, cmd):  # noqa: F811
    assert verdict(cmd) == "ask"


@pytest.mark.parametrize("cmd", [
    f"curl {FAR}", f"curl -sSfL {FAR}", f"curl -I {FAR}", f"curl -X GET {FAR}", f"curl -X HEAD {FAR}", f"curl --request OPTIONS {FAR}", f"curl -sXget {FAR}",
    f"curl -H 'Accept: a/b' -H 'X-Method: DELETE' {FAR}", f"curl -A '-d' {FAR}", f"curl -s -o /dev/null -w '%{{http_code}}' {FAR}",
    f"curl --retry 3 --max-time 5 {FAR}", f"curl -G {FAR}",
    f"curl -s -o /dev/null -w '%{{http_code}}' -X POST {HERE} -H 'A: b' -d '{{}}'", "curl -d a localhost:3000/x", "curl -d a http://127.0.0.1:8000",
    "curl -d a 'http://[::1]:3000/'", "curl -d a --url http://localhost/x", f"curl -sS -i -L -k --fail --max-time 5 --retry 2 -u a:b -d a {HERE}",
    f"curl -d a {HERE} {HERE}",
])
def test_reads_and_local_requests_run(repo, cmd):  # noqa: F811
    assert verdict(cmd) == "allow"


@pytest.mark.parametrize("cmd", ["curl -T f " + FAR, "curl -d @f " + FAR, "curl -d @f " + HERE])
def test_an_upload_from_a_file_is_still_blocked(repo, cmd):  # noqa: F811
    assert verdict(cmd) == "block"


def test_no_approval_covers_a_send(repo):  # noqa: F811
    """An approved shape does not hold the address, so one yes would cover every site."""
    assert dc._danger(f"curl -d a {FAR}", str(repo), str(repo))
    assert not dc._danger(f"curl {FAR}", str(repo), str(repo))
