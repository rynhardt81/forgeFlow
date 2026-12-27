"""T1051, T1052: text from a workflow file never becomes a command of its own,
or a path outside the output folder, in the scripts preflight generates.

A step's `run:` is code by design and the destructive-command check reads it.
Everything else (names, conditions, `uses:`, env, the database host) is data.
Each case below ran its command, or wrote outside the folder, before the fix.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "preflight"))

import preflight  # noqa: E402
from script_generator import generate_scripts, write_lockfile  # noqa: E402
from workflow_parser import parse_workflow_file  # noqa: E402

RUN = {"run": "true"}
DB = "postgresql://u:p@{}:5432/db"


def job(*steps, **extra):
    return {"runs-on": "x", "steps": list(steps), **extra}


CASES = {
    "step name": job({"name": "a\ntouch PWNED", **RUN}),
    "step name, uses": job({"name": "a\ntouch PWNED", "uses": "x/y@v1"}, RUN),
    "uses": job({"name": "a", "uses": "x/y@v1\ntouch PWNED\n#"}, RUN),
    "condition": job({"name": "a", "if": "steps.a.outputs.b\ntouch PWNED\n#", **RUN}, RUN),
    "condition, over-run": job({"name": "a", "if": "github.event_name == 'x'\ntouch PWNED\n#", **RUN}, RUN),
    "disabled step": job({"name": "a\ntouch PWNED", "if": False, **RUN}, RUN),
    "unresolved template": job({"name": "a", "run": "echo ${{ steps.a\ntouch PWNED\n# }}"}, RUN),
    "env name": job(RUN, env={"A=1; touch PWNED; B": "x"}),
    "step env name": job({**RUN, "env": {"A=1; touch PWNED; B": "x"}}),
    "env value beside a template": job(RUN, env={"A": "${{ env.X }}$(touch PWNED)"}),
    "env template default": job(RUN, env={"A": "${{ env.X || '$(touch PWNED)' }}"}),
    "env template default, backtick": job(RUN, env={"A": "${{ env.X || '`touch PWNED`' }}"}),
    "env template default, quote": job(RUN, env={"A": "${{ env.X || 'a\"; touch PWNED; \"' }}"}),
    "env value before a template": job(RUN, env={"A": "$(touch PWNED)${{ env.X }}"}),
    "env template default, brace and quote": job(RUN, env={"A": "${{ env.X || 'a}\"; touch PWNED; \"' }}"}),
    # bash 3.2 reads the `'` as an opening quote: the comment after it was live
    "env template default, single quote": job(
        {"name": "'}\"; touch PWNED #", **RUN}, env={"A": "${{ env.X || ' }}"}),
    "env template default, single quote then a condition": job(
        {"name": "a", "if": "steps.x.outputs.y != '}\"; touch PWNED #'", **RUN}, RUN, env={"A": '${{ env.X || "it\'s" }}'}),
    "env name with a newline": job(RUN, env={"a\ntouch PWNED\n#": "x"}),
    "database host": job(RUN, env={"DATABASE_URL": DB.format("$(touch${IFS}PWNED)")}),
    "database host, quote": job(RUN, env={"DATABASE_URL": DB.format('h";touch${IFS}PWNED;"')}),
    "database host in run": job({"run": "true # DATABASE_URL=" + DB.format("`touch${IFS}PWNED`")}),
}


def generate(tmp_path, jobs, file="ci.yml"):
    flows = tmp_path / "proj" / ".github" / "workflows"
    flows.mkdir(parents=True)
    (flows / file).write_text(yaml.safe_dump({"on": "pull_request", "jobs": jobs}, sort_keys=False))
    out = tmp_path / "proj" / ".forge" / "preflight"
    return generate_scripts(parse_workflow_file(flows / file), out, project_root=tmp_path / "proj"), out


def run(script, cwd):
    return subprocess.run(["bash", str(script)], cwd=cwd, capture_output=True, text=True, timeout=30)


@pytest.mark.parametrize("name", CASES)
def test_workflow_text_never_runs(tmp_path, name):
    (script,), _ = generate(tmp_path, {"build": CASES[name]})
    result = run(script, tmp_path)
    assert not (tmp_path / "PWNED").exists(), script.read_text()
    assert result.returncode == 0, result.stderr


def test_a_job_or_file_name_with_a_newline_never_runs(tmp_path):
    (script,), _ = generate(tmp_path, {"a\ntouch PWNED\n#": job(RUN)}, file="c\ntouch PWNED\n#.yml")
    assert run(script, tmp_path).returncode == 0
    assert not (tmp_path / "PWNED").exists()


@pytest.mark.parametrize("name", ["../x", "../../../x", "/abs", "a/b", "", ".", "..", "a\x00b", "x" * 400, 7])
def test_a_job_name_never_leaves_the_folder(tmp_path, name):
    jobs = {"placeholder": job(RUN)}
    (tmp_path / "w").mkdir()
    (path := tmp_path / "w" / "ci.yml").write_text(yaml.safe_dump({"jobs": jobs}))
    parsed = parse_workflow_file(path)
    parsed[0].name = name
    out = tmp_path / "out" / "deep"
    (script,) = generate_scripts(parsed, out)
    assert script.resolve().parent == out.resolve() and script.suffix == ".sh"
    assert {p.name for p in tmp_path.rglob("*.sh")} == {script.name, "_local_shims.sh"}


def test_names_that_reduce_alike_and_the_shim_keep_their_own_file(tmp_path):
    scripts, out = generate(tmp_path, {n: job(RUN) for n in ("a/b", "a b", "a-b", "_local_shims", "_LOCAL_SHIMS")})
    assert len({s.name.lower() for s in scripts}) == 5
    assert scripts[2].name == "a-b.sh"  # a name GitHub accepts is unchanged
    assert "Generated by" not in (out / "_local_shims.sh").read_text().splitlines()[2]
    assert all(run(s, tmp_path).returncode == 0 for s in scripts)


def test_preflight_runs_a_job_whose_name_was_reduced(tmp_path):
    generate(tmp_path, {"../x": job({"run": "touch RAN"})})
    report = preflight.run_preflight(tmp_path / "proj")
    assert [r.passed for r in report.jobs_run] == [True]
    assert (tmp_path / "proj" / "RAN").exists()


@pytest.mark.parametrize("default", ["it's fine", 'say "hi"', "a}b", "{}", "c:\\d", "c:\\", "p$w `x`", "a;b & c", "two\nlines"])
def test_a_default_reaches_the_step_as_written(tmp_path, default):
    quote = '"' if "'" in default else "'"
    env = {"A": f"<${{{{ env.NOT_SET_X || {quote}{default}{quote} }}}}>"}
    (script,), _ = generate(tmp_path, {"build": job({"run": 'printf %s "$A"', "env": env}, env=env)})
    assert run(script, tmp_path).stdout == f"<{default}>"


def test_two_defaults_in_one_value_keep_their_own_text(tmp_path):
    env = {"A": "${{ env.NOT_SET_X || '{1}' }}-${{ env.NOT_SET_Y || '{2}' }}"}
    (script,), _ = generate(tmp_path, {"build": job({"run": 'printf %s "$A"'}, env=env)})
    assert run(script, tmp_path).stdout == "{1}-{2}"


@pytest.mark.parametrize("host", ["$PG_X", "${PG_X}"])
def test_a_database_host_in_a_variable_is_still_probed(tmp_path, host):
    (script,), _ = generate(tmp_path, {"build": job(
        {"run": "export DATABASE_URL=" + DB.format(host)}, env={"PG_X": "db.internal"})})
    assert f'export FORGE_PG_HOST="{host}" FORGE_PG_PORT="5432"' in script.read_text()


def test_scripts_from_before_the_fix_are_rebuilt(tmp_path):
    (script,), out = generate(tmp_path, {"build": job({"run": "touch NEW"})})
    script.write_text("#!/usr/bin/env bash\n# Generated by /preflight-ci from ci.yml\ntouch OLD\n")
    write_lockfile(tmp_path / "proj" / ".github" / "workflows", out / "drift.lock")
    lock = json.loads((out / "drift.lock").read_text())
    lock["generator_contract"] = 8  # the last version that wrote workflow text as code
    (out / "drift.lock").write_text(json.dumps(lock))
    preflight.run_preflight(tmp_path / "proj")
    assert (tmp_path / "proj" / "NEW").exists() and not (tmp_path / "proj" / "OLD").exists()


def test_ordinary_values_still_reach_the_step(tmp_path):
    show = 'printf "%s|%s|%s|%s\\n" "$A" "$B" "$C" "$FORGE_PG_HOST"'
    (script,), _ = generate(tmp_path, {"build": job({"run": show}, env={
        "A": "p$word`x`\"q\"", "B": "x-${{ env.HOME_X || 'd$1' }}-$y", "C": "${{ vars.NONE }}",
        "DATABASE_URL": DB.format("db.internal-1")})})
    text = script.read_text().replace("! _forge_pg_reachable", "false")
    script.write_text(text)
    assert run(script, tmp_path).stdout == 'p$word`x`"q"|x-d$1-$y||db.internal-1\n'
