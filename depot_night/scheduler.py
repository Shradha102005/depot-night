"""Part 4 resource-constrained depot scheduling and schedule validation."""

import bisect
import heapq
from typing import AbstractSet, Mapping, Optional, Sequence

from depot_night.models import (
    BaySpec,
    ScenarioSpec,
    ScheduleEntry,
    TaskDefinition,
    TaskStatus,
    TaskStatusResult,
)
from depot_night.timing import build_runnable_topological_order


class SchedulingError(ValueError):
    """Raised when a scenario cannot be scheduled within bay and time constraints."""


class ScheduleValidationError(ValueError):
    """Raised when a scenario schedule violates any Part 4 constraint."""


def compute_remaining_critical_paths(
    topo_order: Sequence[str],
    definitions: Mapping[str, TaskDefinition],
    dependents: Mapping[str, Sequence[str]],
) -> dict[str, int]:
    """Compute longest remaining path duration (including self) from each task to a sink."""
    remaining_cp: dict[str, int] = {}
    for tid in reversed(topo_order):
        duration = definitions[tid].duration_min
        if duration is None or duration <= 0:
            raise SchedulingError(
                f"RUNNABLE task {tid!r} has invalid duration {duration!r}"
            )
        tail = max((remaining_cp[dep] for dep in dependents[tid]), default=0)
        remaining_cp[tid] = duration + tail
    return remaining_cp


def find_earliest_bay_slot(
    intervals: Sequence[tuple[int, int]],
    min_start: int,
    duration: int,
    cutoff: Optional[int],
) -> Optional[int]:
    """Return the earliest feasible start >= min_start on a bay, or None if impossible.

    `intervals` must be sorted by (start, finish) and non-overlapping.
    """
    idx = bisect.bisect_right(intervals, (min_start, float("inf")))
    if idx > 0 and intervals[idx - 1][1] > min_start:
        candidate = intervals[idx - 1][1]
    else:
        candidate = min_start

    n_intervals = len(intervals)
    while idx < n_intervals:
        start, finish = intervals[idx]
        if candidate + duration <= start:
            break
        if candidate < finish:
            candidate = finish
        idx += 1

    if cutoff is not None and candidate + duration > cutoff:
        return None
    return candidate


def _select_best_bay(
    candidate_bays: Sequence[str],
    bay_intervals: Mapping[str, Sequence[tuple[int, int]]],
    bay_cutoffs: Mapping[str, Optional[int]],
    bay_order: Mapping[str, int],
    dep_ready: int,
    duration: int,
) -> Optional[tuple[int, str]]:
    """Choose the earliest feasible bay slot with deterministic cutoff/order tie-breaking."""
    best_key: Optional[tuple[int, int, int, int, str]] = None
    for bid in candidate_bays:
        cutoff = bay_cutoffs[bid]
        start = find_earliest_bay_slot(bay_intervals[bid], dep_ready, duration, cutoff)
        if start is None:
            continue
        # Prefer earlier start; on ties prefer bays with an impending cutoff so their
        # early capacity is utilized before closing, then preserve bay input order.
        has_no_cutoff = 1 if cutoff is None else 0
        cutoff_rank = 0 if cutoff is None else cutoff
        key = (start, has_no_cutoff, cutoff_rank, bay_order[bid], bid)
        if best_key is None or key < best_key:
            best_key = key

    if best_key is None:
        return None
    return best_key[0], best_key[4]


