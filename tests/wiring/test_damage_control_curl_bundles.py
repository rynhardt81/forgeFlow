"""T1076: a bundle of short curl options is read the way curl reads it.

An option that takes a value uses up the rest of its bundle, or the next word,
so `-Kw` reads the config file `w` and in `-H -w -Kcfg` the `-w` is a header.
"""

from __future__ import annotations

import pytest

from test_damage_control_uniq_output import repo, verdict  # noqa: F401  (repo is a fixture)

URL = " http://localhost:3000/"


@pytest.mark.parametrize("cmd", [
    "curl -Kw", "curl -Dw", "curl -co /dev/null", "curl -oxw /dev/null", "curl -sKw", "curl -sDo /dev/null", "curl -Oo /dev/null",
    "curl -H -w -Kcfg", "curl --header -w -Kcfg", "curl -H -w --config=cfg", "curl -sH -w -Dfile", "curl -H -sw -Dfile",
    "curl -w -o /dev/null", "curl -so out.txt", "curl -K w",
    # `--` as a value, and curl 8.3's --expand- spellings
    "curl -H -- -Kcfg", "curl -A -- -D hdr", "curl --header -- --config cfg", "curl -H -- -o out.txt", "curl -w -- -Kcfg",
    "curl --expand-config cfg", "curl -o /dev/null --expand-config cfg", "curl --expand-output out.txt",
    "curl --expand-write-out '%output{f}x'",
    "curl --variable 'a=%output{f}x' --expand-write-out '{{a}}'", "curl --variable a=out.txt --expand-output '{{a}}'",
    "curl -o /dev/null --variable 'a=%output{f}x' --expand-write-out '{{a}}'",
])
def test_a_curl_that_reads_a_config_or_writes_a_file_asks(repo, cmd):  # noqa: F811
    assert verdict(cmd + URL) == "ask"


@pytest.mark.parametrize("cmd", [
    "curl", "curl -s -o /dev/null -w '%{http_code}'", "curl -so /dev/null", "curl -sSfLo /dev/null", "curl -sSko /dev/null -w '%{http_code}'",
    "curl -sw '%{http_code}' -o /dev/null", "curl -s -H 'Accept: text/html' -o /dev/null --write-out '%{http_code}'", "curl -sIL",
    "curl -s -w '---\\n%{http_code}\\n'", "curl -s -w '-- %{http_code}'",
])
def test_a_status_check_still_runs_unasked(repo, cmd):  # noqa: F811
    assert verdict(cmd + URL) == "allow"
