# Depot Night

Solution for the **Depot Night** technical assessment.

## Project Setup

- **Language & Runtime**: Python 3 (standard library only; verified with Python 3.13.5 on Windows and Python 3.14.4 on WSL Ubuntu).
- **Dependencies**: None required beyond the Python standard library. Tests are written with `unittest` (and are also runnable with `pytest`).
- **Repository Layout**:
  - `depot_night/` — modular package separating:
    - `models.py` — domain models and output enums/dataclasses (`Issue`, `TaskRow`, `TaskDefinition`, `TaskCheckResult`, `TaskStatus`, `TaskStatusResult`, `TaskTimingResult`).
    - `io_csv.py` — CSV parsing (`read_tasks_csv`, `parse_dependencies`) and CSV output writers (`write_part1_checks_csv`, `write_part2_status_csv`, `write_part3_timing_csv`).
    - `validation.py` — Part 1 task definition collection and issue classification (`collect_task_definitions`, `validate_definitions`, `validate_tasks`).
    - `graph.py` — Part 2 dependency graph construction, cycle detection, and blocked propagation (`build_dependency_graphs`, `find_cycle_tasks`, `propagate_blocked_tasks`, `classify_task_statuses`).
    - `timing.py` — Part 3 Critical Path Method (CPM) timing calculations (`build_runnable_topological_order`, `compute_cpm_timings`).
    - `cli.py` & `__main__.py` — CLI entry point (`--data`, `--out`).
  - `tests/` — unit and integration tests (`test_part1.py`, `test_part2.py`, `test_part3.py`).
  - `Makefile` — root build/run integration (`run` and `test` targets), adapted from `starter/Makefile` so `DATA=./kit/data` works from the repository root while preserving `kit/` and `starter/` unmodified.
  - `kit/` — supplied dataset (`kit/data/`) and example inputs/expected outputs (`kit/example/`).

## How to Run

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
    - Example dataset: `kit/example/input/tasks.csv` (expected outputs in `kit/example/expected_output/`)
- **Output (`OUT`, default `./out`)**:
  - `<OUT>/part1_checks.csv` — columns `task_id,issue`
  - `<OUT>/part2_status.csv` — columns `task_id,status`
  - `<OUT>/part3_timing.csv` — columns `task_id,earliest_start,earliest_finish,slack,critical` (RUNNABLE tasks only)
  - The `OUT` directory is created automatically if it does not exist, and rows preserve the first-occurrence order from `tasks.csv`.

## Part 2 Implementation Details

### Graph Representation

- First-occurrence task definitions from `collect_task_definitions` are partitioned into:
  - **Invalid tasks**: Part 1 issue in `{BAD_DURATION, SELF_DEPENDENCY, UNKNOWN_DEPENDENCY}`.
  - **Valid tasks**: Part 1 issue in `{OK, DUPLICATE}`.
- `build_dependency_graphs` constructs:
  - A **valid-only directed dependency graph** (`valid_deps[A]` lists valid tasks `B` that valid task `A` depends on, plus its reverse adjacency `valid_rev_deps[B]`).
  - A **full reverse-dependency graph** (`all_dependents[B]` lists all defined tasks `A` that depend on defined task `B`, ignoring unknown IDs not present in `tasks.csv`).

### Cycle Detection

- `find_cycle_tasks` runs an **iterative Kosaraju's Strongly Connected Components (SCC)** algorithm on the valid-only dependency graph (`O(V + E)` time, no recursion limit).
- Any valid task belonging to an SCC of size 2 or greater (or with a self-loop guard) can reach itself through valid dependencies and is classified as `CYCLE`.
- Because `INVALID` tasks are excluded from the valid subgraph and `CYCLE` is evaluated before `BLOCKED`, a valid task that participates in a cycle through valid tasks is classified as `CYCLE` even if it also depends on an `INVALID` task.

### Blocked Task Identification

- `propagate_blocked_tasks` performs an iterative breadth-first search (`collections.deque`) over `all_dependents`, seeded with all `INVALID` and `CYCLE` tasks.
- Every valid non-cycle task reachable along reverse dependency edges directly or indirectly depends on an `INVALID`, `CYCLE`, or `BLOCKED` task and is marked `BLOCKED`.
- All remaining valid tasks are classified as `RUNNABLE`.

## Part 3 Implementation Details

- `compute_cpm_timings` filters tasks to those classified as `RUNNABLE` in Part 2 while preserving their first-occurrence order.
- `build_runnable_topological_order` builds the RUNNABLE-only DAG (ignoring bay types and bay counts) and computes an iterative topological order using Kahn's algorithm (`O(V + E)`).
- **Forward pass**: For each task in topological order, `earliest_start` is `0` when it has no dependencies or `max(earliest_finish[dep])` across its dependencies, and `earliest_finish = earliest_start + duration_min`.
- **Backward pass**: Overall project finish is `max(earliest_finish)`. Tasks in reverse topological order get `latest_finish = project_finish` (if they have no dependents) or `min(latest_start[dependent])`, `latest_start = latest_finish - duration_min`, `slack = latest_start - earliest_start`, and `critical = 1` if `slack == 0` else `0`.

## Current Implementation Status

- **Part 1 — Find broken task entries (`part1_checks.csv`)**: Implemented and tested.
- **Part 2 — What can ever be done (`part2_status.csv`)**: Implemented and tested.
- **Part 3 — Timing with unlimited bays (`part3_timing.csv`)**: Implemented and tested.
- **Part 4 — Plan the real depot (`part4_schedule.csv`)**: Not yet implemented.
