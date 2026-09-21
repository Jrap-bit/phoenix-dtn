"""Simulation event loop, capacity accounting, and trace replay engine."""

import argparse
import heapq
import logging
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from itertools import count
from pathlib import Path
from typing import Any

from phoenix.experiments.metrics import MetricsCollector
from phoenix.experiments.plots import plot_delivery_ratio
from phoenix.simulator.contacts import ContactEvent, ContactEventType, load_contact_trace
from phoenix.simulator.workload import WorkloadItem, generate_workload

logger = logging.getLogger(__name__)

_event_sequence = count()


@dataclass(order=True)
class SimulationEvent:
    time: float
    priority: int  # Lower number runs first at the same timestamp.
    sequence: int = field(
        default_factory=lambda: next(_event_sequence),
        init=False,
        repr=False,
    )
    event_type: str = field(compare=False)
    data: Any = field(compare=False)


@dataclass
class ActiveContact:
    """Represents an active connection between two nodes."""

    node_a: str
    node_b: str
    start_time: float
    bandwidth_bps: int
    bytes_transferred: int = 0

    def duration(self, current_time: float) -> float:
        return max(0.0, current_time - self.start_time)

    def max_transfer_bytes(self, current_time: float) -> int:
        """Calculates maximum printable bytes over contact duration: (bps * duration) / 8."""
        dur = self.duration(current_time)
        return int((self.bandwidth_bps * dur) / 8)

    def remaining_bytes(self, current_time: float) -> int:
        """Returns remaining transfer capacity for this active contact."""
        return max(0, self.max_transfer_bytes(current_time) - self.bytes_transferred)

    def consume_bytes(self, num_bytes: int, current_time: float) -> bool:
        """Consume available capacity, rejecting negative transfer sizes."""
        if num_bytes < 0:
            raise ValueError("Transfer size must not be negative.")

        if num_bytes <= self.remaining_bytes(current_time):
            self.bytes_transferred += num_bytes
            return True

        return False


