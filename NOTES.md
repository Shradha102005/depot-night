# Design Notes — Depot Night

This document records the key implementation and algorithmic decisions made for Parts 1–5.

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

## Part 3 Decisions

- **Iterative Kahn's topological sort for CPM**:
  - Filtering to `RUNNABLE` tasks from Part 2 yields a guaranteed acyclic graph (DAG) with positive integer durations. Using Kahn's algorithm with `collections.deque` computes the topological order in `O(V + E)` without recursion, avoiding Python's recursion limit on deep chains.
- **Deduplicating dependency edges per task**:
  - Using `dict.fromkeys` on `depends_on` when constructing the RUNNABLE DAG ensures `in_degree` matches unique dependency edges cleanly if a CSV row repeats the same dependency ID.
- **Single overall project finish for disconnected components**:
  - Consistent with the specification ("how many minutes it can slip without delaying the final finish"), `latest_finish` for every sink node across all disconnected components is initialized to the global `max(earliest_finish)` rather than each component's local finish.
- **Empty RUNNABLE guard**:
  - If zero tasks are `RUNNABLE`, `compute_cpm_timings` returns `[]` immediately rather than calling `max()` on an empty dictionary, producing a header-only `part3_timing.csv`.

## Part 4 Decisions

- **Two-heap per-bay-type list scheduling with gap filling**:
  - Each `RUNNABLE` task is prioritized using its remaining critical-path length (`remaining_cp`: longest path from the task to a sink in the RUNNABLE DAG), then longer task duration, then input order.
  - Using a `waiting` min-heap (by dependency completion time) and an `available` max-heap (by `-remaining_cp`) per bay type avoids `O(N^2)` re-evaluations when many independent tasks contend for the same bay type, while a cross-type event heap (`type_heap` with `type_version` lazy invalidation) preserves chronological scheduling across dependent bay types.
- **Earliest-slot insertion (`find_earliest_bay_slot`) with binary search**:
  - Intervals on each bay are kept sorted (`bisect.insort`), and `bisect_right` locates the starting interval in `O(log K)` time before scanning forward for a gap that fits `duration` before any `from_min` cutoff.
- **Bay tie-breaking for unavailability cutoffs**:
  - When multiple compatible bays offer the same earliest start time, bays with an impending unavailability cutoff (`from_min` not `None`, ordered by smaller `from_min`) are preferred before always-available bays, utilizing expiring capacity early without blocking later tasks.
- **Post-schedule validation and explicit failure**:
  - `validate_scenario_schedule` runs at the end of every scenario and raises `ScheduleValidationError` on any violation; unschedulable scenarios (e.g., missing bay types or tasks that cannot finish before `from_min`) raise `SchedulingError` rather than emitting partial CSVs.
- **Known limitations**:
  - This is a deterministic greedy list-scheduling heuristic (not an exact MILP/CP-SAT solver), so it is not guaranteed to find the global minimum makespan on adversarial inputs where intentionally delaying a task or reserving a bay yields a shorter overall schedule.
  - Because `type_min_tail` advances by the minimum tail of open bays of a type, a task whose `dep_ready` is later than an early gap on a bay is still placed via `find_earliest_bay_slot`, though the heap advances by bay-type horizon rather than enumerating all individual idle gaps upfront.

---

## Part 5 — Taking It to Production

> **Implementation boundary**: The codebase in this repository implements the local batch Python engine (Parts 1–4) and the reproducible scaling benchmark (`benchmarks/benchmark_scale.py`). The production architecture, hardware telemetry ingestion, message broker, and PostgreSQL concurrency layer described below are **proposed production designs** using open-source components (requiring no paid services), not implemented in this repository.

### Production Architecture (600 Depots × 5,000 Tasks, Second-Level Refresh)

