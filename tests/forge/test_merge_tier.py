"""T978: merging follows the cost of undoing the change (create-pr/GATES.md → Merge tier).

Tier 1 merges on green (docs, tests, one source file); tier 2 needs a second
full review pass first (shared code, wide changes, anything else); tier 3
waits for a person and is never self-merged (migrations, auth/permissions,
money, outbound messages, data deletion).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from merge_tier import merge_tier

FORGE = Path(__file__).resolve().parents[2] / "scripts" / "forge" / "forge.py"


@pytest.mark.parametrize("paths, category, name, tier", [
    (["db/migrations/0007_add_leave.sql", "src/leave.ts"], "", "Leave balances", 3),
    (["prisma/schema.prisma", "prisma/migrations/x/migration.sql"], "", "x", 3),
    (["src/auth/session.ts"], "", "x", 3),
    (["src/billing/invoice.ts"], "", "x", 3),
    (["src/notifications/email.ts"], "", "x", 3),
    (["src/api/users.ts"], "", "Delete a user and their records", 3),
    (["src/api/users.ts"], "security", "x", 3),
    (["README.md", "docs/guide.md"], "", "Docs", 1),
    (["tests/test_leave.py"], "", "x", 1),
    (["src/leave.ts", "tests/leave.test.ts"], "", "x", 2),
    (["src/lib/dates.ts"], "", "x", 2),
    (["src/a.ts", "src/b.ts"], "", "x", 2),
    ([], "", "x", 3),                 # no paths read: fail closed
    (["prisma/schema.prisma"], "", "x", 3),
    (["db/structure.sql"], "", "x", 3),
    (["src/push-notifications/send.ts"], "", "x", 3),
    (["src/notify.ts"], "", "x", 3),
    (["src/mail/send.ts"], "", "x", 3),
    (["src/guards/admin.ts"], "", "x", 3),
    (["middleware.ts"], "", "x", 3),
    ([".github/workflows/ci.yml"], "", "x", 3),
    (["package.json"], "", "x", 3),
    (["requirements.txt"], "", "x", 3),
    (["Dockerfile"], "", "x", 3),
    (["infra/main.tf"], "", "x", 3),
    ([".claude/settings.json"], "", "x", 3),
    # routine UI words are not hard floors
    (["src/components/RoleBadge.tsx"], "", "x", 3),  # roles are a hard floor: errs upward
    (["src/lib/tokenizer.ts"], "", "x", 2),
    (["src/components/Dropdown.tsx"], "", "x", 2),
    (["src/ledger/post.ts"], "", "Post journal entries", 2),
])
def test_tier_from_paths_and_ticket(paths, category, name, tier):
    got, reason = merge_tier(paths, category=category, name=name)
    assert got == tier, (paths, reason)
    assert reason


@pytest.mark.parametrize("path", [
    ".gitlab-ci.yml", "azure-pipelines.yml", "bitbucket-pipelines.yml", "pom.xml",
    "build.gradle.kts", "settings.gradle", "composer.json", "Pipfile", ".npmrc", ".yarnrc.yml",
    ".pre-commit-config.yaml", "tox.ini", "noxfile.py", "tests/conftest.py",
])
def test_build_and_ci_files_are_tier3(path):
    assert merge_tier([path])[0] == 3, path


@pytest.mark.parametrize("path", [
    "src/authorize.ts", "src/isAuthorized.ts", "src/authenticated.ts", "src/unauthorized.ts",
    "src/nextauth.ts", "src/session.ts", "src/sessions.ts", "src/token.ts", "src/roles.ts",
    "src/tenant.ts", "src/accessControl.ts", "src/csrf.ts", "src/deleted.ts",
    "src/nodemailer.ts", "src/sendgrid.ts", "src/twilio.ts", "src/pushNotifications.ts",
])
def test_auth_money_messaging_stems_are_tier3(path):
    assert merge_tier([path])[0] == 3, path


@pytest.mark.parametrize("name", [
    "Authorize managers to approve leave", "Session timeout", "Refresh tokens",
    "Role-based visibility", "Tenant isolation",
])
def test_auth_ticket_names_are_tier3(name):
    assert merge_tier(["src/a.ts"], name=name)[0] == 3, name


@pytest.mark.parametrize("paths, tier", [
    (["src/hooks/useLeave.ts"], 2),       # React hooks are not git hooks
    (["hooks/pre-commit.py"], 3),
    ([".husky/pre-commit"], 3),
    ([".githooks/pre-push"], 3),
    # T993: a root skill's hooks are security gates (this repo's damage-control)
    (["skills/damage-control/hooks/damage-control-python/bash-tool-damage-control.py"], 3),
    (["skills/damage-control/hooks/patterns.yaml"], 3),
    (["skills/damage-control/SKILL.md"], 2),
    (["src/skills/x/hooks/useX.ts"], 2),   # an app's own folder named skills is not
    (["src/push.ts"], 2),                  # "push" alone is not a message
    (["tests/test_ui.py"], 1),             # tests and docs only: nothing ships
    (["docs/guide.md"], 1),
    (["tests/test_auth.py"], 3),           # a tier-3 word counts wherever it is: errs upward
])
def test_routine_paths_are_not_parked(paths, tier):
    assert merge_tier(paths)[0] == tier, paths


def test_one_unknown_file_is_not_tier1():
    assert merge_tier(["config/app.yml"])[0] == 2
    assert merge_tier(["src/app.ts"])[0] == 2


def test_ticket_words_match_whole_words():
    assert merge_tier(["src/a.ts"], name="Add author field")[0] == 2
    assert merge_tier(["src/a.ts"], name="Rotate payment keys")[0] == 3


def test_every_tier3_hint_can_match_a_path():
    """A hint the path splitter can never produce is a silent no-op."""
    from merge_tier import TIER3
    for reason, (words, stems) in TIER3.items():
        for h in words + tuple(s + "x" for s in stems):
            assert merge_tier([f"src/{h}/x.ts"])[0] == 3, (reason, h)


def _repo(tmp_path):
    repo = tmp_path / "r"
    repo.mkdir()
    run = lambda *a: subprocess.run(a, cwd=repo, check=True, capture_output=True, text=True)  # noqa: E731
    run("git", "init", "-q", "-b", "main")
    return repo, run


def test_a_renamed_migration_still_counts(tmp_path):
    """--name-only shows only a rename's new path: moving a migration out hid it."""
    repo, run = _repo(tmp_path)
    (repo / "db" / "migrations").mkdir(parents=True)
    (repo / "db" / "migrations" / "001.sql").write_text("create table t (id int);\n" * 20)
    run("git", "add", ".")
    run("git", "-c", "user.email=a@b", "-c", "user.name=a", "commit", "-q", "-m", "base")
    run("git", "switch", "-q", "-c", "feature/x")
    (repo / "docs").mkdir()
    run("git", "mv", "db/migrations/001.sql", "docs/old.txt")
    run("git", "-c", "user.email=a@b", "-c", "user.name=a", "commit", "-q", "-m", "mv")
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(repo)}
    proc = subprocess.run([sys.executable, str(FORGE), "merge-tier", "--base", "main", "--json"],
                          cwd=repo, capture_output=True, text=True, env=env)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["tier"] == 3