class SimulationRunner:
    """Replays contact trace events and message workloads deterministically."""

    def __init__(self, metrics: MetricsCollector | None = None) -> None:
        self.metrics = metrics or MetricsCollector()
        self.event_queue: list[SimulationEvent] = []
        self.current_time: float = 0.0
        self.active_contacts: dict[tuple[str, str], ActiveContact] = {}
        self.event_log: list[str] = []
        self._custom_event_handlers: dict[str, Callable[[SimulationEvent], None]] = {}

    def schedule_contact_events(self, trace_path: str | Path) -> None:
        """Loads CSV contact trace and pushes events into priority queue."""
        events = load_contact_trace(trace_path)
        for ev in events:
            # CONTACT_DOWN (priority 1) comes before CONTACT_UP (priority 2) if at same timestamp
            prio = 1 if ev.event_type == ContactEventType.CONTACT_DOWN else 2
            sim_ev = SimulationEvent(
                time=ev.time,
                priority=prio,
                event_type="CONTACT_EVENT",
                data=ev,
            )
            heapq.heappush(self.event_queue, sim_ev)

    def schedule_workload(self, workload: list[WorkloadItem]) -> None:
        """Pushes message workload creation events into priority queue."""
        for item in workload:
            # Priority 0 for message creation events (processed first at same timestamp)
            sim_ev = SimulationEvent(
                time=item.creation_time,
                priority=0,
                event_type="WORKLOAD_ITEM",
                data=item,
            )
            heapq.heappush(self.event_queue, sim_ev)

    def register_event_handler(
        self, event_type: str, handler: Callable[[SimulationEvent], None]
    ) -> None:
        self._custom_event_handlers[event_type] = handler

    def handle_contact_event(self, event: ContactEvent) -> None:
        pair = tuple(sorted([event.node_a, event.node_b]))

        # Create tuple pair key
        node_key: tuple[str, str] = (pair[0], pair[1])

        if event.event_type == ContactEventType.CONTACT_UP:
            active = ActiveContact(
                node_a=event.node_a,
                node_b=event.node_b,
                start_time=event.time,
                bandwidth_bps=event.bandwidth_bps,
            )
            self.active_contacts[node_key] = active
            log_msg = f"[{event.time:.1f}s] [CONTACT_UP] {event.node_a} <-> {event.node_b} ({event.bandwidth_bps} bps)"
            self.event_log.append(log_msg)
            logger.info(log_msg)
        elif event.event_type == ContactEventType.CONTACT_DOWN:
            active = self.active_contacts.pop(node_key, None)
            total_bytes = active.bytes_transferred if active else 0
            log_msg = f"[{event.time:.1f}s] [CONTACT_DOWN] {event.node_a} <-> {event.node_b} (Total Transferred: {total_bytes} B)"
            self.event_log.append(log_msg)
            logger.info(log_msg)

    def handle_workload_item(self, item: WorkloadItem) -> None:
        self.metrics.record_created(message_id=item.workload_id, priority=item.priority)
        log_msg = f"[{item.creation_time:.1f}s] [MSG_CREATED] {item.workload_id} ({item.source_id} -> {item.destination_id})"
        self.event_log.append(log_msg)
        logger.info(log_msg)

    def reset(self) -> None:
        """Resets all simulation state for clean replay across different routing policies."""
        self.event_queue.clear()
        self.current_time = 0.0
        self.active_contacts.clear()
        self.event_log.clear()
        self.metrics = MetricsCollector()

    def run(self) -> MetricsCollector:
        """Process events sequentially in chronological order."""
        while self.event_queue:
            sim_ev = heapq.heappop(self.event_queue)
            self.current_time = sim_ev.time

            if sim_ev.event_type == "CONTACT_EVENT":
                self.handle_contact_event(sim_ev.data)
            elif sim_ev.event_type == "WORKLOAD_ITEM":
                self.handle_workload_item(sim_ev.data)

            if sim_ev.event_type in self._custom_event_handlers:
                self._custom_event_handlers[sim_ev.event_type](sim_ev)

        return self.metrics


def main(args: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Phoenix DTN Contact Trace Emulator CLI")
    parser.add_argument(
        "--trace",
        type=str,
        default="scenarios/three_node_chain.csv",
        help="Path to CSV contact trace",
    )
    parser.add_argument(
        "--workload-count", type=int, default=5, help="Number of workload messages to generate"
    )
    parser.add_argument(
        "--seed", type=int, default=42, help="Fixed random seed for deterministic workload"
    )
    parser.add_argument(
        "--output-csv", type=str, default=None, help="Path to export CSV metrics summary"
    )
    parser.add_argument(
        "--output-plot", type=str, default=None, help="Path to export PNG performance plot"
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="Print detailed event log to console"
    )

    parsed_args = parser.parse_args(args)

    runner = SimulationRunner()
    runner.schedule_contact_events(parsed_args.trace)

    nodes = ["node-A", "node-B", "node-C"]
    workload = generate_workload(
        nodes=nodes, count=parsed_args.workload_count, seed=parsed_args.seed
    )
    runner.schedule_workload(workload)

    metrics = runner.run()

    if parsed_args.verbose:
        print("\n--- Simulation Event Timeline ---")
        for log_line in runner.event_log:
            print(log_line)

    print("\n--- Simulation Summary ---")
    summary = metrics.summary()
    for key, value in summary.items():
        print(f"  {key}: {value}")

    if parsed_args.output_csv:
        metrics.export_summary_csv(parsed_args.output_csv)
        print(f"\n[+] Exported summary CSV to {parsed_args.output_csv}")

    if parsed_args.output_plot:
        import pandas as pd

        df = pd.DataFrame([{"policy": "Direct/Baseline", "delivery_ratio": metrics.delivery_ratio}])
        plot_delivery_ratio(df, parsed_args.output_plot)
        print(f"[+] Exported performance plot to {parsed_args.output_plot}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
