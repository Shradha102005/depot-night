"""Command-line entry point for Depot Night."""

import argparse
from pathlib import Path
from typing import Optional, Sequence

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
from depot_night.scheduler import schedule_all_scenarios
from depot_night.timing import compute_cpm_timings
from depot_night.validation import (
    collect_task_definitions,
    validate_definitions,
    validate_tasks,
)


def run_part1(data_dir: Path, out_dir: Path) -> Path:
    """Execute Part 1: read tasks.csv from data_dir and write part1_checks.csv to out_dir."""
    tasks_path = data_dir / "tasks.csv"
    output_path = out_dir / "part1_checks.csv"

    rows = read_tasks_csv(tasks_path)
    results = validate_tasks(rows)
    write_part1_checks_csv(output_path, results)
    return output_path


def run_part2(data_dir: Path, out_dir: Path) -> tuple[Path, Path]:
    """Execute Parts 1 and 2 from data_dir/tasks.csv and write CSVs to out_dir."""
    tasks_path = data_dir / "tasks.csv"
    part1_path = out_dir / "part1_checks.csv"
    part2_path = out_dir / "part2_status.csv"

    rows = read_tasks_csv(tasks_path)
    definitions = collect_task_definitions(rows)

    part1_results = validate_definitions(definitions)
    write_part1_checks_csv(part1_path, part1_results)

    part2_results = classify_task_statuses(definitions, part1_results)
    write_part2_status_csv(part2_path, part2_results)

    return part1_path, part2_path


def run_part3(data_dir: Path, out_dir: Path) -> tuple[Path, Path, Path]:
    """Execute Parts 1, 2, and 3 from data_dir/tasks.csv and write CSVs to out_dir."""
    tasks_path = data_dir / "tasks.csv"
    part1_path = out_dir / "part1_checks.csv"
    part2_path = out_dir / "part2_status.csv"
    part3_path = out_dir / "part3_timing.csv"

    rows = read_tasks_csv(tasks_path)
    definitions = collect_task_definitions(rows)

    part1_results = validate_definitions(definitions)
    write_part1_checks_csv(part1_path, part1_results)

    part2_results = classify_task_statuses(definitions, part1_results)
    write_part2_status_csv(part2_path, part2_results)

    part3_results = compute_cpm_timings(definitions, part2_results)
    write_part3_timing_csv(part3_path, part3_results)

    return part1_path, part2_path, part3_path


def run_pipeline(data_dir: Path, out_dir: Path) -> tuple[Path, Path, Path, Path]:
    """Execute Parts 1, 2, 3, and 4 from data_dir and write all four CSVs to out_dir."""
    tasks_path = data_dir / "tasks.csv"
    bays_path = data_dir / "bays.csv"
    scenarios_path = data_dir / "scenarios.csv"

    part1_path = out_dir / "part1_checks.csv"
    part2_path = out_dir / "part2_status.csv"
    part3_path = out_dir / "part3_timing.csv"
    part4_path = out_dir / "part4_schedule.csv"

    rows = read_tasks_csv(tasks_path)
    bays = read_bays_csv(bays_path)
    scenarios = read_scenarios_csv(scenarios_path)
    definitions = collect_task_definitions(rows)

    part1_results = validate_definitions(definitions)
    write_part1_checks_csv(part1_path, part1_results)

    part2_results = classify_task_statuses(definitions, part1_results)
    write_part2_status_csv(part2_path, part2_results)

    part3_results = compute_cpm_timings(definitions, part2_results)
    write_part3_timing_csv(part3_path, part3_results)

    part4_results = schedule_all_scenarios(
        definitions, part2_results, bays, scenarios
    )
    write_part4_schedule_csv(part4_path, part4_results)

    return part1_path, part2_path, part3_path, part4_path


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser."""
    parser = argparse.ArgumentParser(
        description="Depot Night task validation and planning pipeline."
    )
    parser.add_argument(
        "--data",
        default="./data",
        help="Input directory containing tasks.csv (default: ./data).",
    )
    parser.add_argument(
        "--out",
        default="./out",
        help="Output directory for generated CSV files (default: ./out).",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI main function."""
    parser = build_parser()
    args = parser.parse_args(argv)
    run_pipeline(Path(args.data), Path(args.out))
    return 0
