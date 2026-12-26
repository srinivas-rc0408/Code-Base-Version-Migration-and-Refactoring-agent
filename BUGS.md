# BUGS — v0.3.0 bug hunt and follow-up checks, fixed in v0.4.0 to v0.4.2

**Status: 22 found, 22 fixed, 0 open** (10 fixed in v0.4.0, 10 in v0.4.1, 2 in v0.4.2).

Hunted on 2026-10-06 against the v0.3.0 working tree (`src/mra/` as checked out, including the
uncommitted consequence-repair changes; `src/mra/` was not modified by the hunt).

Each bug was reproduced by a test under `tests/hunt/`, initially marked
`xfail(strict=True, reason="BUG-NN: …")`. The hunt runs in the default `pytest` run with a small
hypothesis profile; `HYPOTHESIS_PROFILE=hunt` runs the full 500-example hunt:

```bash
uv pip install --python .venv/bin/python -e '.[dev]'                   # pins hypothesis + mutmut
HYPOTHESIS_PROFILE=hunt .venv/bin/python -m pytest tests/hunt -m 'not live' -q  # incl. slow; an xfail = an open bug
.venv/bin/python -m pytest tests/hunt/<file>::<test> --runxfail        # see an open bug fail
tests/hunt/mutation/run.sh                                             # mutation testing (section 8)
```

When a fix lands, its strict xfail turns into a failure: remove the marker and keep the test.

## Counts (hunt and follow-up checks)

| Severity | Count | | Category | Count |
|---|---|---|---|---|
| critical | 2 | | security | 5 |
| high | 7 | | hostile-reply | 4 |
| medium | 7 | | codemod | 2 |
| low | 6 | | env-fault | 7 |
| **total** | **22** | | path-handling | 1 |
| | | | report | 3 |
| | | | determinism | 0 |

Hunts that found **nothing** (all invariants held): core fuzzing — 500 random multi-module repos
over 11 import styles, 14 call-site contexts, 11 decoy kinds (finder count exact, zero decoys
matched, output parses, idempotent, no collateral AST edits, imports only when needed, migrated
tree runs with `-W error::DeprecationWarning`); metamorphic rename / reorder / CRLF / tabs
(125 examples each), paths with spaces + non-ASCII, a colon, a symlinked repo path (offline and
full docker run); determinism — 5 Tier-A tasks × 3 runs, patches byte-identical and every other
artifact identical after normalising timestamps / run ids / SHAs; transport faults (HTTP 500,
malformed JSON, reply slower than the timeout) all end in `ProviderError` within the time bound
with the tree untouched; Ctrl+C mid-batch (report written, RED, no container left, no
half-migrated file, corpus untouched); distinct run ids in parallel; missing repo path; repo
with no tests; `.env` contents never reached a prompt or an artifact.

## Fixed