def validate_scenario_schedule(
    scenario: ScenarioSpec,
    entries: Sequence[ScheduleEntry],
    definitions: Mapping[str, TaskDefinition],
    runnable_ids: AbstractSet[str],
    bays_by_id: Mapping[str, BaySpec],
) -> None:
    """Validate that a single scenario schedule satisfies all Part 4 constraints."""
    if scenario.unavailable_bay is not None and scenario.unavailable_bay not in bays_by_id:
        raise ScheduleValidationError(
            f"Scenario {scenario.name!r} references unknown bay {scenario.unavailable_bay!r}"
        )

    scheduled_times: dict[str, tuple[int, int]] = {}
    bay_intervals: dict[str, list[tuple[int, int, str]]] = {
        bid: [] for bid in bays_by_id
    }

    for entry in entries:
        if entry.scenario != scenario.name:
            raise ScheduleValidationError(
                f"Expected scenario {scenario.name!r}, found {entry.scenario!r}"
            )
        if (
            not isinstance(entry.start_min, int)
            or isinstance(entry.start_min, bool)
            or entry.start_min < 0
        ):
            raise ScheduleValidationError(
                f"Scenario {scenario.name!r}: task {entry.task_id!r} has invalid start_min {entry.start_min!r}"
            )
        if entry.task_id not in definitions or entry.task_id not in runnable_ids:
            raise ScheduleValidationError(
                f"Scenario {scenario.name!r}: non-RUNNABLE or unknown task {entry.task_id!r} scheduled"
            )
        if entry.task_id in scheduled_times:
            raise ScheduleValidationError(
                f"Scenario {scenario.name!r}: task {entry.task_id!r} scheduled more than once"
            )
        bay = bays_by_id.get(entry.bay_id)
        if bay is None:
            raise ScheduleValidationError(
                f"Scenario {scenario.name!r}: unknown bay {entry.bay_id!r} for task {entry.task_id!r}"
            )

        task = definitions[entry.task_id]
        if bay.bay_type != task.needs:
            raise ScheduleValidationError(
                f"Scenario {scenario.name!r}: task {entry.task_id!r} needs {task.needs!r}, "
                f"assigned to bay {bay.bay_id!r} of type {bay.bay_type!r}"
            )

        duration = task.duration_min
        if (
            duration is None
            or not isinstance(duration, int)
            or isinstance(duration, bool)
            or duration <= 0
        ):
            raise ScheduleValidationError(
                f"Scenario {scenario.name!r}: task {entry.task_id!r} has invalid duration {duration!r}"
            )

        finish_min = entry.start_min + duration
        if (
            scenario.unavailable_bay == bay.bay_id
            and scenario.from_min is not None
            and finish_min > scenario.from_min
        ):
            raise ScheduleValidationError(
                f"Scenario {scenario.name!r}: task {entry.task_id!r} finishes at {finish_min} "
                f"on bay {bay.bay_id!r} after cutoff {scenario.from_min}"
            )

        scheduled_times[entry.task_id] = (entry.start_min, finish_min)
        bay_intervals[bay.bay_id].append((entry.start_min, finish_min, entry.task_id))

    missing = runnable_ids - scheduled_times.keys()
    if missing:
        sample = ", ".join(sorted(missing)[:5])
        raise ScheduleValidationError(
            f"Scenario {scenario.name!r}: missing {len(missing)} RUNNABLE task(s) (e.g. {sample})"
        )

    for tid, (start_min, _) in scheduled_times.items():
        for dep_id in definitions[tid].depends_on:
            if dep_id not in scheduled_times:
                raise ScheduleValidationError(
                    f"Scenario {scenario.name!r}: dependency {dep_id!r} of {tid!r} missing"
                )
            _, dep_finish = scheduled_times[dep_id]
            if start_min < dep_finish:
                raise ScheduleValidationError(
                    f"Scenario {scenario.name!r}: task {tid!r} starts at {start_min} "
                    f"before dependency {dep_id!r} finishes at {dep_finish}"
                )

    for bid, intervals in bay_intervals.items():
        intervals.sort()
        for idx in range(1, len(intervals)):
            prev_start, prev_finish, prev_tid = intervals[idx - 1]
            curr_start, _, curr_tid = intervals[idx]
            if curr_start < prev_finish:
                raise ScheduleValidationError(
                    f"Scenario {scenario.name!r}: bay {bid!r} overlap between "
                    f"{prev_tid!r} [{prev_start}, {prev_finish}) and {curr_tid!r} starting at {curr_start}"
                )


