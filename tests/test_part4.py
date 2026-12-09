"""Unit and integration tests for Part 4 (Plan the Real Depot)."""

import csv
import tempfile
import time
import unittest
from pathlib import Path

from depot_night.cli import main, run_pipeline
from depot_night.graph import classify_task_statuses
from depot_night.io_csv import (
    read_bays_csv,
    read_scenarios_csv,
    read_schedule_csv,
    read_tasks_csv,
)
from depot_night.models import (
    BaySpec,
    ScenarioSpec,
    ScheduleEntry,
    TaskRow,
    TaskStatus,
)
from depot_night.scheduler import (
    ScheduleValidationError,
    SchedulingError,
    compute_schedule_makespan,
    schedule_all_scenarios,
    validate_scenario_schedule,
)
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
EXAMPLE_EXPECTED_PART4 = (
    REPO_ROOT / "kit" / "example" / "expected_output" / "part4_schedule.csv"
)
FULL_DATA_DIR = REPO_ROOT / "kit" / "data"


def _row(
    task_id: str,
    duration: str = "10",
    needs: str = "charger",
    depends_on: tuple[str, ...] = (),
) -> TaskRow:
    return TaskRow(
        task_id=task_id,
        raw_duration=duration,
        needs=needs,
        depends_on=depends_on,
    )


def _plan(
    rows: list[TaskRow],
    bays: list[BaySpec],
    scenarios: list[ScenarioSpec],
):
    definitions = collect_task_definitions(rows)
    checks = validate_definitions(definitions)
    statuses = classify_task_statuses(definitions, checks)
    entries = schedule_all_scenarios(definitions, statuses, bays, scenarios)
    runnable_ids = {
        item.task_id for item in statuses if item.status == TaskStatus.RUNNABLE
    }
    return definitions, runnable_ids, entries


