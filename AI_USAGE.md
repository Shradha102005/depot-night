# AI Usage Declaration

This file documents AI tool usage during the implementation of Depot Night.

## Tools Used

- **Google Antigravity (Gemini)**: Used to scaffold the Python package structure, implement Parts 1 and 2 (`depot_night/`), write unit and integration tests (`tests/`), configure `Makefile`, and draft `README.md` and `NOTES.md`.

## How Output Was Verified

- Every generated module and rule was checked against `SE2_Depot_Night.pdf` and `kit/example/expected_output/`.
- Automated tests were written and executed with both `unittest` and `pytest` (including byte-for-byte comparison against `kit/example/expected_output/part1_checks.csv` and `kit/example/expected_output/part2_status.csv`, plus synthetic 3,000-node chain and 2,500-node cycle stress tests).
- Cross-checked the 700-task `kit/data/tasks.csv` run outputs (`part1_checks.csv` and `part2_status.csv`) by inspecting invalid and cyclic task rows directly against `kit/data/tasks.csv`.

## Issues Caught and Corrected

- **CLI regression test scope between Part 1 and Part 2**: An initial Part 1 integration test asserted that calling the top-level CLI `main()` produced only `part1_checks.csv`. When Part 2 extended `main()` to generate both `part1_checks.csv` and `part2_status.csv`, the Part 1 test was updated to target `run_part1()` directly while Part 2 integration tests verify `main()` produces both CSVs (and no placeholders for Parts 3 and 4).
- **Duration parsing edge cases**: Python's built-in `int()` accepts numeric underscores (`1_0`) and Unicode digits; explicit ASCII digit regex validation (`^[0-9]+$`) was added before integer conversion so malformed durations are reliably flagged as `BAD_DURATION`.
- **Windows `Makefile` compatibility**: Defaulting the `Makefile` interpreter unconditionally to `python3` fails on Windows environments where `python3` is a Microsoft Store stub; an `ifeq ($(OS),Windows_NT)` conditional was added to select `python` on Windows and `python3` on POSIX/WSL.