def schedule_scenario(
    scenario: ScenarioSpec,
    runnable_ids: Sequence[str],
    definitions: Mapping[str, TaskDefinition],
    deps: Mapping[str, Sequence[str]],
    dependents: Mapping[str, Sequence[str]],
    remaining_cp: Mapping[str, int],
    bays: Sequence[BaySpec],
) -> list[ScheduleEntry]:
    """Schedule all RUNNABLE tasks for a single scenario using precedence-aware list scheduling."""
    bays_by_id = {bay.bay_id: bay for bay in bays}
    if scenario.unavailable_bay is not None and scenario.unavailable_bay not in bays_by_id:
        raise SchedulingError(
            f"Scenario {scenario.name!r} references unknown bay {scenario.unavailable_bay!r}"
        )

    if not runnable_ids:
        return []

    bays_by_type: dict[str, list[str]] = {}
    bay_order: dict[str, int] = {}
    bay_cutoffs: dict[str, Optional[int]] = {}
    for idx, bay in enumerate(bays):
        bays_by_type.setdefault(bay.bay_type, []).append(bay.bay_id)
        bay_order[bay.bay_id] = idx
        bay_cutoffs[bay.bay_id] = (
            scenario.from_min if scenario.unavailable_bay == bay.bay_id else None
        )

    for tid in runnable_ids:
        needs = definitions[tid].needs
        if not bays_by_type.get(needs):
            raise SchedulingError(
                f"Scenario {scenario.name!r}: no bay of type {needs!r} available for task {tid!r}"
            )

    bay_intervals: dict[str, list[tuple[int, int]]] = {bay.bay_id: [] for bay in bays}
    bay_tails: dict[str, int] = {bay.bay_id: 0 for bay in bays}
    remaining_deps: dict[str, int] = {tid: len(deps[tid]) for tid in runnable_ids}
    task_order: dict[str, int] = {tid: idx for idx, tid in enumerate(runnable_ids)}
    finish_times: dict[str, int] = {}

    # Per-bay-type two-heap queue:
    # - waiting[bt]: min-heap of (dep_ready, -remaining_cp, -duration, task_order, tid)
    # - available[bt]: max-heap of (-remaining_cp, -duration, task_order, tid) for tasks
    #   with dep_ready <= current bay availability horizon
    waiting: dict[str, list[tuple[int, int, int, int, str]]] = {
        bt: [] for bt in bays_by_type
    }
    available: dict[str, list[tuple[int, int, int, str]]] = {
        bt: [] for bt in bays_by_type
    }
    type_min_tail: dict[str, int] = {bt: 0 for bt in bays_by_type}
    type_version: dict[str, int] = {bt: 0 for bt in bays_by_type}
    type_heap: list[tuple[int, str, int]] = []

    def next_time_for_type(bay_type: str) -> Optional[int]:
        if available[bay_type]:
            return type_min_tail[bay_type]
        if waiting[bay_type]:
            return max(type_min_tail[bay_type], waiting[bay_type][0][0])
        return None

    def enqueue_type_event(bay_type: str) -> None:
        nt = next_time_for_type(bay_type)
        if nt is not None:
            type_version[bay_type] += 1
            heapq.heappush(type_heap, (nt, bay_type, type_version[bay_type]))

    for tid in runnable_ids:
        if remaining_deps[tid] == 0:
            task = definitions[tid]
            duration = task.duration_min
            assert duration is not None
            heapq.heappush(
                waiting[task.needs],
                (0, -remaining_cp[tid], -duration, task_order[tid], tid),
            )

    for bt in bays_by_type:
        enqueue_type_event(bt)

    entries: list[ScheduleEntry] = []
    scheduled_count = 0
    total_runnable = len(runnable_ids)

    while scheduled_count < total_runnable:
        if not type_heap:
            raise SchedulingError(
                f"Scenario {scenario.name!r}: scheduler stalled with {total_runnable - scheduled_count} unscheduled tasks"
            )
        nt, bt, ver = heapq.heappop(type_heap)
        if ver != type_version[bt]:
            continue

        while waiting[bt] and waiting[bt][0][0] <= nt:
            _, neg_cp, neg_dur, order_idx, w_tid = heapq.heappop(waiting[bt])
            heapq.heappush(available[bt], (neg_cp, neg_dur, order_idx, w_tid))

        if not available[bt]:
            enqueue_type_event(bt)
            continue

        _, neg_dur, _, tid = heapq.heappop(available[bt])
        duration = -neg_dur
        dep_ready = max((finish_times[dep] for dep in deps[tid]), default=0)
        choice = _select_best_bay(
            bays_by_type[bt],
            bay_intervals,
            bay_cutoffs,
            bay_order,
            dep_ready,
            duration,
        )
        if choice is None:
            raise SchedulingError(
                f"Scenario {scenario.name!r}: task {tid!r} (needs {bt!r}, "
                f"duration {duration}, ready at {dep_ready}) cannot fit on any compatible bay"
            )

        start, bay_id = choice
        finish = start + duration
        bisect.insort(bay_intervals[bay_id], (start, finish))
        if finish > bay_tails[bay_id]:
            bay_tails[bay_id] = finish
        type_min_tail[bt] = min(
            (
                bay_tails[bid]
                for bid in bays_by_type[bt]
                if bay_cutoffs[bid] is None or bay_tails[bid] < bay_cutoffs[bid]
            ),
            default=0,
        )

        finish_times[tid] = finish
        scheduled_count += 1
        entries.append(
            ScheduleEntry(
                scenario=scenario.name,
                task_id=tid,
                bay_id=bay_id,
                start_min=start,
            )
        )

        for dependent in dependents[tid]:
            remaining_deps[dependent] -= 1
            if remaining_deps[dependent] == 0:
                dep_task = definitions[dependent]
                dep_duration = dep_task.duration_min
                assert dep_duration is not None
                d_ready = max((finish_times[d] for d in deps[dependent]), default=0)
                heapq.heappush(
                    waiting[dep_task.needs],
                    (
                        d_ready,
                        -remaining_cp[dependent],
                        -dep_duration,
                        task_order[dependent],
                        dependent,
                    ),
                )
                enqueue_type_event(dep_task.needs)

        enqueue_type_event(bt)

    entries.sort(key=lambda e: (e.start_min, bay_order[e.bay_id], task_order[e.task_id]))
    validate_scenario_schedule(
        scenario,
        entries,
        definitions,
        frozenset(runnable_ids),
        bays_by_id,
    )
    return entries


