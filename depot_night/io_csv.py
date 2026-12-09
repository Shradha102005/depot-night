"""CSV reading and writing helpers for Depot Night."""

import csv
import re
from pathlib import Path
from typing import Optional, Sequence

from depot_night.models import (
    BaySpec,
    ScenarioSpec,
    ScheduleEntry,
    TaskCheckResult,
    TaskRow,
    TaskStatusResult,
    TaskTimingResult,
)

REQUIRED_TASK_COLUMNS = ("task_id", "duration_min", "needs", "depends_on")
REQUIRED_BAY_COLUMNS = ("bay_id", "type")
REQUIRED_SCENARIO_COLUMNS = ("scenario", "unavailable_bay", "from_min")
PART1_OUTPUT_COLUMNS = ("task_id", "issue")
PART2_OUTPUT_COLUMNS = ("task_id", "status")
PART3_OUTPUT_COLUMNS = (
    "task_id",
    "earliest_start",
    "earliest_finish",
    "slack",
    "critical",
)
PART4_OUTPUT_COLUMNS = ("scenario", "task_id", "bay_id", "start_min")

_NON_NEGATIVE_DIGITS_RE = re.compile(r"^[0-9]+$")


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


def _parse_non_negative_int(raw_value: str, field_name: str, path: Path) -> int:
    cleaned = raw_value.strip()
    if not _NON_NEGATIVE_DIGITS_RE.fullmatch(cleaned):
        raise ValueError(f"Invalid {field_name} value {raw_value!r} in {path}")
    return int(cleaned)


def read_bays_csv(path: Path) -> list[BaySpec]:
    """Read bay definitions from bays.csv."""
    with path.open("r", newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"Missing CSV header in {path}")

        missing = [col for col in REQUIRED_BAY_COLUMNS if col not in reader.fieldnames]
        if missing:
            raise ValueError(
                f"Missing required columns in {path}: {', '.join(missing)}"
            )

        bays: list[BaySpec] = []
        seen_ids: set[str] = set()
        for raw_row in reader:
            bay_id = (raw_row.get("bay_id") or "").strip()
            bay_type = (raw_row.get("type") or "").strip()
            if not bay_id or not bay_type:
                raise ValueError(f"Empty bay_id or type in {path}")
            if bay_id in seen_ids:
                raise ValueError(f"Duplicate bay_id {bay_id!r} in {path}")
            seen_ids.add(bay_id)
            bays.append(BaySpec(bay_id=bay_id, bay_type=bay_type))
        return bays


def read_scenarios_csv(path: Path) -> list[ScenarioSpec]:
    """Read scenario availability rows from scenarios.csv."""
    with path.open("r", newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"Missing CSV header in {path}")

        missing = [
            col for col in REQUIRED_SCENARIO_COLUMNS if col not in reader.fieldnames
        ]
        if missing:
            raise ValueError(
                f"Missing required columns in {path}: {', '.join(missing)}"
            )

        scenarios: list[ScenarioSpec] = []
        seen_names: set[str] = set()
        for raw_row in reader:
            name = (raw_row.get("scenario") or "").strip()
            if not name:
                raise ValueError(f"Empty scenario name in {path}")
            if name in seen_names:
                raise ValueError(f"Duplicate scenario {name!r} in {path}")
            seen_names.add(name)

            raw_bay = (raw_row.get("unavailable_bay") or "").strip()
            raw_from = (raw_row.get("from_min") or "").strip()

            unavailable_bay: Optional[str] = raw_bay if raw_bay else None
            from_min: Optional[int] = None
            if raw_from:
                if unavailable_bay is None:
                    raise ValueError(
                        f"Scenario {name!r} sets from_min without unavailable_bay in {path}"
                    )
                from_min = _parse_non_negative_int(raw_from, "from_min", path)
            elif unavailable_bay is not None:
                raise ValueError(
                    f"Scenario {name!r} sets unavailable_bay without from_min in {path}"
                )

            scenarios.append(
                ScenarioSpec(
                    name=name,
                    unavailable_bay=unavailable_bay,
                    from_min=from_min,
                )
            )
        return scenarios


def read_schedule_csv(path: Path) -> list[ScheduleEntry]:
    """Read schedule rows from a part4_schedule.csv file."""
    with path.open("r", newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"Missing CSV header in {path}")

        missing = [col for col in PART4_OUTPUT_COLUMNS if col not in reader.fieldnames]
        if missing:
            raise ValueError(
                f"Missing required columns in {path}: {', '.join(missing)}"
            )

        entries: list[ScheduleEntry] = []
        for raw_row in reader:
            entries.append(
                ScheduleEntry(
                    scenario=(raw_row.get("scenario") or "").strip(),
                    task_id=(raw_row.get("task_id") or "").strip(),
                    bay_id=(raw_row.get("bay_id") or "").strip(),
                    start_min=_parse_non_negative_int(
                        raw_row.get("start_min") or "", "start_min", path
                    ),
                )
            )
        return entries


def write_part4_schedule_csv(path: Path, entries: Sequence[ScheduleEntry]) -> None:
    """Write Part 4 scenario schedules to part4_schedule.csv."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(PART4_OUTPUT_COLUMNS)
        for entry in entries:
            writer.writerow(
                (entry.scenario, entry.task_id, entry.bay_id, entry.start_min)
            )