At 600 depots with up to 5,000 tasks per depot, each depot's tasks, bays, and dependencies are **independent**: vehicles and bays do not cross depot boundaries. The key architectural principle is **depot-level partitioning** combined with **event-driven incremental refreshes** so a change at depot `D` only recomputes depot `D`'s plan rather than all 600 depots.

```mermaid
flowchart TB
    Sup["Depot Supervisors (Web UI / CLI)"] -->|"HTTPS + expected plan_version"| GW["API Gateway (FastAPI / Nginx)"]
    Chg["Depot Chargers & Vehicles (OCPP / Telemetry)"] -->|"Heartbeats & MeterValues"| Ingest["Telemetry Ingest & Watchdog"]

    GW -->|"ACID Tx + OCC Version Check"| PG["PostgreSQL (Sharded / Partitioned by depot_id)"]
    Ingest -->|"Stall / Fault Events"| Broker["Event Broker (NATS JetStream / Kafka, partitioned by depot_id)"]
    GW -->|"Plan Refresh Event"| Broker

    Broker -->|"Coalesced per-depot jobs"| Workers["Stateless Scheduler Worker Pool (Depot Engine)"]
    Workers -->|"Read current tasks, bays, locked running tasks"| PG
    Workers -->|"Atomic new plan_version + GIST exclusion check"| PG

    PG -->|"LISTEN/NOTIFY or Valkey Pub/Sub"| Push["WebSocket / SSE Push Gateway"]
    Push -->|"Live plan & fault alerts"| Sup
```

How the pieces fit together:
- **Independent per-depot state**: All core tables (`bays`, `tasks`, `task_dependencies`, `bay_assignments`, `depot_plans`) are keyed and partitioned by `depot_id`.
- **Storage & consistency**: Open-source PostgreSQL stores canonical task definitions, live execution state (`PENDING`, `RUNNING`, `COMPLETED`, `INTERRUPTED`), bay availability windows, and versioned schedule headers (`plan_version`).
- **Event coalescing & stateless workers**: Changes (supervisor edits, bay faults, task completions) publish a lightweight `(depot_id, trigger_reason)` message to a depot-partitioned broker (NATS JetStream or Kafka). Workers debounce bursts per depot (e.g., 100–250 ms), load only that depot's ~5,000 tasks and bays, pin already-completed/in-progress work, re-run the scheduling engine on remaining tasks, and commit atomically.
- **No paid services**: Nginx/Envoy, FastAPI, NATS/Kafka, PostgreSQL, Valkey/Redis, and containerized Python/Rust worker replicas are all self-hostable open-source software.

---

### Question 1 — Unreported Charger Failure

> *A charger fails halfway through a task and nobody reports it. How would your system notice, and what happens to that task and the ones waiting on it?*

1. **Detection without human reporting**:
   - The telemetry ingest service tracks periodic charger signals (e.g., OCPP `Heartbeat`, `StatusNotification`, `MeterValues` power kW / current A, and vehicle SoC updates).
   - Two automated detectors run on every active `RUNNING` task:
     - **Liveness watchdog**: If no heartbeat or meter frame arrives within a timeout window (e.g., 60–90 seconds), the charger is flagged `UNREACHABLE`.
     - **Progress-stall detector**: If heartbeats arrive but delivered power drops to ~0 W / current falls below active charging threshold before completion (or an internal hardware fault code is emitted) for longer than a grace period (e.g., 2–3 minutes), the session is flagged `STALLED / FAULTED`.
2. **Preventing silent false completion**:
   - The scheduler and state machine **never** infer task completion from wall-clock time (`now >= start_min + duration_min`). A task transitions to `COMPLETED` only upon an explicit completion signal (OCPP `StopTransaction` at target SoC/energy or explicit supervisor sign-off).
3. **Recording and surfacing the failure**:
   - Inside an atomic database transaction, the bay is marked unavailable from `now` (`unavailable_bay = bay_id, from_min = now`), the interrupted attempt is recorded as `INTERRUPTED` with actual energy/minutes delivered, an audit log entry is written, and a high-priority alert is pushed to the depot supervisor dashboard.
