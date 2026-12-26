"""Check that a run's PDF report says what its JSON files say.

Usage: python scripts/check_report.py RUN_DIR

Reads the newest PDF in RUN_DIR and compares it with report.json, trajectory.json and
metrics.json. Prints one line per field and exits 1 if any field does not match.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

from pypdf import PdfReader

MAX_PAGES = 14


def squeeze(text: object) -> str:
    """Without white space: the PDF wraps lines, and a wrap is not a difference."""
    return "".join(str(text).split())


def stamp(iso: str, zone: str | None) -> str:
    when = datetime.fromisoformat(iso)
    return f"{when:%Y-%m-%d %H:%M:%S} {zone or when.tzname()} ({when.isoformat()[19:]})"


def fonts_not_embedded(reader: PdfReader) -> list[str]:
    missing = set()
    for page in reader.pages:
        for font in (page.get("/Resources", {}).get("/Font") or {}).values():
            font = font.get_object()
            for part in font.get("/DescendantFonts", [font]):
                descriptor = part.get_object().get("/FontDescriptor")
                files = ("/FontFile", "/FontFile2", "/FontFile3")
                if descriptor is None or not any(f in descriptor.get_object() for f in files):
                    missing.add(str(font.get("/BaseFont")))
    return sorted(missing)


def check(run_dir: Path) -> list[tuple[str, bool, str]]:
    """``(field, matches, what was compared)`` for every field."""
    model = json.loads((run_dir / "report.json").read_text())
    trajectory_file, metrics_file = run_dir / "trajectory.json", run_dir / "metrics.json"
    trajectory = json.loads(trajectory_file.read_text()) if trajectory_file.is_file() else []
    pdfs = sorted(run_dir.glob("*_MigrationReport_v*.pdf"), key=lambda p: p.stat().st_mtime)
    if not pdfs:
        return [("PDF", False, "no report PDF in the run directory")]
    reader = PdfReader(pdfs[-1])
    text = squeeze("".join(page.extract_text() for page in reader.pages))
    first_page = squeeze(reader.pages[0].extract_text())
    meta, m, cuts = model["meta"], model["metrics"], model["pdf"]["truncation"]
    out: list[tuple[str, bool, str]] = []

    def shows(field: str, *wanted: str, where: str = text) -> None:
        out.append((field, all(squeeze(w) in where for w in wanted), "; ".join(wanted)))

    status = model["verdict"]["status"]
    others = [s for s in ("GREEN", "YELLOW", "RED") if s != status]
    out.append(
        (
            "verdict",
            f"✓{status}" in first_page or f"✕{status}" in first_page or f"!{status}" in first_page
            if not any(o in first_page for o in others)
            else False,
            status,
        )
    )
    shows("run ID", f"Run id {meta['run_id']}", where=first_page)
    shows("start time and zone", f"Run started {stamp(meta['started_at'], None)}", where=first_page)
    shows(
        "end time and zone",
        f"Run completed {stamp(meta['completed_at'], meta['completed_tz'])}",
        where=first_page,
    )
    if m:
        out.append(
            ("metrics.json", json.loads(metrics_file.read_text()) == m, "equal to report.json")
        )
        shows(
            "M1",
            f"M1 recall / precision {m['m1_recall']:.1f}% / {m['m1_precision']:.1f}%",
            where=first_page,
        )
        shows(
            "M2",
            f"M2 pass rate / regressions {m['m2_pass_rate']:.1f}% / {m['m2_regressions']}",
            where=first_page,
        )
        shows(
            "M3",
            f"M3 tokens / steps / cost {m['m3_tokens']:,} / {m['m3_steps']} / "
            f"${m['m3_cost_usd']:.4f}",
            where=first_page,
        )

    # report.json against trajectory.json: same steps, same nodes, same order.
    rows = [r for r in model["timeline"] if r["step"] != "pre"]
    events = [(str(e["seq"]), e["node"]) for e in trajectory]
    same = [(r["step"], r["node"]) for r in rows] == events and all(
        r["text"].startswith(e["action"]) for r, e in zip(rows, trajectory, strict=False)
    )
    out.append(("timeline in trajectory.json", same, f"{len(events)} step(s)"))
    # The PDF against report.json: each row found after the one before it.
    shown = model["timeline"][: cuts.get("timeline", len(model["timeline"]))]
    position, lost = text.find("Executiontimeline"), None
    for row in shown:
        found = text.find(squeeze(f"{row['step']}{row['node']}{row['text']}"), max(position, 0))
        if position < 0 or found < 0:
            lost = row
            break
        position = found + 1
    out.append(
        (
            "timeline steps and order",
            lost is None,
            f"{len(shown)} row(s)" if lost is None else f"step {lost['step']} missing or misplaced",
        )
    )

    changes = model["changes"][: cuts.get("change_rows", len(model["changes"]))]
    shows(
        "changed files",
        f"({len(model['changes'])} file(s), ",
        *(f"{c['file']}+{c['added']}–{c['removed']}{c['sites']}" for c in changes),
    )
    updates = model["docstring_updates"]
    if model["changes"]:
        shows(
            "docstring updates",
            f"Docstrings updated: {len(updates)}",
            *(f"{u['name']} in {u['file']}" for u in updates[:5]),
        )
    pages = len(reader.pages)
    out.append(
        ("page count", pages == model["pdf"]["pages"] and pages <= MAX_PAGES, f"{pages} page(s)")
    )
    missing = fonts_not_embedded(reader)
    out.append(("fonts embedded", not missing, ", ".join(missing) or "all"))
    return out


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__.strip())
        return 2
    results = check(Path(sys.argv[1]))
    for field, ok, detail in results:
        print(f"{'ok  ' if ok else 'FAIL'}  {field}: {detail}")
    bad = [field for field, ok, _ in results if not ok]
    print(f"MISMATCH: {', '.join(bad)}" if bad else f"PDF matches the run: {len(results)} fields")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
