# Depot Night

Solution for the **Depot Night** technical assessment.

## Project Setup

- **Language & Runtime**: Python 3 (standard library only; verified with Python 3.13.5).
- **Dependencies**: None required beyond the Python standard library. Tests are written with `unittest` (and are also runnable with `pytest`).
- **Repository Layout**:
  - `depot_night/` — modular package separating domain models (`models.py`), CSV I/O (`io_csv.py`), Part 1 validation (`validation.py`), and CLI orchestration (`cli.py`, `__main__.py`).
  - `tests/` — unit and integration tests for Part 1.
  - `Makefile` — root build/run integration (`run` and `test` targets), adapted from `starter/Makefile` so `DATA=./kit/data` works from the repository root while preserving `kit/` and `starter/` unmodified.
  - `kit/` — supplied dataset (`kit/data/`) and example inputs/expected outputs (`kit/example/`).

## How to Run Part 1

Using `make` from the repository root:

```sh
make run DATA=./kit/data OUT=./out
```

If `make` is not installed (for example, in a default Windows PowerShell environment), run the Python module directly:

```sh
python -m depot_night --data ./kit/data --out ./out
```

(Use `python3` instead of `python` on Linux/macOS if needed, or override in `make` via `PYTHON=python3`.)

### Running Tests

Using `make`:

```sh
make test
```

Or directly with Python:

```sh
python -m unittest discover -s tests -v
python -m pytest -v
```

## Input and Output Locations

- **Input (`DATA`, default `./data`)**:
  - Reads `<DATA>/tasks.csv` with columns `task_id,duration_min,needs,depends_on` (pipe-separated dependencies in `depends_on`).
  - Supplied datasets:
    - Main dataset: `kit/data/tasks.csv`
    - Example dataset: `kit/example/input/tasks.csv` (expected Part 1 output in `kit/example/expected_output/part1_checks.csv`)
- **Output (`OUT`, default `./out`)**:
  - Writes `<OUT>/part1_checks.csv` with columns `task_id,issue`, creating the `OUT` directory automatically if it does not exist.
  - Preserves the first-occurrence order of distinct `task_id` values.

## Current Implementation Status

- **Part 1 — Find broken task entries (`part1_checks.csv`)**: Implemented.
  - Uses the first occurrence of each `task_id` as its definition and classifies issues in priority order: `BAD_DURATION`, `SELF_DEPENDENCY`, `UNKNOWN_DEPENDENCY`, `DUPLICATE`, `OK`.
- **Part 2 — What can ever be done (`part2_status.csv`)**: Not yet implemented.
- **Part 3 — Timing with unlimited bays (`part3_timing.csv`)**: Not yet implemented.
- **Part 4 — Plan the real depot (`part4_schedule.csv`)**: Not yet implemented.