def test_cli_unknown_task_is_a_clean_error(tmp_path):
    repo, run = _repo(tmp_path)
    run("git", "-c", "user.email=a@b", "-c", "user.name=a", "commit", "-q", "--allow-empty", "-m", "b")
    (repo / "docs" / "tasks").mkdir(parents=True)
    (repo / "docs" / "tasks" / "registry.json").write_text('{"epics": [], "tasks": []}')
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(repo)}
    proc = subprocess.run([sys.executable, str(FORGE), "merge-tier", "--base", "main", "--task", "T999"],
                          cwd=repo, capture_output=True, text=True, env=env)
    assert proc.returncode != 0 and "Traceback" not in proc.stderr, proc.stderr


def test_cli_bad_base_exits_nonzero(tmp_path):
    repo, run = _repo(tmp_path)
    run("git", "-c", "user.email=a@b", "-c", "user.name=a", "commit", "-q", "--allow-empty", "-m", "b")
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(repo)}
    proc = subprocess.run([sys.executable, str(FORGE), "merge-tier", "--base", "nope"],
                          cwd=repo, capture_output=True, text=True, env=env)
    assert proc.returncode == 1 and "tier 3" in proc.stderr


def test_cli_dry_run_prints_tier_and_reason(tmp_path):
    repo = tmp_path / "r"
    repo.mkdir()
    run = lambda *a: subprocess.run(a, cwd=repo, check=True, capture_output=True, text=True)  # noqa: E731
    run("git", "init", "-q", "-b", "main")
    run("git", "-c", "user.email=a@b", "-c", "user.name=a", "commit", "-q", "--allow-empty", "-m", "base")
    run("git", "switch", "-q", "-c", "feature/x")
    (repo / "db" / "migrations").mkdir(parents=True)
    (repo / "db" / "migrations" / "001.sql").write_text("create table t (id int);")
    run("git", "add", ".")
    run("git", "-c", "user.email=a@b", "-c", "user.name=a", "commit", "-q", "-m", "m")
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(repo)}
    proc = subprocess.run([sys.executable, str(FORGE), "merge-tier", "--base", "main", "--json"],
                          cwd=repo, capture_output=True, text=True, env=env)
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)
    assert out["tier"] == 3 and "migration" in out["reason"]
    assert out["merge"] == "wait for a person: never self-merged"


