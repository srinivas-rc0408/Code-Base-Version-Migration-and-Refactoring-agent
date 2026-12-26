# Run guide

How to set up the agent, show a demo, repeat the published results, and use it on your own code.
Every command runs from the repository's top directory, and works in bash and in fish. Nothing here
needs an API key: `MRA_PRIVACY=local-only` blocks every remote model call.

## 1. Set up a fresh clone

You need Linux, Git, Python 3.12 and Docker.

```bash
docker info --format '{{.ServerVersion}}'      # prints a version number if Docker works
git clone https://github.com/srinivas-rc0408/Code-Base-Version-Migration-and-Refactoring-agent.git
cd Code-Base-Version-Migration-and-Refactoring-agent
python3.12 -m venv .venv
.venv/bin/pip install -e '.[dev]'              # keep the quotes: fish and zsh need them
docker build -f Dockerfile.sandbox -t mra-sandbox:py312 .
docker images mra-sandbox                      # lists the tag py312
```

If `python3.12` is not installed but `uv` is, replace the two Python lines with
`uv venv --python 3.12 .venv` and `uv pip install --python .venv/bin/python -e '.[dev]'`.

The clone and the two installs use the network. Migrations do not.

## 2. Two-minute demo

`task03` is a small package in which three files depend on one clock function. Migrating only the
first file breaks a test, so the demo shows the agent noticing and repairing that.

**Run it.**

```bash
MRA_PRIVACY=local-only .venv/bin/mra run --task-dir corpus/tierA/task03_half_migration --run-id demo
```

Expected (the report path differs):

```text
[GREEN] task03_half_migration  datetime.utcnow -> datetime.now(timezone.utc)  (run demo)
  Suite green, no residual sites, every edited file exercised by a test.
  M1 recall 100.0%  precision 100.0%   M2 100.0% (0 regressions)   M3 0 tokens, 9 steps
  Data egress: 0 remote calls (MRA_PRIVACY=local-only)
  Report: .../runs/demo/task03_half_migration_MigrationReport_v0.4.3_....pdf
```

**Read what it did, step by step.**

```bash
.venv/bin/python -c "import json; [print(e['seq'], e['node'], '-', e['action']) for e in json.load(open('runs/demo/trajectory.json'))]"
```

Expected: nine steps. Step 3 is the broken test and step 4 is the repair.

```text
0 MAP - found 3 call site(s) in 3 file(s)
1 PLAN - planned 2 batch(es) over 3 file(s)
2 EDIT - batch 0: codemod changed 1 of 1 file(s)
3 TEST - suite after batch 1: 6/7 passed
4 CORRECT - attempt 1/3 on tests/test_report.py::test_stamp_age_is_non_negative
5 TEST - suite after batch 1: 7/7 passed
6 EDIT - batch 1: codemod changed 1 of 2 file(s)
7 TEST - suite after batch 2: 7/7 passed
8 FINISH - success after batch 2/2
```

**See the old and the new code.**

```bash
.venv/bin/mra show demo --open
```

Expected: the verdict, M1, M2 and the three changed files in the terminal, and a page in the browser
with the old code on the left and the new code on the right. The page is
`runs/demo/side_by_side.html`; `runs/demo/BEFORE_AFTER.md` has the same changes as text, and
`before/` and `after/` have the files themselves.

**Open the PDF report, and check it.**

```bash
xdg-open runs/demo/*.pdf
.venv/bin/python scripts/check_report.py runs/demo
```

Expected: a five-page report whose first page says GREEN, then 14 lines starting with `ok` and
`PDF matches the run: 14 fields`.

Running `--run-id demo` again replaces the earlier demo.

## 3. The checks

```bash
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -rxXs
.venv/bin/pytest -m slow -rxXs
.venv/bin/python docs/paper/verify_paper.py
.venv/bin/python scripts/dataset_stats.py --check
.venv/bin/pytest --cov=src/mra --cov-report=term-missing
```

| Check | Expected in v0.4.3 |
|---|---|
| `ruff check` | `All checks passed!` |
| `ruff format --check` | every file already formatted |
| `pytest` | 512 passed, none failed, skipped or xfailed |
| `pytest -m slow` | 21 passed |
| `verify_paper.py` | `50/50 checks passed.` |
| `dataset_stats.py --check` | `docs/DATASET.md is current` |
| coverage | about 91 % |

Seven more tests call real model providers. They are off by default and need API keys
(`pytest -m live`). Without Docker, tests that need it are skipped, so the counts are lower.

## 4. Repeat the published results

