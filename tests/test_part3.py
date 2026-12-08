"""Unit and integration tests for Part 3 (Timing with Unlimited Bays)."""

import csv
import tempfile
import unittest
from pathlib import Path

from depot_night.cli import main, run_pipeline
from depot_night.graph import classify_task_statuses
from depot_night.models import TaskRow, TaskTimingResult
from depot_night.timing import compute_cpm_timings
from depot_night.validation import collect_task_definitions, validate_definitions

REPO_ROOT = Path(__file__).resolve().parent.parent
EXAMPLE_INPUT_DIR = REPO_ROOT / "kit" / "example" / "input"
EXAMPLE_EXPECTED_PART1 = (
    REPO_ROOT / "kit" / "example" / "expected_output" / "part1_checks.csv"
)
EXAMPLE_EXPECTED_PART2 = (
    REPO_ROOT / "kit" / "example" / "expected_output" / "part2_status.csv"
)
EXAMPLE_EXPECTED_PART3 = (
    REPO_ROOT / "kit" / "example" / "expected_output" / "part3_timing.csv"
)


def _row(
    task_id: str,
    duration: str = "10",
    depends_on: tuple[str, ...] = (),
    needs: str = "charger",
) -> TaskRow:
    return TaskRow(
        task_id=task_id,
        raw_duration=duration,
        needs=needs,
        depends_on=depends_on,
    )


def _compute_timings(rows: list[TaskRow]) -> list[TaskTimingResult]:
    definitions = collect_task_definitions(rows)
    checks = validate_definitions(definitions)
    statuses = classify_task_statuses(definitions, checks)
    return compute_cpm_timings(definitions, statuses)


class Part3CpmTests(unittest.TestCase):
    def test_single_task_with_no_dependencies(self) -> None:
        results = _compute_timings([_row("T1", duration="12")])
        self.assertEqual(
            results,
            [TaskTimingResult("T1", 0, 12, 0, 1)],
        )

    def test_simple_dependency_chain(self) -> None:
        results = _compute_timings(
            [
                _row("T1", duration="5"),
                _row("T2", duration="8", depends_on=("T1",)),
                _row("T3", duration="4", depends_on=("T2",)),
            ]
        )
        self.assertEqual(
            results,
            [
                TaskTimingResult("T1", 0, 5, 0, 1),
                TaskTimingResult("T2", 5, 13, 0, 1),
                TaskTimingResult("T3", 13, 17, 0, 1),
            ],
        )

    def test_multiple_dependencies_uses_max_dependency_finish(self) -> None:
        results = _compute_timings(
            [
                _row("A", duration="4"),
                _row("B", duration="10"),
                _row("C", duration="6", depends_on=("A", "B")),
            ]
        )
        self.assertEqual(
            results,
            [
                TaskTimingResult("A", 0, 4, 6, 0),
                TaskTimingResult("B", 0, 10, 0, 1),
                TaskTimingResult("C", 10, 16, 0, 1),
            ],
        )

    def test_multiple_dependents_uses_min_dependent_latest_start(self) -> None:
        results = _compute_timings(
            [
                _row("ROOT", duration="5"),
                _row("FAST_BRANCH", duration="3", depends_on=("ROOT",)),
                _row("SLOW_BRANCH", duration="12", depends_on=("ROOT",)),
                _row("FAST_TAIL", duration="2", depends_on=("FAST_BRANCH",)),
            ]
        )
        # Project finish = 5 + 12 = 17.
        # SLOW_BRANCH: ES=5, EF=17, LS=5, LF=17, slack=0
        # FAST_TAIL: ES=8, EF=10, LF=17, LS=15, slack=7
        # FAST_BRANCH: ES=5, EF=8, LF=15, LS=12, slack=7
        # ROOT: LF = min(LS(FAST_BRANCH)=12, LS(SLOW_BRANCH)=5) = 5, LS=0, slack=0
        self.assertEqual(
            results,
            [
                TaskTimingResult("ROOT", 0, 5, 0, 1),
                TaskTimingResult("FAST_BRANCH", 5, 8, 7, 0),
                TaskTimingResult("SLOW_BRANCH", 5, 17, 0, 1),
                TaskTimingResult("FAST_TAIL", 8, 10, 7, 0),
            ],
        )

    def test_independent_tasks_and_positive_slack(self) -> None:
        results = _compute_timings(
            [
                _row("SHORT", duration="7"),
                _row("LONG", duration="20"),
                _row("MED", duration="11"),
            ]
        )
        self.assertEqual(
            results,
            [
                TaskTimingResult("SHORT", 0, 7, 13, 0),
                TaskTimingResult("LONG", 0, 20, 0, 1),
                TaskTimingResult("MED", 0, 11, 9, 0),
            ],
        )

    def test_disconnected_dependency_chains(self) -> None:
        results = _compute_timings(
            [
                _row("A1", duration="6"),
                _row("A2", duration="9", depends_on=("A1",)),
                _row("B1", duration="10"),
                _row("B2", duration="15", depends_on=("B1",)),
            ]
        )
        # Chain A finish = 15 (slack 10), Chain B finish = 25 (slack 0)
        self.assertEqual(
            results,
            [
                TaskTimingResult("A1", 0, 6, 10, 0),
                TaskTimingResult("A2", 6, 15, 10, 0),
                TaskTimingResult("B1", 0, 10, 0, 1),
                TaskTimingResult("B2", 10, 25, 0, 1),
            ],
        )

    def test_multiple_critical_paths(self) -> None:
        results = _compute_timings(
            [
                _row("START", duration="5"),
                _row("TOP", duration="10", depends_on=("START",)),
                _row("BOT", duration="10", depends_on=("START",)),
                _row("END", duration="4", depends_on=("TOP", "BOT")),
                _row("SIDE", duration="19"),
            ]
        )
        self.assertEqual(
            results,
            [
                TaskTimingResult("START", 0, 5, 0, 1),
                TaskTimingResult("TOP", 5, 15, 0, 1),
                TaskTimingResult("BOT", 5, 15, 0, 1),
                TaskTimingResult("END", 15, 19, 0, 1),
                TaskTimingResult("SIDE", 0, 19, 0, 1),
            ],
        )

    def test_only_runnable_tasks_appear_and_order_is_preserved(self) -> None:
        results = _compute_timings(
            [
                _row("T_INV", duration="0"),
                _row("T_C1", duration="5", depends_on=("T_C2",)),
                _row("T_C2", duration="5", depends_on=("T_C1",)),
                _row("T_BLK", duration="5", depends_on=("T_INV",)),
                _row("T_BLK_CYC", duration="5", depends_on=("T_C1",)),
                _row("T_Z", duration="7", depends_on=("T_A",)),
                _row("T_A", duration="3"),
            ]
        )
        # Note T_Z appears before T_A in input, so output preserves [T_Z, T_A].
        self.assertEqual(
            results,
            [
                TaskTimingResult("T_Z", 3, 10, 0, 1),
                TaskTimingResult("T_A", 0, 3, 0, 1),
            ],
        )

    def test_no_runnable_tasks_returns_empty_list(self) -> None:
        results = _compute_timings(
            [
                _row("T_INV", duration="-1"),
                _row("T_BLK", duration="5", depends_on=("T_INV",)),
            ]
        )
        self.assertEqual(results, [])

    def test_long_dependency_chain_avoids_recursion_limit(self) -> None:
        chain_len = 3000
        rows = [_row("L0", duration="2")]
        for idx in range(1, chain_len):
            rows.append(_row(f"L{idx}", duration="3", depends_on=(f"L{idx - 1}",)))

        results = _compute_timings(rows)
        self.assertEqual(len(results), chain_len)
        self.assertEqual(results[0], TaskTimingResult("L0", 0, 2, 0, 1))
        self.assertEqual(
            results[-1],
            TaskTimingResult(
                f"L{chain_len - 1}",
                2 + 3 * (chain_len - 2),
                2 + 3 * (chain_len - 1),
                0,
                1,
            ),
        )


