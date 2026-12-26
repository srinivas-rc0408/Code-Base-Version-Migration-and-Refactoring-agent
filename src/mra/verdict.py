"""GREEN / YELLOW / RED: one answer to "can a human merge this patch?".

``verdict(run_artifacts)`` reads only what a run left behind (see
:func:`mra.report.load_run` for the keys) and returns ``{status, reasons}``.
Precedence is RED > YELLOW > GREEN; every reason that applies is listed, not
just the first, so the report can show the reviewer the whole picture.

* RED — the patch must not be merged as is: the precondition failed, the run
  crashed or gave up, the final suite is not green, the test oracle was
  touched, the patch does not apply to a fresh checkout, no file was
  scanned, or a budget blew.
* YELLOW — the suite is green but the evidence is weaker than it looks:
  sites remain, none were found where the ground truth expects some, it
  over-edited, a semantic check failed, lint got worse, a
  file could not be parsed, or an edited line never ran under any test.
* GREEN — none of the above.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from mra.recovery import is_green
from mra.sandbox.runner import needs_network, sandbox_error


def _reason(level: str, code: str, text: str, evidence: str, action: str) -> dict[str, str]:
    return {"level": level, "code": code, "text": text, "evidence": evidence, "action": action}


def _listing(items: list[str], limit: int = 5) -> str:
    shown = ", ".join(items[:limit])
    return shown + (f", +{len(items) - limit} more" if len(items) > limit else "")


def new_lint(lint: dict[str, Any]) -> list[dict[str, str]]:
    """Findings after the migration that were not there before, minus declared exemptions.

    Compared as a multiset of (code, file): line numbers move under an edit, and
    messages quote the edited code (B008 names the call it flags), so neither
    can be part of the key. ``lint["exempt"]`` is the contract's ``expected_lint``.
    """
    if lint.get("pre") is None or lint.get("post") is None:
        return []
    before = Counter((f["code"], f["file"]) for f in lint["pre"])
    new = []
    for finding in lint["post"]:
        key = (finding["code"], finding["file"])
        if before[key]:
            before[key] -= 1
        elif finding["code"] not in set(lint.get("exempt") or []):
            new.append(finding)
    return new


def exempted_lint(lint: dict[str, Any]) -> list[dict[str, str]]:
    """Post-migration findings waived by the contract's ``expected_lint``."""
    exempt = set(lint.get("exempt") or [])
    return [f for f in lint.get("post") or [] if f["code"] in exempt]


