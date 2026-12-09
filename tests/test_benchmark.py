"""Tests for reproducible Part 5 scaling benchmarks and scheduling weakness example."""

import tempfile
import unittest
from pathlib import Path

from benchmarks.benchmark_scale import (
    generate_synthetic_dataset,
    run_benchmark_suite,
)
from depot_night.graph import classify_task_statuses
from depot_night.io_csv import read_bays_csv, read_scenarios_csv, read_tasks_csv
from depot_night.models import BaySpec, ScenarioSpec, TaskRow
from depot_night.scheduler import compute_schedule_makespan, schedule_all_scenarios
from depot_night.validation import collect_task_definitions, validate_definitions


class BenchmarkHarnessTests(unittest.TestCase):
    def test_synthetic_dataset_generation_is_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            dir_a = Path(tmp_dir) / "a"
            dir_b = Path(tmp_dir) / "b"
            generate_synthetic_dataset(dir_a, num_tasks=100, seed=42)
            generate_synthetic_dataset(dir_b, num_tasks=100, seed=42)

            for filename in ("tasks.csv", "bays.csv", "scenarios.csv"):
                self.assertEqual(
                    (dir_a / filename).read_bytes(),
                    (dir_b / filename).read_bytes(),
                )

            rows = read_tasks_csv(dir_a / "tasks.csv")
            definitions = collect_task_definitions(rows)
            self.assertEqual(len(definitions), 100)
            self.assertEqual(len(read_bays_csv(dir_a / "bays.csv")), 13)
            self.assertEqual(len(read_scenarios_csv(dir_a / "scenarios.csv")), 3)

    def test_benchmark_suite_runs_and_reports_all_stages(self) -> None:
        report = run_benchmark_suite(sizes=(50, 100), repetitions=2, seed=7)
        self.assertEqual(len(report["results"]), 2)
        for item in report["results"]:
            self.assertGreater(item["runnable_tasks"], 0)
            self.assertEqual(item["scenario_count"], 3)
            stages = item["stages_ms"]
            self.assertEqual(
                set(stages.keys()),
                {
                    "part1_parse_and_validate",
                    "part2_graph_classify",
                    "part3_cpm_timing",
                    "part4_schedule",
                    "csv_write",
                    "total",
                },
            )
            for metrics in stages.values():
                self.assertGreaterEqual(metrics["min_ms"], 0.0)
                self.assertGreaterEqual(metrics["median_ms"], metrics["min_ms"])
                self.assertGreaterEqual(metrics["max_ms"], metrics["median_ms"])


class HeuristicWeaknessExampleTests(unittest.TestCase):
    def test_non_delay_heuristic_suboptimal_vs_intentional_idle_wait(self) -> None:
        # Concrete weakness input:
        # Bay B1 (charger) is free at t=0, while C (charger, dur=10) becomes ready at t=2
        # after A (washbay, dur=2) finishes, and D (washbay, dur=10) depends on C.
        # Non-delay dispatch schedules B (charger, dur=10) at t=0, pushing C to t=10
        # and D to t=20 (makespan 30), whereas leaving B1 idle for [0, 2) achieves 22.
        rows = [
            TaskRow("A", "2", "washbay", ()),
            TaskRow("B", "10", "charger", ()),
            TaskRow("C", "10", "charger", ("A",)),
            TaskRow("D", "10", "washbay", ("C",)),
        ]
        bays = [BaySpec("B1", "charger"), BaySpec("B2", "washbay")]
        scenarios = [ScenarioSpec("NORMAL")]

        defs = collect_task_definitions(rows)
        checks = validate_definitions(defs)
        statuses = classify_task_statuses(defs, checks)
        entries = schedule_all_scenarios(defs, statuses, bays, scenarios)

        self.assertEqual(compute_schedule_makespan(entries, defs), 30)
