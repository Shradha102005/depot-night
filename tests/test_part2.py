"""Unit and integration tests for Part 2 (What Can Ever Be Done)."""

import csv
import tempfile
import unittest
from pathlib import Path

from depot_night.cli import main, run_pipeline
from depot_night.graph import classify_task_statuses
from depot_night.models import TaskRow, TaskStatus, TaskStatusResult
from depot_night.validation import collect_task_definitions, validate_definitions

REPO_ROOT = Path(__file__).resolve().parent.parent
EXAMPLE_INPUT_DIR = REPO_ROOT / "kit" / "example" / "input"
EXAMPLE_EXPECTED_PART1 = (
    REPO_ROOT / "kit" / "example" / "expected_output" / "part1_checks.csv"
)
EXAMPLE_EXPECTED_PART2 = (
    REPO_ROOT / "kit" / "example" / "expected_output" / "part2_status.csv"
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


def _classify(rows: list[TaskRow]) -> list[TaskStatusResult]:
    definitions = collect_task_definitions(rows)
    checks = validate_definitions(definitions)
    return classify_task_statuses(definitions, checks)


class Part2ClassificationTests(unittest.TestCase):
    def test_task_with_no_dependencies_is_runnable(self) -> None:
        results = _classify([_row("T1")])
        self.assertEqual(results, [TaskStatusResult("T1", TaskStatus.RUNNABLE)])

    def test_normal_dependency_chain_is_runnable(self) -> None:
        results = _classify(
            [
                _row("T1"),
                _row("T2", depends_on=("T1",)),
                _row("T3", depends_on=("T2",)),
            ]
        )
        self.assertEqual(
            results,
            [
                TaskStatusResult("T1", TaskStatus.RUNNABLE),
                TaskStatusResult("T2", TaskStatus.RUNNABLE),
                TaskStatusResult("T3", TaskStatus.RUNNABLE),
            ],
        )

    def test_invalid_tasks_from_part1_issues(self) -> None:
        results = _classify(
            [
                _row("T_BAD_DUR", duration="0"),
                _row("T_SELF", depends_on=("T_SELF",)),
                _row("T_UNK", depends_on=("T_MISSING",)),
            ]
        )
        self.assertEqual(
            results,
            [
                TaskStatusResult("T_BAD_DUR", TaskStatus.INVALID),
                TaskStatusResult("T_SELF", TaskStatus.INVALID),
                TaskStatusResult("T_UNK", TaskStatus.INVALID),
            ],
        )

    def test_direct_and_indirect_dependents_of_invalid_are_blocked(self) -> None:
        results = _classify(
            [
                _row("T_INV", duration="ten"),
                _row("T_DIRECT", depends_on=("T_INV",)),
                _row("T_INDIRECT", depends_on=("T_DIRECT",)),
            ]
        )
        self.assertEqual(
            results,
            [
                TaskStatusResult("T_INV", TaskStatus.INVALID),
                TaskStatusResult("T_DIRECT", TaskStatus.BLOCKED),
                TaskStatusResult("T_INDIRECT", TaskStatus.BLOCKED),
            ],
        )

    def test_two_task_cycle_both_marked_cycle(self) -> None:
        results = _classify(
            [
                _row("A", depends_on=("B",)),
                _row("B", depends_on=("A",)),
            ]
        )
        self.assertEqual(
            results,
            [
                TaskStatusResult("A", TaskStatus.CYCLE),
                TaskStatusResult("B", TaskStatus.CYCLE),
            ],
        )

    def test_three_or_more_task_cycle_all_marked_cycle(self) -> None:
        results = _classify(
            [
                _row("A", depends_on=("C",)),
                _row("B", depends_on=("A",)),
                _row("C", depends_on=("B",)),
            ]
        )
        self.assertEqual(
            results,
            [
                TaskStatusResult("A", TaskStatus.CYCLE),
                TaskStatusResult("B", TaskStatus.CYCLE),
                TaskStatusResult("C", TaskStatus.CYCLE),
            ],
        )

    def test_tasks_depending_on_cycle_or_blocked_are_blocked(self) -> None:
        results = _classify(
            [
                _row("C1", depends_on=("C2",)),
                _row("C2", depends_on=("C1",)),
                _row("B1", depends_on=("C1",)),
                _row("B2", depends_on=("B1",)),
            ]
        )
        self.assertEqual(
            results,
            [
                TaskStatusResult("C1", TaskStatus.CYCLE),
                TaskStatusResult("C2", TaskStatus.CYCLE),
                TaskStatusResult("B1", TaskStatus.BLOCKED),
                TaskStatusResult("B2", TaskStatus.BLOCKED),
            ],
        )

    def test_disconnected_runnable_component(self) -> None:
        results = _classify(
            [
                _row("C1", depends_on=("C2",)),
                _row("C2", depends_on=("C1",)),
                _row("R1"),
                _row("R2", depends_on=("R1",)),
            ]
        )
        self.assertEqual(
            results,
            [
                TaskStatusResult("C1", TaskStatus.CYCLE),
                TaskStatusResult("C2", TaskStatus.CYCLE),
                TaskStatusResult("R1", TaskStatus.RUNNABLE),
                TaskStatusResult("R2", TaskStatus.RUNNABLE),
            ],
        )

    def test_duplicate_task_id_uses_first_definition(self) -> None:
        results = _classify(
            [
                _row("T1"),
                _row("T2", depends_on=("T1",)),
                _row("T2", duration="0", depends_on=("T999",)),
                _row("T3", duration="0"),
                _row("T3", duration="10", depends_on=()),
            ]
        )
        self.assertEqual(
            results,
            [
                TaskStatusResult("T1", TaskStatus.RUNNABLE),
                TaskStatusResult("T2", TaskStatus.RUNNABLE),
                TaskStatusResult("T3", TaskStatus.INVALID),
            ],
        )

    def test_valid_task_in_cycle_that_also_depends_on_invalid_is_cycle(self) -> None:
        results = _classify(
            [
                _row("X_INV", duration="0"),
                _row("A", depends_on=("B", "X_INV")),
                _row("B", depends_on=("A",)),
                _row("DOWNSTREAM", depends_on=("A",)),
            ]
        )
        self.assertEqual(
            results,
            [
                TaskStatusResult("X_INV", TaskStatus.INVALID),
                TaskStatusResult("A", TaskStatus.CYCLE),
                TaskStatusResult("B", TaskStatus.CYCLE),
                TaskStatusResult("DOWNSTREAM", TaskStatus.BLOCKED),
            ],
        )

    def test_long_dependency_chain_and_long_cycle_avoid_recursion_limit(self) -> None:
        chain_len = 3000
        rows = [_row("L0")]
        for idx in range(1, chain_len):
            rows.append(_row(f"L{idx}", depends_on=(f"L{idx - 1}",)))

        cycle_len = 2500
        rows.append(_row("C0", depends_on=(f"C{cycle_len - 1}",)))
        for idx in range(1, cycle_len):
            rows.append(_row(f"C{idx}", depends_on=(f"C{idx - 1}",)))

        results = _classify(rows)
        self.assertEqual(len(results), chain_len + cycle_len)
        self.assertTrue(
            all(r.status == TaskStatus.RUNNABLE for r in results[:chain_len])
        )
        self.assertTrue(
            all(r.status == TaskStatus.CYCLE for r in results[chain_len:])
        )


class Part2IntegrationTests(unittest.TestCase):
    def test_supplied_example_matches_expected_outputs_exactly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            out_dir = Path(tmp_dir) / "out"
            part1_path, part2_path = run_pipeline(EXAMPLE_INPUT_DIR, out_dir)

            self.assertEqual(part1_path, out_dir / "part1_checks.csv")
            self.assertEqual(part2_path, out_dir / "part2_status.csv")
            self.assertEqual(
                sorted(p.name for p in out_dir.iterdir()),
                ["part1_checks.csv", "part2_status.csv"],
            )

            self.assertEqual(
                part1_path.read_bytes(), EXAMPLE_EXPECTED_PART1.read_bytes()
            )
            self.assertEqual(
                part2_path.read_bytes(), EXAMPLE_EXPECTED_PART2.read_bytes()
            )

    def test_cli_generates_part1_and_part2_only_with_order_preserved(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            data_dir = Path(tmp_dir) / "data"
            out_dir = Path(tmp_dir) / "out"
            data_dir.mkdir()
            (data_dir / "tasks.csv").write_text(
                "task_id,duration_min,needs,depends_on\n"
                "T_Z,5,charger,\n"
                "T_B,10,washbay,T_C\n"
                "T_C,10,washbay,T_B\n"
                "T_A,7,workshop,T_Z\n"
                "T_Z,5,charger,\n",
                encoding="utf-8",
            )

            exit_code = main(["--data", str(data_dir), "--out", str(out_dir)])
            self.assertEqual(exit_code, 0)
            self.assertEqual(
                sorted(p.name for p in out_dir.iterdir()),
                ["part1_checks.csv", "part2_status.csv"],
            )

            with (out_dir / "part2_status.csv").open(
                "r", newline="", encoding="utf-8"
            ) as handle:
                rows = list(csv.reader(handle))

            self.assertEqual(
                rows,
                [
                    ["task_id", "status"],
                    ["T_Z", "RUNNABLE"],
                    ["T_B", "CYCLE"],
                    ["T_C", "CYCLE"],
                    ["T_A", "RUNNABLE"],
                ],
            )
