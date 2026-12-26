"""End-to-end slice: analyse -> snapshot -> codemod -> verify -> recover -> score.

One task, one batch, no planner. Everything runs on a writable copy under
``runs/<run_id>/repo``; the corpus source is only ever read.

Two P3 seams sit on top of the P2 path, both optional so the deterministic
run is unchanged when they are unused:

* ``edit_only`` restricts EDIT to a subset of the flagged files. That is what
  batching does in P4, and it is how the half-migration recovery fixture is
  produced (``corpus/tierA/task03_half_migration``).
* ``corrector`` turns on the recovery loop: if the post-edit suite is red, the
  loop runs CORRECT/TEST until green or ``MAX_FIX_ATTEMPTS`` (FR-7, FR-9).

Outputs land in ``runs/<run_id>/`` (NFR-13):
``migration.patch``, ``metrics.json``, ``trajectory.json``, ``test_report.json``.
"""

from __future__ import annotations

import argparse
import json
import uuid
from collections.abc import Collection
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from mra.analysis import analyze, flat_sites
from mra.codemods.datetime_utcnow import TARGET
from mra.graph import PreconditionError, precondition_problem
from mra.metrics import imports, m2, source_tree
from mra.metrics.m1 import score_migration
from mra.metrics.m2 import comparable_counts
from mra.models import cost_usd, total_tokens
from mra.nodes.edit_node import apply_codemod
from mra.recovery import is_green, recover
from mra.sandbox import SandboxRunner, UnsafeRepoError, copy_repo, diff, snapshot
from mra.sandbox.workspace import prepare_run_dir, run_path
from mra.state import MigrationState, new_state


class Trajectory:
    """Append-only event log, the ``mra:trajectory_event`` shape (SRS §4.1)."""

    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    def record(self, node: str, action: str, **detail: Any) -> None:
        self.events.append(
            {
                "seq": len(self.events),
                "ts": datetime.now(UTC).isoformat(),
                "node": node,
                "action": action,
                "detail": detail,
            }
        )


