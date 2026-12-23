"""T1073: a git library's push in inline code asks again.

T1055 read every `.push(` as a JavaScript array push, so a push made through
a git library (`simple-git`, `isomorphic-git`, GitPython) was no push at all.
The exemption now holds only when the command names neither git nor a way to
start a program (child_process, exec, spawn, subprocess, os.system); with
one of those, the word push asks however it is written.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import test_unattended_round_4 as r4


@pytest.fixture
def repo(tmp_path):
    work, _ = r4.sandbox(tmp_path, ["feature/T001-x"])
    return work


def gate(cmd: str, work: Path) -> "str | None":
    return r4.guard.decide(cmd, cwd=str(work), root=str(work))


@pytest.mark.parametrize("cmd", [
    """node -e 'require("simple-git")().push("origin","main")'""",
    """node -pe 'require("simple-git")().push("origin","main")'""",
    """python3 -Ic "import pygit2; pygit2.Repository('.').remotes['origin'].push(['refs/heads/main'])\"""",
    "python3 - <<'EOF'\nimport pygit2\npygit2.Repository('.').remotes['origin'].push(['refs/heads/main'])\nEOF",
    """bun -e 'const g=require("isomorphic-git"); g.push({dir:"."})'""",
    """python3 -c "import git; git.Repo('.').remote().push('main')\"""",
    """node -e 'const c=require("child_process"); const a=[]; a.push("x"); c.execSync(`echo ${a}`)'""",
    """python3 -c "from git import Repo; Repo('.').remotes.origin.push()\"""",
    """node -e 'const G=require("nodegit"); G.Remote.lookup(r,"origin").then(o=>o.push(["refs/heads/main"]))'""",
    """python3 -c "import pygit2; pygit2.Repository('.').remotes['origin'].push(['refs/heads/main'])\"""",
    """python3 -c "from dulwich import porcelain; porcelain.push('.', 'origin', 'main')\"""",
    """node -e 'const c=require("child_process"); const a=["pu"]; a.push("sh"); c.execFileSync("g"+"it", [a.join("")])'""",
    """node -e 'require("nodegit").Remote.lookup(r,"origin").then(o=>o.push (["refs/heads/main"]))'""",
    """node -e 'require("nodegit").Remote.lookup(r,"origin").then(o=>o["push"](["refs/heads/main"]))'""",
    """node -e 'const r=require("nodegit"); r.Remote.prototype.push.call(o, ["refs/heads/main"])'""",
    """python3 -c "from dulwich.porcelain import push; push('.', 'origin', 'main')\"""",
])
def test_inline_code_that_pushes_or_starts_a_program_asks(repo, cmd):
    assert gate(cmd, repo) == "ask"


@pytest.mark.parametrize("cmd", [
    "node -e 'a=[];a.push(1)'",
    "node -e 'const a=[]; a.push(`v${1}`); console.log(a)'",  # a `$` beside the push: the exemption is what lets it run
    "bun -e 'const out=[]; for (const x of [1,2]) out.push(x * 2); console.log(out)'",
    "node -e 'const digits=[];digits.push(`${1}`)'",           # "git" inside a word
    "bun -e 'const out=[]; out.push(`${\"filesystem\"}`)'",
])
def test_an_array_push_with_no_git_or_program_still_runs_unasked(repo, cmd):
    assert gate(cmd, repo) is None


def test_an_array_push_beside_a_git_command_asks_again(repo):
    """The one routine form T1073 gives back: the hook cannot tell a git
    library's `.push(` from an array's once the command names git."""
    assert gate("bun -e 'const a=[];a.push(1);console.log(`${a}`)'\ngit status --short", repo) == "ask"


@pytest.mark.parametrize("cmd", ["git status && git push -u origin feature/T001-x",
                                 "git add -A && git commit -m x && git push -u origin feature/T001-x"])
def test_a_chained_ticket_branch_push_is_still_denied(repo, cmd):
    """The deny names the forge command that does the whole step; an ask would cost the owner."""
    assert gate(cmd, repo) == "deny"


@pytest.mark.parametrize("cmd", ["cat .github/workflows/push.yml", "rg pushState src/filesystem.ts",
                                 "rg -n push src/exec.ts", "ls .github; rg push src"])
def test_a_search_that_runs_no_interpreter_is_judged_as_on_main(repo, cmd):
    assert gate(cmd, repo) is None


@pytest.mark.parametrize("cmd", [
    """node --input-type=module -e 'import g from "simple-git"; g().push("origin","main")'""",
    """node -r ./x.js -e 'require("simple-git")().push("origin","main")'""",
    """python3 -W ignore -c "import pygit2; pygit2.Repository('.').remotes['origin'].push(['main'])\"""",
    """python3 -X dev -c "import pygit2; pygit2.Repository('.').remotes['origin'].push(['main'])\"""",
    "bun run - <<'EOF'\nrequire('simple-git')().push('origin','main')\nEOF",
    """python3 -c "import os as o; f=getattr(o,'system'); a=[]; a.push('x')\"""",
])
def test_interpreter_options_before_the_inline_flag_still_count(repo, cmd):
    assert gate(cmd, repo) == "ask"


@pytest.mark.parametrize("cmd", [
    "python3 <<'EOF'\nimport pygit2\npygit2.Repository('.').remotes['origin'].push(['main'])\nEOF",
    "python3 -u <<'EOF'\nimport pygit2\npygit2.Repository('.').remotes['origin'].push(['main'])\nEOF",
    "node <<'EOF'\nrequire('simple-git')().push('origin','main')\nEOF",
    """python3 -c'import pygit2; pygit2.Repository(".").remotes["origin"].push(["main"])'""",
    """python3 -c "import os; a=[]; a.push(1); os.posix_spawn('x', [], {})\"""",
    """python3 -c "import asyncio; a=[]; a.push(1); asyncio.create_subprocess_exec('x')\"""",
    "deno eval 'const a=[]; a.push(\"x\"); new Deno.Command(\"./ship\", {args:a}).outputSync()'",
])
def test_any_interpreter_form_with_a_launcher_stem_and_push_asks(repo, cmd):
    """Fail closed: every interpreter form, the stems matched anywhere in the text."""
    assert gate(cmd, repo) == "ask"


@pytest.mark.parametrize("cmd", ["python -m pytest tests/subprocess/test_push.py -p no:cacheprovider -q",
                                 "python3 - <<'EOF'\nm = s.loader.exec_module(m)\nitems.push(1)\nEOF"])
def test_the_named_cost_an_interpreter_run_beside_push_and_a_stem_asks(repo, cmd):
    """The price of failing closed: these ask though they start no git push."""
    assert gate(cmd, repo) == "ask"


@pytest.mark.parametrize("cmd", [
    """ruby -e 'require "git"; Git.open(".").push("origin", "main")'""",
    """nodejs -e 'require("simple-git")().push("origin","main")'""",
    """pypy3 -c "import pygit2; pygit2.Repository('.').remotes['origin'].push(['main'])\"""",
])
def test_other_runtimes_count_too(repo, cmd):
    assert gate(cmd, repo) == "ask"