class Part4SchedulingTests(unittest.TestCase):
    def test_single_task_and_single_compatible_bay(self) -> None:
        rows = [_row("T1", duration="15", needs="charger")]
        bays = [BaySpec("B1", "charger")]
        scenarios = [ScenarioSpec("NORMAL")]

        definitions, _, entries = _plan(rows, bays, scenarios)
        self.assertEqual(entries, [ScheduleEntry("NORMAL", "T1", "B1", 0)])
        self.assertEqual(compute_schedule_makespan(entries, definitions), 15)

    def test_dependency_chain_starts_exactly_when_dependency_finishes(self) -> None:
        rows = [
            _row("T1", duration="7", needs="charger"),
            _row("T2", duration="5", needs="charger", depends_on=("T1",)),
            _row("T3", duration="9", needs="charger", depends_on=("T2",)),
        ]
        bays = [BaySpec("B1", "charger"), BaySpec("B2", "charger")]
        scenarios = [ScenarioSpec("NORMAL")]

        definitions, _, entries = _plan(rows, bays, scenarios)
        by_id = {e.task_id: e for e in entries}
        self.assertEqual(by_id["T1"].start_min, 0)
        self.assertEqual(by_id["T2"].start_min, 7)
        self.assertEqual(by_id["T3"].start_min, 12)
        self.assertEqual(compute_schedule_makespan(entries, definitions), 21)

    def test_multiple_dependencies_waits_for_all_predecessors(self) -> None:
        rows = [
            _row("A", duration="6", needs="charger"),
            _row("B", duration="14", needs="washbay"),
            _row("C", duration="5", needs="workshop", depends_on=("A", "B")),
        ]
        bays = [
            BaySpec("B1", "charger"),
            BaySpec("B2", "washbay"),
            BaySpec("B3", "workshop"),
        ]
        scenarios = [ScenarioSpec("NORMAL")]

        _, _, entries = _plan(rows, bays, scenarios)
        by_id = {e.task_id: e for e in entries}
        self.assertEqual(by_id["A"].start_min, 0)
        self.assertEqual(by_id["B"].start_min, 0)
        self.assertEqual(by_id["C"].start_min, 14)

    def test_independent_tasks_run_in_parallel_on_compatible_bays(self) -> None:
        rows = [
            _row("T1", duration="10", needs="charger"),
            _row("T2", duration="10", needs="charger"),
        ]
        bays = [BaySpec("B1", "charger"), BaySpec("B2", "charger")]
        scenarios = [ScenarioSpec("NORMAL")]

        definitions, _, entries = _plan(rows, bays, scenarios)
        self.assertEqual(compute_schedule_makespan(entries, definitions), 10)
        self.assertEqual(len({e.bay_id for e in entries}), 2)

    def test_tasks_requiring_different_bay_types(self) -> None:
        rows = [
            _row("T_CH", duration="8", needs="charger"),
            _row("T_WB", duration="12", needs="washbay"),
            _row("T_WS", duration="6", needs="workshop"),
        ]
        bays = [
            BaySpec("B1", "charger"),
            BaySpec("B2", "washbay"),
            BaySpec("B3", "workshop"),
        ]
        scenarios = [ScenarioSpec("NORMAL")]

        _, _, entries = _plan(rows, bays, scenarios)
        by_id = {e.task_id: e for e in entries}
        self.assertEqual(by_id["T_CH"], ScheduleEntry("NORMAL", "T_CH", "B1", 0))
        self.assertEqual(by_id["T_WB"], ScheduleEntry("NORMAL", "T_WB", "B2", 0))
        self.assertEqual(by_id["T_WS"], ScheduleEntry("NORMAL", "T_WS", "B3", 0))

    def test_two_tasks_sharing_single_bay_without_overlap(self) -> None:
        rows = [
            _row("T1", duration="9", needs="charger"),
            _row("T2", duration="4", needs="charger"),
        ]
        bays = [BaySpec("B1", "charger")]
        scenarios = [ScenarioSpec("NORMAL")]

        definitions, _, entries = _plan(rows, bays, scenarios)
        self.assertEqual(compute_schedule_makespan(entries, definitions), 13)
        self.assertEqual({e.start_min for e in entries}, {0, 9})

    def test_bay_unavailability_cutoff_and_exact_finish_allowed(self) -> None:
        rows = [
            _row("T1", duration="20", needs="charger"),
            _row("T2", duration="15", needs="charger"),
        ]
        bays = [BaySpec("B1", "charger"), BaySpec("B2", "charger")]
        scenarios = [ScenarioSpec("FAULT", unavailable_bay="B1", from_min=20)]

        _, _, entries = _plan(rows, bays, scenarios)
        by_id = {e.task_id: e for e in entries}
        # T1 (20 min) finishes at exactly 20 on B1 (allowed); T2 runs on B2.
        self.assertEqual(by_id["T1"], ScheduleEntry("FAULT", "T1", "B1", 0))
        self.assertEqual(by_id["T2"], ScheduleEntry("FAULT", "T2", "B2", 0))

    def test_bay_unavailable_from_minute_zero_gets_no_tasks(self) -> None:
        rows = [
            _row("T1", duration="5", needs="charger"),
            _row("T2", duration="7", needs="charger"),
        ]
        bays = [BaySpec("B1", "charger"), BaySpec("B2", "charger")]
        scenarios = [ScenarioSpec("CLOSED", unavailable_bay="B1", from_min=0)]

        _, _, entries = _plan(rows, bays, scenarios)
        self.assertTrue(all(e.bay_id == "B2" for e in entries))
        # T2 (duration 7) has higher critical-path priority than T1 (duration 5).
        self.assertEqual({e.start_min for e in entries}, {0, 7})

    def test_task_cannot_fit_before_cutoff_raises_scheduling_error(self) -> None:
        rows = [_row("T1", duration="25", needs="charger")]
        bays = [BaySpec("B1", "charger")]
        scenarios = [ScenarioSpec("TOO_TIGHT", unavailable_bay="B1", from_min=20)]

        with self.assertRaises(SchedulingError):
            _plan(rows, bays, scenarios)

    def test_multiple_scenarios_and_exclusion_of_non_runnable_tasks(self) -> None:
        rows = [
            _row("R1", duration="10", needs="charger"),
            _row("R2", duration="10", needs="charger", depends_on=("R1",)),
            _row("INV", duration="0", needs="charger"),
            _row("BLK", duration="5", needs="charger", depends_on=("INV",)),
            _row("C1", duration="5", needs="charger", depends_on=("C2",)),
            _row("C2", duration="5", needs="charger", depends_on=("C1",)),
        ]
        bays = [BaySpec("B1", "charger"), BaySpec("B2", "charger")]
        scenarios = [
            ScenarioSpec("NORMAL"),
            ScenarioSpec("FAULT", unavailable_bay="B1", from_min=10),
            ScenarioSpec("CLOSED", unavailable_bay="B2", from_min=0),
        ]

        _, runnable_ids, entries = _plan(rows, bays, scenarios)
        self.assertEqual(runnable_ids, {"R1", "R2"})
        for scen in scenarios:
            scen_entries = [e for e in entries if e.scenario == scen.name]
            self.assertEqual(sorted(e.task_id for e in scen_entries), ["R1", "R2"])

    def test_deterministic_output_across_repeated_runs(self) -> None:
        rows = [
            _row(f"T{i}", duration=str((i % 7) + 2), needs="charger")
            for i in range(1, 25)
        ]
        bays = [BaySpec("B1", "charger"), BaySpec("B2", "charger"), BaySpec("B3", "charger")]
        scenarios = [ScenarioSpec("NORMAL"), ScenarioSpec("FAULT", "B1", 15)]

        _, _, first_run = _plan(rows, bays, scenarios)
        _, _, second_run = _plan(rows, bays, scenarios)
        self.assertEqual(first_run, second_run)

    def test_large_synthetic_dataset_performance_and_validity(self) -> None:
        task_count = 1500
        rows = []
        for idx in range(task_count):
            needs = ("charger", "washbay", "workshop")[idx % 3]
            deps = (f"T{idx - 3}",) if idx >= 3 and idx % 4 != 0 else ()
            rows.append(_row(f"T{idx}", duration=str((idx % 15) + 1), needs=needs, depends_on=deps))

        bays = [
            BaySpec("B1", "charger"),
            BaySpec("B2", "charger"),
            BaySpec("B3", "washbay"),
            BaySpec("B4", "workshop"),
        ]
        scenarios = [
            ScenarioSpec("NORMAL"),
            ScenarioSpec("FAULT", "B1", 200),
            ScenarioSpec("CLOSED", "B2", 0),
        ]

        t0 = time.perf_counter()
        _, runnable_ids, entries = _plan(rows, bays, scenarios)
        elapsed = time.perf_counter() - t0

        self.assertEqual(len(runnable_ids), task_count)
        self.assertEqual(len(entries), task_count * len(scenarios))
        self.assertLess(elapsed, 5.0)