def _red(a: dict[str, Any]) -> list[dict[str, str]]:
    reasons = []
    pre, post, metrics = a.get("pre_report"), a.get("post_report"), a.get("metrics")
    refused = a.get("refused")

    crash = (a.get("crash") or "").strip()
    if crash.startswith("ProviderError"):
        reasons.append(
            _reason(
                "RED",
                "provider",
                "An LLM provider this run needed was unreachable.",
                crash.splitlines()[0],
                "Run `mra providers check`, fix the endpoint or the role chain in mra.toml, "
                "or re-run without --llm (the deterministic path needs no provider).",
            )
        )
    elif crash:
        reasons.append(
            _reason(
                "RED",
                "crashed",
                "The run crashed before it finished.",
                crash.splitlines()[0],
                "Read the traceback in run_meta.json, fix the cause, re-run.",
            )
        )
    elif metrics is None and not refused:
        reasons.append(
            _reason(
                "RED",
                "crashed",
                "The run left no metrics.json.",
                "metrics.json missing",
                "Re-run; inspect the run directory.",
            )
        )

    sandbox_failure = sandbox_error(pre or {}) or sandbox_error(post or {})
    if sandbox_failure:
        detail = sandbox_failure.get("trace") or sandbox_failure.get("message", "")
        reasons.append(
            _reason(
                "RED",
                "sandbox",
                "The container sandbox could not run the test suite.",
                detail.strip()[:1000],
                "Check Docker or Podman access and the configured image. For the default image, "
                "run docker build -f Dockerfile.sandbox -t mra-sandbox:py312 .",
            )
        )
    elif pre is not None and not is_green(pre):
        evidence = (
            f"test_report_pre.json: {pre.get('passed', 0)}/{pre.get('total', 0)} "
            f"passed, {pre.get('failed', 0)} failed, {pre.get('errors', 0)} errors"
        )
        if offline := needs_network(pre):
            evidence += (
                f"; {_listing(offline, 3)} need(s) the network, which the sandbox "
                "does not have (--network none)"
            )
        reasons.append(
            _reason(
                "RED",
                "precondition",
                "The pre-migration suite was not green, so the agent refused to migrate "
                "(NB-10: M2 is undefined without a green baseline)."
                + (" Nothing was edited." if refused else ""),
                evidence,
                "Make every baseline test pass before migrating; "
                "mock dependencies that need network access.",
            )
        )
    elif refused and refused.startswith("UnsafeRepoError"):
        reasons.append(
            _reason(
                "RED",
                "unsafe_symlink",
                "The repo links outside itself, so the run was refused; "
                "nothing was read or edited.",
                refused.splitlines()[0],
                "Replace each listed link with a real file inside the repo (or delete it), "
                "then re-run.",
            )
        )
    elif refused:
        reasons.append(
            _reason(
                "RED",
                "refused",
                "The run was refused before it started; nothing was edited.",
                refused.splitlines()[0],
                "Configure a local provider for every role (or unset MRA_PRIVACY), then re-run.",
            )
        )
    elif pre is None and not crash and metrics is not None:
        reasons.append(
            _reason(
                "RED",
                "precondition",
                "The saved run has no pre-migration test result.",
                "test_report_pre.json missing or unreadable",
                "Re-run to establish a passing baseline before evaluating the patch.",
            )
        )

    if metrics is not None and metrics.get("outcome") == "gave_up" and not sandbox_failure:
        reasons.append(
            _reason(
                "RED",
                "gave_up",
                "The agent stopped before completing a verified migration.",
                "metrics.json: outcome=gave_up",
                "Fix the blocked failures by hand; the timeline lists every attempt.",
            )
        )

    if post is None and not a.get("crash") and not refused:
        reasons.append(
            _reason(
                "RED",
                "suite_red",
                "There is no final test-suite result to judge the patch by.",
                "test_report.json missing or pre-migration only",
                "Re-run the migration; a run that never tested its result cannot pass.",
            )
        )
    baseline_total = (pre or {}).get("total")
    if post is not None and not sandbox_failure and not is_green(post, baseline_total):
        ids = [
            f"{f.get('nodeid', '?')} ({f.get('exc_type', '?')}"
            + (f": {f['message']}" if f.get("nodeid") == "<sandbox>" else "")
            + ")"
            for f in post.get("failures", [])
        ]
        reasons.append(
            _reason(
                "RED",
                "suite_red",
                "The final suite did not pass the full baseline test set.",
                f"test_report.json: {post.get('passed', 0)}/{post.get('total', 0)} passed; "
                f"baseline collected {baseline_total if baseline_total is not None else '?'}; "
                f"{post.get('failed', 0)} failed, {post.get('errors', 0)} errors"
                + (f" — {_listing(ids)}" if ids else ""),
                "Check why tests failed, were skipped, or changed collection, then rerun.",
            )
        )

    tampered = sorted({*a.get("tamper", []), *a.get("rejected_tamper", [])})
    if tampered:
        reasons.append(
            _reason(
                "RED",
                "tamper",
                "A change to the test oracle was detected (NB-4).",
                _listing(tampered),
                "Audit the patch and the CORRECT attempts; tests must not be edited.",
            )
        )

    check = a.get("apply_check")
    if check is not None and not check.get("ok"):
        reasons.append(
            _reason(
                "RED",
                "apply_check",
                "migration.patch does not apply to a fresh checkout.",
                f"git apply --check: {check.get('detail', '')}",
                "Regenerate the patch from the run's repo before using it.",
            )
        )

    if a.get("scanned_files") == 0 and not crash and not refused:
        reasons.append(
            _reason(
                "RED",
                "no_files_scanned",
                "No Python files were scanned, so the run checked nothing.",
                "verification.json inventory: 0 files",
                "Point --task-dir at a task whose old/ holds the Python sources, then re-run.",
            )
        )

    budget, tokens = a.get("token_budget"), (metrics or {}).get("m3_tokens", 0)
    if budget and tokens > budget:
        reasons.append(
            _reason(
                "RED",
                "token_budget",
                "The run spent more tokens than its budget.",
                f"{tokens} tokens > MRA_TOKEN_BUDGET={budget}",
                "Raise the budget deliberately or reduce LLM use (cheaper role chain).",
            )
        )
    limit, wall = a.get("run_timeout_s"), a.get("wall_clock_s") or 0
    if limit and wall > limit:
        reasons.append(
            _reason(
                "RED",
                "timeout",
                "The run took longer than its wall-clock limit.",
                f"{wall:.0f}s > MRA_RUN_TIMEOUT_SEC={limit}",
                "Investigate the slow step in the timeline; raise the limit only deliberately.",
            )
        )
    return reasons