def schedule_all_scenarios(
    definitions: Mapping[str, TaskDefinition],
    statuses: Sequence[TaskStatusResult],
    bays: Sequence[BaySpec],
    scenarios: Sequence[ScenarioSpec],
) -> list[ScheduleEntry]:
    """Schedule and validate all RUNNABLE tasks for every scenario in scenarios.csv."""
    runnable_ids = [
        item.task_id for item in statuses if item.status == TaskStatus.RUNNABLE
    ]
    if runnable_ids:
        topo_order, deps, dependents = build_runnable_topological_order(
            runnable_ids, definitions
        )
        remaining_cp = compute_remaining_critical_paths(
            topo_order, definitions, dependents
        )
    else:
        deps = {}
        dependents = {}
        remaining_cp = {}

    all_entries: list[ScheduleEntry] = []
    for scenario in scenarios:
        scenario_entries = schedule_scenario(
            scenario=scenario,
            runnable_ids=runnable_ids,
            definitions=definitions,
            deps=deps,
            dependents=dependents,
            remaining_cp=remaining_cp,
            bays=bays,
        )
        all_entries.extend(scenario_entries)
    return all_entries


def compute_schedule_makespan(
    entries: Sequence[ScheduleEntry],
    definitions: Mapping[str, TaskDefinition],
) -> int:
    """Return the makespan (maximum finish time, or 0 if empty) for schedule entries."""
    makespan = 0
    for entry in entries:
        duration = definitions[entry.task_id].duration_min
        if duration is None:
            raise ValueError(f"Task {entry.task_id!r} missing duration")
        finish = entry.start_min + duration
        if finish > makespan:
            makespan = finish
    return makespan
