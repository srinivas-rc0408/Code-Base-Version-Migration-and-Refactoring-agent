"""The before/after view, ``mra show``, the PDF checker and ``mra run --repo``."""

from __future__ import annotations

import importlib.util
import json
import re
import shutil
import webbrowser
from pathlib import Path
from typing import Any

import pytest

from mra import cli
from mra.benchmark.runner import codemod_corrector
from mra.report import run_with_report
from tests.test_report import needs_docker

ROOT = Path(__file__).resolve().parents[1]
TASK = ROOT / "corpus" / "tierA" / "task03_half_migration"
CHANGED = ["src/pkg/audit.py", "src/pkg/core.py", "src/pkg/report.py"]

_spec = importlib.util.spec_from_file_location("check_report", ROOT / "scripts/check_report.py")
check_report = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_report)


@pytest.fixture(scope="module")
def task03(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    return run_with_report(
        TASK, run_id="ba", runs_dir=tmp_path_factory.mktemp("runs"), corrector=codemod_corrector
    )


def _files(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


@needs_docker
def test_before_and_after_hold_exactly_the_changed_files(task03: dict[str, Any]) -> None:
    out = task03["out_dir"]
    assert _files(out / "before") == {f: (TASK / "old" / f).read_bytes() for f in CHANGED}
    assert _files(out / "after") == {f: (out / "repo" / f).read_bytes() for f in CHANGED}


@needs_docker
def test_side_by_side_page_is_self_contained_and_has_the_header(task03: dict[str, Any]) -> None:
    page = (task03["out_dir"] / "side_by_side.html").read_text()
    assert not re.findall(r"https?:|//\w|\bsrc=|@import|url\(|<script|<link", page)
    assert [f for f in CHANGED if f"<h2>{f}</h2>" in page] == CHANGED
    header = dict(re.findall(r"<dt>(.*?)</dt><dd[^>]*>(.*?)</dd>", page))
    assert header == {
        "Task": "task03_half_migration",
        "Run ID": "ba",
        "Verdict": "GREEN",
        "M1 recall / precision": "100.0% / 100.0%",
        "M2 pass rate": "100.0% (0 regressions)",
        "Files changed": "3",
        "Docstring updates": "1",
    }


@needs_docker
def test_markdown_view_shows_old_and_new_lines(task03: dict[str, Any]) -> None:
    text = (task03["out_dir"] / "BEFORE_AFTER.md").read_text()
    assert "-    return datetime.utcnow()\n+    " in text
    assert '+    """Return the current UTC time as a timezone-aware datetime."""' in text


@needs_docker
def test_docstring_line_is_not_counted_as_an_untested_line(task03: dict[str, Any]) -> None:
    core = task03["model"]["verification"]["coverage"]["src/pkg/core.py"]
    assert core["changed"] == core["executed"] == [3, 8]


@needs_docker
def test_show_prints_the_run_and_opens_the_page(
    task03: dict[str, Any], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    out, opened = task03["out_dir"], []
    monkeypatch.setattr(webbrowser, "open", lambda url: opened.append(url) or True)
    assert cli.main(["show", "ba", "--runs-dir", str(out.parent)]) == 0
    by_id = capsys.readouterr().out
    assert not opened
    assert cli.main(["show", str(out), "--open"]) == 0
    assert capsys.readouterr().out == by_id
    page = out / "side_by_side.html"
    assert opened == [page.as_uri()]
    assert all(text in by_id for text in ("GREEN", "src/pkg/core.py  +3 -3", str(page)))


def test_show_reports_an_unknown_run(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    assert cli.main(["show", "nope", "--runs-dir", str(tmp_path)]) == 2
    assert "cannot show run 'nope'" in capsys.readouterr().out


@needs_docker
def test_pdf_checker_accepts_a_fresh_run(task03: dict[str, Any]) -> None:
    results = check_report.check(task03["out_dir"])
    assert [field for field, ok, _ in results if not ok] == []
    assert len(results) == 14


def _edit(path: Path, change: Any) -> None:
    data = json.loads(path.read_text())
    change(data)
    path.write_text(json.dumps(data))


@needs_docker
@pytest.mark.parametrize(
    ("file", "change", "field"),
    [
        ("report.json", lambda d: d["verdict"].update(status="RED"), "verdict"),
        ("report.json", lambda d: d["meta"].update(run_id="other"), "run ID"),
        ("report.json", lambda d: d["meta"].update(completed_tz="UTC"), "end time and zone"),
        ("metrics.json", lambda d: d.update(m1_recall=50.0), "metrics.json"),
        ("report.json", lambda d: d["metrics"].update(m2_regressions=1), "M2"),
        ("report.json", lambda d: d["changes"][0].update(added=9), "changed files"),
        ("report.json", lambda d: d["docstring_updates"].clear(), "docstring updates"),
        ("report.json", lambda d: d["pdf"].update(pages=4), "page count"),
        ("trajectory.json", lambda d: d.reverse(), "timeline in trajectory.json"),
        ("report.json", lambda d: d["timeline"].reverse(), "timeline steps and order"),
    ],
)
def test_pdf_checker_names_the_field_that_is_wrong(
    task03: dict[str, Any], tmp_path: Path, file: str, change: Any, field: str
) -> None:
    copy = tmp_path / "run"
    copy.mkdir()
    for path in task03["out_dir"].iterdir():
        if path.is_file():
            shutil.copy2(path, copy)
    _edit(copy / file, change)
    assert field in [name for name, ok, _ in check_report.check(copy) if not ok]


@needs_docker
def test_repo_and_contract_give_the_same_patch_and_leave_the_repo_alone(
    task03: dict[str, Any], tmp_path: Path
) -> None:
    repo = tmp_path / "my_project"
    shutil.copytree(TASK / "old", repo)
    before = _files(repo)
    contract = ["--contract", str(TASK / "ground_truth.json")]
    args = ["run", "--repo", str(repo), *contract, "--run-id", "mine"]
    assert cli.main([*args, "--runs-dir", str(tmp_path / "runs")]) == 0
    assert _files(repo) == before
    mine, reference = tmp_path / "runs" / "mine", task03["out_dir"]
    assert (mine / "migration.patch").read_bytes() == (reference / "migration.patch").read_bytes()
    assert json.loads((mine / "report.json").read_text())["meta"]["repo_name"] == "my_project"


@needs_docker
def test_a_refused_run_can_be_shown_and_checked(
    tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    repo = tmp_path / "skips"
    shutil.copytree(TASK / "old", repo)
    skipped = "import pytest\n\n\n@pytest.mark.skip\ndef test_later():\n    pass\n"
    (repo / "tests" / "test_later.py").write_text(skipped)
    runs = ["--runs-dir", str(tmp_path / "runs")]
    contract = str(TASK / "ground_truth.json")
    args = ["run", "--repo", str(repo), "--contract", contract, "--run-id", "no", *runs]
    assert cli.main(args) == 2
    capsys.readouterr()
    assert cli.main(["show", "no", *runs]) == 0
    shown = capsys.readouterr().out
    assert "No file was changed." in shown and "suite was not green" in shown
    results = check_report.check(tmp_path / "runs" / "no")
    assert [field for field, ok, _ in results if not ok] == []


@pytest.mark.parametrize(
    ("contract", "runs", "message"),
    [
        ({"source_api": "datetime.utcnow"}, "runs", "has no target_api, call_sites"),
        ({"source_api": "os.popen", "target_api": "x", "call_sites": []}, "runs", "only"),
        (
            {"source_api": "datetime.utcnow", "target_api": "x", "call_sites": []},
            "repo/runs",
            "inside the repository",
        ),
    ],
)
def test_repo_run_refuses_a_bad_contract_or_runs_directory(
    tmp_path: Path, capsys: pytest.CaptureFixture, contract: dict, runs: str, message: str
) -> None:
    (tmp_path / "repo").mkdir()
    (tmp_path / "c.json").write_text(json.dumps(contract))
    args = ["run", "--repo", str(tmp_path / "repo"), "--contract", str(tmp_path / "c.json")]
    assert cli.main([*args, "--runs-dir", str(tmp_path / runs)]) == 2
    assert message in capsys.readouterr().out
    assert not (tmp_path / runs).exists()
