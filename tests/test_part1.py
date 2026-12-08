"""Unit and integration tests for Part 1 (Find Broken Task Entries)."""

import csv
import tempfile
import unittest
from pathlib import Path

from depot_night.cli import main, run_part1
from depot_night.io_csv import parse_dependencies, read_tasks_csv
from depot_night.models import Issue, TaskCheckResult, TaskRow
from depot_night.validation import parse_positive_whole_number, validate_tasks

REPO_ROOT = Path(__file__).resolve().parent.parent
EXAMPLE_INPUT_DIR = REPO_ROOT / "kit" / "example" / "input"
EXAMPLE_EXPECTED_PART1 = (
    REPO_ROOT / "kit" / "example" / "expected_output" / "part1_checks.csv"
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


class DurationParsingTests(unittest.TestCase):
    def test_valid_positive_whole_numbers(self) -> None:
        self.assertEqual(parse_positive_whole_number("1"), 1)
        self.assertEqual(parse_positive_whole_number("42"), 42)
        self.assertEqual(parse_positive_whole_number(" 15 "), 15)

    def test_zero_negative_and_malformed_durations(self) -> None:
        invalid_values = ["0", "-1", "-5", "ten", "", "   ", "3.5", "3.0", "1_0", "+5"]
        for raw in invalid_values:
            with self.subTest(raw=raw):
                self.assertIsNone(parse_positive_whole_number(raw))


class DependencyParsingTests(unittest.TestCase):
    def test_empty_and_multiple_dependencies(self) -> None:
        self.assertEqual(parse_dependencies(""), ())
        self.assertEqual(parse_dependencies("   "), ())
        self.assertEqual(parse_dependencies("T0001"), ("T0001",))
        self.assertEqual(
            parse_dependencies("T0001|T0002|T0003"),
            ("T0001", "T0002", "T0003"),
        )
        self.assertEqual(parse_dependencies(" T0001 | T0002 "), ("T0001", "T0002"))


class Part1ValidationTests(unittest.TestCase):
    def test_valid_task_and_empty_dependency_field(self) -> None:
        rows = [_row("T0001", duration="12", depends_on=())]
        self.assertEqual(
            validate_tasks(rows),
            [TaskCheckResult("T0001", Issue.OK)],
        )

    def test_zero_negative_and_non_numeric_durations(self) -> None:
        rows = [
            _row("T_ZERO", duration="0"),
            _row("T_NEG", duration="-5"),
            _row("T_TEXT", duration="ten"),
            _row("T_FLOAT", duration="4.5"),
            _row("T_EMPTY", duration=""),
        ]
        results = validate_tasks(rows)
        self.assertEqual(
            results,
            [
                TaskCheckResult("T_ZERO", Issue.BAD_DURATION),
                TaskCheckResult("T_NEG", Issue.BAD_DURATION),
                TaskCheckResult("T_TEXT", Issue.BAD_DURATION),
                TaskCheckResult("T_FLOAT", Issue.BAD_DURATION),
                TaskCheckResult("T_EMPTY", Issue.BAD_DURATION),
            ],
        )

    def test_self_dependency(self) -> None:
        rows = [
            _row("T1", duration="10"),
            _row("T2", duration="10", depends_on=("T1", "T2")),
        ]
        self.assertEqual(
            validate_tasks(rows),
            [
                TaskCheckResult("T1", Issue.OK),
                TaskCheckResult("T2", Issue.SELF_DEPENDENCY),
            ],
        )

    def test_unknown_dependency(self) -> None:
        rows = [
            _row("T1", duration="10", depends_on=("T999",)),
        ]
        self.assertEqual(
            validate_tasks(rows),
            [TaskCheckResult("T1", Issue.UNKNOWN_DEPENDENCY)],
        )

    def test_multiple_dependencies_all_known(self) -> None:
        rows = [
            _row("T1", duration="5"),
            _row("T2", duration="8"),
            _row("T3", duration="12", depends_on=("T1", "T2")),
        ]
        self.assertEqual(
            validate_tasks(rows),
            [
                TaskCheckResult("T1", Issue.OK),
                TaskCheckResult("T2", Issue.OK),
                TaskCheckResult("T3", Issue.OK),
            ],
        )

    def test_duplicate_task_id(self) -> None:
        rows = [
            _row("T1", duration="10"),
            _row("T1", duration="10"),
        ]
        self.assertEqual(
            validate_tasks(rows),
            [TaskCheckResult("T1", Issue.DUPLICATE)],
        )

    def test_duplicate_uses_first_occurrence_as_definition(self) -> None:
        rows = [
            _row("T1", duration="10", depends_on=()),
            _row("T1", duration="bad", depends_on=("T999",)),
        ]
        self.assertEqual(
            validate_tasks(rows),
            [TaskCheckResult("T1", Issue.DUPLICATE)],
        )

    def test_duplicate_where_first_occurrence_has_higher_priority_issue(self) -> None:
        rows = [
            _row("T_BAD_DUR", duration="0", depends_on=("T_BAD_DUR", "T_MISSING")),
            _row("T_BAD_DUR", duration="10"),
            _row("T_SELF", duration="10", depends_on=("T_SELF", "T_MISSING")),
            _row("T_SELF", duration="10"),
            _row("T_UNK", duration="10", depends_on=("T_MISSING",)),
            _row("T_UNK", duration="10"),
        ]
        self.assertEqual(
            validate_tasks(rows),
            [
                TaskCheckResult("T_BAD_DUR", Issue.BAD_DURATION),
                TaskCheckResult("T_SELF", Issue.SELF_DEPENDENCY),
                TaskCheckResult("T_UNK", Issue.UNKNOWN_DEPENDENCY),
            ],
        )

    def test_depending_on_existing_invalid_task_is_ok_in_part1(self) -> None:
        rows = [
            _row("T1", duration="ten"),
            _row("T2", duration="15", depends_on=("T1",)),
        ]
        self.assertEqual(
            validate_tasks(rows),
            [
                TaskCheckResult("T1", Issue.BAD_DURATION),
                TaskCheckResult("T2", Issue.OK),
            ],
        )

    def test_preserves_first_occurrence_order(self) -> None:
        rows = [
            _row("T_C", duration="5"),
            _row("T_A", duration="5"),
            _row("T_B", duration="5"),
            _row("T_A", duration="5"),
            _row("T_D", duration="5"),
        ]
        results = validate_tasks(rows)
        self.assertEqual(
            [r.task_id for r in results],
            ["T_C", "T_A", "T_B", "T_D"],
        )
        self.assertEqual(
            [r.issue for r in results],
            [Issue.OK, Issue.DUPLICATE, Issue.OK, Issue.OK],
        )


class Part1IntegrationTests(unittest.TestCase):
    def test_supplied_example_matches_expected_output_exactly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            out_dir = Path(tmp_dir) / "out"
            output_path = run_part1(EXAMPLE_INPUT_DIR, out_dir)

            self.assertEqual(output_path, out_dir / "part1_checks.csv")
            self.assertEqual(
                [p.name for p in out_dir.iterdir()],
                ["part1_checks.csv"],
            )

            actual_bytes = output_path.read_bytes()
            expected_bytes = EXAMPLE_EXPECTED_PART1.read_bytes()
            self.assertEqual(actual_bytes, expected_bytes)

    def test_cli_generates_only_part1_checks_with_exact_headers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            data_dir = Path(tmp_dir) / "data"
            out_dir = Path(tmp_dir) / "out"
            data_dir.mkdir()
            (data_dir / "tasks.csv").write_text(
                "task_id,duration_min,needs,depends_on\n"
                "T10,5,charger,\n"
                "T02,-1,washbay,T10\n",
                encoding="utf-8",
            )

            exit_code = main(["--data", str(data_dir), "--out", str(out_dir)])
            self.assertEqual(exit_code, 0)

            files = sorted(p.name for p in out_dir.iterdir())
            self.assertEqual(files, ["part1_checks.csv"])

            with (out_dir / "part1_checks.csv").open(
                "r", newline="", encoding="utf-8"
            ) as handle:
                rows = list(csv.reader(handle))

            self.assertEqual(
                rows,
                [
                    ["task_id", "issue"],
                    ["T10", "OK"],
                    ["T02", "BAD_DURATION"],
                ],
            )

    def test_empty_tasks_file_writes_header_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            data_dir = Path(tmp_dir) / "data"
            out_dir = Path(tmp_dir) / "out"
            data_dir.mkdir()
            (data_dir / "tasks.csv").write_text(
                "task_id,duration_min,needs,depends_on\n",
                encoding="utf-8",
            )

            run_part1(data_dir, out_dir)
            with (out_dir / "part1_checks.csv").open(
                "r", newline="", encoding="utf-8"
            ) as handle:
                rows = list(csv.reader(handle))

            self.assertEqual(rows, [["task_id", "issue"]])

    def test_missing_required_column_raises_value_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            bad_csv = Path(tmp_dir) / "tasks.csv"
            bad_csv.write_text("task_id,duration_min\nT1,5\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                read_tasks_csv(bad_csv)