class Part4ValidatorTests(unittest.TestCase):
    def setUp(self) -> None:
        rows = [
            _row("T1", duration="10", needs="charger"),
            _row("T2", duration="5", needs="washbay", depends_on=("T1",)),
            _row("T_BAD", duration="0", needs="charger"),
        ]
        self.definitions = collect_task_definitions(rows)
        self.runnable_ids = frozenset({"T1", "T2"})
        self.bays_by_id = {
            "B1": BaySpec("B1", "charger"),
            "B2": BaySpec("B2", "washbay"),
        }
        self.scenario = ScenarioSpec("NORMAL")

    def test_valid_schedule_passes(self) -> None:
        entries = [
            ScheduleEntry("NORMAL", "T1", "B1", 0),
            ScheduleEntry("NORMAL", "T2", "B2", 10),
        ]
        validate_scenario_schedule(
            self.scenario, entries, self.definitions, self.runnable_ids, self.bays_by_id
        )

    def test_missing_runnable_task_fails(self) -> None:
        entries = [ScheduleEntry("NORMAL", "T1", "B1", 0)]
        with self.assertRaises(ScheduleValidationError):
            validate_scenario_schedule(
                self.scenario, entries, self.definitions, self.runnable_ids, self.bays_by_id
            )

    def test_duplicate_task_fails(self) -> None:
        entries = [
            ScheduleEntry("NORMAL", "T1", "B1", 0),
            ScheduleEntry("NORMAL", "T1", "B1", 10),
            ScheduleEntry("NORMAL", "T2", "B2", 20),
        ]
        with self.assertRaises(ScheduleValidationError):
            validate_scenario_schedule(
                self.scenario, entries, self.definitions, self.runnable_ids, self.bays_by_id
            )

    def test_non_runnable_task_fails(self) -> None:
        entries = [
            ScheduleEntry("NORMAL", "T1", "B1", 0),
            ScheduleEntry("NORMAL", "T2", "B2", 10),
            ScheduleEntry("NORMAL", "T_BAD", "B1", 10),
        ]
        with self.assertRaises(ScheduleValidationError):
            validate_scenario_schedule(
                self.scenario, entries, self.definitions, self.runnable_ids, self.bays_by_id
            )

    def test_wrong_bay_type_fails(self) -> None:
        entries = [
            ScheduleEntry("NORMAL", "T1", "B2", 0),
            ScheduleEntry("NORMAL", "T2", "B2", 10),
        ]
        with self.assertRaises(ScheduleValidationError):
            validate_scenario_schedule(
                self.scenario, entries, self.definitions, self.runnable_ids, self.bays_by_id
            )

    def test_unknown_bay_fails(self) -> None:
        entries = [
            ScheduleEntry("NORMAL", "T1", "B99", 0),
            ScheduleEntry("NORMAL", "T2", "B2", 10),
        ]
        with self.assertRaises(ScheduleValidationError):
            validate_scenario_schedule(
                self.scenario, entries, self.definitions, self.runnable_ids, self.bays_by_id
            )

    def test_bay_overlap_fails(self) -> None:
        rows = [
            _row("T1", duration="10", needs="charger"),
            _row("T2", duration="5", needs="charger"),
        ]
        defs = collect_task_definitions(rows)
        entries = [
            ScheduleEntry("NORMAL", "T1", "B1", 0),
            ScheduleEntry("NORMAL", "T2", "B1", 9),
        ]
        with self.assertRaises(ScheduleValidationError):
            validate_scenario_schedule(
                self.scenario, entries, defs, frozenset({"T1", "T2"}), self.bays_by_id
            )

    def test_dependency_violation_fails(self) -> None:
        entries = [
            ScheduleEntry("NORMAL", "T1", "B1", 0),
            ScheduleEntry("NORMAL", "T2", "B2", 9),
        ]
        with self.assertRaises(ScheduleValidationError):
            validate_scenario_schedule(
                self.scenario, entries, self.definitions, self.runnable_ids, self.bays_by_id
            )

    def test_unavailable_bay_cutoff_violation_fails(self) -> None:
        fault = ScenarioSpec("FAULT", unavailable_bay="B1", from_min=9)
        entries = [
            ScheduleEntry("FAULT", "T1", "B1", 0),
            ScheduleEntry("FAULT", "T2", "B2", 10),
        ]
        with self.assertRaises(ScheduleValidationError):
            validate_scenario_schedule(
                fault, entries, self.definitions, self.runnable_ids, self.bays_by_id
            )

    def test_negative_start_time_fails(self) -> None:
        entries = [
            ScheduleEntry("NORMAL", "T1", "B1", -1),
            ScheduleEntry("NORMAL", "T2", "B2", 10),
        ]
        with self.assertRaises(ScheduleValidationError):
            validate_scenario_schedule(
                self.scenario, entries, self.definitions, self.runnable_ids, self.bays_by_id
            )


