#!/usr/bin/env bash
# Build docs/paper/build/paper.pdf from paper.md. Needs only uv: the pinned tools below come
# from PyPI, without sudo, and are not installed into the project's environment.
# The PDF carries today's date; set SOURCE_DATE_EPOCH to rebuild an earlier one byte for byte.
set -euo pipefail
cd "$(dirname "$0")/.."
run() {
    uv run --quiet --no-project --python 3.12 --with matplotlib==3.11.2 \
        --with pypandoc_binary==1.17 --with typst==0.15.2 python "$@"
}
run docs/paper/make_figures.py
run docs/paper/build_paper.py
