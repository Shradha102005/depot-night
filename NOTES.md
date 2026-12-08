# Design Notes — Depot Night

This document records the key implementation and algorithmic decisions made so far (Parts 1 and 2).

## Project Structure and Language Choice

- **Python standard library only**: Using Python 3 with no third-party runtime dependencies keeps setup trivial (`make run` works immediately on any Python 3 environment) and ensures `unittest` works alongside `pytest`.
- **Modular separation**: Parsing and serialization (`io_csv.py`), domain types (`models.py`), Part 1 validation (`validation.py`), Part 2 graph analysis (`graph.py`), and CLI orchestration (`cli.py`) are separated so Parts 3 and 4 can consume validated `TaskDefinition` and `TaskStatusResult` objects directly without re-parsing `tasks.csv`.
- **Root `Makefile` alongside preserved `kit/` and `starter/`**: Putting `Makefile` at the repository root allows `make run DATA=./kit/data OUT=./out` to run directly from the root while leaving the supplied `kit/` and `starter/` files unmodified.
- **Cross-platform `Makefile` Python selection**: On Windows (`OS=Windows_NT`), `python3` points to a Microsoft Store stub while `python` runs the installed interpreter; the `Makefile` checks `OS` to default `PYTHON` to `python` on Windows and `python3` on POSIX/WSL, while allowing command-line override (`PYTHON=...`).

## Part 1 Decisions

- **Strict integer check for `duration_min`**: Python's `int()` accepts underscores (e.g., `"1_0"`) and non-ASCII Unicode digits. Checking stripped values against `^[0-9]+$` before converting to `int` and verifying `> 0` avoids silent misparsing of malformed durations.
- **First-occurrence canonicalization**: `collect_task_definitions` uses a Python `dict` keyed by `task_id`. Only the first row populates the task's duration, bay requirement, and dependencies; subsequent rows increment `occurrence_count`. Python `dict` preserves insertion order, matching the requirement to output rows in first-occurrence order.
- **Priority ordering**: `classify_task_issue` checks `BAD_DURATION`, `SELF_DEPENDENCY`, `UNKNOWN_DEPENDENCY`, `DUPLICATE`, and `OK` in sequence, guaranteeing that a duplicated task whose first row has a higher-priority defect reports that defect instead of `DUPLICATE`.

## Part 2 Decisions

- **Iterative Kosaraju's SCC instead of recursive DFS or Kahn's peeling**:
  - *Why not recursive DFS / recursive Tarjan?* Python's default recursion limit (~1,000 frames) would crash with `RecursionError` on deep dependency chains (e.g., 3,000+ chained tasks or cycles). Iterative Kosaraju uses explicit Python lists as stacks, handling arbitrary graph depth in `O(V + E)` time.
  - *Why SCC instead of Kahn's topological peeling alone?* Topological peeling identifies nodes that cannot be ordered (both cycle members and tasks downstream of cycles), so it cannot distinguish `CYCLE` from `BLOCKED`-by-cycle on its own. SCC on the valid subgraph cleanly separates true cycle participants (`|SCC| >= 2`) from downstream `BLOCKED` tasks.
- **Evaluating `CYCLE` on the valid-only subgraph before `BLOCKED`**:
  - Per the specification, a `CYCLE` task is a valid task that can reach itself by following dependencies through valid tasks. Excluding `INVALID` tasks when building the subgraph for SCC detection ensures that a valid task participating in a valid cycle is still classified as `CYCLE` even if it also has a dependency on an `INVALID` task.
- **Reverse-BFS for `BLOCKED` propagation**:
  - Seeding a queue (`collections.deque`) with `INVALID | CYCLE` and traversing `all_dependents` marks every direct and indirect dependent in `O(V + E)` time while explicitly skipping `INVALID` and `CYCLE` tasks.