# Independent review of PR #11: every one of these returned tier 1.
@pytest.mark.parametrize("path", [
    "db/migrations/0005_add_test.sql", "src/auth/test_utils.py",          # test-looking name
    "next.config.js", "vite.config.ts", ".eslintrc.js", "myproj/settings.py",
    "scripts/release.py",                                                 # build / app config
    "src/server/oidc.ts", "src/server/cors.ts", "src/server/csp.ts", "src/server/hmac.ts",
    "src/server/encrypt.ts", "src/api/apiKeys.ts", "src/admin/users.ts",
    "app/api/upload/route.ts",                                            # security code
    "CLAUDE.md", "AGENTS.md", "app/pricing/page.mdx", "docs/conf.py",
    "src/payments/README.py",                                             # not docs
])
def test_never_tier1(path):
    assert merge_tier([path])[0] != 1, (path, merge_tier([path]))


# Second review round: a word list can never name every risky file, so no
# source file is tier 1 — each of these was tier 1 as "one source file".
@pytest.mark.parametrize("path", [
    "internal/userauth.go", "basicauth.go", "src/loginform.tsx", "src/webauthn.ts",
    "src/unauthenticated.ts", "src/softdelete.go", "src/sendemail.go", "src/SignIn.tsx",
    "src/signup.ts", "src/passport.ts", "src/cookies.ts", "src/creds.py", "src/perms.py",
    "src/bcrypt.ts", "src/otp.ts", "src/ratelimit.ts", "src/pay.ts", "src/payfast.ts",
    "src/PayButton.tsx", "src/wallet.ts", "src/ledger.py", "src/transfer.py", "src/resend.ts",
    "src/mailgun.ts", "src/slack.ts", "src/web-hook.ts", "src/sendInvite.ts", "src/cleanup.ts",
    "src/prune.py", "src/wipe.ts", "src/removeUser.ts", "app/models.py", "app/models/user.rb",
    "src/entities/user.entity.ts", "myproj/settings/production.py",
    "config/environments/production.rb", "src/config.ts", "src/env.ts", "gunicorn.conf.py",
    "build.rs", "gulpfile.js", "serverless.ts", "pulumi/index.ts", "deploy.py", "ci/build.py",
    "tools/release.py", ".lintstagedrc.js", ".releaserc.js", "src/app.ts",
])
def test_no_source_file_is_tier1(path):
    assert merge_tier([path])[0] != 1, (path, merge_tier([path]))


@pytest.mark.parametrize("path", [
    ".yarn/releases/yarn-3.6.4.cjs", ".mvn/wrapper/MavenWrapperDownloader.java", "vendor/x/y.go",
    "CLAUDE.local.md", ".cursor/rules/a.md", ".clinerules/rules.md", "CONVENTIONS.md",
])
def test_committed_tools_vendored_code_and_agent_rules_are_tier3(path):
    assert merge_tier([path])[0] == 3, (path, merge_tier([path]))


def test_docs_are_exempt_from_tier3_words():
    assert merge_tier(["docs/guides/api-keys.md"])[0] == 1
    # agent memory loads into every session: not plain docs
    assert merge_tier(["docs/project-memory/key-facts.md"])[0] != 1


# Final review round: tier 1 is an allowlist — tests only inside a test folder,
# docs only under docs/ or as README/CHANGELOG/CONTRIBUTING.
@pytest.mark.parametrize("path", [
    "src/features/ab-test.ts", "src/test_mode.py", "app/test/page.tsx", "api/openapi-spec.yaml",
    "Chart/templates/deployment-test.yaml", "src/x.spec.yaml",
    "skills/foo/SKILL.md", "rules/privacy.md", "agents/reviewer.md", "commands/ship.md",
    "plugins/p/skills/s/SKILL.md", "AGENT.md", "WARP.md", "notes.md",
])
def test_tier1_is_an_allowlist(path):
    assert merge_tier([path])[0] != 1, (path, merge_tier([path]))


