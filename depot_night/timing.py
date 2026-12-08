"""Part 3 Critical Path Method (CPM) timing calculations with unlimited bays."""

from collections import deque
from typing import Mapping, Sequence

from depot_night.models import (
    TaskDefinition,
    TaskStatus,
    TaskStatusResult,
    TaskTimingResult,
)


def build_runnable_topological_order(
    runnable_ids: Sequence[str],
    definitions: Mapping[str, TaskDefinition],
) -> tuple[list[str], dict[str, tuple[str, ...]], dict[str, list[str]]]:
    """Compute an iterative Kahn topological order for the RUNNABLE DAG.

    Returns (topo_order, deps, dependents) where `deps[tid]` holds unique
    runnable dependency IDs and `dependents[tid]` holds tasks depending on `tid`.
    """
    runnable_set = frozenset(runnable_ids)
    deps: dict[str, tuple[str, ...]] = {}
    dependents: dict[str, list[str]] = {tid: [] for tid in runnable_ids}
    in_degree: dict[str, int] = {}

    for tid in runnable_ids:
        unique_deps = tuple(
            dict.fromkeys(
                dep_id for dep_id in definitions[tid].depends_on if dep_id in runnable_set
            )
        )
        deps[tid] = unique_deps
        in_degree[tid] = len(unique_deps)
        for dep_id in unique_deps:
            dependents[dep_id].append(tid)

    queue: deque[str] = deque(tid for tid in runnable_ids if in_degree[tid] == 0)
    topo_order: list[str] = []

    while queue:
        current = queue.popleft()
        topo_order.append(current)
        for dependent in dependents[current]:
            in_degree[dependent] -= 1
            if in_degree[dependent] == 0:
                queue.append(dependent)

    if len(topo_order) != len(runnable_ids):
        raise ValueError("Cycle detected while topologically sorting RUNNABLE tasks")

    return topo_order, deps, dependents


def compute_cpm_timings(
    definitions: Mapping[str, TaskDefinition],
    statuses: Sequence[TaskStatusResult],
) -> list[TaskTimingResult]:
    """Compute earliest start/finish, slack, and criticality for RUNNABLE tasks."""
    runnable_ids = [
        item.task_id for item in statuses if item.status == TaskStatus.RUNNABLE
    ]
    if not runnable_ids:
        return []

    durations: dict[str, int] = {}
    for tid in runnable_ids:
        duration = definitions[tid].duration_min
        if duration is None or duration <= 0:
            raise ValueError(f"RUNNABLE task {tid!r} has invalid duration {duration!r}")
        durations[tid] = duration

    topo_order, deps, dependents = build_runnable_topological_order(
        runnable_ids, definitions
    )

    earliest_start: dict[str, int] = {}
    earliest_finish: dict[str, int] = {}
    for tid in topo_order:
        task_deps = deps[tid]
        start = 0 if not task_deps else max(earliest_finish[dep] for dep in task_deps)
        earliest_start[tid] = start
        earliest_finish[tid] = start + durations[tid]

    project_finish = max(earliest_finish.values())

    latest_start: dict[str, int] = {}
    for tid in reversed(topo_order):
        task_dependents = dependents[tid]
        latest_finish = (
            project_finish
            if not task_dependents
            else min(latest_start[dep] for dep in task_dependents)
        )
        latest_start[tid] = latest_finish - durations[tid]

    results: list[TaskTimingResult] = []
    for tid in runnable_ids:
        es = earliest_start[tid]
        ef = earliest_finish[tid]
        slack = latest_start[tid] - es
        critical = 1 if slack == 0 else 0
        results.append(
            TaskTimingResult(
                task_id=tid,
                earliest_start=es,
                earliest_finish=ef,
                slack=slack,
                critical=critical,
            )
        )

    return results