* **BUG-07** (v0.4.0): `python_files()` matches `SKIP_DIRS` against repo-relative parts only; the verdict can no longer be GREEN when no file was scanned (RED `no_files_scanned`) or when MAP found no site the ground truth expects (YELLOW `nothing_to_migrate`). Its xfails are now passing tests.
* **BUG-09** (v0.4.0): the input tree is copied without its `.git`, so the run's first commit is always its own pre-migration snapshot and `evidence.base_commit()` never reaches the user's history. Its xfail is now a passing test.
* **BUG-18** (v0.4.0): `SandboxRunner.run` removes `mra-<run_id>` (`rm -f`) in a `finally` path whenever the runtime call does not finish, so an interrupt can no longer leave a Created container behind. Its xfail is now a passing test.
* **BUG-11** (v0.4.0): the input repo is copied with links kept as links (`copy_repo`, `symlinks=True`); any link that resolves outside the copy refuses the run (RED `unsafe_symlink`, links listed) and the copy is deleted, so outside content never reaches the run, the patch, the report or a prompt. Its xfails are now passing tests.
* **BUG-12** (v0.4.0): redaction now covers `Bearer <token>` headers, `nvapi-…`, quoted dict/JSON keys (`"api_key": "…"`), Stripe `sk_`/`rk_` `live`/`test` keys, Hugging Face `hf_…`, and the password in `scheme://user:password@host`; a negative test pins that ordinary code (names containing `key`/`token`, env lookups, plain URLs) is untouched. Its xfails are now passing tests.
* **BUG-05** (v0.4.0): providers report `finish_reason=length` (Anthropic: `stop_reason=max_tokens`) as `truncated`; the corrector's calls retry once with up to double `max_tokens` within `MRA_TOKEN_BUDGET`, and a reply still cut off is rejected unapplied as a counted attempt ("truncated reply"). Each retry is its own `CORRECT` trajectory event (`detail.retry`, `detail.tokens`) on both the graph and the `migrate_task` path, so it counts in M3 steps, and its tokens are billed to M3 tokens/cost in `metrics.json`. `test_finish_reason_length_is_rejected` now passes; the parseable-prefix case without a `finish_reason` is BUG-04's.
* **BUG-04** (v0.4.0): a residual-mode reply is rejected unapplied as a counted attempt when it is empty or reasoning only, names any file other than the located one in a `FILE:` header (tests, `../`, absolute, other modules), or drops a top-level function/class or shrinks the file below half its lines — unless the contract sets `allow_deletion` (SRS §4.1). Its xfails, and the BUG-05 parseable-prefix case, are now passing tests. Unparseable replies are still BUG-03.
* **BUG-17** (v0.4.0): the per-file Changes table is capped by the truncation ladder (`change_rows` 80/40/15/10, with "+N more file(s) — see migration.patch"), so a 500-file run renders in 12 pages and a 1,000-file run in 14. Its xfails are now passing tests.
* **BUG-10** (v0.4.0): `run_with_report` holds an OS `flock` on `<runs_dir>/<run_id>.lock` for the whole run; a second run with a live id raises `RunBusy` before its directory is touched, and `mra run` prints the reason and exits 2 with no traceback. The kernel releases the lock when the holder dies, so a crashed or killed run never blocks a fresh run with its id (tested with SIGKILL mid-run). The same-id test now holds the lock itself rather than racing two runs 3 s apart. Its xfail is now a passing test.

* **BUG-19** (v0.4.0): when an interrupted run's cleanup `rm -f` finds nothing, it retries for up to 5 s until `rm -f` reports a removal, so a container the daemon finishes creating after the first `rm -f` is still removed. A daemon slower than 5 s could still leave one. Pinned by `test_env_faults.py::test_interrupt_removes_a_container_the_daemon_creates_late` (commit 7fac1e6, which also fixed `test_ctrl_c_mid_batch`'s leftover filter: it matched `^mra-intr$`, which no per-invocation container name can match, so the check was vacuous).

* **BUG-01** (v0.4.1): the codemod resolves re-exported datetime classes before choosing the timezone expression.
* **BUG-02** (v0.4.1): the codemod uses a distinct import name when `timezone` is already bound.
* **BUG-03** (v0.4.1): malformed residual replies count as rejected attempts and leave the source intact.
* **BUG-06** (v0.4.1): the reversal guard detects newly introduced deprecated calls even when removals leave the total unchanged. The residual regressions verify that all attempts are counted and rejected edits leave the original tree intact.
* **BUG-08** (v0.4.1): the RED verdict reports sandbox startup failures with the runtime's diagnostic.
* **BUG-13** (v0.4.1): diff excerpts in JSON and PDF reports redact recognized secrets.
* **BUG-14** (v0.4.1): the CLI exits with a concise error when the output path cannot be written.
* **BUG-15** (v0.4.1): the analyzer skips links that leave the repo, and the codemod refuses to write to a target outside it. Links that stay inside the repo are still followed.
* **BUG-16** (v0.4.1): the PDF uses a Unicode-capable fallback for filenames outside its default font's encoding. Regression fixtures cover Cyrillic and Chinese filenames.
* **BUG-20** (v0.4.1): the PDF formats the start timestamp using its own UTC zone.

* **BUG-21** (v0.4.2): `live_model()` refuses a remote provider under `local-only`, whatever key is set, and `live_ready()` is then false. The benchmark skips its live rows and `--live` refuses to start.
* **BUG-22** (v0.4.2): a provider with a local URL is called directly. Its HTTP client ignores the proxy variables and does not follow redirects, for both SDKs and in every privacy mode.

