"""Reproducible stage-by-stage scaling benchmark for Depot Night.

Generates realistic synthetic depot datasets at multiple task counts, runs each
pipeline stage across multiple repetitions, and reports median/min/max timings.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import platform
import random
import statistics
import tempfile
import time
from pathlib import Path
from typing import Any, Sequence

from depot_night.graph import classify_task_statuses
from depot_night.io_csv import (
    read_bays_csv,
    read_scenarios_csv,
    read_tasks_csv,
    write_part1_checks_csv,
    write_part2_status_csv,
    write_part3_timing_csv,
    write_part4_schedule_csv,
)
from depot_night.models import TaskStatus
from depot_night.scheduler import compute_schedule_makespan, schedule_all_scenarios
from depot_night.timing import compute_cpm_timings
from depot_night.validation import collect_task_definitions, validate_definitions

DEFAULT_SIZES = (500, 2500, 5000)
DEFAULT_REPETITIONS = 5
DEFAULT_SEED = 42

DEFAULT_BAYS = (
    ("B1", "charger"),
    ("B2", "charger"),
    ("B3", "charger"),
    ("B4", "charger"),
    ("B5", "charger"),
    ("B6", "charger"),
    ("B7", "charger"),
    ("B8", "workshop"),
    ("B9", "workshop"),
    ("B10", "workshop"),
    ("B11", "washbay"),
    ("B12", "washbay"),
    ("B13", "washbay"),
)


def generate_synthetic_dataset(
    data_dir: Path,
    num_tasks: int,
    seed: int = DEFAULT_SEED,
) -> None:
    """Write reproducible tasks.csv, bays.csv, and scenarios.csv for num_tasks."""
    if num_tasks < 10:
        raise ValueError("num_tasks must be at least 10")

    data_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed + num_tasks)

    with (data_dir / "bays.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(("bay_id", "type"))
        for bay_id, bay_type in DEFAULT_BAYS:
            writer.writerow((bay_id, bay_type))

    fault_cutoff = max(600, num_tasks)
    with (data_dir / "scenarios.csv").open(
        "w", newline="", encoding="utf-8"
    ) as handle:
        writer = csv.writer(handle)
        writer.writerow(("scenario", "unavailable_bay", "from_min"))
        writer.writerow(("NORMAL", "", ""))
        writer.writerow(("BAY_FAULT", "B1", str(fault_cutoff)))
        writer.writerow(("BAY_CLOSED", "B2", "0"))

    bay_types = ("charger", "washbay", "workshop")
    bay_weights = (0.61, 0.20, 0.19)

    task_ids = [f"T{idx:05d}" for idx in range(1, num_tasks + 1)]
    rows: list[tuple[str, str, str, str]] = []

    # Reserve small deterministic fractions for invalid/cyclic/duplicate entries,
    # mirroring kit/data/tasks.csv proportions while keeping most tasks RUNNABLE.
    cycle_pairs: dict[int, int] = {}
    num_cycles = max(1, num_tasks // 250)
    for c in range(num_cycles):
        a = 15 + c * 100
        b = a + 1
        if b < num_tasks:
            cycle_pairs[a] = b
            cycle_pairs[b] = a

    for idx, tid in enumerate(task_ids):
        needs = rng.choices(bay_types, weights=bay_weights, k=1)[0]
        duration_str = str(rng.randint(2, 40))

        if idx in cycle_pairs:
            partner = task_ids[cycle_pairs[idx]]
            rows.append((tid, duration_str, needs, partner))
            continue

        # ~1% bad duration, ~0.8% self-dep, ~0.5% unknown dep
        roll = rng.random()
        if idx >= 10 and roll < 0.008:
            duration_str = rng.choice(("0", "-5", "ten"))
            deps_str = ""
        elif idx >= 10 and roll < 0.016:
            deps_str = tid
        elif idx >= 10 and roll < 0.021:
            deps_str = "T99999"
        else:
            dep_count = rng.choices((0, 1, 2, 3), weights=(0.30, 0.35, 0.25, 0.10), k=1)[
                0
            ]
            if idx == 0 or dep_count == 0:
                deps_str = ""
            else:
                low = max(0, idx - 40)
                pool = [
                    p
                    for p in range(low, idx)
                    if p not in cycle_pairs
                ]
                chosen = rng.sample(pool, k=min(dep_count, len(pool)))
                deps_str = "|".join(task_ids[p] for p in chosen)

        rows.append((tid, duration_str, needs, deps_str))

    # Add ~1% duplicate rows (first occurrence remains canonical).
    dup_count = max(1, num_tasks // 100)
    for dup_idx in rng.sample(range(num_tasks), k=min(dup_count, num_tasks)):
        rows.append(rows[dup_idx])

    with (data_dir / "tasks.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(("task_id", "duration_min", "needs", "depends_on"))
        writer.writerows(rows)


def _summarize_ms(samples_sec: Sequence[float]) -> dict[str, float]:
    samples_ms = [s * 1000.0 for s in samples_sec]
    return {
        "median_ms": round(statistics.median(samples_ms), 3),
        "min_ms": round(min(samples_ms), 3),
        "max_ms": round(max(samples_ms), 3),
    }


def benchmark_single_size(
    num_tasks: int,
    repetitions: int = DEFAULT_REPETITIONS,
    seed: int = DEFAULT_SEED,
) -> dict[str, Any]:
    """Benchmark all pipeline stages for a single synthetic task count."""
    if repetitions < 1:
        raise ValueError("repetitions must be >= 1")

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        data_dir = tmp_path / "data"
        out_dir = tmp_path / "out"
        generate_synthetic_dataset(data_dir, num_tasks=num_tasks, seed=seed)

        stage_samples: dict[str, list[float]] = {
            "part1_parse_and_validate": [],
            "part2_graph_classify": [],
            "part3_cpm_timing": [],
            "part4_schedule": [],
            "csv_write": [],
            "total": [],
        }

        runnable_count = 0
        makespans: dict[str, int] = {}

        # Run 1 warmup + `repetitions` measured passes.
        for iteration in range(repetitions + 1):
            t_total_0 = time.perf_counter()

            t0 = time.perf_counter()
            rows = read_tasks_csv(data_dir / "tasks.csv")
            bays = read_bays_csv(data_dir / "bays.csv")
            scenarios = read_scenarios_csv(data_dir / "scenarios.csv")
            definitions = collect_task_definitions(rows)
            part1_results = validate_definitions(definitions)
            t1 = time.perf_counter()

            part2_results = classify_task_statuses(definitions, part1_results)
            t2 = time.perf_counter()

            part3_results = compute_cpm_timings(definitions, part2_results)
            t3 = time.perf_counter()

            part4_results = schedule_all_scenarios(
                definitions, part2_results, bays, scenarios
            )
            t4 = time.perf_counter()

            write_part1_checks_csv(out_dir / "part1_checks.csv", part1_results)
            write_part2_status_csv(out_dir / "part2_status.csv", part2_results)
            write_part3_timing_csv(out_dir / "part3_timing.csv", part3_results)
            write_part4_schedule_csv(out_dir / "part4_schedule.csv", part4_results)
            t5 = time.perf_counter()

            if iteration > 0:
                stage_samples["part1_parse_and_validate"].append(t1 - t0)
                stage_samples["part2_graph_classify"].append(t2 - t1)
                stage_samples["part3_cpm_timing"].append(t3 - t2)
                stage_samples["part4_schedule"].append(t4 - t3)
                stage_samples["csv_write"].append(t5 - t4)
                stage_samples["total"].append(t5 - t_total_0)
            else:
                runnable_count = sum(
                    1 for s in part2_results if s.status == TaskStatus.RUNNABLE
                )
                for scen in scenarios:
                    scen_entries = [
                        e for e in part4_results if e.scenario == scen.name
                    ]
                    makespans[scen.name] = compute_schedule_makespan(
                        scen_entries, definitions
                    )

        return {
            "num_tasks": num_tasks,
            "runnable_tasks": runnable_count,
            "scenario_count": len(makespans),
            "makespans": makespans,
            "repetitions": repetitions,
            "stages_ms": {
                name: _summarize_ms(samples) for name, samples in stage_samples.items()
            },
        }


def run_benchmark_suite(
    sizes: Sequence[int] = DEFAULT_SIZES,
    repetitions: int = DEFAULT_REPETITIONS,
    seed: int = DEFAULT_SEED,
) -> dict[str, Any]:
    """Run scaling benchmarks across all requested sizes and capture environment metadata."""
    results = [
        benchmark_single_size(size, repetitions=repetitions, seed=seed)
        for size in sizes
    ]
    return {
        "environment": {
            "python_version": platform.python_version(),
            "platform": platform.platform(),
            "processor": platform.processor(),
            "cpu_count": os.cpu_count(),
        },
        "config": {
            "sizes": list(sizes),
            "repetitions": repetitions,
            "seed": seed,
            "bays_count": len(DEFAULT_BAYS),
            "scenarios_count": 3,
        },
        "results": results,
    }


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for running benchmarks and writing JSON results."""
    parser = argparse.ArgumentParser(
        description="Run Depot Night scaling benchmarks across synthetic dataset sizes."
    )
    parser.add_argument(
        "--sizes",
        type=int,
        nargs="+",
        default=list(DEFAULT_SIZES),
        help="Task counts to benchmark (default: 500 2500 5000).",
    )
    parser.add_argument(
        "--reps",
        type=int,
        default=DEFAULT_REPETITIONS,
        help="Measured repetitions per size after 1 warmup (default: 5).",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SEED,
        help="Random seed for synthetic dataset generation (default: 42).",
    )
    parser.add_argument(
        "--output",
        default="benchmarks/benchmark_results.json",
        help="Path to write JSON benchmark report.",
    )
    args = parser.parse_args(argv)

    report = run_benchmark_suite(
        sizes=args.sizes,
        repetitions=args.reps,
        seed=args.seed,
    )

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(
        f"Environment: Python {report['environment']['python_version']} | "
        f"{report['environment']['platform']} | "
        f"{report['environment']['cpu_count']} cores"
    )
    print(
        f"{'Tasks':>7} {'Runnable':>9} {'Part1(ms)':>10} {'Part2(ms)':>10} "
        f"{'Part3(ms)':>10} {'Part4(ms)':>10} {'Write(ms)':>10} {'Total(ms)':>10}"
    )
    for row in report["results"]:
        st = row["stages_ms"]
        print(
            f"{row['num_tasks']:>7} "
            f"{row['runnable_tasks']:>9} "
            f"{st['part1_parse_and_validate']['median_ms']:>10.3f} "
            f"{st['part2_graph_classify']['median_ms']:>10.3f} "
            f"{st['part3_cpm_timing']['median_ms']:>10.3f} "
            f"{st['part4_schedule']['median_ms']:>10.3f} "
            f"{st['csv_write']['median_ms']:>10.3f} "
            f"{st['total']['median_ms']:>10.3f}"
        )
    print(f"Saved report to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
