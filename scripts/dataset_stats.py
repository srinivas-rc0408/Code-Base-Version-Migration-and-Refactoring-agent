"""Count everything docs/DATASET.md states about the corpus; nothing there is typed by hand.

Rewrites the block between the STATS markers of docs/DATASET.md. Call sites come from each
``ground_truth.json``, import cycles from the agent's own dependency graph, and test counts
from running every suite in the Docker sandbox (so parametrized tests count as pytest counts
them). Gold states are run too, and scanned for calls left on the old API.

Usage: python scripts/dataset_stats.py [--check]    # --check: fail if the document is stale
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import networkx as nx

from mra.analysis import find_in_repo
from mra.analysis.dep_graph import build, python_files
from mra.codemods.datetime_utcnow import TARGETS
from mra.sandbox import SandboxRunner

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "DATASET.md"
BEGIN, END = "<!-- STATS:BEGIN (scripts/dataset_stats.py) -->", "<!-- STATS:END -->"


def tags(task: Path) -> str:
    """Whether the task's git tags still hold exactly the trees in this checkout."""
    number = task.name[:6]
    for state in ("old", "gold"):
        path = (task / state).relative_to(ROOT).as_posix()
        command = ["git", "-C", str(ROOT), "diff", "--quiet", f"{number}/{state}", "--", path]
        code = subprocess.run(command, capture_output=True).returncode
        if code:
            return "no tags" if code > 1 else f"{number}/{state} differs"
    return f"`{number}/old`, `{number}/gold` match"


def measure(task: Path) -> dict[str, Any]:
    old, gold = task / "old", task / "gold"
    files = python_files(old)
    tests = [f for f in files if "tests" in f.relative_to(old).parts]
    truth = json.loads((task / "ground_truth.json").read_text())
    graph = build(old)
    row = {
        "name": task.name,
        "source": len(files) - len(tests),
        "test_files": len(tests),
        "sites": len(truth["call_sites"]),
        "site_files": len({s["file"] for s in truth["call_sites"]}),
        "cycle": any(len(c) > 1 for c in nx.strongly_connected_components(graph)),
    }
    with tempfile.TemporaryDirectory() as tmp:
        runner = SandboxRunner(runs_dir=tmp)
        for state, repo in (("old", old), ("gold", gold)):
            if (repo / "tests").is_dir():
                report = runner.run(repo, task_id=task.name, phase="pre", run_id=state, lint=False)
                row[state] = (report["passed"], report["total"])
                row[f"{state}_left"] = sum(map(len, find_in_repo(repo, TARGETS).values()))
    return row


def table(header: str, rows: list[str]) -> list[str]:
    return [header, "|" + "---|" * (header.count("|") - 1), *rows, ""]


def render() -> str:
    tier_a = sorted((ROOT / "corpus/tierA").glob("task*"))
    blind = sorted((ROOT / "corpus/blind").glob("task*"))
    edge = sorted(p.parent for p in (ROOT / "corpus/edge").glob("*/case.json"))
    with ThreadPoolExecutor(8) as pool:
        everything = tier_a + blind + edge
        stats = dict(zip(everything, pool.map(measure, everything), strict=True))
    out = ["### Summary", ""]
    groups = (("Tier A", tier_a), ("Blind held-out", blind), ("Edge suite", edge))
    summary = []
    for name, tasks in (*groups, ("**Total**", tier_a + blind + edge)):
        rows = [stats[t] for t in tasks]
        total = lambda key, rows=rows: sum(r[key] for r in rows)  # noqa: E731
        summary.append(
            f"| {name} | {len(rows)} | {total('source')} | {total('test_files')} | "
            f"{total('sites')} | {sum(r['old'][1] for r in rows)} | "
            f"{sum(r['cycle'] for r in rows)} |"
        )
    out += table(
        "| Group | Repositories | Source files | Test files | Call sites | Tests "
        "| With an import cycle |",
        summary,
    )
    out += ["### Tier A and blind tasks", ""]
    out += table(
        "| Task | Source files | Test files | Call sites (files) | Import cycle "
        "| Tests passing, `old/` | Tests passing, `gold/` | Old-API calls left in `gold/` "
        "| Git tags |",
        [
            f"| `{r['name']}` | {r['source']} | {r['test_files']} | {r['sites']} "
            f"({r['site_files']}) | {'yes' if r['cycle'] else 'no'} | "
            f"{r['old'][0]}/{r['old'][1]} | {r['gold'][0]}/{r['gold'][1]} | "
            f"{r['gold_left']} | {tags(t)} |"
            for t in tier_a + blind
            for r in [stats[t]]
        ],
    )
    out += [f"### Edge suite ({len(edge)} cases)", ""]
    rows = []
    for t in edge:
        r, case = stats[t], json.loads((t / "case.json").read_text())
        what = case["note"] or t.name.replace("_", " ")
        rows.append(
            f"| `{t.name}` | {case['category']} | {what} | {case['expect']} | {r['source']} | "
            f"{r['test_files']} | {r['sites']} | {r['old'][0]}/{r['old'][1]} | "
            f"{'yes' if r['cycle'] else 'no'} |"
        )
    out += table(
        "| Case | Category | What it tests | Expected verdict | Source files | Test files "
        "| Call sites | Tests passing, `old/` | Import cycle |",
        rows,
    )
    return "\n".join(out)


def main() -> int:
    text = DOC.read_text()
    head, rest = text.split(BEGIN)
    fresh = f"{head}{BEGIN}\n\n{render()}\n{END}{rest.split(END)[1]}"
    if "--check" in sys.argv[1:]:
        print("docs/DATASET.md is current" if fresh == text else "docs/DATASET.md is stale")
        return int(fresh != text)
    DOC.write_text(fresh)
    print(f"wrote {DOC.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