def _yellow(a: dict[str, Any]) -> list[dict[str, str]]:
    reasons = []
    residual = a.get("residual") or {}
    left = [f"{s['file']}:{s['line']}" for s in residual.get("sites", [])]
    left += [f"{s['file']}:{s['line']} ({s['kind']})" for s in residual.get("skipped", [])]
    if left:
        reasons.append(
            _reason(
                "YELLOW",
                "residual",
                "Sites of the old API remain in the migrated tree.",
                f"{len(left)} site(s): {_listing(left)}",
                "Migrate the remaining sites by hand; star imports and bare references "
                "are skipped by design.",
            )
        )

    expected = a.get("expected_sites") or 0
    if a.get("scanned_files") and a.get("found_sites") == 0 and expected:
        reasons.append(
            _reason(
                "YELLOW",
                "nothing_to_migrate",
                "Nothing to migrate was found, but the ground truth expects call sites.",
                f"MAP found 0 sites in {a['scanned_files']} file(s); "
                f"ground_truth.json lists {expected}",
                "Check that the sites are reachable by the analyzer (paths, imports) "
                "before trusting this run.",
            )
        )

    metrics = a.get("metrics") or {}
    if expected and a.get("found_sites") != 0 and metrics.get("m1_recall", 100.0) < 100.0:
        reasons.append(
            _reason(
                "YELLOW",
                "recall",
                "Some required migration sites could not be confirmed.",
                f"M1 recall {metrics['m1_recall']:.1f}%",
                "Compare the patch with ground_truth.json and check each required replacement.",
            )
        )
    # Precision is 0/0 when nothing was edited (an already-migrated repo): undefined,
    # not "over-edited". Judged only when the agent actually changed something.
    if (
        a.get("has_ground_truth")
        and a.get("edited_files", 1)
        and metrics.get("m1_precision", 100.0) < 100.0
    ):
        reasons.append(
            _reason(
                "YELLOW",
                "precision",
                "Some edited sites could not be confirmed as correct and required.",
                f"M1 precision {metrics['m1_precision']:.1f}%",
                "Review the call-site replacements in the patch against ground_truth.json.",
            )
        )

    failed = [f"{c['file']}: {c['detail']}" for c in a.get("semantic", []) if not c["passed"]]
    if failed:
        reasons.append(
            _reason(
                "YELLOW",
                "semantic",
                "A semantic check failed.",
                _listing(failed, 3),
                "Inspect the named file: the code runs but may not mean what the target API means.",
            )
        )

    new = new_lint(a.get("lint") or {})
    if new:
        reasons.append(
            _reason(
                "YELLOW",
                "lint",
                "The migration introduced new ruff errors.",
                _listing([f"{f['code']} {f['file']}" for f in new], 4),
                "Run `ruff check` on the migrated tree and fix the new findings.",
            )
        )

    unparseable = residual.get("unparseable", [])
    if unparseable:
        reasons.append(
            _reason(
                "YELLOW",
                "unparseable",
                "Files were skipped because they could not be parsed.",
                _listing(unparseable),
                "Check those files by hand; the agent never saw them.",
            )
        )

    if "evidence" in a and not a.get("crash") and a.get("metrics") is not None:
        checks = {"inventory", "residual", "apply_check", "semantic", "coverage"}
        evidence = a["evidence"]
        missing = sorted(check for check in checks if evidence.get(check) is None)
        if "state.db" in (evidence.get("errors") or {}):
            missing.append("state.db")
        if None in (a["lint"].get("pre"), a["lint"].get("post")):
            missing.append("lint")
        if missing:
            reasons.append(
                _reason(
                    "YELLOW",
                    "verification_incomplete",
                    "Some verification checks could not finish.",
                    ", ".join(missing),
                    "Review the verification details and rerun to collect complete evidence.",
                )
            )
        rerun = evidence.get("coverage_report")
        post = a.get("post_report") or {}
        if rerun and is_green(post) and not is_green(rerun, post.get("total")):
            reasons.append(
                _reason(
                    "YELLOW",
                    "verification_rerun",
                    "The coverage rerun did not reproduce the passing test suite.",
                    f"Coverage rerun: {rerun.get('passed', 0)}/{rerun.get('total', 0)} passed; "
                    f"initial final suite: {post.get('passed', 0)} passed",
                    "Inspect the coverage test result and rerun before relying on the patch.",
                )
            )

    coverage = a.get("coverage") or {}
    if coverage.get("available"):
        cold = [
            f"{file}: 0/{len(c['changed'])} changed lines run"
            for file, c in sorted(coverage.get("files", {}).items())
            if c["changed"] and not set(c["changed"]) & set(c["executed"])
        ]
        if cold:
            reasons.append(
                _reason(
                    "YELLOW",
                    "unexecuted",
                    "An edited file's changes were not executed by any test.",
                    _listing(cold, 3),
                    "Add a test that exercises the change; a green suite that never runs it "
                    "is weak evidence.",
                )
            )
    elif coverage.get("files"):
        reasons.append(
            _reason(
                "YELLOW",
                "unexecuted",
                "Coverage of the edited files could not be measured.",
                coverage.get("error", "coverage.json missing"),
                "Fix the sandbox and re-run the migration, or check coverage by hand.",
            )
        )
    return reasons


def verdict(run_artifacts: dict[str, Any]) -> dict[str, Any]:
    """``{status, reasons}`` with RED > YELLOW > GREEN; see the module docstring."""
    red = _red(run_artifacts)
    yellow = [] if run_artifacts.get("refused") else _yellow(run_artifacts)
    status = "RED" if red else "YELLOW" if yellow else "GREEN"
    return {"status": status, "reasons": red + yellow}


def headline(result: dict[str, Any]) -> str:
    """The one-line reason under the banner."""
    if result["reasons"]:
        first = result["reasons"][0]["text"]
        more = len(result["reasons"]) - 1
        return first + (f" (+{more} more issue{'s' * (more > 1)})" if more else "")
    return "Suite green, no residual sites, every edited file exercised by a test."