```bash
MRA_PRIVACY=local-only .venv/bin/python -m mra.benchmark
MRA_PRIVACY=local-only .venv/bin/python -m mra.benchmark --out-dir runs/benchmark/ablation-e --configs memory-off memory-warm memory-off-llm memory-warm-llm
MRA_PRIVACY=local-only .venv/bin/python -m mra.benchmark --out-dir runs/benchmark/ablation-f --configs rules-off rules-on rules-off-llm rules-on-llm
MRA_PRIVACY=local-only .venv/bin/python -m mra.benchmark.edge
git diff --stat runs/benchmark
.venv/bin/python docs/paper/verify_paper.py
```

Expected: 165 benchmark rows, 30 rows in each ablation, and 39 of 39 edge cases. The files in
`runs/benchmark` change only in dates, run IDs and wall-clock times. The rows that need a live model
are listed as not run. On the
development laptop the four runs took about 5½ minutes, 2½ minutes, 2½ minutes and 1 minute.

`verify_paper.py` compares every figure in the paper with these files, so it also reports a changed
commit or date. `git restore runs/benchmark` brings the published files back.

## 5. Use it on your own repository

The agent performs one migration: `datetime.utcnow()` to `datetime.now(timezone.utc)`. Your
repository needs a pytest suite in which every test passes, because that suite is how the agent
knows it broke nothing. The sandbox has no network and only the packages in `Dockerfile.sandbox`.

The contract is a JSON file with the old call, the new call, and every place the old call is used.
You write that list yourself, so that M1 can compare the agent's edits with something the agent did
not produce. Lines start at 1, columns at 0. This prints the places to check and copy:

```bash
grep -rnE "utcnow|utcfromtimestamp" --include='*.py' src
```

[`docs/example-contract.json`](example-contract.json) is a complete contract:

```json
{
  "source_api": "datetime.utcnow",
  "target_api": "datetime.now(timezone.utc)",
  "call_sites": [
    {"file": "src/pkg/core.py", "line": 8, "col": 11, "symbol": "datetime.datetime.utcnow"}
  ]
}
```

Try it on a copy of a small repository, then use your own paths:

```bash
cp -r corpus/tierA/task01_datetime/old /tmp/my-project
MRA_PRIVACY=local-only .venv/bin/mra run --repo /tmp/my-project --contract docs/example-contract.json --run-id mine
.venv/bin/mra show mine
```

Expected: `[GREEN] my-project`. The agent works on a copy, so your repository is not changed. To
apply the result, run this inside your repository, with the full path to the patch:

```bash
git apply --check /path/to/runs/mine/migration.patch
git apply /path/to/runs/mine/migration.patch
```

## 6. What the verdict means

| Verdict | Exit code | Meaning | What to do |
|---|---|---|---|
| GREEN | 0 | All tests passed before and after, no old call is left, no test file was touched, and tests execute every edited file | Read the diff, then apply the patch |
| YELLOW | 1 | The tests pass, but something needs a person, such as an edited line no test runs | Read "Issues & residuals" in the PDF |
| RED | 2 | The run was refused, or its result cannot be trusted | Do not apply the patch; read the reason |

Exit code 2 without a verdict means the command itself was wrong, for example a missing contract.

Common RED reasons:

| Reason | What the terminal says | What to do |
|---|---|---|
| Skipped or xfailed tests | `The pre-migration suite was not green` | A test that did not run proves nothing. Fix it, or remove the skip or xfail, then run again |
| A test already fails | `The pre-migration suite was not green` | Make every test pass before migrating. Replace network calls with mocks |
| A link leads outside the repository | `The repo links outside itself` | Replace the link with a real file, or delete it |
| Docker is not ready | `The container sandbox could not run the test suite` | See section 7 |

## 7. Troubleshooting

| Problem | Fix |
|---|---|
| `Cannot connect to the Docker daemon` | Start it: `sudo systemctl start docker` |
| `permission denied` on `/var/run/docker.sock` | `sudo usermod -aG docker $USER`, then log out and in |
| `No such image: mra-sandbox:py312` | Run the `docker build` command from section 1 |
| `mra: command not found` | Use `.venv/bin/mra`, or activate the environment: `source .venv/bin/activate` (fish: `source .venv/bin/activate.fish`) |
| `no matches found: .[dev]` | Put quotes around it: `'.[dev]'` |
| A port is in use | Not caused by the agent: it opens no port. A local model server such as Ollama does, and is only needed with `--llm` |
| Files in `runs/` belong to root | The agent was run with `sudo`. Run it as your own user; the sandbox uses the same user. Fix old files with `sudo chown -R $USER runs` |
| No browser opens | `mra show` prints the path of the page; open it yourself |
| `No side-by-side page` | The run was made before v0.4.3. Run the task again |
