"""M2 — Post-Migration Test Pass Rate.

Transcribed verbatim from ``docs/05_DATA_EVALUATION_PROTOCOL.md`` §2.4. The
precondition is that the suite is green before migration (NB-10); without it
M2 is undefined, which is why the runner tests the tree before editing it.
"""

from __future__ import annotations


def comparable_counts(baseline: int | None, final: int | None) -> bool:
    """Whether a baseline-relative pass rate can be shown for these reports."""
    return baseline is not None and baseline > 0 and final == baseline


def m2(t_total: int, t_post_pass: int):
    # Extra collected cases cannot count as baseline tests. The verdict reports
    # changed collection separately and the presentation suppresses the comparison.
    passed = min(t_post_pass, t_total)
    return {"pass_rate": 100 * passed / max(t_total, 1), "regressions": t_total - passed}
