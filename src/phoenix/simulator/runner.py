"""Simulation event loop, capacity accounting, policy routing integration, and trace replay engine."""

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
from phoenix.experiments.plots import generate_summary_table, plot_delivery_ratio
from phoenix.routing import (
    DirectDelivery,
    EpidemicRouting,
    LocalState,
    MessageView,
    PeerSummary,
    ProphetRouting,
    RoutingPolicy,
    SprayAndWait,
)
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
        """Calculate transferable bytes over the elapsed contact duration."""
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


@dataclass(frozen=True, slots=True)
class SimulationReceipt:
    """Minimal receipt view propagated by the in-memory emulator."""

    message_id: str
    destination_id: str
    delivered_at: float


def create_routing_policy(name: str) -> RoutingPolicy:
    """Factory function for instantiating baseline routing policies."""
    key = name.lower().replace("-", "_")
    if key in ("direct", "direct_delivery"):
        return DirectDelivery()
    elif key in ("epidemic", "epidemic_routing"):
        return EpidemicRouting()
    elif key in ("spray_wait", "spray_and_wait"):
        return SprayAndWait(initial_tokens=4)
    elif key in ("prophet", "prophet_routing"):
        return ProphetRouting()
    else:
        raise ValueError(
            f"Unknown routing policy: '{name}'. Supported: direct, epidemic, spray_wait, prophet"
        )


