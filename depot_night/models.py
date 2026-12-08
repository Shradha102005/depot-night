"""Domain models for Depot Night."""

from dataclasses import dataclass
from enum import Enum
from typing import Optional


class Issue(str, Enum):
    """Part 1 validation issue classifications in priority order."""

    BAD_DURATION = "BAD_DURATION"
    SELF_DEPENDENCY = "SELF_DEPENDENCY"
    UNKNOWN_DEPENDENCY = "UNKNOWN_DEPENDENCY"
    DUPLICATE = "DUPLICATE"
    OK = "OK"


@dataclass(frozen=True)
class TaskRow:
    """Single parsed row from tasks.csv."""

    task_id: str
    raw_duration: str
    needs: str
    depends_on: tuple[str, ...]


@dataclass
class TaskDefinition:
    """Canonical task definition taken from the first occurrence of a task_id."""

    task_id: str
    raw_duration: str
    duration_min: Optional[int]
    needs: str
    depends_on: tuple[str, ...]
    occurrence_count: int = 1


@dataclass(frozen=True)
class TaskCheckResult:
    """Part 1 validation output row."""

    task_id: str
    issue: Issue


class TaskStatus(str, Enum):
    """Part 2 feasibility status classifications."""

    INVALID = "INVALID"
    CYCLE = "CYCLE"
    BLOCKED = "BLOCKED"
    RUNNABLE = "RUNNABLE"


@dataclass(frozen=True)
class TaskStatusResult:
    """Part 2 status output row."""

    task_id: str
    status: TaskStatus


@dataclass(frozen=True)
class TaskTimingResult:
    """Part 3 CPM timing output row."""

    task_id: str
    earliest_start: int
    earliest_finish: int
    slack: int
    critical: int