def migrate_task(
    task_dir: Path | str,
    run_id: str | None = None,
    runs_dir: Path | str = "runs",
    target: str = TARGET,
    *,
    edit_only: Collection[str] | None = None,
    corrector: Any = None,
    state: MigrationState | None = None,
    max_attempts: int | None = None,
) -> dict[str, Any]:
    """Migrate a Tier-A task end to end and score it. Returns the run summary."""
    task_dir = Path(task_dir)
    task_id = task_dir.name
    run_id = run_id or uuid.uuid4().hex[:12]
    out_dir = run_path(runs_dir, run_id, task_dir)
    prepare_run_dir(out_dir)

    truth = json.loads((task_dir / "ground_truth.json").read_text())
    if state is None:
        state = new_state(
            run_id,
            str(out_dir / "repo"),
            {
                "task_id": task_id,
                "source_api": truth["source_api"],
                "target_api": truth["target_api"],
            },
        )
    trajectory = Trajectory()
    work = out_dir / "repo"
    copy_repo(task_dir / "old", work)

    # -- MAP ---------------------------------------------------------------
    analysis = analyze(work, target)
    sites = flat_sites(analysis["call_sites"])
    trajectory.record(
        "MAP",
        f"found {len(sites)} call site(s)",
        files=sorted(analysis["call_sites"]),
        target=target,
    )

    # -- TEST (pre) --------------------------------------------------------
    # NB-10: M2 is undefined unless the suite is green before we touch anything.
    runner = SandboxRunner(runs_dir=runs_dir)
    pre = runner.run(work, task_id=task_id, phase="pre", run_id=run_id, lint=False)
    (out_dir / "test_report_pre.json").write_text(json.dumps(pre, indent=2) + "\n")
    if problem := precondition_problem(pre):
        raise PreconditionError(problem)
    trajectory.record(
        "TEST",
        "pre-migration suite",
        total=pre["total"],
        passed=pre["passed"],
        failed=pre["failed"],
    )

    # -- EDIT --------------------------------------------------------------
    base_sha = snapshot(work, "pre-migration snapshot")
    trajectory.record("EDIT", "git snapshot before batch 0", sha=base_sha)
    batch = (
        analysis["call_sites"]
        if edit_only is None
        else {file: found for file, found in analysis["call_sites"].items() if file in edit_only}
    )
    if edit_only is not None:
        trajectory.record(
            "EDIT",
            f"batch restricted to {len(batch)} of {len(analysis['call_sites'])} flagged file(s)",
            files=sorted(batch),
        )
    changed = apply_codemod(work, batch)
    trajectory.record("EDIT", f"codemod applied to {len(changed)} file(s)", files=changed)

    # -- TEST (post) -------------------------------------------------------
    post = runner.run(work, task_id=task_id, phase="post", run_id=run_id)
    trajectory.record(
        "TEST",
        "post-migration suite",
        total=post["total"],
        passed=post["passed"],
        failed=post["failed"],
    )

    # -- CORRECT -----------------------------------------------------------
    recovery: dict[str, Any] | None = None
    green = is_green(post, pre["total"])
    if corrector is not None and not green:
        recovery = recover(
            work,
            post,
            runner=runner,
            corrector=corrector,
            task_id=task_id,
            trajectory=trajectory,
            run_id=run_id,
            max_attempts=max_attempts,
            baseline_total=pre["total"],
            fix_attempts=state.setdefault("fix_attempts", {}),
            context={
                "call_sites": analysis["call_sites"],
                "dep_graph": analysis["dep_graph"],
                "contract": state["contract"],
            },
        )
        post = recovery["report"]
        green = recovery["outcome"] == "success"
        # Files repaired during recovery count as migrated for M1, same as EDIT's.
        changed = sorted({*changed, *(f for c in recovery["corrections"] for f in c["changed"])})

    state["last_test_report"] = post
    # Against the pre-migration snapshot, not HEAD: recovery commits its own
    # rounds, so a HEAD-relative diff would report an empty migration.
    patch = diff(work, base_sha)
    (out_dir / "migration.patch").write_text(patch, errors="surrogateescape")

    # -- score -------------------------------------------------------------
    old, new = source_tree(task_dir / "old"), source_tree(work)
    m1_score = score_migration(task_dir / "old", work, old, new, sites, truth["call_sites"])
    m2_score = m2(t_total=pre["total"], t_post_pass=post["passed"])

    tokens = state["tokens"]
    metrics = {
        "task_id": task_id,
        "m1_recall": m1_score["recall"],
        "m1_precision": m1_score["precision"],
        "m2_pass_rate": m2_score["pass_rate"],
        "m2_regressions": m2_score["regressions"],
        # Zero for a purely deterministic run: codemods cost no tokens (rule 5).
        "m3_tokens": total_tokens(tokens),
        "m3_steps": len(trajectory.events),
        "m3_cost_usd": round(cost_usd(tokens), 6),
        "recovery_used": recovery is not None and recovery["rounds"] > 0,
        "outcome": "success" if green else "gave_up",
        "imports": imports(old, new, truth.get("expected_import_changes")),
    }
    (out_dir / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")
    (out_dir / "trajectory.json").write_text(json.dumps(trajectory.events, indent=2) + "\n")
    state["trajectory"] = trajectory.events
    state["done"] = green

    return {
        "state": state,
        "recovery": recovery,
        "run_id": run_id,
        "task_id": task_id,
        "out_dir": out_dir,
        "repo": work,
        "call_sites": analysis["call_sites"],
        "dep_graph": analysis["dep_graph"],
        "changed_files": changed,
        "pre_report": pre,
        "test_report": post,
        "patch": patch,
        "metrics": metrics,
        "trajectory": trajectory.events,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run one Tier-A migration task end to end.")
    parser.add_argument(
        "--task-dir", required=True, help="task directory holding old/, gold/ and ground_truth.json"
    )
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--runs-dir", default="runs")
    args = parser.parse_args(argv)

    try:
        result = migrate_task(args.task_dir, run_id=args.run_id, runs_dir=args.runs_dir)
    except (PreconditionError, UnsafeRepoError, OSError, ValueError) as exc:
        print(f"Migration refused: {exc}")
        return 2
    metrics = result["metrics"]
    print(f"{result['task_id']}  run {result['run_id']}  -> {metrics['outcome']}")
    print(f"  M1 recall {metrics['m1_recall']:.1f}%  precision {metrics['m1_precision']:.1f}%")
    if comparable_counts(result["pre_report"]["total"], result["test_report"]["total"]):
        print(
            f"  M2 pass rate {metrics['m2_pass_rate']:.1f}%  "
            f"regressions {metrics['m2_regressions']}"
        )
    else:
        print("  M2 unavailable (final suite differs from baseline)")
    print(f"  artifacts: {result['out_dir']}")
    return 0 if metrics["outcome"] == "success" else 1


if __name__ == "__main__":
    raise SystemExit(main())
