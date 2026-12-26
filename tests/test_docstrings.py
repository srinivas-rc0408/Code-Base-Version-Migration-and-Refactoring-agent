"""A migrated function's docstring must not go on saying it returns a naive datetime.

``gold/src`` is the reference: the agent may only edit package source, and gold's own
``tests/`` and package description differ from ``old/`` on purpose.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import pytest

from mra.analysis import analyze
from mra.benchmark.runner import codemod_corrector
from mra.codemods.datetime_utcnow import TARGET
from mra.nodes.edit_node import apply_codemod
from mra.report import run_with_report
from tests.test_report import needs_docker

TIER_A = Path(__file__).resolve().parents[1] / "corpus" / "tierA"
TASKS = sorted(p.name for p in TIER_A.glob("task*"))
STALE = '"""Return the current UTC time as a naive datetime."""'
SYNCED = '"""Return the current UTC time as a timezone-aware datetime."""'

#: sha256 of migration.patch as release v0.4.2 wrote it.
V042_PATCHES = {
    "task01_datetime": "8b29faf6230d9cce423571deac4a9a2d2cf7c23844b984465b6c088f5bbfb9d1",
    "task02_datetime_aliased": "25c8c867d2835743594df357bdf3c7e1e59cabaa24ba5da4df722e4e3f3567d1",
    "task03_half_migration": "ad40a23c01ca13f70f5a05d52dc9b1121bf5301473c1db8c37d6b8f860a50ea2",
    "task04_multimodule": "fa83cf950327d74074ce7d94713e40df2e1f1c5081705bd5758afcd745b75376",
    "task05_signature_break": "fd64304db8b43ef0127f6aaec8693d377af4d25f688f98b2cc54a2319bdf4ad3",
}


def _run(task: str, runs_dir: Path, run_id: str) -> dict[str, Any]:
    return run_with_report(
        TIER_A / task, run_id=run_id, runs_dir=runs_dir, corrector=codemod_corrector
    )


def _sources(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): p.read_text() for p in (root / "src").rglob("*.py")}


def _migrate(tmp_path: Path, source: str, file: str = "pkg/core.py") -> str:
    path = tmp_path / file
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source)
    apply_codemod(tmp_path, analyze(tmp_path, TARGET)["call_sites"])
    return path.read_text()


@needs_docker
@pytest.mark.parametrize("task", TASKS)
def test_final_source_tree_equals_gold(task: str, tmp_path: Path) -> None:
    """Byte for byte, but for one line: task04's pinned gold kept the stale sentence itself."""
    result = _run(task, tmp_path, "first")
    gold = _sources(TIER_A / task / "gold")
    if task == "task04_multimodule":
        assert gold["src/pkg/clock.py"].count(STALE) == 1
        gold["src/pkg/clock.py"] = gold["src/pkg/clock.py"].replace(STALE, SYNCED)
    assert _sources(result["out_dir"] / "repo") == gold

    model = result["model"]
    assert model["verdict"]["status"] == "GREEN"
    assert model["metrics"]["m1_recall"] == model["metrics"]["m1_precision"] == 100.0
    expected = 0 if task == "task05_signature_break" else 1
    assert [u["name"] for u in model["docstring_updates"]] == ["make_timestamp"] * expected
    assert (result["out_dir"] / "migration.patch").read_text().count("+    " + SYNCED) == expected


@needs_docker
@pytest.mark.parametrize("task", TASKS)
def test_switch_off_reproduces_the_v042_patch(
    task: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MRA_SYNC_DOCSTRINGS", "0")
    result = _run(task, tmp_path, "off")
    patch = (result["out_dir"] / "migration.patch").read_bytes()
    assert hashlib.sha256(patch).hexdigest() == V042_PATCHES[task]
    assert result["model"]["docstring_updates"] == []


@needs_docker
def test_running_twice_gives_an_identical_patch(tmp_path: Path) -> None:
    one, two = (_run("task03_half_migration", tmp_path, run_id) for run_id in ("one", "two"))
    assert (one["out_dir"] / "migration.patch").read_bytes() == (
        two["out_dir"] / "migration.patch"
    ).read_bytes()


def test_docstring_of_a_function_without_a_call_site_is_unchanged(tmp_path: Path) -> None:
    other = f"def epoch():\n    {STALE}\n    return datetime(1970, 1, 1)\n"
    source = f"from datetime import datetime\n\n\ndef now():\n    {STALE}\n"
    migrated = _migrate(tmp_path, source + f"    return datetime.utcnow()\n\n\n{other}")
    assert migrated.endswith(other)
    assert migrated.count(SYNCED) == 1


def test_a_test_file_docstring_is_never_changed(tmp_path: Path) -> None:
    source = f"from datetime import datetime\n\n\ndef now():\n    {STALE}\n"
    source += "    return datetime.utcnow()\n"
    assert _migrate(tmp_path, source, "tests/test_core.py") == source


@pytest.mark.parametrize(
    ("docstring", "body"),
    [
        ("Return a naive datetime.", "datetime.utcnow()\n    return parse(x)"),
        ("Return a naive datetime.", "if x:\n        return x\n    return datetime.utcnow()"),
        ("Return a naive datetime.", "yield 1\n    return datetime.utcnow()"),
        ("Now.\n\n    Unlike parse, which returns a naive datetime.", "return datetime.utcnow()"),
        ("Now. Mixing it with a naive datetime raises.", "return datetime.utcnow()"),
        ("Return the time, not a naive datetime.", "return datetime.utcnow()"),
        ("Now.\n\n    Args:\n        x: a naive datetime", "return datetime.utcnow()"),
        ("Return a non-naive datetime.", "return datetime.utcnow()"),
        ("Return a naive datetime" + " and so on" * 5, "return datetime.utcnow()"),
    ],
    ids=[
        "value-not-returned", "other-return", "generator", "contrast", "not-about-return",
        "negated", "argument", "non-naive", "line-too-long",
    ],
)  # fmt: skip
def test_wording_the_codemod_cannot_vouch_for_is_unchanged(
    tmp_path: Path, docstring: str, body: str
) -> None:
    literal = f'"""{docstring}"""'
    source = f"from datetime import datetime\n\n\ndef now(x):\n    {literal}\n    {body}\n"
    assert literal in _migrate(tmp_path, source)


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("'Naive UTC datetime, now.'", "'Timezone-aware UTC datetime, now.'"),
        (
            'r"""Now.\n\n    Returns:\n        naive UTC\n    """',
            'r"""Now.\n\n    Returns:\n        timezone-aware UTC\n    """',
        ),
    ],
)
def test_quotes_prefix_and_layout_survive(tmp_path: Path, before: str, after: str) -> None:
    source = "from datetime import datetime\n\n\nasync def now():\n    {}\n    return {}\n"
    migrated = _migrate(tmp_path, source.format(before, "datetime.utcnow()"))
    assert migrated == source.format(after, "datetime.now(timezone.utc)").replace(
        "import datetime\n", "import datetime, timezone\n"
    )