@pytest.mark.parametrize("path", [
    "compose.yaml", "Containerfile", "bun.lockb", "requirements/base.txt", "fly.toml",
    "wrangler.toml", "pnpm-workspace.yaml", "Chart.yaml", "flake.nix", "renovate.json",
    ".gitmodules", "db/changelog/001-users.xml",
])
def test_deploy_dependency_and_migration_files_are_tier3(path):
    assert merge_tier([path])[0] == 3, (path, merge_tier([path]))


@pytest.mark.parametrize("paths", [
    ["docs/guide.md"], ["README.md"], ["src/README.md"], ["CHANGELOG.md"],
    ["tests/test_ui.py"], ["src/__tests__/Button.test.tsx"], ["e2e/home.spec.ts"],
])
def test_plain_docs_and_tests_stay_tier1(paths):
    assert merge_tier(paths)[0] == 1, (paths, merge_tier(paths))


# Second independent review of PR #11 (69ef193): each was tier 1.
@pytest.mark.parametrize("path", [
    "app/tests/page.tsx", "pages/tests/index.tsx", "app/e2e/route.ts", "pages/api/tests/run.ts",
    "src/lib/tests/util.ts", "src/pkg/tests/__init__.py", "tests/foo.go",
    "tests/vitest.setup.ts", "tests/fixtures/users.ts", "e2e/helpers.ts",   # setup and fixtures run
    "pages/__tests__/a.test.tsx",                    # the pages router serves every file
    "public/tests/FooTest.php", "src/main/java/x/tests/FooTest.java",   # served / built
])
def test_test_folder_code_that_ships_or_runs_is_not_tier1(path):
    assert merge_tier([path])[0] != 1, (path, merge_tier([path]))


@pytest.mark.parametrize("path", [
    "tests/test_ui.py", "tests/ui_test.py", "src/__tests__/Button.test.tsx", "e2e/home.spec.ts",
    "tests/handler_test.go", "src/app/__tests__/page.test.tsx", "tests/models/user_spec.rb",
])
def test_test_named_files_in_a_test_folder_stay_tier1(path):
    assert merge_tier([path])[0] == 1, (path, merge_tier([path]))


def _branch_changing(tmp_path, path):
    repo, run = _repo(tmp_path)
    commit = lambda m: run("git", "-c", "user.email=a@b", "-c", "user.name=a", "commit", "-q", "--allow-empty", "-m", m)  # noqa: E731
    commit("base")
    run("git", "switch", "-q", "-c", "feature/x")
    (repo / path).parent.mkdir(parents=True, exist_ok=True)
    (repo / path).write_text("x = 1\n")
    run("git", "add", ".")
    commit("change")
    return repo


@pytest.mark.parametrize("base", ["--output=out", "--relative=docs/", "HEAD", "HEAD~1", "-p"])
def test_cli_a_base_that_is_not_a_branch_is_tier3(tmp_path, base):
    """`--base=--output=out` wrote `out...HEAD` and said tier 1; `--base HEAD`
    diffed nothing and said tier 1 for a branch changing src/auth/login.py."""
    repo = _branch_changing(tmp_path, "src/auth/login.py")
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(repo)}
    proc = subprocess.run([sys.executable, str(FORGE), "merge-tier", f"--base={base}", "--json"],
                          cwd=repo, capture_output=True, text=True, env=env)
    assert proc.returncode != 0, (base, proc.stdout)
    assert json.loads(proc.stdout)["tier"] == 3, (base, proc.stdout)
    assert sorted(p.name for p in repo.iterdir()) == [".git", "src"], base   # nothing written


def test_cli_the_right_base_still_works(tmp_path):
    repo = _branch_changing(tmp_path, "tests/test_ui.py")
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(repo)}
    proc = subprocess.run([sys.executable, str(FORGE), "merge-tier", "--base", "main", "--json"],
                          cwd=repo, capture_output=True, text=True, env=env)
    assert proc.returncode == 0 and json.loads(proc.stdout)["tier"] == 1, proc.stdout + proc.stderr
