"""Part 2 dependency graph construction, cycle detection, and blocked propagation."""

from collections import deque
from dataclasses import dataclass
from typing import AbstractSet, Iterable, Mapping, Sequence

from depot_night.models import (
    Issue,
    TaskCheckResult,
    TaskDefinition,
    TaskStatus,
    TaskStatusResult,
)

INVALID_PART1_ISSUES = frozenset(
    {
        Issue.BAD_DURATION,
        Issue.SELF_DEPENDENCY,
        Issue.UNKNOWN_DEPENDENCY,
    }
)


@dataclass(frozen=True)
class DependencyGraphs:
    """Directed dependency views built from canonical task definitions."""

    ordered_ids: tuple[str, ...]
    valid_ids: tuple[str, ...]
    invalid_ids: frozenset[str]
    valid_deps: dict[str, tuple[str, ...]]
    valid_rev_deps: dict[str, list[str]]
    all_dependents: dict[str, list[str]]


def build_dependency_graphs(
    definitions: Mapping[str, TaskDefinition],
    checks: Sequence[TaskCheckResult],
) -> DependencyGraphs:
    """Build valid-only dependency graphs and full reverse-dependency adjacency lists.

    Edge convention:
    - If task A depends on task B, `valid_deps[A]` contains B (when both A and B are valid),
      `valid_rev_deps[B]` contains A (valid subgraph), and `all_dependents[B]` contains A
      (across all defined tasks).
    """
    ordered_ids = tuple(definitions.keys())
    invalid_ids = frozenset(
        check.task_id for check in checks if check.issue in INVALID_PART1_ISSUES
    )
    valid_ids = tuple(tid for tid in ordered_ids if tid not in invalid_ids)

    valid_deps: dict[str, tuple[str, ...]] = {}
    valid_rev_deps: dict[str, list[str]] = {tid: [] for tid in valid_ids}
    all_dependents: dict[str, list[str]] = {tid: [] for tid in ordered_ids}

    for tid in ordered_ids:
        task = definitions[tid]
        is_valid = tid not in invalid_ids
        filtered_valid_deps: list[str] = []

        for dep_id in task.depends_on:
            if dep_id not in definitions:
                continue
            all_dependents[dep_id].append(tid)
            if is_valid and dep_id not in invalid_ids:
                filtered_valid_deps.append(dep_id)
                valid_rev_deps[dep_id].append(tid)

        if is_valid:
            valid_deps[tid] = tuple(filtered_valid_deps)

    return DependencyGraphs(
        ordered_ids=ordered_ids,
        valid_ids=valid_ids,
        invalid_ids=invalid_ids,
        valid_deps=valid_deps,
        valid_rev_deps=valid_rev_deps,
        all_dependents=all_dependents,
    )


def find_cycle_tasks(
    valid_ids: Sequence[str],
    valid_deps: Mapping[str, Sequence[str]],
    valid_rev_deps: Mapping[str, Sequence[str]],
) -> set[str]:
    """Return all valid task IDs that can reach themselves through valid dependencies.

    Uses iterative Kosaraju's strongly connected components (SCC) algorithm in O(V + E)
    time without Python recursion limits.
    """
    visited: set[str] = set()
    postorder: list[str] = []

    for start in valid_ids:
        if start in visited:
            continue
        dfs_stack: list[tuple[str, bool]] = [(start, False)]
        while dfs_stack:
            node, expanded = dfs_stack.pop()
            if expanded:
                postorder.append(node)
                continue
            if node in visited:
                continue
            visited.add(node)
            dfs_stack.append((node, True))
            for dep in valid_deps.get(node, ()):
                if dep not in visited:
                    dfs_stack.append((dep, False))

    assigned: set[str] = set()
    cycle_ids: set[str] = set()

    for start in reversed(postorder):
        if start in assigned:
            continue
        component: list[str] = []
        scc_stack = [start]
        assigned.add(start)
        while scc_stack:
            node = scc_stack.pop()
            component.append(node)
            for dependent in valid_rev_deps.get(node, ()):
                if dependent not in assigned:
                    assigned.add(dependent)
                    scc_stack.append(dependent)

        if len(component) >= 2 or (
            len(component) == 1 and component[0] in valid_deps.get(component[0], ())
        ):
            cycle_ids.update(component)

    return cycle_ids


def propagate_blocked_tasks(
    invalid_ids: AbstractSet[str],
    cycle_ids: AbstractSet[str],
    all_dependents: Mapping[str, Sequence[str]],
) -> set[str]:
    """Identify all valid non-cycle tasks depending directly or indirectly on INVALID/CYCLE."""
    blocked_ids: set[str] = set()
    queue: deque[str] = deque()
    for seed in invalid_ids:
        queue.append(seed)
    for seed in cycle_ids:
        queue.append(seed)

    while queue:
        current = queue.popleft()
        for dependent in all_dependents.get(current, ()):
            if (
                dependent in invalid_ids
                or dependent in cycle_ids
                or dependent in blocked_ids
            ):
                continue
            blocked_ids.add(dependent)
            queue.append(dependent)

    return blocked_ids


def classify_task_statuses(
    definitions: Mapping[str, TaskDefinition],
    checks: Sequence[TaskCheckResult],
) -> list[TaskStatusResult]:
    """Classify every distinct task as INVALID, CYCLE, BLOCKED, or RUNNABLE."""
    graphs = build_dependency_graphs(definitions, checks)
    cycle_ids = find_cycle_tasks(
        graphs.valid_ids,
        graphs.valid_deps,
        graphs.valid_rev_deps,
    )
    blocked_ids = propagate_blocked_tasks(
        graphs.invalid_ids,
        cycle_ids,
        graphs.all_dependents,
    )

    results: list[TaskStatusResult] = []
    for tid in graphs.ordered_ids:
        if tid in graphs.invalid_ids:
            status = TaskStatus.INVALID
        elif tid in cycle_ids:
            status = TaskStatus.CYCLE
        elif tid in blocked_ids:
            status = TaskStatus.BLOCKED
        else:
            status = TaskStatus.RUNNABLE
        results.append(TaskStatusResult(task_id=tid, status=status))

    return results
