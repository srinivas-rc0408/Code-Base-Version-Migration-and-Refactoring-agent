# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions follow
[Semantic Versioning](https://semver.org/). The bugs are described in [BUGS.md](BUGS.md).

## [0.4.3] - 2026-12-26

Readable results: the old and new code side by side, and a guide to run everything. No published
result changed.

### Added

- Each run writes `side_by_side.html`, `BEFORE_AFTER.md`, `before/` and `after/`, which show the old
  and the new code of every changed file. `mra show RUN [--open]` prints the result and opens the page.
- `mra run --repo DIR --contract FILE` migrates any repository without a corpus-style task directory.
- [Run guide](docs/RUN_GUIDE.md): setup, demo, checks, benchmark, your own repository, troubleshooting.
- `scripts/check_report.py RUN_DIR` checks the PDF report against the run's JSON files.

### Changed

- The PDF report embeds all its fonts (Liberation Sans and Mono, same widths as before), so it looks
  the same in every reader.
- Docstring lines no longer count as changed lines that no test executed.

### Fixed

- A migrated function no longer keeps a docstring saying it returns a naive datetime. The change is
  in the patch, in `report.json` (`docstring_updates`) and in the PDF, and is not counted in M1.
  `MRA_SYNC_DOCSTRINGS=0` restores the v0.4.2 output byte for byte.

## [0.4.2] - 2026-12-26

A privacy fix release, with a complete draft of the paper. No published figure changed.

### Security

- **A call to a local model could leave the machine** through `HTTP_PROXY`/`ALL_PROXY` or a
  redirect, even under `MRA_PRIVACY=local-only`, with unredacted code in it. Local providers are now
  called directly (BUG-22).

### Fixed

- `MRA_PRIVACY=local-only` wins over a key in `.env` in the benchmark and edge runners: live rows
  are skipped and `--live` refuses to start. Before, the benchmark crashed; no prompt was sent
  (BUG-21).

### Changed

- `python -m mra.benchmark` runs the published matrix by default. Ablations E and F need
  `--configs`. The offline command is now `MRA_PRIVACY=local-only python -m mra.benchmark`.
- The offline benchmark, ablations E and F, and the edge suite were re-run on this version.

### Added

- The paper is a complete draft: Related Work, Conclusion, 19 checked references and two figures.
  `scripts/build_paper.sh` builds the PDF.
- The README and the SRS (NB-10) say why a repository with skipped or xfailed tests is refused, and
  what to do about it.

## [0.4.1] - 2026-12-26

A bug-fix release. All 20 bugs found by the v0.3.0 bug hunt are now fixed.

### Fixed

- **Codemod:** a `datetime` class reached through another module of the repo is migrated correctly
  (BUG-01); an existing name `timezone` is never overwritten (BUG-02); links that leave the repo
  are not followed or written through (BUG-15); comments stay beside the code they describe.
- **Recovery:** a model reply that is not valid Python costs one attempt instead of ending the run
  (BUG-03); a patch that removes one old-API call and adds another is rejected (BUG-06).
- **Verdict and scoring:** a sandbox that cannot start is reported as such, not as failing tests
  (BUG-08); M1 counts a call site only when a correct replacement is found in its place; a run is
  green only if every test of the original suite was collected and passed again; missing or damaged
  evidence gives YELLOW or RED, never GREEN.
- **Report:** secrets in diff excerpts are redacted (BUG-13); Cyrillic and Chinese file names are
  shown in the PDF (BUG-16); the start time has the right time-zone label (BUG-20); a report that
  cannot fit in 14 pages falls back to a one-page summary.
- **Command line:** an output folder that cannot be written gives a one-line error (BUG-14).

### Changed

- A repository whose original suite has a skipped or xfailed test is refused (RED) before any edit.
- `python -m mra.run` refuses a run ID whose folder already holds files, and no run may write inside
  its input repository.
- The offline benchmark, ablations E and F, and the edge suite were re-run on this version.

### Added

- `docs/DATASET.md` and `scripts/dataset_stats.py`: the corpus description, with generated counts.
- `pytest-cov` as a development dependency, and this changelog.

## [0.4.0] - 2026-10-29

### Fixed

- Ten bugs from the hunt, including all 8 of critical or high severity: BUG-04, 05, 07, 09, 10, 11,
  12, 17, 18 and 19.

### Changed

- The default test run is parallel (`pytest-xdist`); Docker-heavy tests moved to `pytest -m slow`.

## [0.3.0] - 2026-10-06

### Added

- Consequence repair: recovery can fix a break in a file that holds no old-API call.
- A guard that rejects patches which undo the migration.

Earlier versions are recorded in the git history only.

[0.4.3]: https://github.com/srinivas-rc0408/Code-Base-Version-Migration-and-Refactoring-agent/releases/tag/v0.4.3
[0.4.2]: https://github.com/srinivas-rc0408/Code-Base-Version-Migration-and-Refactoring-agent/releases/tag/v0.4.2
[0.4.1]: https://github.com/srinivas-rc0408/Code-Base-Version-Migration-and-Refactoring-agent/releases/tag/v0.4.1
[0.4.0]: https://github.com/srinivas-rc0408/Code-Base-Version-Migration-and-Refactoring-agent/releases/tag/v0.4.0
