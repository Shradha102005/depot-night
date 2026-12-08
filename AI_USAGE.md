# AI Usage Declaration

This file documents AI tool usage during the implementation of Depot Night.

## Tools Used

- **Google Antigravity (Gemini)**: Used to scaffold the Python package structure, implement Parts 1, 2, and 3 (`depot_night/`), write unit and integration tests (`tests/`), configure `Makefile`, and update `README.md` and `NOTES.md`.

## How Output Was Verified

- Every generated module and rule was checked against `SE2_Depot_Night.pdf` and `kit/example/expected_output/`.
- Automated tests were written and executed with both `unittest` and `pytest` (including byte-for-byte comparison against `kit/example/expected_output/part1_checks.csv`, `part2_status.csv`, and `part3_timing.csv`, plus synthetic 3,000-node chain and 2,500-node cycle stress tests).
- Cross-checked the 700-task `kit/data/tasks.csv` run outputs (`part1_checks.csv`, `part2_status.csv`, and `part3_timing.csv`) by inspecting invalid, cyclic, and runnable timing counts.

## Issues Caught and Corrected

- **CLI regression test scope as parts are added**: Integration tests for earlier parts were scoped to `run_part1` and `run_part2` so each part's standalone test remains isolated while `run_pipeline` / `main()` integration tests verify all active parts together without creating placeholder outputs for unfinished parts.
- **Duration parsing edge cases**: Python's built-in `int()` accepts numeric underscores (`1_0`) and Unicode digits; explicit ASCII digit regex validation (`^[0-9]+$`) was added before integer conversion so malformed durations are reliably flagged as `BAD_DURATION`.
- **Windows `Makefile` compatibility**: Defaulting the `Makefile` interpreter unconditionally to `python3` fails on Windows environments where `python3` is a Microsoft Store stub; an `ifeq ($(OS),Windows_NT)` conditional was added to select `python` on Windows and `python3` on POSIX/WSL.
