"""Turn paper.md into a two-column IEEE-style PDF. Run by scripts/build_paper.sh."""

from __future__ import annotations

import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path

import pypandoc
import typst

HERE = Path(__file__).resolve().parent
BUILD = HERE / "build"
#: Tables with at most this many characters per row fit one column; wider ones span the page.
COLUMN_CHARS = 58


def to_typst(markdown: str) -> str:
    return pypandoc.convert_text(
        markdown, "typst", format="markdown-citations", extra_args=["--wrap=none"]
    )


def column_widths(table: str) -> list[int]:
    """The longest cell of each column; an escaped pipe is not a separator."""
    rows = [[c.strip() for c in re.split(r"(?<!\\)\|", r)[1:-1]] for r in table.split("\n")]
    return [max(map(len, column)) for column in zip(rows[0], *rows[2:], strict=True)]


def tables(markdown: str) -> str:
    """Give each captioned pipe table a caption and content-sized columns."""

    def convert(match: re.Match[str]) -> str:
        caption, table = match.group(1), match.group(2).strip()
        widths = column_widths(table)
        scope = "column" if sum(widths) <= COLUMN_CHARS else "parent"
        size = 6 if table.count("\n") > 40 else 7.5
        sizes = ", ".join("1fr" if width > 40 else "auto" for width in widths)
        body = to_typst(table)
        body = body[body.index("table(") : body.rindex(")]") + 1].strip()
        body = re.sub(r"columns: .*?,\n", f"columns: ({sizes},),\n", body, count=1, flags=re.S)
        body = re.sub(r"\n\s*align: \(.*?\),(?=\n)", "", body, count=1)
        return (
            f'\n```{{=typst}}\n#figure(kind: table, scope: "{scope}", placement: auto, '
            f"caption: [{to_typst(caption).strip()}], text(size: {size}pt, {body}))\n```\n"
        )

    return re.sub(r"^\*Table \d+\. (.*?)\.\*\n\n((?:\|.*\n)+)", convert, markdown, flags=re.M)


def figures(markdown: str) -> str:
    def convert(match: re.Match[str]) -> str:
        caption, path = match.groups()
        svg = (HERE / path).read_text()
        w, h = map(float, re.search(r'viewBox="0 0 (\S+) (\S+)"', svg).groups())
        # Both figures span the page (7.25 in, see template.typ). The height is explicit
        # because Typst otherwise crops an image to the space left.
        width = 7.25
        size = f"width: {width}in, height: {width * h / w:.3f}in"
        return (
            f'\n```{{=typst}}\n#figure(scope: "parent", placement: auto, '
            f'caption: [{to_typst(caption).strip()}], image("/{path}", {size}))\n```\n'
        )

    return re.sub(r"^!\[Fig\. \d+\. (.*?)\]\((.*?)\)$", convert, markdown, flags=re.M)


def equations(markdown: str) -> str:
    """A column is too narrow for formulas side by side: put each one on its own line."""
    return re.sub(r"^\\qquad$", "$$\n\n$$", markdown, flags=re.M)


def main() -> None:
    source = (HERE / "paper.md").read_text()
    _, front, body = source.split("---\n", 2)
    meta = dict(re.findall(r'^(\w+): "(.*)"$', front, re.M))
    body = re.sub(r"<!--.*?-->", "", body, flags=re.S)
    body = re.sub(r"^---$", "", body, flags=re.M)
    abstract, body = body.split("# Abstract", 1)[1].split("# 1. Introduction", 1)
    body, references = ("# 1. Introduction" + body).split("# References", 1)
    stamp = int(os.getenv("SOURCE_DATE_EPOCH", datetime.now(UTC).timestamp()))
    day = datetime.fromtimestamp(stamp, UTC)
    text = lambda key: json.dumps(meta[key], ensure_ascii=False)  # noqa: E731
    document = f"""#import "/template.typ": paper, references
#show: paper.with(
  title: {text("title")}, author: {text("author")}, affiliation: {text("affiliation")},
  email: {text("email")}, date: "{day.day} {day:%B %Y}",
  abstract: [{to_typst(abstract)}],
)
{to_typst(equations(figures(tables(body))))}
#references[{to_typst(references)}]
"""
    BUILD.mkdir(exist_ok=True)
    (BUILD / "paper.typ").write_text(document)
    pdf, warnings = typst.compile_with_warnings(
        BUILD / "paper.typ", root=HERE, ignore_system_fonts=True, timestamp=stamp
    )
    for warning in warnings:
        print(f"typst: {warning.message}")
    (BUILD / "paper.pdf").write_bytes(pdf)
    print(f"{(BUILD / 'paper.pdf').relative_to(HERE.parents[1])}: {len(pdf):,} bytes")


if __name__ == "__main__":
    main()
