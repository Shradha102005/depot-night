"""CSV reading and writing helpers for Depot Night."""

import csv
from pathlib import Path
from typing import Sequence

from depot_night.models import (
    TaskCheckResult,
    TaskRow,
    TaskStatusResult,
    TaskTimingResult,
)

REQUIRED_TASK_COLUMNS = ("task_id", "duration_min", "needs", "depends_on")
PART1_OUTPUT_COLUMNS = ("task_id", "issue")
PART2_OUTPUT_COLUMNS = ("task_id", "status")
PART3_OUTPUT_COLUMNS = (
    "task_id",
    "earliest_start",
    "earliest_finish",
    "slack",
    "critical",
)


def parse_dependencies(raw_depends_on: str) -> tuple[str, ...]:
    """Parse pipe-separated dependency IDs, ignoring empty entries."""
    if not raw_depends_on:
        return ()
    return tuple(dep.strip() for dep in raw_depends_on.split("|") if dep.strip())


def read_tasks_csv(path: Path) -> list[TaskRow]:
    """Read task rows from a tasks.csv file in input order."""
    with path.open("r", newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"Missing CSV header in {path}")

        missing = [col for col in REQUIRED_TASK_COLUMNS if col not in reader.fieldnames]
        if missing:
            raise ValueError(
                f"Missing required columns in {path}: {', '.join(missing)}"
            )

        rows: list[TaskRow] = []
        for raw_row in reader:
            task_id = (raw_row.get("task_id") or "").strip()
            raw_duration = (raw_row.get("duration_min") or "").strip()
            needs = (raw_row.get("needs") or "").strip()
            depends_on = parse_dependencies((raw_row.get("depends_on") or "").strip())
            rows.append(
                TaskRow(
                    task_id=task_id,
                    raw_duration=raw_duration,
                    needs=needs,
                    depends_on=depends_on,
                )
            )
        return rows


def write_part1_checks_csv(path: Path, results: Sequence[TaskCheckResult]) -> None:
    """Write Part 1 validation results to part1_checks.csv."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(PART1_OUTPUT_COLUMNS)
        for result in results:
            writer.writerow((result.task_id, result.issue.value))


def write_part2_status_csv(path: Path, results: Sequence[TaskStatusResult]) -> None:
    """Write Part 2 feasibility status results to part2_status.csv."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(PART2_OUTPUT_COLUMNS)
        for result in results:
            writer.writerow((result.task_id, result.status.value))


def write_part3_timing_csv(path: Path, results: Sequence[TaskTimingResult]) -> None:
    """Write Part 3 unlimited-bay CPM timing results to part3_timing.csv."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(PART3_OUTPUT_COLUMNS)
        for result in results:
            writer.writerow(
                (
                    result.task_id,
                    result.earliest_start,
                    result.earliest_finish,
                    result.slack,
                    result.critical,
                )
            )