4. **Impact on the interrupted task, dependents, and replan**:
   - **Interrupted task**: Re-queued into the schedulable set with its remaining required work (`remaining_duration` if resumable, or full `duration_min` if atomic), eligible only for healthy compatible bays (`bay_id != failed_bay`). If no compatible healthy bay exists, it transitions to `BLOCKED` and alerts the supervisor.
   - **Dependent tasks**: Any downstream task depending directly or indirectly on the interrupted task remains held back (`dep_ready >= new_finish_min` of the rescheduled task) — or becomes `BLOCKED` if the interrupted task cannot be rescheduled within the night window.
   - **Schedule refresh**: Tasks already `COMPLETED` are locked; tasks currently `RUNNING` on healthy bays remain pinned with their current `bay_id` and `start_min`; the failed bay is given `cutoff = now` (matching Part 4's `BAY_FAULT` model); and the depot worker recomputes the suffix schedule in sub-second time.

---

### Question 2 — Concurrent Supervisor Edits

> *Two supervisors edit the plan at the same moment. How do you prevent a bay being given to two vehicles?*

**Why checking in application code is insufficient**:
Reading a bay's schedule in Python, verifying no overlap in memory, and then writing the new assignment is a classic TOCTOU (time-of-check to time-of-use) race condition. Two concurrent requests can both read the same pre-edit state, both pass validation in application memory, and both commit overlapping intervals to the database.

**Concurrency-safe solution**:
1. **Optimistic Concurrency Control (OCC) via `plan_version`**:
   - Every depot has a `depot_plans` header row with a monotonic `plan_version`. The supervisor UI sends `expected_plan_version` with every edit or manual pin request.
   - Inside a single PostgreSQL `READ COMMITTED` or `SERIALIZABLE` transaction, the server executes:
     ```sql
     UPDATE depot_plans
     SET plan_version = plan_version + 1, updated_at = NOW()
     WHERE depot_id = $1 AND plan_version = $2;
     ```
   - If `0` rows are updated, another edit committed first — the transaction rolls back immediately and returns `409 Conflict`.
2. **Database-enforced bay non-overlap invariant (defense in depth)**:
   - Active bay assignments carry `int4range(start_min, finish_min, '[)')` and a PostgreSQL exclusion constraint:
     ```sql
     EXCLUDE USING gist (
         depot_id WITH =,
         bay_id WITH =,
         int4range(start_min, finish_min, '[)') WITH &&
     )
     ```
   - Alternatively/additionally, mutations touching live bay intervals acquire row locks on the affected bay rows in deterministic `bay_id` order (`SELECT ... FROM bays WHERE depot_id = $1 AND bay_id = ANY($2) ORDER BY bay_id FOR UPDATE`) to serialize conflicting bay writes without deadlocks.
   - Together, OCC prevents lost updates at the plan level while the `GIST` exclusion constraint guarantees at the storage layer that no two tasks can ever occupy overlapping minutes on the same bay.
3. **Conflict resolution and supervisor feedback**:
   - The winning supervisor's edit commits and triggers an async plan refresh/broadcast.
   - The losing supervisor receives HTTP `409 Conflict` containing the current `plan_version` and conflicting bay/task interval; their UI automatically refreshes to the latest committed schedule so they can review the conflict and re-submit if still desired.

---

### Question 3 — Performance, Measurements, and Bottleneck Analysis

#### Benchmark Setup and Environment
- **Script**: `benchmarks/benchmark_scale.py` (`python -m benchmarks.benchmark_scale --sizes 500 2500 5000 --reps 5`).
- **Results artifact**: `benchmarks/benchmark_results.json`.
- **Environment**: Python `3.13.5`, `Windows-11-10.0.26100-SP0`, `Intel64 Family 6 Model 140 Stepping 1` (8 logical cores).
- **Workload shape**: Reproducible synthetic datasets (`seed=42`) matching `kit/data/` characteristics (13 bays: 7 charger, 3 workshop, 3 washbay; 3 scenarios `NORMAL`, `BAY_FAULT`, `BAY_CLOSED`; 0–3 DAG dependencies within a 40-task lookback window; ~2% invalid/cycle tasks plus ~1% duplicates, causing realistic downstream `BLOCKED` cascades). Each size ran 1 warmup pass followed by 5 measured repetitions.

#### Measured Median Runtimes (ms)

| Input Tasks | Runnable Tasks | Part 1 Parse & Validate (ms) | Part 2 Graph Classify (ms) | Part 3 CPM Timing (ms) | Part 4 Schedule (3 Scenarios) (ms) | CSV Write (ms) | Total Pipeline (ms) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 500 | 411 | 9.561 | 5.008 | 5.424 | 69.463 | 12.014 | 97.119 |
| 2,500 | 1,824 | 50.545 | 17.125 | 15.068 | 442.664 | 22.892 | 510.590 |
| 5,000 | 3,243 | 52.599 | 22.926 | 18.863 | 826.031 | 28.200 | 943.729 |

*(Full min/median/max distributions are stored in `benchmarks/benchmark_results.json`.)*

#### Which Part Slows Down First and Why
- **First bottleneck**: **Part 4 (`schedule_all_scenarios`)** dominates at every size and grows faster than earlier stages, consuming **71.5%** of total time at 500 tasks (`69.5 ms / 97.1 ms`), **86.7%** at 2,500 tasks (`442.7 ms / 510.6 ms`), and **87.5%** at 5,000 tasks (`826.0 ms / 943.7 ms`).
- **Why the shape looks like this**:
  - Parts 1, 2, and 3 are single-pass linear $O(V + E)$ algorithms in `V` tasks and `E` edges. Even at 5,000 tasks, all three combined take `94.4 ms` (`52.6 + 22.9 + 18.9 ms`).
  - Part 4 runs **once per scenario** (`3×` multiplier in batch mode), performs heap operations (`waiting`, `available`, `type_heap` in $O(N \log N)$), queries `_select_best_bay` across compatible bays ($O(N \cdot B \log K)$ via `bisect_right` + gap scan), inserts into sorted interval lists (`bisect.insort`), sorts output entries ($O(N \log N)$), and runs full `validate_scenario_schedule` verification ($O(N \log N + E)$).
  - Scaling from 411 → 1,824 → 3,243 runnable tasks (`1.0× → 4.44× → 7.89×`), Part 4 runtime scales `1.0× → 6.37× → 11.89×`, matching mild super-linear $O(S \cdot (N \log N + N \cdot B \log K))$ growth rather than quadratic blow-up.

#### Extrapolation and Optimizations for 600 Depots × 5,000 Tasks
- **Single-depot refresh**: In production, a live refresh only needs **1 scenario** (current depot state) rather than 3 offline scenarios, which extrapolates from `826 ms / 3 ≈ 275 ms` for Part 4 (plus `~40 ms` for Parts 2–3 when parsed data is cached in memory) — already sub-second for a single depot.
- **600-depot fleet extrapolation**: Running 600 single-scenario 5,000-task refreshes sequentially on 1 CPU core would take `~600 × 0.30s ≈ 180s` (not seconds). Horizontal sharding by `depot_id` across e.g. 32 worker cores brings a simultaneous fleet-wide recompute down to `~6s`, and event-driven refreshes only recompute the specific depot(s) that changed.
- **Targeted code optimizations at 5,000 tasks**:
  1. **Bay-tail min-heap per bay type**: When a task has `dep_ready >= bay_tail` (no gap needed), pick the earliest bay in $O(\log B)$ instead of scanning all $B$ bays in `_select_best_bay` (crucial if a 5,000-task depot also has 50–100 bays instead of 13).
  2. **Incremental / suffix-only rescheduling**: Lock completed/running tasks and only re-schedule unstarted tasks.
  3. **Compiled inner scheduling loop**: Moving the scheduler kernel to Rust/Cython (called from Python or worker binary) would typically reduce the `275 ms` Python loop by ~10–30×.
  4. **Conditional validator mode**: Keep `validate_scenario_schedule` always-on in tests/CI and configurable or lightweight in trusted hot paths if needed (though keeping invariant checks fast in $O(N)$ is preferable).

---

### Question 4 — Scheduling Idea and Concrete Weakness

#### How the Implemented Algorithm Works (`depot_night/scheduler.py`)
1. **Remaining critical-path priority**: On the `RUNNABLE` DAG, `compute_remaining_critical_paths` computes `remaining_cp[u] = duration[u] + max(remaining_cp[v])` for all dependents `v` (the longest path from `u` to a sink).
2. **Event-driven per-bay-type two-heap dispatch**:
   - Each bay type maintains a `waiting` min-heap ordered by `dep_ready` (when all predecessors finish) and an `available` max-heap ordered by `(-remaining_cp, -duration, task_order)`.
   - A cross-type `type_heap` advances chronologically to the earliest `(bay_availability_horizon, bay_type)` event and moves ready tasks from `waiting` into `available`.
3. **Earliest feasible bay slot & cutoff tie-breaking**:
   - For the selected task, `_select_best_bay` calls `find_earliest_bay_slot` (binary search + forward gap scan on sorted non-overlapping `bay_intervals`) across all bays matching `task.needs`, enforcing `start + duration <= from_min` when a bay has an unavailability cutoff.
   - Ties among bays are broken deterministically by `(earliest_start, has_no_cutoff, cutoff_rank, bay_input_order, bay_id)`, preferring bays that close sooner when `earliest_start` ties.
4. **Why it is a heuristic, not optimal**: Placement is **non-delay (work-conserving)** and **irrevocable** — whenever a bay is free and any compatible task is ready, it dispatches immediately without lookahead or backtracking.

#### Concrete Input Where It Performs Badly
Consider 2 bays (`B1` type `charger`, `B2` type `washbay`) and 4 tasks (verified in `tests/test_benchmark.py::HeuristicWeaknessExampleTests`):

| task_id | duration_min | needs | depends_on |
|---|---:|---|---|
| `A` | 2 | `washbay` | *(none)* |
| `B` | 10 | `charger` | *(none)* |
| `C` | 10 | `charger` | `A` |
| `D` | 10 | `washbay` | `C` |

- **What our heuristic produces (makespan = 30)**:
  - At `t = 0`, `A` (`washbay`) and `B` (`charger`) are both ready (`dep_ready = 0`), while `C` (`remaining_cp = 20`) is waiting on `A` (`dep_ready = 2`).
  - Because `B1` (`charger`) is free at `t = 0` and `B` is already in `available["charger"]`, the non-delay dispatcher immediately schedules `B` on `B1` at `[0, 10)` and `A` on `B2` at `[0, 2)`.
  - When `A` finishes at `t = 2`, `C` becomes ready, but `B1` is now occupied until `10`, pushing `C` to `[10, 20)` and `D` to `[20, 30)`.
- **Optimal schedule (makespan = 22)**:
  - Leave `B1` intentionally idle during `[0, 2)`, run `A` on `B2` `[0, 2)`, then run `C` on `B1` at `[2, 12)`, followed by `D` on `B2` `[12, 22)` in parallel with `B` on `B1` `[12, 22)`.
- **Trade-off**: Allowing intentional idle-time insertion ("active schedules" / branch-and-bound / CP-SAT) eliminates this 36% makespan gap (`30` vs `22`), at the cost of exponential search complexity instead of fast $O(N \log N)$ list scheduling.
