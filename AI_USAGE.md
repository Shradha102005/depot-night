# AI Usage Declaration

This file documents AI tool usage during the implementation of Depot Night.

## Tools Used

- **Google Antigravity (Gemini)**: Used to scaffold the Python package structure, implement Parts 1–4 (`depot_night/`), write unit and integration tests (`tests/`), configure `Makefile`, and update `README.md` and `NOTES.md`.

## How Output Was Verified

- Every generated module and rule was checked against `SE2_Depot_Night.pdf` and `kit/example/expected_output/`.
- Automated tests were written and executed with both `unittest` and `pytest` (including byte-for-byte comparison against `kit/example/expected_output/part1_checks.csv`, `part2_status.csv`, and `part3_timing.csv`, independent schedule validation of `part4_schedule.csv` on both the example and full datasets, synthetic 3,000-node chain and 2,500-node cycle stress tests, and a 1,500-task multi-scenario scheduling benchmark).
- Cross-checked the 700-task `kit/data/tasks.csv` run outputs (`part1_checks.csv`, `part2_status.csv`, `part3_timing.csv`, and `part4_schedule.csv`) by validating every scenario schedule and inspecting makespans (`NORMAL`: 631, `BAY_FAULT`: 635, `BAY_CLOSED`: 735).

## Issues Caught and Corrected

- **Part 4 scheduler contention scaling**: An initial single-heap lazy-invalidation prototype suffered `O(N^2)` re-evaluations and `O(N)` interval scans when hundreds of ready tasks targeted a single bay, taking ~9.25s on a 1,500-task synthetic benchmark. Replacing it with per-bay-type `waiting`/`available` heaps and `bisect`-assisted gap lookup cut the entire 66-test suite (including the 1,500-task benchmark) to under 0.5s.
- **Test expectation alignment with priority rules**: `test_bay_unavailable_from_minute_zero_gets_no_tasks` initially expected `{0, 5}` start times for tasks of durations 5 and 7, whereas critical-path priority schedules the 7-minute task before the 5-minute task (`{0, 7}`).
- **CLI regression test scope as parts are added**: Integration tests for earlier parts were scoped to `run_part1`, `run_part2`, and `run_part3` so each part's standalone test remains isolated while `run_pipeline` / `main()` integration tests verify all four parts together.
- **Duration parsing edge cases**: Python's built-in `int()` accepts numeric underscores (`1_0`) and Unicode digits; explicit ASCII digit regex validation (`^[0-9]+$`) was added before integer conversion so malformed durations are reliably flagged as `BAD_DURATION`.
- **Windows `Makefile` compatibility**: Defaulting the `Makefile` interpreter unconditionally to `python3` fails on Windows environments where `python3` is a Microsoft Store stub; an `ifeq ($(OS),Windows_NT)` conditional was added to select `python` on Windows and `python3` on POSIX/WSL.
