"""The old and the new code of a run, for a person to read.

``before/`` and ``after/`` hold every file the run changed, ``side_by_side.html`` and
``BEFORE_AFTER.md`` show them. The page is one file with no script and no link to the
network, so it opens anywhere. Secret-shaped strings are masked, as in the PDF, because
people share these files; a file without one is copied byte for byte.
"""

from __future__ import annotations

import difflib
import shutil
from html import escape
from pathlib import Path
from typing import Any

from mra.metrics.m2 import comparable_counts
from mra.models.privacy import redact_secrets

#: ponytail: past this many lines HtmlDiff gets slow and a page unreadable, so a longer
#: file shows only its changes with ten lines around each.
WHOLE_FILE_LINES = 400

STYLE = """
:root { color-scheme: light; }
body { margin: 0; padding: 24px; background: #fff; color: #1f2328;
       font: 15px/1.5 system-ui, "Segoe UI", "Noto Sans", sans-serif; }
h1 { margin: 0 0 12px; font-size: 22px; }
h2 { margin: 32px 0 8px; font: 600 15px ui-monospace, "DejaVu Sans Mono", monospace; }
dl { display: flex; flex-wrap: wrap; gap: 8px 32px; margin: 0; padding: 12px 16px;
     border: 1px solid #d1d9e0; border-radius: 6px; }
dt { color: #59636e; font-size: 13px; }
dd { margin: 0; font-weight: 600; }
.GREEN { color: #1a7f37; } .YELLOW { color: #9a6700; } .RED { color: #cf222e; }
.scroll { overflow-x: auto; border: 1px solid #d1d9e0; border-radius: 6px; }
table.diff { width: 100%; border-collapse: collapse; font: 13px/1.5 ui-monospace,
             "DejaVu Sans Mono", monospace; }
table.diff th { padding: 6px 8px; text-align: left; background: #f6f8fa; }
table.diff td { padding: 0 6px; vertical-align: top; }
td.diff_header { width: 1%; color: #59636e; text-align: right; background: #f6f8fa; }
.diff_next, colgroup { display: none; }
.diff_add { background: #aceebb; } .diff_chg { background: #ffe58f; }
.diff_sub { background: #ffcecb; }
"""


def copy_changed(base: Path, repo: Path, files: list[str], out_dir: Path) -> None:
    """``before/`` and ``after/``: a copy of each changed file, and of nothing else."""
    for name, root in (("before", base), ("after", repo)):
        shutil.rmtree(out_dir / name, ignore_errors=True)
        (out_dir / name).mkdir()
        for file in files:
            source = root / file
            if source.is_file() and not source.is_symlink():
                target = out_dir / name / file
                target.parent.mkdir(parents=True, exist_ok=True)
                data = source.read_bytes()
                text, masked = redact_secrets(data.decode("utf-8", "surrogateescape"))
                target.write_bytes(text.encode("utf-8", "surrogateescape") if masked else data)


def facts(model: dict[str, Any]) -> list[tuple[str, str]]:
    """The header both views share, read from the report model."""
    meta, m, checks = model["meta"], model["metrics"], model["verification"]
    comparable = m and comparable_counts(checks["pre"]["total"], checks["post"]["total"])
    return [
        ("Task", str(meta.get("task_id"))),
        ("Run ID", str(meta.get("run_id"))),
        ("Verdict", model["verdict"]["status"]),
        (
            "M1 recall / precision",
            f"{m['m1_recall']:.1f}% / {m['m1_precision']:.1f}%" if m else "not measured",
        ),
        (
            "M2 pass rate",
            f"{m['m2_pass_rate']:.1f}% ({m['m2_regressions']} regressions)"
            if comparable
            else "not measured",
        ),
        ("Files changed", str(len(model["changes"]))),
        ("Docstring updates", str(len(model.get("docstring_updates") or []))),
    ]


def _lines(path: Path) -> list[str]:
    if not path.is_file():
        return []
    return path.read_bytes().decode("utf-8", "replace").splitlines()


def write_views(out_dir: Path, model: dict[str, Any]) -> None:
    """``side_by_side.html`` and ``BEFORE_AFTER.md`` from the copies in ``out_dir``."""
    if not (out_dir / "before").is_dir():
        return  # a run recorded before these copies existed
    header, status = facts(model), model["verdict"]["status"]
    sections, blocks = [], []
    for file in (change["file"] for change in model["changes"]):
        old, new = _lines(out_dir / "before" / file), _lines(out_dir / "after" / file)
        table = difflib.HtmlDiff(tabsize=4, wrapcolumn=88).make_table(
            old,
            new,
            "Before (old code)",
            "After (new code)",
            context=max(len(old), len(new)) > WHOLE_FILE_LINES,
            numlines=10,
        )
        sections.append(f'<h2>{escape(file)}</h2>\n<div class="scroll">{table}</div>')
        diff = "\n".join(
            difflib.unified_diff(old, new, f"before/{file}", f"after/{file}", lineterm="")
        )
        # The fence must be longer than any run of backticks in the code it holds.
        fence = "`" * 3
        while fence in diff:
            fence += "`"
        blocks.append(f"## {file}\n\n{fence}diff\n{diff}\n{fence}\n")
    nothing = "This run changed no file."
    title = f"Before and after: {model['meta'].get('task_id')}"
    items = "\n".join(
        f"<div><dt>{escape(k)}</dt><dd{f' class={status}' if k == 'Verdict' else ''}>"
        f"{escape(v)}</dd></div>"
        for k, v in header
    )
    (out_dir / "side_by_side.html").write_text(
        f'<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        f'<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{escape(title)}</title>\n<style>{STYLE}</style>\n</head>\n<body>\n"
        f"<h1>{escape(title)}</h1>\n<dl>\n{items}\n</dl>\n"
        + ("\n".join(sections) or f"<p>{nothing}</p>")
        + "\n</body>\n</html>\n"
    )
    (out_dir / "BEFORE_AFTER.md").write_text(
        f"# {title}\n\n"
        + "\n".join(f"- **{k}:** {v}" for k, v in header)
        + "\n\n"
        + ("\n".join(blocks) or f"{nothing}\n")
    )
