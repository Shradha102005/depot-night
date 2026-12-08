"""Part 1 task validation logic."""

import re
from typing import AbstractSet, Iterable, Mapping, Optional

from depot_night.models import Issue, TaskCheckResult, TaskDefinition, TaskRow

_POSITIVE_DIGITS_RE = re.compile(r"^[0-9]+$")


def parse_positive_whole_number(raw_duration: str) -> Optional[int]:
    """Return a positive integer if raw_duration is a whole number > 0, else None."""
    cleaned = raw_duration.strip()
    if not _POSITIVE_DIGITS_RE.fullmatch(cleaned):
        return None
    value = int(cleaned)
    return value if value > 0 else None


def collect_task_definitions(rows: Iterable[TaskRow]) -> dict[str, TaskDefinition]:
    """Collapse rows by task_id, keeping first occurrence as definition and preserving order."""
    definitions: dict[str, TaskDefinition] = {}
    for row in rows:
        existing = definitions.get(row.task_id)
        if existing is not None:
            existing.occurrence_count += 1
            continue

        definitions[row.task_id] = TaskDefinition(
            task_id=row.task_id,
            raw_duration=row.raw_duration,
            duration_min=parse_positive_whole_number(row.raw_duration),
            needs=row.needs,
            depends_on=row.depends_on,
            occurrence_count=1,
        )
    return definitions


def classify_task_issue(task: TaskDefinition, known_task_ids: AbstractSet[str]) -> Issue:
    """Return the highest-priority Part 1 issue for a task definition."""
    if task.duration_min is None:
        return Issue.BAD_DURATION
    if task.task_id in task.depends_on:
        return Issue.SELF_DEPENDENCY
    if any(dep not in known_task_ids for dep in task.depends_on):
        return Issue.UNKNOWN_DEPENDENCY
    if task.occurrence_count > 1:
        return Issue.DUPLICATE
    return Issue.OK


def validate_definitions(
    definitions: Mapping[str, TaskDefinition],
) -> list[TaskCheckResult]:
    """Validate pre-collected task definitions in first-occurrence order."""
    known_task_ids = definitions.keys()
    return [
        TaskCheckResult(
            task_id=task.task_id,
            issue=classify_task_issue(task, known_task_ids),
        )
        for task in definitions.values()
    ]


def validate_tasks(rows: Iterable[TaskRow]) -> list[TaskCheckResult]:
    """Validate all distinct tasks in first-occurrence order."""
    definitions = collect_task_definitions(rows)
    return validate_definitions(definitions)
