"""Orchestrator: derive → generate → drift-check → execute → report.

Single entry point reused by `/preflight-ci`, the pre-push git hook, and
`/create-pr --preflight`. Exit codes:

    0 — all gating jobs green
    2 — drift detected (refuses to execute until --regenerate)
    3 — at least one gating job red
    4 — degraded (e.g. no workflows found)
    5 — nothing failed, but a job self-skipped: green is NOT the whole story,
        that job's coverage did not run (see JOB_SKIP_MARKER)

Outputs JSON when --json is passed; otherwise human-readable.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

# Run-as-script support: the pre-push hook invokes this file directly
# (python3 .../preflight.py), where relative imports fail. Prepend our
# own directory so sibling modules resolve under both forms.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from hook_installer import refresh_if_stale  # noqa: E402
from script_generator import (  # noqa: E402
    JOB_SKIP_MARKER,
    compute_drift,
    dropped_gating_steps,
    generate_scripts,
    rebuild_scripts,
    script_file_name,
)
from workflow_parser import derive_gating_jobs, load_protection_required  # noqa: E402


DEFAULT_WORKFLOWS_DIR = Path(".github/workflows")
DEFAULT_OUT_DIR = Path(".forge/preflight")


def _extract_skip_reason(stderr: str) -> str | None:
    """First `JOB_SKIP_MARKER` line in stderr, marker stripped, else None.

    Takes FULL stderr, never `stderr_tail` — the tail keeps only the last 40
    lines, so deriving this from the tail would lose the marker for any job that
    self-skips and then emits more than 40 further stderr lines, silently
    restoring the plain-green bug. The one built-in emitter exits immediately so
    its marker is always last, but `JOB_SKIP_MARKER` is a published contract and
    the next emitter need not.
    """
    for line in stderr.splitlines():
        stripped = line.strip()
        if stripped.startswith(JOB_SKIP_MARKER):
            return stripped[len(JOB_SKIP_MARKER):].strip()
    return None


@dataclass
class JobResult:
    name: str
    exit_code: int
    duration_seconds: float
    stdout_tail: str
    stderr_tail: str
    # Set only for a job that exited 0 after announcing JOB_SKIP_MARKER. A
    # failing job is reported as a failure regardless of what its stderr says,
    # so this stays None there — failure is strictly louder than skip.
    skip_reason: str | None = None
    # Gating `uses:` steps that could not be mirrored locally. The job DID run —
    # unlike skip_reason — but it proved less than the same job proves in CI.
    dropped_steps: list[str] = field(default_factory=list)

    @property
    def incomplete(self) -> bool:
        """Ran and passed, but a gating step was dropped from the mirror.

        Only meaningful for a green job: a failure is already the loudest
        signal, and a red job's missing coverage is not what needs attention.
        """
        return self.passed and self.skip_reason is None and bool(self.dropped_steps)

    @property
    def passed(self) -> bool:
        return self.exit_code == 0


@dataclass
class PreflightReport:
    project_root: str
    workflows_dir: str
    out_dir: str
    drift_detected: bool
    drift_changed: list[str]
    drift_new: list[str]
    drift_removed: list[str]
    jobs_run: list[JobResult] = field(default_factory=list)
    skipped_reason: str | None = None
    # T973: jobs not run because their workflow's pull_request paths filter
    # matches no file the PR changes; CI skips them too, so they are not a gap.
    jobs_filtered: list[str] = field(default_factory=list)

    @property
    def all_green(self) -> bool:
        return bool(self.jobs_run) and all(j.passed for j in self.jobs_run)

    @property
    def jobs_skipped(self) -> list[JobResult]:
        """Jobs that exited 0 after announcing JOB_SKIP_MARKER on stderr.

        The only emitter today is the pg-reachability guard, which exits before
        any step runs — so these jobs contributed zero coverage, which is what
        the summary tells the user. A future guard that skipped only *part* of a
        job would be over-reported here as a whole-job skip; that direction is
        deliberate (over-warn, never under-warn).
        """
        return [j for j in self.jobs_run if j.skip_reason is not None]

    @property
    def jobs_incomplete(self) -> list[JobResult]:
        """Green jobs that proved less locally than they prove in CI."""
        return [j for j in self.jobs_run if j.incomplete]

    def to_dict(self) -> dict[str, Any]:
        return {
            **{k: v for k, v in asdict(self).items() if k != "jobs_run"},
            "jobs_run": [asdict(j) for j in self.jobs_run],
            "all_green": self.all_green,
            "jobs_skipped": [j.name for j in self.jobs_skipped],
            "jobs_incomplete": [j.name for j in self.jobs_incomplete],
        }


def _tail(text: str, lines: int = 40) -> str:
    parts = text.splitlines()
    if len(parts) <= lines:
        return text
    return "\n".join(parts[-lines:])


def _dropped_steps_for(script: Path) -> list[str]:
    """Non-inert `uses:` steps the mirror could not run. Never fatal."""
    try:
        return dropped_gating_steps(script.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return []


def run_one_script(script: Path, cwd: Path, name: str | None = None) -> JobResult:
    start = time.monotonic()
    proc = subprocess.run(
        ["bash", str(script)],
        cwd=cwd,
        capture_output=True,
        text=True,
        # A job's output is arbitrary bytes from arbitrary tools, and at least
        # one (gitleaks) truncates a finding mid-character and emits invalid
        # UTF-8. Without this the decode raises inside subprocess.run and takes
        # down the whole preflight run with a traceback — turning "one job is
        # red" into "the runner crashed", which is strictly less useful.
        errors="replace",
        env={**os.environ, "FORGE_PREFLIGHT": "1"},
    )
    return JobResult(
        name=name or script.stem,
        exit_code=proc.returncode,
        duration_seconds=round(time.monotonic() - start, 2),
        stdout_tail=_tail(proc.stdout),
        stderr_tail=_tail(proc.stderr),
        # Derived from FULL stderr, before truncation — see _extract_skip_reason.
        skip_reason=(
            _extract_skip_reason(proc.stderr) if proc.returncode == 0 else None
        ),
        # Read back from the script we just ran, so this needs no new emission
        # format and no GENERATOR_CONTRACT bump — existing generated scripts are
        # classified correctly without being regenerated.
        dropped_steps=_dropped_steps_for(script),
    )


def run_preflight(
    project_root: Path,
    *,
    workflows_dir: Path | None = None,
    out_dir: Path | None = None,
    default_branch: str = "main",
    protection_mock: Path | None = None,
    regenerate: bool = False,
    only: list[str] | None = None,
    fail_fast: bool = True,
) -> PreflightReport:
    wf_dir = workflows_dir or (project_root / DEFAULT_WORKFLOWS_DIR)
    out = out_dir or (project_root / DEFAULT_OUT_DIR)

    report = PreflightReport(
        project_root=str(project_root),
        workflows_dir=str(wf_dir),
        out_dir=str(out),
        drift_detected=False,
        drift_changed=[],
        drift_new=[],
        drift_removed=[],
    )

    if not wf_dir.exists():
        report.skipped_reason = f"no workflows directory at {wf_dir}"
        return report

    drift = compute_drift(wf_dir, out / "drift.lock")
    # No lockfile means nothing has been generated on THIS machine yet — a fresh
    # clone, or a checkout that just received the un-tracking of drift.lock. That
    # is not user-authored workflow drift, but `compute_drift` reports every
    # workflow as `new`, so the drift branch below would bail with exit 2 and
    # demand a manual --regenerate before preflight (and the pre-push hook)
    # would run at all. First run regenerates implicitly instead.
    first_run = not (out / "drift.lock").exists()
    if drift.has_drift and not regenerate and not first_run:
        report.drift_detected = True
        report.drift_changed = drift.changed
        report.drift_new = drift.new
        report.drift_removed = drift.removed
        return report

    required = None
    if protection_mock and protection_mock.exists():
        required = load_protection_required(protection_mock)

    jobs = derive_gating_jobs(wf_dir, default_branch, required)
    if not jobs:
        report.skipped_reason = "no gating jobs derived from workflows"
        return report

    # Regenerate on an explicit request, a missing lockfile, or a generator
    # contract bump. The last one matters most: scripts built against an older
    # contract still *run*, so without this the runner silently misreads them.
    if regenerate or first_run or drift.contract_stale:
        rebuild_scripts(jobs, out, wf_dir, project_root)

    # A name picks every job that has it; the label the report prints picks one.
    unknown = set(only or ()) - {n for j in jobs for n in (str(j.name), j.label)}
    if unknown:
        report.skipped_reason = f"no gating job named {', '.join(sorted(unknown))}"
        return report
    selected = jobs if not only else [j for j in jobs if {str(j.name), j.label} & set(only)]
    changed = _changed_files(project_root, default_branch)
    for job in selected:
        if changed is not None and _filtered_out(job, changed):
            report.jobs_filtered.append(job.label)
            continue
        script = out / script_file_name(job.label)
        if not script.exists():
            generate_scripts([job], out, project_root=project_root)
        result = run_one_script(script, cwd=project_root, name=job.label)
        report.jobs_run.append(result)
        if fail_fast and not result.passed:
            break

    return report


# T973: GitHub's path filters. `*` stays inside a folder, `**` crosses them,
# `!` negates (last match wins). A pattern using anything else is unreadable.
_UNMODELLED = re.compile(r"[\[\]{}\\+]")
_GITHUB_DIFF_LIMIT = 300


def _changed_files(project_root: Path, default_branch: str) -> list[str] | None:
    """The files a PR into origin/<default_branch> would hold, or None when that
    cannot be worked out (no such ref, a git error): then every job runs."""
    def git(*a: str) -> subprocess.CompletedProcess:
        return subprocess.run(["git", *a], cwd=project_root, capture_output=True, text=True)

    base = git("merge-base", f"origin/{default_branch}", "HEAD")
    if base.returncode:
        return None
    diff = git("diff", "--name-only", "--no-renames", "-z", base.stdout.strip(), "HEAD", "--")
    if diff.returncode:
        return None
    return [p for p in diff.stdout.split("\0") if p]


def _glob(pattern: str) -> re.Pattern[str]:
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**", i):
            out, i = out + ".*", i + 2
        elif pattern[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif pattern[i] == "?":
            out, i = out + "[^/]", i + 1
        else:
            out, i = out + re.escape(pattern[i]), i + 1
    return re.compile(out)


def _matches(patterns: list[str], path: str) -> bool:
    hit = False
    for p in patterns:
        negated = p.startswith("!")
        if _glob(p[1:] if negated else p).fullmatch(path):
            hit = not negated
    return hit


def _filtered_out(job: Any, changed: list[str]) -> bool:
    """True only when the job's workflow surely does not run for these files.
    No filter, an unmodelled pattern, an empty or over-limit diff: it runs."""
    paths, ignore = job.paths, job.paths_ignore
    if (paths is None and ignore is None) or not changed or len(changed) >= _GITHUB_DIFF_LIMIT:
        return False
    if any(_UNMODELLED.search(p) for p in (paths or []) + (ignore or [])):
        return False
    if paths is not None:
        return not any(_matches(paths, c) for c in changed)
    return all(_matches(ignore, c) for c in changed)


def format_human(report: PreflightReport) -> str:
    lines: list[str] = []
    if report.skipped_reason:
        lines.append(f"⏭️  preflight skipped: {report.skipped_reason}")
        return "\n".join(lines)
    if report.drift_detected:
        lines.append("⚠️  Preflight drift detected — local scripts are stale")
        if report.drift_changed:
            lines.append(f"   changed:  {', '.join(report.drift_changed)}")
        if report.drift_new:
            lines.append(f"   new:      {', '.join(report.drift_new)}")
        if report.drift_removed:
            lines.append(f"   removed:  {', '.join(report.drift_removed)}")
        lines.append("   run: /preflight-ci --regenerate")
        return "\n".join(lines)
    for name in report.jobs_filtered:
        lines.append(f"⏭️  {name} — not run: its workflow's paths filter matches no file this PR changes "
                     "(CI skips it too)")
    for j in report.jobs_run:
        if j.skip_reason is not None:
            lines.append(f"⏭️  {j.name}  ({j.duration_seconds}s) — SKIPPED")
            lines.append(f"   {j.skip_reason}")
            continue
        if j.incomplete:
            lines.append(f"⚠️  {j.name}  ({j.duration_seconds}s) — INCOMPLETE")
            lines.append(
                f"   {len(j.dropped_steps)} gating step(s) cannot run locally; "
                f"CI still runs them:"
            )
            for step in j.dropped_steps:
                lines.append(f"     · {step}")
            continue
        mark = "✅" if j.passed else "❌"
        lines.append(f"{mark} {j.name}  ({j.duration_seconds}s)")
        if not j.passed:
            lines.append("   --- stderr tail ---")
            lines.append("   " + j.stderr_tail.replace("\n", "\n   "))
    if report.all_green:
        lines.append("")
        skipped, incomplete = report.jobs_skipped, report.jobs_incomplete
        if skipped or incomplete:
            parts = []
            if skipped:
                parts.append(
                    f"{len(skipped)} SKIPPED ({', '.join(j.name for j in skipped)})"
                )
            if incomplete:
                parts.append(
                    f"{len(incomplete)} INCOMPLETE "
                    f"({', '.join(j.name for j in incomplete)})"
                )
            lines.append(
                f"✓ no gating job failed — but {' and '.join(parts)};"
                " that coverage did NOT run locally"
            )
        else:
            lines.append("✓ all gating jobs passed — safe to push")
    elif report.jobs_run:
        lines.append("")
        lines.append("✗ preflight failed — fix above before pushing")
        lines.append("  diagnose: see skills/diagnose-ci/SKILL.md (Step 2 table)")
    return "\n".join(lines)


def exit_code_for(report: PreflightReport) -> int:
    """Map a report to the process exit code.

    Load-bearing: the pre-push hook and `/create-pr --preflight` read ONLY this,
    never the printed summary. Kept a pure function so the mapping is directly
    testable rather than buried in main().
    """
    if report.skipped_reason:
        return 4
    if report.drift_detected:
        return 2
    if not report.all_green and report.jobs_run:
        return 3
    # Nothing failed, but a job self-skipped, so coverage is incomplete. Distinct
    # from 0 because the machine consumers read only this value — collapsing it
    # into 0 leaves them seeing the plain green this feature exists to remove.
    # Deliberately NOT folded into 3 either: the pre-push hook must keep allowing
    # the push (T600 — an absent local stack must not block one), so a skip needs
    # its own code the hook can wave through while a PR gate blocks on it.
    # Same verdict for a job that never ran and one that ran without its gating
    # step: green overstates what was actually proved. Consumers already know
    # how to treat 5 (hook warns and allows, /create-pr blocks), so an
    # incomplete job needs no new code, only the same honest signal.
    if report.jobs_skipped or report.jobs_incomplete:
        return 5
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="preflight")
    p.add_argument("--project-root", type=Path, default=Path.cwd())
    p.add_argument("--workflows-dir", type=Path)
    p.add_argument("--out", type=Path, dest="out_dir")
    p.add_argument("--default-branch", default="main")
    p.add_argument("--protection-mock", type=Path)
    p.add_argument("--regenerate", action="store_true", help="Re-derive + re-write local scripts")
    p.add_argument("--only", help="Comma-separated job names to run")
    p.add_argument("--keep-going", action="store_true", help="Don't stop at first failure")
    p.add_argument("--quick", action="store_true", help="Pre-push hook mode — terse output")
    p.add_argument("--json", action="store_true")
    args = p.parse_args(argv)

    only = [s.strip() for s in args.only.split(",") if s.strip()] if args.only else None

    # The installed pre-push hook is a COPY of the template, so nothing else
    # updates it when the template's contract changes. Heal it here — this is the
    # one code path every hook invocation reaches. `hook_was_stale` matters for
    # the exit code below: if we just refreshed, the hook running RIGHT NOW is
    # still the old one, which blocks on any non-zero.
    try:
        hook_was_stale = refresh_if_stale(args.project_root)
    except OSError:
        # Read-only .git, permissions, exotic worktree layout — a hook we could
        # not refresh must never take down the preflight run itself.
        hook_was_stale = False

    report = run_preflight(
        args.project_root,
        workflows_dir=args.workflows_dir,
        out_dir=args.out_dir,
        default_branch=args.default_branch,
        protection_mock=args.protection_mock,
        regenerate=args.regenerate,
        only=only,
        fail_fast=not args.keep_going,
    )

    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        text = format_human(report)
        if args.quick and report.all_green:
            skipped, incomplete = report.jobs_skipped, report.jobs_incomplete
            if skipped or incomplete:
                # Deliberately NOT "✓ … green". This line scrolls past during a
                # push; a green-shaped signal here is the bug this reports on.
                bits = []
                if skipped:
                    bits.append(
                        f"{len(skipped)} DID NOT RUN "
                        f"({', '.join(j.name for j in skipped)})"
                    )
                if incomplete:
                    bits.append(
                        f"{len(incomplete)} ran WITHOUT a gating step "
                        f"({', '.join(j.name for j in incomplete)})"
                    )
                clean = len(report.jobs_run) - len(skipped) - len(incomplete)
                print(f"⚠️  preflight: {'; '.join(bits)}; {clean} fully passed")
            else:
                filtered = f"; {len(report.jobs_filtered)} not run, outside their paths filter" \
                    if report.jobs_filtered else ""
                print(f"✓ preflight green ({len(report.jobs_run)} jobs{filtered})")
        else:
            print(text)

    code = exit_code_for(report)
    if code == 5 and hook_was_stale and args.quick:
        # Backward compatibility, exactly once, and ONLY for the pre-push hook —
        # `--quick` is how the hook identifies itself (pre-push.template.sh
        # invokes preflight.py with it). The hook executing this run is the
        # pre-refresh copy, whose catch-all branch blocks the push on ANY
        # non-zero — so returning 5 here would break the documented "a skip never
        # blocks a push" contract for the very users being migrated. The refresh
        # above already landed, so the next push gets the real 5.
        #
        # Gated on `--quick` because a stale hook merely being INSTALLED used to
        # waive the 5 for every other caller too: `/create-pr --preflight`
        # documents blocking on exit 5, and would have proceeded over a skipped
        # or incomplete job that never ran.
        print(
            "preflight: pre-push hook was out of date and has been refreshed; "
            "treating this run's skip as non-blocking. Next push reports it "
            "properly.",
            file=sys.stderr,
        )
        return 0
    return code


if __name__ == "__main__":
    sys.exit(main())
