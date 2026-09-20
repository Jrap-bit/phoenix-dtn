"""Simulation event loop and trace replay engine."""

import heapq
from dataclasses import dataclass, field
from typing import Any

from phoenix.experiments.metrics import MetricsCollector
from phoenix.simulator.contacts import load_contact_trace
from phoenix.simulator.workload import WorkloadItem


@dataclass(order=True)
class SimulationEvent:
    time: float
    priority: int
    event_type: str = field(compare=False)
    data: Any = field(compare=False)


class SimulationRunner:
    """Replays contact trace events and message workloads deterministically."""

    def __init__(self, metrics: MetricsCollector | None = None) -> None:
        self.metrics = metrics or MetricsCollector()
        self.event_queue: list[SimulationEvent] = []
        self.current_time: float = 0.0

    def schedule_contact_events(self, trace_path: str) -> None:
        events = load_contact_trace(trace_path)
        for ev in events:
            # Priority 1 for contact events, sorted by time
            sim_ev = SimulationEvent(
                time=ev.time,
                priority=1,
                event_type="CONTACT_EVENT",
                data=ev,
            )
            heapq.heappush(self.event_queue, sim_ev)

    def schedule_workload(self, workload: list[WorkloadItem]) -> None:
        for item in workload:
            # Priority 0 for message creation events at the same timestamp
            sim_ev = SimulationEvent(
                time=item.creation_time,
                priority=0,
                event_type="WORKLOAD_ITEM",
                data=item,
            )
            heapq.heappush(self.event_queue, sim_ev)

    def run(self) -> None:
        """Process events sequentially in chronological order."""
        while self.event_queue:
            ev = heapq.heappop(self.event_queue)
            self.current_time = ev.time
            # Event processing logic will connect with Node lifecycle & Transport in Day 4 integration