class SimulationRunner:
    """Replays contact trace events and message workloads deterministically."""

    def __init__(
        self,
        policy_name: str = "direct",
        metrics: MetricsCollector | None = None,
    ) -> None:
        self.policy_name = policy_name
        self.metrics = metrics or MetricsCollector()
        self.event_queue: list[SimulationEvent] = []
        self.current_time: float = 0.0
        self.active_contacts: dict[tuple[str, str], ActiveContact] = {}
        self.event_log: list[str] = []
        self._custom_event_handlers: dict[str, Callable[[SimulationEvent], None]] = {}

        # Node storage and policy maps
        self.node_buffers: dict[str, dict[str, MessageView]] = {}
        self.node_policies: dict[str, RoutingPolicy] = {}
        self.node_created_times: dict[str, float] = {}
        self.node_priorities: dict[str, int] = {}
        self.delivered_message_ids: set[str] = set()
        self._scheduled_workload_ids: set[str] = set()
        self._expired_counted: set[str] = set()

    def _get_policy_for_node(self, node_id: str) -> RoutingPolicy:
        if node_id not in self.node_policies:
            self.node_policies[node_id] = create_routing_policy(self.policy_name)
        return self.node_policies[node_id]

    def _ensure_node(self, node_id: str) -> None:
        if node_id not in self.node_buffers:
            self.node_buffers[node_id] = {}
        self._get_policy_for_node(node_id)

    @staticmethod
    def _contact_key(node_a: str, node_b: str) -> tuple[str, str]:
        """Return the canonical key for an unordered node pair."""
        return tuple(sorted((node_a, node_b)))

    def schedule_contact_events(self, trace_path: str | Path) -> None:
        """Loads CSV contact trace and pushes events into priority queue."""
        events = load_contact_trace(trace_path)
        for ev in events:
            self._ensure_node(ev.node_a)
            self._ensure_node(ev.node_b)
            # Close an old window before opening a new one at the same time.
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
            if item.workload_id in self._scheduled_workload_ids:
                raise ValueError(f"duplicate workload_id: {item.workload_id}")
            self._scheduled_workload_ids.add(item.workload_id)
            self._ensure_node(item.source_id)
            self._ensure_node(item.destination_id)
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
        node_key = self._contact_key(event.node_a, event.node_b)

        if event.event_type == ContactEventType.CONTACT_UP:
            if node_key in self.active_contacts:
                raise ValueError(f"contact is already active: {event.node_a} <-> {event.node_b}")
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

            # Policies learn that the contact opened immediately. Transfers
            # are evaluated later, once elapsed time provides byte capacity.
            self._notify_contact_up(active, event.time)

        elif event.event_type == ContactEventType.CONTACT_DOWN:
            active = self.active_contacts.pop(node_key, None)
            if active is None:
                raise ValueError(
                    f"CONTACT_DOWN has no matching CONTACT_UP: {event.node_a} <-> {event.node_b}"
                )

            self._process_contact_transfers(active, event.time)
            total_bytes = active.bytes_transferred

            # Notify routing policies of contact down
            policy_a = self._get_policy_for_node(event.node_a)
            policy_b = self._get_policy_for_node(event.node_b)
            policy_a.on_contact_down(event.node_b, event.time)
            policy_b.on_contact_down(event.node_a, event.time)

            log_msg = f"[{event.time:.1f}s] [CONTACT_DOWN] {event.node_a} <-> {event.node_b} (Total Transferred: {total_bytes} B)"
            self.event_log.append(log_msg)
            logger.info(log_msg)

    def _notify_contact_up(self, contact: ActiveContact, now: float) -> None:
        """Notify both policies using peer-state snapshots from before updates."""
        nodes = [(contact.node_a, contact.node_b), (contact.node_b, contact.node_a)]

        summaries = {
            (sender_id, receiver_id): self._peer_summary(receiver_id)
            for sender_id, receiver_id in nodes
        }

        for sender_id, receiver_id in nodes:
            sender_buffer = self.node_buffers.get(sender_id, {})
            policy = self._get_policy_for_node(sender_id)

            messages_tuple = tuple(sender_buffer.values())
            local_state = LocalState(node_id=sender_id, messages=messages_tuple)
            policy.on_contact_up(local_state, summaries[(sender_id, receiver_id)], now)

    def _peer_summary(self, peer_id: str) -> PeerSummary:
        """Build the inventory and routing state advertised by a peer."""
        peer_policy = self._get_policy_for_node(peer_id)
        predictability = None
        if isinstance(peer_policy, ProphetRouting):
            predictability = dict(peer_policy.predictability)

        return PeerSummary(
            peer_id=peer_id,
            inventory=frozenset(self.node_buffers.get(peer_id, {})),
            predictability=predictability,
        )

    def _process_contact_transfers(self, contact: ActiveContact, now: float) -> None:
        """Execute policy decisions within the contact's actual byte budget."""
        nodes = [(contact.node_a, contact.node_b), (contact.node_b, contact.node_a)]

        for sender_id, receiver_id in nodes:
            sender_buffer = self.node_buffers.get(sender_id, {})
            receiver_buffer = self.node_buffers.get(receiver_id, {})
            policy = self._get_policy_for_node(sender_id)

            messages_tuple = tuple(sender_buffer.values())
            local_state = LocalState(node_id=sender_id, messages=messages_tuple)

            peer_summary = self._peer_summary(receiver_id)

            # Select transfers up to remaining contact capacity
            cap_bytes = contact.remaining_bytes(now)
            if cap_bytes <= 0:
                continue

            # Policy capacity is a decision-count limit. The runner below is
            # authoritative for byte capacity using each real payload size.
            transfers = policy.select_transfers(
                local_state, peer_summary, capacity=len(messages_tuple), now=now
            )

            for tr in transfers:
                msg = sender_buffer.get(tr.message_id)
                if msg is None or msg.is_expired(now):
                    continue

                if tr.message_id in receiver_buffer:
                    continue

                if msg.payload_size > contact.remaining_bytes(now):
                    continue

                contact.consume_bytes(msg.payload_size, now)
                self.metrics.record_forwarded(msg.message_id, msg.payload_size, is_duplicate=False)

                # Store copy at receiver node
                new_tokens = (
                    tr.copy_tokens_sent if tr.copy_tokens_sent is not None else msg.copy_tokens
                )
                rx_msg = MessageView(
                    message_id=msg.message_id,
                    source_id=msg.source_id,
                    destination_id=msg.destination_id,
                    payload_size=msg.payload_size,
                    expires_at=msg.expires_at,
                    priority=msg.priority,
                    copy_tokens=new_tokens,
                    hop_count=msg.hop_count + 1,
                )
                receiver_buffer[msg.message_id] = rx_msg

                # Notify receiver policy of message receipt
                rx_policy = self._get_policy_for_node(receiver_id)
                rx_policy.on_message_received(rx_msg, from_peer=sender_id, now=now)

                on_sent = getattr(policy, "on_message_sent", None)
                if on_sent is not None and tr.copy_tokens_after is not None:
                    on_sent(tr.message_id, tr.copy_tokens_after)

                log_msg = (
                    f"[{now:.1f}s] [TRANSFER] {sender_id} -> {receiver_id} | "
                    f"msg_id={msg.message_id} (hops={rx_msg.hop_count}, reason='{tr.reason}')"
                )
                self.event_log.append(log_msg)
                logger.info(log_msg)

                # Check if message reached destination
                if (
                    receiver_id == msg.destination_id
                    and msg.message_id not in self.delivered_message_ids
                ):
                    self.delivered_message_ids.add(msg.message_id)
                    created_at = self.node_created_times.get(msg.message_id, now)
                    prio = self.node_priorities.get(msg.message_id, 1)
                    delay = max(0.0, now - created_at)
                    self.metrics.record_delivered(
                        message_id=msg.message_id,
                        delay=delay,
                        hops=rx_msg.hop_count,
                        priority=prio,
                    )
                    del_log = (
                        f"[{now:.1f}s] [DELIVERED] {msg.message_id} reached destination {receiver_id}! "
                        f"(delay={delay:.1f}s, hops={rx_msg.hop_count})"
                    )
                    self.event_log.append(del_log)
                    logger.info(del_log)
                    self._apply_delivery_receipt(msg.message_id, receiver_id, now)

    def _apply_delivery_receipt(self, message_id: str, destination_id: str, now: float) -> None:
        """Propagate delivery knowledge and remove obsolete simulated copies."""
        receipt = SimulationReceipt(message_id, destination_id, now)
        for node_id, buffer in self.node_buffers.items():
            buffer.pop(message_id, None)
            self._get_policy_for_node(node_id).on_receipt(receipt, destination_id, now)

    def handle_workload_item(self, item: WorkloadItem) -> None:
        """Inject a deterministic simulator-only message view.

        Workload IDs are readable scenario labels, not core UUIDs. They remain
        isolated from the wire and SQLite message model.
        """
        self.metrics.record_created(message_id=item.workload_id, priority=item.priority)
        self.node_created_times[item.workload_id] = item.creation_time
        self.node_priorities[item.workload_id] = item.priority

        msg = MessageView(
            message_id=item.workload_id,
            source_id=item.source_id,
            destination_id=item.destination_id,
            payload_size=item.payload_size,
            expires_at=item.creation_time + item.ttl_seconds,
            priority=item.priority,
            copy_tokens=1,
            hop_count=0,
        )

        # Store in source node's message buffer
        self._ensure_node(item.source_id)
        self.node_buffers[item.source_id][item.workload_id] = msg

        log_msg = f"[{item.creation_time:.1f}s] [MSG_CREATED] {item.workload_id} ({item.source_id} -> {item.destination_id})"
        self.event_log.append(log_msg)
        logger.info(log_msg)

        # A message created during an open contact can use capacity accrued up
        # to its creation time instead of waiting until the contact closes.
        for contact in list(self.active_contacts.values()):
            if item.source_id in (contact.node_a, contact.node_b):
                self._process_contact_transfers(contact, item.creation_time)

    def reset(self) -> None:
        """Resets all simulation state for clean replay across different routing policies."""
        self.event_queue.clear()
        self.current_time = 0.0
        self.active_contacts.clear()
        self.event_log.clear()
        self.node_buffers.clear()
        self.node_policies.clear()
        self.node_created_times.clear()
        self.node_priorities.clear()
        self.delivered_message_ids.clear()
        self._scheduled_workload_ids.clear()
        self._expired_counted.clear()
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

        # A replicated message expires once logically, not once per node copy.
        for buffer in self.node_buffers.values():
            for msg_id, msg in buffer.items():
                if (
                    msg.is_expired(self.current_time)
                    and msg_id not in self.delivered_message_ids
                    and msg_id not in self._expired_counted
                ):
                    self._expired_counted.add(msg_id)
                    self.metrics.record_expired(msg_id)

        return self.metrics