class Part3IntegrationTests(unittest.TestCase):
    def test_supplied_example_matches_expected_outputs_exactly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            out_dir = Path(tmp_dir) / "out"
            part1_path, part2_path, part3_path = run_pipeline(
                EXAMPLE_INPUT_DIR, out_dir
            )

            self.assertEqual(part1_path, out_dir / "part1_checks.csv")
            self.assertEqual(part2_path, out_dir / "part2_status.csv")
            self.assertEqual(part3_path, out_dir / "part3_timing.csv")
            self.assertEqual(
                sorted(p.name for p in out_dir.iterdir()),
                ["part1_checks.csv", "part2_status.csv", "part3_timing.csv"],
            )

            self.assertEqual(
                part1_path.read_bytes(), EXAMPLE_EXPECTED_PART1.read_bytes()
            )
            self.assertEqual(
                part2_path.read_bytes(), EXAMPLE_EXPECTED_PART2.read_bytes()
            )
            self.assertEqual(
                part3_path.read_bytes(), EXAMPLE_EXPECTED_PART3.read_bytes()
            )

    def test_cli_generates_parts_1_2_3_with_exact_headers_and_order(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            data_dir = Path(tmp_dir) / "data"
            out_dir = Path(tmp_dir) / "out"
            data_dir.mkdir()
            (data_dir / "tasks.csv").write_text(
                "task_id,duration_min,needs,depends_on\n"
                "T_LATE,4,charger,T_EARLY\n"
                "T_BAD,0,charger,\n"
                "T_EARLY,6,washbay,\n"
                "T_SLACK,3,workshop,\n",
                encoding="utf-8",
            )

            exit_code = main(["--data", str(data_dir), "--out", str(out_dir)])
            self.assertEqual(exit_code, 0)
            self.assertEqual(
                sorted(p.name for p in out_dir.iterdir()),
                ["part1_checks.csv", "part2_status.csv", "part3_timing.csv"],
            )

            with (out_dir / "part3_timing.csv").open(
                "r", newline="", encoding="utf-8"
            ) as handle:
                rows = list(csv.reader(handle))

            self.assertEqual(
                rows,
                [
                    [
                        "task_id",
                        "earliest_start",
                        "earliest_finish",
                        "slack",
                        "critical",
                    ],
                    ["T_LATE", "6", "10", "0", "1"],
                    ["T_EARLY", "0", "6", "0", "1"],
                    ["T_SLACK", "0", "3", "7", "0"],
                ],
            )