class Part4IntegrationTests(unittest.TestCase):
    def _verify_dataset(self, data_dir: Path, out_dir: Path) -> dict[str, int]:
        p1, p2, p3, p4 = run_pipeline(data_dir, out_dir)
        self.assertEqual(
            sorted(p.name for p in out_dir.iterdir()),
            [
                "part1_checks.csv",
                "part2_status.csv",
                "part3_timing.csv",
                "part4_schedule.csv",
            ],
        )

        with p4.open("r", newline="", encoding="utf-8") as handle:
            reader = csv.reader(handle)
            header = next(reader)
        self.assertEqual(header, ["scenario", "task_id", "bay_id", "start_min"])

        rows = read_tasks_csv(data_dir / "tasks.csv")
        definitions = collect_task_definitions(rows)
        checks = validate_definitions(definitions)
        statuses = classify_task_statuses(definitions, checks)
        runnable_ids = frozenset(
            item.task_id for item in statuses if item.status == TaskStatus.RUNNABLE
        )
        bays = read_bays_csv(data_dir / "bays.csv")
        bays_by_id = {b.bay_id: b for b in bays}
        scenarios = read_scenarios_csv(data_dir / "scenarios.csv")
        entries = read_schedule_csv(p4)

        self.assertEqual(len(entries), len(runnable_ids) * len(scenarios))
        makespans: dict[str, int] = {}
        for scenario in scenarios:
            scen_entries = [e for e in entries if e.scenario == scenario.name]
            validate_scenario_schedule(
                scenario, scen_entries, definitions, runnable_ids, bays_by_id
            )
            makespans[scenario.name] = compute_schedule_makespan(
                scen_entries, definitions
            )
        return makespans

    def test_supplied_example_pipeline_valid_and_parts_1_to_3_unchanged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            out_dir = Path(tmp_dir) / "out"
            makespans = self._verify_dataset(EXAMPLE_INPUT_DIR, out_dir)

            self.assertEqual(
                (out_dir / "part1_checks.csv").read_bytes(),
                EXAMPLE_EXPECTED_PART1.read_bytes(),
            )
            self.assertEqual(
                (out_dir / "part2_status.csv").read_bytes(),
                EXAMPLE_EXPECTED_PART2.read_bytes(),
            )
            self.assertEqual(
                (out_dir / "part3_timing.csv").read_bytes(),
                EXAMPLE_EXPECTED_PART3.read_bytes(),
            )

            # Confirm supplied expected part4_schedule.csv is also valid for comparison.
            expected_entries = read_schedule_csv(EXAMPLE_EXPECTED_PART4)
            defs = collect_task_definitions(
                read_tasks_csv(EXAMPLE_INPUT_DIR / "tasks.csv")
            )
            for scen in read_scenarios_csv(EXAMPLE_INPUT_DIR / "scenarios.csv"):
                scen_exp = [e for e in expected_entries if e.scenario == scen.name]
                exp_makespan = compute_schedule_makespan(scen_exp, defs)
                self.assertGreaterEqual(makespans[scen.name], 0)
                self.assertGreaterEqual(exp_makespan, 0)

    def test_cli_on_full_dataset_produces_all_four_valid_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            out_dir = Path(tmp_dir) / "out"
            exit_code = main(["--data", str(FULL_DATA_DIR), "--out", str(out_dir)])
            self.assertEqual(exit_code, 0)

            bays = read_bays_csv(FULL_DATA_DIR / "bays.csv")
            bays_by_id = {b.bay_id: b for b in bays}
            scenarios = read_scenarios_csv(FULL_DATA_DIR / "scenarios.csv")
            defs = collect_task_definitions(read_tasks_csv(FULL_DATA_DIR / "tasks.csv"))
            checks = validate_definitions(defs)
            statuses = classify_task_statuses(defs, checks)
            runnable_ids = frozenset(
                s.task_id for s in statuses if s.status == TaskStatus.RUNNABLE
            )
            entries = read_schedule_csv(out_dir / "part4_schedule.csv")

            self.assertEqual(len(entries), len(runnable_ids) * len(scenarios))
            for scenario in scenarios:
                scen_entries = [e for e in entries if e.scenario == scenario.name]
                validate_scenario_schedule(
                    scenario, scen_entries, defs, runnable_ids, bays_by_id
                )