def run_comparative_benchmark(
    trace_path: str | Path,
    policies: list[str] | None = None,
    workload_count: int = 5,
    seed: int = 42,
) -> list[dict[str, Any]]:
    """Runs the exact same trace and workload across multiple routing policies."""
    policies = policies or ["direct", "epidemic", "spray_wait", "prophet"]
    nodes = ["node-A", "node-B", "node-C"]
    results = []

    for pol in policies:
        runner = SimulationRunner(policy_name=pol)
        runner.schedule_contact_events(trace_path)
        workload = generate_workload(nodes=nodes, count=workload_count, seed=seed)
        runner.schedule_workload(workload)
        metrics = runner.run()

        summary = metrics.summary()
        summary["policy"] = pol
        results.append(summary)

    return results


def main(args: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Phoenix DTN Contact Trace Emulator CLI")
    parser.add_argument(
        "--trace",
        type=str,
        default="scenarios/three_node_chain.csv",
        help="Path to CSV contact trace",
    )
    parser.add_argument(
        "--policy",
        type=str,
        default="epidemic",
        help="Routing policy: direct, epidemic, spray_wait, prophet, all",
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

    if parsed_args.policy.lower() == "all":
        results = run_comparative_benchmark(
            trace_path=parsed_args.trace,
            workload_count=parsed_args.workload_count,
            seed=parsed_args.seed,
        )
        df = generate_summary_table(results)
        print("\n=== Comparative Policy Evaluation Results ===")
        print(
            df[
                [
                    "policy",
                    "messages_created",
                    "messages_delivered",
                    "delivery_ratio",
                    "average_delay",
                    "total_transmissions",
                    "overhead_ratio",
                ]
            ].to_string(index=False)
        )

        if parsed_args.output_plot:
            plot_delivery_ratio(df, parsed_args.output_plot)
            print(f"\n[+] Exported comparison plot to {parsed_args.output_plot}")
    else:
        runner = SimulationRunner(policy_name=parsed_args.policy)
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

        print(f"\n--- Simulation Summary (Policy: {parsed_args.policy}) ---")
        summary = metrics.summary()
        for key, value in summary.items():
            print(f"  {key}: {value}")

        if parsed_args.output_csv:
            metrics.export_summary_csv(parsed_args.output_csv)
            print(f"\n[+] Exported summary CSV to {parsed_args.output_csv}")

        if parsed_args.output_plot:
            df = generate_summary_table(
                [{"policy": parsed_args.policy, "delivery_ratio": metrics.delivery_ratio}]
            )
            plot_delivery_ratio(df, parsed_args.output_plot)
            print(f"[+] Exported performance plot to {parsed_args.output_plot}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
