"""Offline trace diagnostics. Oracle reachability is never exposed to routing policies."""

import heapq
from collections import defaultdict
from dataclasses import dataclass

from phoenix.simulator.contacts import ContactEvent, ContactEventType
from phoenix.simulator.workload import WorkloadItem


@dataclass(frozen=True)
class ContactWindow:
    start: float
    end: float
    a: str
    b: str
    bandwidth_bps: int


def contact_windows(events: list[ContactEvent] | tuple[ContactEvent, ...]) -> list[ContactWindow]:
    """Validate paired windows independently of input order at equal timestamps."""
    active = {}
    windows = []
    ids = set()
    for event in sorted(
        events,
        key=lambda e: (
            e.time,
            0 if e.event_type == ContactEventType.CONTACT_DOWN else 1,
            e.event_id,
        ),
    ):
        if event.event_id in ids:
            raise ValueError(f"Duplicate event_id: {event.event_id}")
        ids.add(event.event_id)
        key = tuple(sorted((event.node_a, event.node_b)))
        if event.event_type == ContactEventType.CONTACT_UP:
            if key in active:
                raise ValueError(f"Contact already active: {key}")
            active[key] = event
        else:
            opened = active.pop(key, None)
            if opened is None:
                raise ValueError(f"CONTACT_DOWN without matching CONTACT_UP: {key}")
            if event.time <= opened.time:
                raise ValueError(f"Contact must have positive duration: {key}")
            windows.append(
                ContactWindow(
                    opened.time, event.time, opened.node_a, opened.node_b, opened.bandwidth_bps
                )
            )
    if active:
        raise ValueError(f"Unclosed contacts: {', '.join(str(pair) for pair in active)}")
    return sorted(windows, key=lambda w: (w.start, w.end, w.a, w.b))


def relaxed_arrivals(
    windows: list[ContactWindow],
    workload: list[WorkloadItem] | tuple[WorkloadItem, ...],
    end_time: float,
) -> dict[str, float | None]:
    """Earliest temporal paths ignoring competing traffic, control bytes and buffer limits.

    Each hop takes payload_bytes * 8 / bandwidth_bps. An earliest arrival can wait for any
    subsequent contact. A path proves only potential reachability, not achievable delivery.
    """
    adjacency = defaultdict(list)
    for window in windows:
        adjacency[window.a].append((window.b, window))
        adjacency[window.b].append((window.a, window))
    result = {}
    for item in workload:
        expiry = item.creation_time + item.ttl_seconds
        latest = min(end_time, expiry)
        earliest = {item.source_id: item.creation_time}
        queue = [(item.creation_time, item.source_id)]
        arrival = None
        while queue:
            time, node = heapq.heappop(queue)
            if time != earliest[node] or time > latest or time >= expiry:
                continue
            if node == item.destination_id:
                arrival = time
                break
            for peer, window in adjacency[node]:
                finish = max(time, window.start) + item.payload_size * 8 / window.bandwidth_bps
                if (
                    finish <= min(latest, window.end)
                    and finish < expiry
                    and finish < earliest.get(peer, float("inf"))
                ):
                    earliest[peer] = finish
                    heapq.heappush(queue, (finish, peer))
        result[item.workload_id] = arrival
    return result


def diagnose(
    events: list[ContactEvent] | tuple[ContactEvent, ...],
    workload: list[WorkloadItem] | tuple[WorkloadItem, ...],
    end_time: float,
) -> tuple[list[dict], dict[str, float | None]]:
    windows = contact_windows(events)
    arrivals = relaxed_arrivals(windows, workload, end_time)
    nodes = {node for window in windows for node in (window.a, window.b)}
    last_contact = max((window.end for window in windows), default=0.0)
    findings = []

    def note(code: str, count: int, message: str) -> None:
        if count:
            findings.append({"code": code, "count": count, "message": message})

    note(
        "unknown_endpoints",
        sum(w.source_id not in nodes or w.destination_id not in nodes for w in workload),
        "Messages have an endpoint absent from the trace.",
    )
    note(
        "created_after_contacts",
        sum(w.creation_time >= last_contact for w in workload),
        "Messages are created at or after the final contact closes.",
    )
    note(
        "no_relaxed_path",
        sum(arrival is None for arrival in arrivals.values()),
        "Messages have no complete temporal path before expiry/end, even without competing traffic.",
    )
    note(
        "oversized_payload",
        sum(
            not any((w.end - w.start) * w.bandwidth_bps / 8 >= item.payload_size for w in windows)
            for item in workload
        ),
        "Messages are too large for every individual contact window; fragmentation is not modeled.",
    )
    if len({w.priority for w in workload}) < 2:
        findings.append(
            {
                "code": "single_priority",
                "count": len(workload),
                "message": "Only one priority class is present; this run cannot test fairness.",
            }
        )
    return findings, arrivals