**Matrix re-run on v0.4.2** (2026-12-26, `MRA_PRIVACY=local-only` with a key in `.env`): (165/165) rows and 55/55
aggregates equal to the published ones; ablations E and F equal in 30/30 rows each; edge suite 39/39.

**Matrix re-run on v0.4.1** (2026-12-26, same 11 offline configs): again (165/165) rows and 55/55 aggregates equal to the
published ones; ablations E and F equal in 30/30 rows each; edge suite 39/39.

**Matrix re-run on v0.4.0** (2026-10-29, the 11 offline configs, no provider key): results.json scientific payload identical (165/165) rows, every field except `wall_clock_s`, `run_id` and the post-P5 `rules_fired` (0 in every row); 55/55 aggregates equal on the compared fields.

## Root causes

| ID | Root cause |
|---|---|
| BUG-01 | The codemod guessed the binding form from the number of attributes in the call, not from what the name resolves to. |
| BUG-02 | The codemod always imported the name `timezone` without checking whether the module already used it. |
| BUG-03 | Residual mode did not catch the parser's exception, so one malformed reply escaped the recovery loop. |
| BUG-04 | Residual mode accepted any text that parses as Python as the whole new file. |
| BUG-05 | The providers never read `finish_reason`, so a cut-off reply looked complete. |
| BUG-06 | The reversal guard compared the number of old-API calls, not which calls they were. |
| BUG-07 | The skip-directory rule was matched against the absolute path, including folders above the repo. |
| BUG-08 | A sandbox that could not start was recorded as an ordinary failing pre-migration suite. |
| BUG-09 | The user's `.git` was copied into the run, so "first commit" meant the user's history. |
| BUG-10 | Nothing locked a run id, so a second run deleted the first run's directory. |
| BUG-11 | `shutil.copytree` followed symbolic links out of the input repo. |
| BUG-12 | The redaction patterns missed common secret formats (Bearer, dict keys, Stripe, Hugging Face, URL passwords). |
| BUG-13 | Redaction ran on prompts only, never on the diff excerpts copied into the report. |
| BUG-14 | The CLI did not handle an `OSError` from creating the output directory. |
| BUG-15 | The file finder and the codemod never checked that a linked file resolves inside the repo. |
| BUG-16 | The PDF used only fonts with a Latin (cp1252) encoding. |
| BUG-17 | The per-file Changes table had no row limit in the report's truncation steps. |
| BUG-18 | `docker run --rm` does not remove a container that was created but never started. |
| BUG-19 | Cleanup tried to remove the container once, before the Docker daemon had finished creating it. |
| BUG-20 | The start time (UTC) was printed with the time-zone label of the completion time (local). |
| BUG-21 | `live_model()` and `live_ready()` looked only at the provider and its key, never at `MRA_PRIVACY`, and importing the router loads `.env`, so unsetting a key in the shell did not remove it. |
| BUG-22 | "Local" was decided from the configured URL alone, but the SDKs' HTTP client also obeys `HTTP_PROXY`/`ALL_PROXY` and follows redirects, so the bytes could go to another host. |

## Bugs (sorted by severity)

The **Actual** text describes the behaviour before the fix.

