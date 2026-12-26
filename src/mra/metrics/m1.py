"""M1 — Migration Completeness.

Transcribed verbatim from ``docs/05_DATA_EVALUATION_PROTOCOL.md`` §2.4, which is
the scoring contract. Do not re-derive the formula here; if it changes, it
changes in the protocol first and this follows (golden rule 4).

Recall answers "did it find every required site?", precision answers "of what it
touched, how much was correct and necessary?". Completeness alone can be gamed
by editing everything, which is why both are reported.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from mra.analysis.call_sites import find_in_repo
from mra.codemods.datetime_utcnow import TARGET, UTCFROMTIMESTAMP

_REPLACEMENTS = {
    TARGET: "datetime.datetime.now",
    UTCFROMTIMESTAMP: "datetime.datetime.fromtimestamp",
}


def m1(agent_sites: set, correct_sites: set, ground_truth_sites: set):
    tp = len(correct_sites & ground_truth_sites)
    recall = 100 * tp / max(len(ground_truth_sites), 1)
    precision = 100 * tp / max(len(agent_sites), 1)
    f1 = 0 if (recall + precision) == 0 else 2 * recall * precision / (recall + precision)
    return {"recall": recall, "precision": precision, "f1": f1}


def score_migration(
    old_repo: Path,
    new_repo: Path,
    old_sources: dict[str, bytes],
    new_sources: dict[str, bytes],
    sites: Iterable[dict[str, Any]],
    expected: Iterable[dict[str, Any]],
) -> dict[str, float]:
    """Score site edits from the source diff and resolved replacement calls.

    A replacement must appear in the same changed block as its original call.
    A partial or ambiguous block gets no credit when its remaining original
    calls prevent individual attribution. Outcome semantics are verified separately.
    """

    def key(site: dict[str, Any]) -> tuple[str, int, int, str]:
        return site["file"], site["line"], site["col"], site["symbol"]

    original: dict[str, list[dict[str, Any]]] = {}
    for site in sites:
        file = site["file"]
        if file in old_sources and old_sources[file] != new_sources.get(file):
            original.setdefault(file, []).append(site)
    if not original:
        return m1(set(), set(), set(map(key, expected)))

    replacements = set(_REPLACEMENTS.values())
    before = find_in_repo(old_repo, replacements, [old_repo / file for file in original])
    after = find_in_repo(
        new_repo, {*_REPLACEMENTS, *replacements}, [new_repo / file for file in original]
    )
    edited, confirmed = set(), set()
    for file, calls in original.items():
        old_lines = old_sources[file].splitlines()
        new_lines = new_sources.get(file, b"").splitlines()
        for tag, old_start, old_end, new_start, new_end in SequenceMatcher(
            None, old_lines, new_lines, autojunk=False
        ).get_opcodes():
            if tag not in ("replace", "delete"):
                continue
            changed = [site for site in calls if old_start < site["line"] <= old_end]
            edited.update(map(key, changed))
            old_counts = Counter(
                site["symbol"]
                for site in before.get(file, [])
                if old_start < site["line"] <= old_end
            )
            new_counts = Counter(
                site["symbol"]
                for site in after.get(file, [])
                if new_start < site["line"] <= new_end
            )
            for symbol, count in Counter(site["symbol"] for site in changed).items():
                replacement = _REPLACEMENTS.get(symbol)
                if (
                    replacement
                    and not new_counts[symbol]
                    and (new_counts[replacement] - old_counts[replacement] == count)
                ):
                    confirmed.update(key(site) for site in changed if site["symbol"] == symbol)

    return m1(edited, confirmed, set(map(key, expected)))