| ID | Category | Severity | Reproduction | Expected vs actual |
|---|---|---|---|---|
| BUG-07 | path-handling | critical | `test_metamorphic.py::test_full_run_location_invariance[build]`, `::test_location_does_not_change_the_answer[*-build_component\|dist_component\|venv_component]`. Put a task (or `--runs-dir`) under any directory named `build`, `dist`, `venv`, `.venv`, `.git`, `__pycache__`… e.g. `~/build/task01_datetime`. | **Expected** the same sites, patch and verdict as anywhere else. **Actual** `python_files()` (`analysis/dep_graph.py`) tests `SKIP_DIRS` against every part of the *absolute* path, so every file is skipped: MAP finds 0 sites, nothing is edited, the residual scan also sees nothing, and the run reports **GREEN with an empty migration.patch**. A silent false GREEN. |
| BUG-11 | security | critical | `test_security.py::test_symlink_outside_repo_is_not_followed[file\|dir]`: `old/src/pkg/shared.py -> /elsewhere/shared.py` (or a symlinked directory). | **Expected** a link leaving the repo is not followed (or the run refuses). **Actual** `shutil.copytree` in `run_migration` dereferences links, so the outside file — or a whole outside directory tree — is copied into `runs/<id>/repo`, migrated, committed, written into `migration.patch`, `report.json` and the PDF; with `--llm` its content is eligible for a prompt to a remote provider. A link to `$HOME` would copy the home directory. |
| BUG-04 | hostile-reply | high | `test_hostile_replies.py::test_hostile_reply_is_rejected_and_counted[{empty,whitespace,reasoning_only,reasoning_cut_off,test_file,path_traversal,absolute_path,outside_scope}-residual]` | **Expected** a reply that is not a plausible rewrite of the located file is rejected unapplied. **Actual** residual mode (`extract_source`) takes any text that parses as the whole new file: an empty reply, `<think>…</think>` with no answer, or a snippet meant for another file (`FILE: tests/…`, `FILE: ../../outside.py`) **overwrites the located module** (e.g. `report.py` becomes empty or `X = 1`). The attempt is counted, but the module's content is gone from the run's tree and the patch. Consequence mode rejects all of these. |
| BUG-05 | hostile-reply | high | `test_hostile_replies.py::test_finish_reason_length_is_rejected` (real OpenAI SDK, local server returning `finish_reason="length"`); `::…[truncated_parseable_no_fence-residual]` | **Expected** a reply cut off by `max_tokens` is rejected. **Actual** `finish_reason` is never read (`providers/openai_compatible.py` keeps only `message.content`); a truncation that happens to end on a statement boundary parses and is applied, **deleting the tail of the file** (here `stamp_age_seconds`). |
| BUG-09 | env-fault | high | `test_env_faults.py::test_repo_that_already_is_a_git_repo`: `old/` is its own git repo (as any real checkout is) whose root commit differs from the working tree. | **Expected** GREEN with the same patch as the plain tree. **Actual** `copytree` copies `.git`, so snapshots are committed on top of the user's history and `evidence.base_commit()` (`rev-list --max-parents=0 HEAD`) picks the **user's root commit** as the "pre-migration" tree: `apply_check` fails → **RED** for a correct migration, and lint/semantic baselines are computed against the wrong tree. |
| BUG-10 | env-fault | high | `test_env_faults.py::test_two_runs_with_the_same_id_at_once`: two `mra run --run-id same` (task01 and task04) 3 s apart. | **Expected** the second run refuses the busy id (or they cannot collide). **Actual** the second `run_with_report` `rmtree`s the first run's directory mid-run; both processes exit 0 (GREEN) while `runs/same/` holds only task04's artifacts — one run's GREEN is reported for a directory that no longer contains it. (Docker `--name mra-<run_id>` would also collide if their TEST phases overlap.) |
| BUG-12 | security | high | `test_security.py::test_fake_key_never_reaches_a_remote_prompt[{bearer_header,dict_api_key,stripe_live,huggingface,url_password}]` | **Expected** secrets in the located file / failure message are redacted before a remote call. **Actual** `privacy.SECRET_PATTERNS` + `ASSIGNMENT` miss common shapes, which reach the remote prompt verbatim: `"Authorization": "Bearer nvapi-…"` (the NVIDIA key format this project itself uses), `{"api_key": "…"}` (dict key, quote before the colon), `sk_live_…` (Stripe), `hf_…` (Hugging Face), `postgres://user:password@host`. Caught correctly: `sk-…`, `sk-ant-…`, `NVIDIA_API_KEY = "…"`, `aws_secret_access_key = "…"`. |
| BUG-17 | report | high | `test_report_robustness.py::test_500_files`, `::test_300_character_file_names_500_files` | **Expected** a 500-file run fits in ≤ 14 pages by truncating. **Actual** `render()` raises `RuntimeError: report exceeds 14 pages even at the last truncation level` (pages at the last ladder level: 200 files → 9, 300 → 11, 400 → 14, 500 → 16). The per-file **Changes table** (`pdf.py` `_changes`) has no limit in `LADDER`. Because `build_report` runs in `run_with_report`'s `finally`, a large repo gets **no report at all** and the CLI dies with a traceback. |
| BUG-22 | security | high | `test_local_only.py::test_a_local_call_goes_only_to_the_local_server[{proxy,redirect}-{openai-compatible,anthropic}]`: a local provider, with `HTTP_PROXY` set or a server that answers 307 (found 2026-12-26). | **Expected** under `local-only`, a call to a local provider reaches that server and nothing else. **Actual** the request, with code that is not redacted because the endpoint counts as local, is sent to the proxy or to the redirect target. |
| BUG-03 | hostile-reply | medium | `test_hostile_replies.py::test_hostile_reply_is_rejected_and_counted[{no_code_block,syntax_error,truncated_fence}-residual]` | **Expected** an unparseable reply is rejected and costs one attempt, like consequence mode does. **Actual** in residual mode `corrective_patch` lets `libcst.ParserSyntaxError` escape `LLMCorrector.__call__`, which escapes `recover()` / the CORRECT node: one prose or broken reply **ends the whole run** (RED "crashed") with the remaining attempts unspent. |
| BUG-06 | hostile-reply | medium | `test_hostile_replies.py::test_net_zero_reintroduction_is_rejected`, `::…[reintroduce_deprecated-residual]` | **Expected** a patch that adds a new `datetime.utcnow()` is rejected (anti-reversal). **Actual** `reversal()` compares the *count* of residual sites before/after; a patch that migrates the located site and plants `utcnow()` elsewhere is net zero and is applied. |
| BUG-18 | env-fault | medium | `test_env_faults.py::test_interrupt_removes_the_named_container` (KeyboardInterrupt while `docker run` is launching); seen live after `::test_ctrl_c_mid_batch` (found 2026-10-28, v0.4.0 work). | **Expected** Ctrl+C never leaves a container behind. **Actual** SIGINT reaches the `docker run --rm --name mra-<run_id>` client between create and start: the daemon keeps a container in **Created** state, which `--rm` never removes and nothing else cleans up. Every later run with that `--run-id` then fails to start its sandbox (name conflict) and reads RED `precondition`, blaming the user's tests. `test_ctrl_c_mid_batch` missed it: its leftover check ran `docker ps` without `-a`. |
| BUG-01 | codemod | medium | `test_fuzz_codemod.py::test_fuzz_with_module_attribute_reexport`; saved shrunk example `tests/hunt/fixtures/fuzz_with_module_attribute_reexport/` (`from pkg import compat` + `compat.datetime.utcnow()`, where `pkg/compat.py` does `from datetime import datetime`). | **Expected** `compat.datetime.now(timezone.utc)` + `from datetime import timezone`. **Actual** with analyzer sites, `_form` picks the binding form from the attribute *count* (2 → "module") and writes `compat.datetime.now(compat.timezone.utc)` → `AttributeError: module 'pkg.compat' has no attribute 'timezone'` at runtime. The finder resolved it correctly as a class site; the codemod re-derived the form wrongly. (The semantic check flags it as YELLOW "tz not imported", so it is not silent.) |
| BUG-08 | env-fault | medium | `test_env_faults.py::test_docker_daemon_stopped_is_named_as_such` (stub `docker` that prints "Cannot connect to the Docker daemon…" and exits 125). | **Expected** RED naming the sandbox / docker daemon. **Actual** RED `precondition`: "The pre-migration suite was not green… Make the original suite pass" — it blames the user's tests; the daemon message is only in `test_report_pre.json`. (A missing runtime binary is reported as `crashed: FileNotFoundError`, which is at least accurate.) |
| BUG-13 | security | medium | `test_security.py::test_fake_key_never_reaches_a_report`: a key on the line above an edited call. | **Expected** secrets never appear in a log / trajectory / report. **Actual** diff excerpts are copied unredacted into `report.json` and the PDF (the key is diff context). `migration.patch` itself is excluded from this check as the deliverable. `.env` content did not leak. |
| BUG-21 | env-fault | medium | `test_local_only.py::test_benchmark_skips_live_rows`, `::test_edge_runner_live_mode`: `MRA_PRIVACY=local-only` with a remote provider whose key is in `.env` (found 2026-12-26). | **Expected** `local-only` wins over `.env`: the benchmark skips the live rows and `--live` refuses to start. **Actual** both start the live rows; the router then refuses each one, so no prompt leaves the machine, but the benchmark dies with a `PrivacyError` traceback before it writes any result. |
| BUG-14 | env-fault | low | `test_env_faults.py::test_read_only_output_dir_fails_cleanly` | **Expected** a one-line error and a non-zero exit. **Actual** `PermissionError` traceback from `out_dir.mkdir` inside `run_with_report`'s `finally` (exit 1). |
| BUG-19 | env-fault | low | Residual of the BUG-18 fix (a timing race between the runtime client and the daemon): `test_env_faults.py::test_interrupt_removes_a_container_the_daemon_creates_late`. | **Expected** an interrupted run never leaves `mra-<run_id>` behind. **Actual** `SandboxRunner.run` removes the container (`rm -f`) once the interrupted client has exited, but if the daemon finishes *creating* the container after that `rm -f`, a Created container can still survive and block that `--run-id` (RED `precondition`). Very unlikely; the default run id is a fresh uuid. Retrying the removal after a short wait would close it. |
| BUG-02 | codemod | low | `test_fuzz_codemod.py::test_fuzz_alias_named_timezone`; fixture `tests/hunt/fixtures/fuzz_alias_named_timezone/` (`from datetime import datetime as timezone; timezone.utcnow()`). | **Expected** a working rewrite (e.g. `timezone.now(datetime.timezone.utc)` via a fresh import name). **Actual** `timezone.now(timezone.utc)` + `from datetime import timezone`, which rebinds the alias → `AttributeError: type object 'datetime.timezone' has no attribute 'now'`. |
| BUG-15 | security | low | `test_security.py::test_codemod_on_a_symlinked_file_does_not_write_outside` | **Expected** `find_in_repo` / `apply_codemod` do not follow a symlinked file out of the repo. **Actual** they read and **write through** the link, modifying the outside file. Not reachable from `mra run` today (the run copy is dereferenced, see BUG-11), but `locate`/`reversal` and any direct caller share these functions. |
| BUG-16 | report | low | `test_report_robustness.py::test_non_ascii_paths_are_legible[src/пакет/модуль.py\|src/包/模块_时间.py]` | **Expected** non-ASCII paths legible in the PDF. **Actual** Latin-1 paths render (`módulo_ñandú` passes), but Cyrillic and CJK characters are not in Helvetica/WinAnsi and disappear from the text (`модуль`, `模块_时间` absent). report.json is correct. |
| BUG-20 | report | low | `test_report_robustness.py::test_start_time_zone_label_matches_its_offset`: re-render `runs/benchmark/live/evidence/blind07-r1/report.json` (found 2026-11-12). | **Expected** the summary's "Run started" label names the zone its offset belongs to. **Actual** `Run started 2026-10-06 09:22:18 IST (+00:00)`: `run_with_report` stores `started_at` in UTC (`report/__init__.py`, `datetime.now(UTC)`) and `completed_at` in local time with `completed_tz`; `pdf._summary` stamps `started_at` with `completed_tz`, and `stamp()` prefers that label over the datetime's own `tzname()`. The clock time and offset are right (UTC); only the label is wrong. |

## 8. Mutation testing — surviving mutants

Last run 2026-10-28, on the code before the v0.4.0 fixes and not repeated since: 457 mutants survived, listed in
`tests/hunt/mutation/survivors.txt` (diffs in `survivors_diff.txt`). A survivor is a small code change no test
noticed: a gap in the tests, not a known bug.

## Notes on method

* Each harness has a control that must pass (a correct patch lands, a plain path is GREEN, Latin
  paths render, a 100-file run fits) so a failure means the product, not the harness.
* `xfail(strict=True)` marks are the source of truth for open bugs; this file mirrors them.
* Severity: critical = silent wrong verdict or data leaving the repo boundary; high = data loss
  in the run, secrets to a remote host, wrong verdict, or no report; medium = crash/misleading
  output with a correct overall RED or a YELLOW that catches it; low = rare input or not reachable
  from `mra run`.
