"""Deterministic simulation with timed transfers, finite buffers and local control knowledge.

See `docs/transfer-timing.md` (stage 1) and `docs/resource-model.md` (stage 2) for the contract.
"""

import heapq
import logging
import math
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, field, replace
from fractions import Fraction
from itertools import count
from pathlib import Path
from typing import Any

from phoenix.experiments.metrics import MetricsCollector
from phoenix.routing import (
    DirectDelivery,
    EpidemicRouting,
    LocalState,
    MessageView,
    PeerSummary,
    PhoenixConfig,
    PhoenixRouting,
    ProphetRouting,
    RoutingPolicy,
    SprayAndWait,
)
from phoenix.routing.priority_epidemic import PriorityEpidemicRouting
from phoenix.routing.priority_spray import PrioritySprayAndWait, PrioritySprayConfig
from phoenix.routing.prophet import ProphetConfig
from phoenix.routing.utility_drop import UtilityDropConfig, UtilityDropRouting
from phoenix.simulator.buffers import NodeBuffer, buffer_rule
from phoenix.simulator.contacts import ContactEvent, ContactEventType, load_contact_trace
from phoenix.simulator.control import (
    Advertisement,
    ControlExchange,
    ControlModel,
    SimulationReceipt,
)
from phoenix.simulator.diagnostics import contact_windows
from phoenix.simulator.transfers import ActiveContact, InFlightTransfer, TransferEngine, exact_time
from phoenix.simulator.workload import WorkloadItem

logger = logging.getLogger(__name__)
_event_sequence = count()

# At a common time: expiry wins; a completed send fits the closing boundary; dispatch is last.
EXPIRE, COMPLETE, CONTACT_DOWN, CREATE, CONTACT_UP, DISPATCH = range(6)
INTERNAL_EVENTS = {"MESSAGE_EXPIRE", "TRANSFER_COMPLETE", "CONTROL_COMPLETE", "DISPATCH"}
MODEL_VERSION = "milestone_2_resource_model_v1"

__all__ = [
    "MODEL_VERSION",
    "PHOENIX_VARIANTS",
    "SUPPORTED_POLICIES",
    "AdmissionPlan",
    "SimulationEvent",
    "SimulationReceipt",
    "SimulationRunner",
    "create_routing_policy",
    "parse_policy",
    "policy_parameters",
]


@dataclass(order=True)
class SimulationEvent:
    time: Fraction | float
    priority: int
    sequence: int = field(default_factory=lambda: next(_event_sequence), init=False, repr=False)
    event_type: str = field(compare=False)
    data: Any = field(compare=False)

    def __post_init__(self) -> None:
        self.time = exact_time(self.time)
        if self.time < 0:
            raise ValueError("Event time cannot be negative.")


@dataclass(frozen=True, slots=True)
class AdmissionPlan:
    """A receiver's own decision about one offered or locally created message."""

    accepted: bool
    reason: str
    reserve_bytes: int = 0
    victims: tuple[str, ...] = ()


# Phoenix and its one-component-off ablations (docs/phoenix-method.md). Each ablation is a
# separately named configuration so results can never silently mix variants.
PHOENIX_VARIANTS: dict[str, PhoenixConfig] = {
    "phoenix": PhoenixConfig(),
    "phoenix_no_relay_estimates": PhoenixConfig(use_relay_estimates=False),
    "phoenix_fixed_copies": PhoenixConfig(use_adaptive_source_copies=False),
    "phoenix_no_fairness_credit": PhoenixConfig(use_fairness_credit=False),
    "phoenix_shared_eviction": PhoenixConfig(use_joint_eviction=False),
}


@dataclass(frozen=True)
class _PolicySpec:
    """How to build one named policy and which parameters it accepts."""

    defaults: dict[str, Any]
    build: Callable[[dict[str, Any]], RoutingPolicy]


def _config_spec(config: Any, build: Callable[[Any], RoutingPolicy]) -> _PolicySpec:
    return _PolicySpec(asdict(config), lambda params: build(replace(config, **params)))


_POLICY_SPECS: dict[str, _PolicySpec] = {
    "direct": _PolicySpec({}, lambda _: DirectDelivery()),
    "epidemic": _PolicySpec({}, lambda _: EpidemicRouting()),
    "spray_wait": _PolicySpec(
        {"initial_tokens": 4}, lambda p: SprayAndWait(initial_tokens=p["initial_tokens"])
    ),
    "prophet": _config_spec(ProphetConfig(), lambda c: ProphetRouting(config=c)),
    # Naive priority baseline: Epidemic + strict priority order + evict_lower_priority.
    "priority_epidemic": _PolicySpec({}, lambda _: PriorityEpidemicRouting()),
    # Comparator A (simplified): class-dependent Spray-and-Wait budgets, priority order.
    "priority_spray_wait": _config_spec(
        PrioritySprayConfig(), lambda c: PrioritySprayAndWait(config=c)
    ),
    # Comparator B (simplified): class-weighted marginal-utility scheduling and drop.
    "utility_drop": _config_spec(UtilityDropConfig(), lambda c: UtilityDropRouting(config=c)),
    **{
        name: _config_spec(config, lambda c: PhoenixRouting(config=c))
        for name, config in PHOENIX_VARIANTS.items()
    },
}
_POLICY_ALIASES = {
    "direct_delivery": "direct",
    "epidemic_routing": "epidemic",
    "spray_and_wait": "spray_wait",
    "prophet_routing": "prophet",
}
SUPPORTED_POLICIES = tuple(_POLICY_SPECS)


def _coerce(name: str, raw: str, default: Any) -> Any:
    if isinstance(default, bool):
        if raw.lower() in {"true", "1", "yes"}:
            return True
        if raw.lower() in {"false", "0", "no"}:
            return False
        raise ValueError(f"Parameter {name!r} expects true/false, got {raw!r}.")
    if isinstance(default, int):
        return int(raw)
    if isinstance(default, float):
        return float(raw)
    return raw


def parse_policy(name: str) -> tuple[str, dict[str, Any]]:
    """Split ``base:key=value:key=value`` into a canonical base name and typed overrides."""
    base, *assignments = name.strip().split(":")
    key = base.lower().replace("-", "_")
    key = _POLICY_ALIASES.get(key, key)
    if key not in _POLICY_SPECS:
        raise ValueError(
            f"Unknown routing policy: '{name}'. Supported: {', '.join(SUPPORTED_POLICIES)}"
        )
    defaults = _POLICY_SPECS[key].defaults
    overrides: dict[str, Any] = {}
    for assignment in assignments:
        if "=" not in assignment:
            raise ValueError(f"Policy parameter {assignment!r} in {name!r} must be key=value.")
        param, raw = (part.strip() for part in assignment.split("=", 1))
        if param not in defaults:
            known = ", ".join(defaults) or "none"
            raise ValueError(f"Policy {key!r} has no parameter {param!r} (known: {known}).")
        try:
            overrides[param] = _coerce(param, raw, defaults[param])
        except ValueError as exc:
            raise ValueError(f"Invalid value for {key}.{param}: {exc}") from exc
    return key, overrides


def policy_parameters(name: str) -> dict[str, Any]:
    """Every parameter of the named policy (defaults plus overrides), for run provenance."""
    key, overrides = parse_policy(name)
    return {**_POLICY_SPECS[key].defaults, **overrides}


def create_routing_policy(name: str) -> RoutingPolicy:
    """Build a policy from ``name`` or ``name:key=value:...`` (e.g. ``spray_wait:initial_tokens=8``)."""
    key, overrides = parse_policy(name)
    spec = _POLICY_SPECS[key]
    return spec.build({**spec.defaults, **overrides})


class SimulationRunner:
    """One independent run. No contact end times, offline paths or remote state enter policies.

    The runner is the monitor: it knows ground truth (`delivered_message_ids`) for measurement,
    but nodes learn deliveries only from receipts they hold. Peer knowledge comes from a charged
    control exchange at contact start.
    """

    def __init__(
        self,
        policy_name: str = "direct",
        metrics: MetricsCollector | None = None,
        *,
        transfer_overhead_bytes: int = 0,
        buffer_capacity_bytes: int | None = None,
        node_buffer_capacities: Mapping[str, int | None] | None = None,
        control_model: ControlModel | None = None,
        buffer_policy: str = "reject",
    ) -> None:
        self.policy_name = policy_name
        self.metrics = metrics or MetricsCollector()
        self.transfer_engine = TransferEngine(transfer_overhead_bytes)
        self.buffer_capacity_bytes = buffer_capacity_bytes
        self.node_buffer_capacities = dict(node_buffer_capacities or {})
        self.control_model = control_model if control_model is not None else ControlModel()
        self.buffer_policy = buffer_policy
        self._buffer_rule = buffer_rule(buffer_policy)
        NodeBuffer("default", buffer_capacity_bytes)  # validate early
        for node_id, capacity in self.node_buffer_capacities.items():
            NodeBuffer(node_id, capacity)
        self.event_queue: list[SimulationEvent] = []
        self.current_time = 0.0
        self._clock = Fraction(0)
        self._dispatch_at: Fraction | None = None
        self.active_contacts: dict[tuple[str, str], ActiveContact] = {}
        self.event_log: list[str] = []
        self.events: list[dict[str, Any]] = []
        self._custom_event_handlers: dict[str, Callable[[SimulationEvent], None]] = {}
        self.buffers: dict[str, NodeBuffer] = {}
        self.node_buffers: dict[str, dict[str, MessageView]] = {}
        self.node_receipts: dict[str, dict[str, SimulationReceipt]] = {}
        self.peer_views: dict[tuple[str, str], PeerSummary] = {}
        # (sender, receiver) -> advertisement from their last *completed* exchange; both ends
        # hold it, so a delta-encoded advertisement reconstructs exactly.
        self.last_exchanged: dict[tuple[str, str], Advertisement] = {}
        self.node_policies: dict[str, RoutingPolicy] = {}
        self.node_created_times: dict[str, float] = {}
        self.node_priorities: dict[str, int] = {}
        self.message_expiries: dict[str, Fraction] = {}
        self.delivered_message_ids: set[str] = set()
        self.expired_message_ids: set[str] = set()
        self.source_rejected_message_ids: set[str] = set()
        self._refusals_noted: set[tuple[str, str, str, str]] = set()
        self._control_ids = count(1)
        self._scheduled_workload_ids: set[str] = set()
        self._scheduled_contact_ids: set[str] = set()

    # ------------------------------------------------------------------ setup and helpers

    def _get_policy_for_node(self, node_id: str) -> RoutingPolicy:
        if node_id not in self.node_policies:
            self.node_policies[node_id] = create_routing_policy(self.policy_name)
        return self.node_policies[node_id]

    def _ensure_node(self, node_id: str) -> None:
        if node_id not in self.buffers:
            capacity = self.node_buffer_capacities.get(node_id, self.buffer_capacity_bytes)
            buffer = NodeBuffer(node_id, capacity)
            self.buffers[node_id] = buffer
            self.node_buffers[node_id] = buffer.messages
            self.node_receipts[node_id] = {}
        self._get_policy_for_node(node_id)

    @staticmethod
    def _contact_key(a: str, b: str) -> tuple[str, str]:
        return tuple(sorted((a, b)))

    def _schedule(self, time: Fraction | float, priority: int, kind: str, data: Any) -> None:
        heapq.heappush(self.event_queue, SimulationEvent(time, priority, kind, data))

    def _emit(self, kind: str, **details: Any) -> None:
        self.events.append({"type": kind, "time": self.current_time, **details})

    def _log(self, message: str) -> None:
        line = f"[{self.current_time:.9f}s] {message}"
        self.event_log.append(line)
        logger.info(line)

    def _emit_occupancy(self, node_id: str, cause: str) -> None:
        buffer = self.buffers[node_id]
        self._emit(
            "buffer_occupancy",
            node=node_id,
            used_bytes=buffer.used_bytes,
            reserved_bytes=buffer.reserved_bytes,
            capacity_bytes=buffer.capacity_bytes,
            messages=len(buffer.messages),
            cause=cause,
        )

    def _store(self, node_id: str, message: MessageView, cause: str) -> None:
        self.buffers[node_id].add(message)
        self.metrics.record_buffer_peak(self.buffers[node_id].peak_used_bytes)
        self._emit_occupancy(node_id, cause)

    def _drop(self, node_id: str, message_id: str, cause: str) -> MessageView | None:
        buffer = self.buffers[node_id]
        removed = buffer.evict(message_id) if cause == "evicted" else buffer.remove(message_id)
        if removed is not None:
            self._emit_occupancy(node_id, cause)
            self._refusals_noted = {
                key
                for key in self._refusals_noted
                if not (key[1] == node_id and key[3] == "buffer_full")
            }
        return removed

    # ------------------------------------------------------------------ input scheduling

    def schedule_contact_events(self, trace_path: str | Path) -> None:
        self.schedule_contacts(load_contact_trace(trace_path))

    def schedule_contacts(self, events: list[ContactEvent] | tuple[ContactEvent, ...]) -> None:
        contact_windows(events)  # Validate the complete batch before mutating the run.
        ids = {event.event_id for event in events}
        if ids & self._scheduled_contact_ids:
            raise ValueError("Duplicate scheduled contact event ID.")
        if any(exact_time(event.time) < self._clock for event in events):
            raise ValueError("Cannot schedule a contact in the past.")
        self._scheduled_contact_ids.update(ids)
        for event in sorted(
            events, key=lambda e: (e.time, self._contact_key(e.node_a, e.node_b), e.event_id)
        ):
            self._ensure_node(event.node_a)
            self._ensure_node(event.node_b)
            priority = (
                CONTACT_DOWN if event.event_type == ContactEventType.CONTACT_DOWN else CONTACT_UP
            )
            self._schedule(event.time, priority, "CONTACT_EVENT", event)

    def schedule_workload(self, workload: list[WorkloadItem]) -> None:
        ids = [item.workload_id for item in workload]
        if len(set(ids)) != len(ids) or set(ids) & self._scheduled_workload_ids:
            raise ValueError("duplicate workload_id in scheduled traffic")
        if any(exact_time(item.creation_time) < self._clock for item in workload):
            raise ValueError("Cannot schedule a message in the past.")
        if any(not math.isfinite(item.creation_time + item.ttl_seconds) for item in workload):
            raise ValueError("Message expiry time must be finite.")
        self._scheduled_workload_ids.update(ids)
        for item in workload:
            self._ensure_node(item.source_id)
            self._ensure_node(item.destination_id)
            self._schedule(item.creation_time, CREATE, "WORKLOAD_ITEM", item)

    def register_event_handler(
        self, event_type: str, handler: Callable[[SimulationEvent], None]
    ) -> None:
        if event_type in INTERNAL_EVENTS:
            raise ValueError("Internal transfer events cannot be overridden.")
        self._custom_event_handlers[event_type] = handler

    # ------------------------------------------------------------------ contacts and control

    def handle_contact_event(self, event: ContactEvent) -> None:
        key = self._contact_key(event.node_a, event.node_b)
        if event.event_type == ContactEventType.CONTACT_UP:
            if key in self.active_contacts:
                raise ValueError(f"contact is already active: {event.node_a} <-> {event.node_b}")
            # Canonical direction avoids input row orientation bias. Later sends alternate sides.
            contact = ActiveContact(key[0], key[1], self.current_time, event.bandwidth_bps)
            self.active_contacts[key] = contact
            self._log(f"[CONTACT_UP] {event.node_a} <-> {event.node_b} ({event.bandwidth_bps} bps)")
            self._emit(
                "contact_up",
                source=event.node_a,
                target=event.node_b,
                bandwidth_bps=event.bandwidth_bps,
            )
            self._start_control(contact)
        else:
            contact = self.active_contacts.pop(key, None)
            if contact is None:
                raise ValueError(
                    f"CONTACT_DOWN has no matching CONTACT_UP: {event.node_a} <-> {event.node_b}"
                )
            if contact.control is not None:
                self._abort_control(contact, "contact_down")
            if contact.busy_transfer is not None:
                self._abort_transfer(contact.busy_transfer, "contact_down")
            for a, b in (key, key[::-1]):
                self.peer_views.pop((a, b), None)
                self._get_policy_for_node(a).on_contact_down(b, self.current_time)
            self._refusals_noted = {
                k for k in self._refusals_noted if self._contact_key(k[0], k[1]) != key
            }
            self._log(
                f"[CONTACT_DOWN] {event.node_a} <-> {event.node_b} "
                f"(Completed payload: {contact.bytes_transferred} B; wire: {contact.wire_bits_sent / 8} B)"
            )
            self._emit(
                "contact_down",
                source=event.node_a,
                target=event.node_b,
                bytes=contact.bytes_transferred,
                wire_bytes=contact.wire_bits_sent / 8,
            )
        self._request_dispatch()

    def _advertise(self, node_id: str) -> Advertisement:
        policy = self._get_policy_for_node(node_id)
        estimator = getattr(policy, "advertised_estimates", None)
        receipts = tuple(
            receipt
            for _, receipt in sorted(self.node_receipts[node_id].items())
            if self._clock < exact_time(receipt.expires_at)
        )
        return Advertisement(
            node_id,
            self.current_time,
            frozenset(self.node_buffers[node_id]),
            receipts,
            estimator(self.current_time) if estimator is not None else None,
            self.buffers[node_id].free_bytes(),
        )

    def _start_control(self, contact: ActiveContact) -> None:
        # Both snapshots are taken before either side processes the other's, so encounter
        # updates do not depend on call order.
        ads = {node: self._advertise(node) for node in contact.key}
        a, b = contact.key
        previous = {a: self.last_exchanged.get((a, b)), b: self.last_exchanged.get((b, a))}
        sizes = {
            node: self.control_model.advertisement_bytes(ad, previous[node])
            for node, ad in ads.items()
        }
        entries = {
            node: self.control_model.entry_counts(ad, previous[node]) for node, ad in ads.items()
        }
        wire_bits = 8 * sum(sizes.values())
        exchange = ControlExchange(
            f"ctrl-{next(self._control_ids):07d}",
            self._clock,
            self._clock + Fraction(wire_bits, contact.bandwidth_bps),
            wire_bits,
            contact.bandwidth_bps,
            ads,
            entries,
        )
        contact.control = exchange
        self._emit(
            "control_started",
            exchange_id=exchange.exchange_id,
            source=contact.key[0],
            target=contact.key[1],
            planned_wire_bits=wire_bits,
            advertisement_bytes={node: sizes[node] for node in contact.key},
            delta_encoded={
                node: previous[node] is not None and self.control_model.delta
                for node in contact.key
            },
            expected_complete_at=float(exchange.completes_at),
        )
        if wire_bits == 0:
            self._complete_control(contact, exchange)
        else:
            self._schedule(exchange.completes_at, COMPLETE, "CONTROL_COMPLETE", (contact, exchange))

    def _abort_control(self, contact: ActiveContact, reason: str) -> None:
        exchange = contact.control
        contact.control = None
        bits = exchange.bits_sent_at(self._clock)
        contact.wire_bits_sent += bits
        self.metrics.record_control_aborted(bits)
        self._log(f"[CONTROL_ABORTED] {contact.node_a} <-> {contact.node_b} ({reason})")
        self._emit(
            "control_aborted",
            exchange_id=exchange.exchange_id,
            source=contact.key[0],
            target=contact.key[1],
            reason=reason,
            wire_bits=bits,
            wire_bytes=bits / 8,
        )

    def _complete_control(self, contact: ActiveContact, exchange: ControlExchange) -> None:
        if contact.control is not exchange or self.active_contacts.get(contact.key) is not contact:
            return  # Stale completion of an aborted exchange.
        contact.control = None
        contact.wire_bits_sent += exchange.wire_bits
        self.metrics.record_control_completed(exchange.wire_bits)
        a, b = contact.key
        for sender, receiver in ((a, b), (b, a)):
            self.last_exchanged[(sender, receiver)] = exchange.advertisements[sender]
        for local, peer in ((a, b), (b, a)):
            ad = exchange.advertisements[peer]
            for receipt in ad.receipts:
                self._learn_receipt(local, receipt, peer)
            self.peer_views[(local, peer)] = PeerSummary(
                peer,
                ad.inventory,
                dict(ad.estimates) if ad.estimates is not None else None,
                frozenset(r.message_id for r in ad.receipts),
                ad.free_buffer_bytes,
                ad.created_at,
            )
        self._emit(
            "control_completed",
            exchange_id=exchange.exchange_id,
            source=a,
            target=b,
            wire_bits=exchange.wire_bits,
            wire_bytes=exchange.wire_bits / 8,
            inventory_entries=sum(e["inventory"] for e in exchange.entries.values()),
            receipt_entries=sum(e["receipts"] for e in exchange.entries.values()),
            estimate_entries=sum(e["estimates"] for e in exchange.entries.values()),
        )
        for local, peer in ((a, b), (b, a)):
            state = LocalState(local, tuple(self.node_buffers[local].values()))
            self._get_policy_for_node(local).on_contact_up(
                state, self.peer_views[(local, peer)], self.current_time
            )
        self._request_dispatch()

    def _update_peer_inventory(self, node_id: str, peer_id: str, message_id: str) -> None:
        view = self.peer_views.get((node_id, peer_id))
        if view is not None and message_id not in view.inventory:
            self.peer_views[(node_id, peer_id)] = replace(
                view, inventory=view.inventory | {message_id}
            )

    # ------------------------------------------------------------------ receipts

    def _learn_receipt(self, node_id: str, receipt: SimulationReceipt, via: str) -> None:
        if self._clock >= exact_time(receipt.expires_at):
            return
        if receipt.message_id in self.node_receipts[node_id]:
            return
        self.node_receipts[node_id][receipt.message_id] = receipt
        self.metrics.record_receipt_learned()
        self._emit("receipt_learned", node=node_id, message_id=receipt.message_id, via=via)
        for transfer_id, transfer in list(self.transfer_engine.pending.items()):
            if transfer.message.message_id == receipt.message_id and node_id in (
                transfer.source,
                transfer.target,
            ):
                self._abort_transfer(transfer_id, "receipt_known")
        if self._drop(node_id, receipt.message_id, "receipt_purge") is not None:
            self._emit("receipt_purged", node=node_id, message_id=receipt.message_id, via=via)
        self._get_policy_for_node(node_id).on_receipt(receipt, via, self.current_time)

    # ------------------------------------------------------------------ admission

    def _evictable(self, node_id: str) -> tuple[MessageView, ...]:
        buffer = self.buffers[node_id]
        locked = buffer.locked
        sending = {
            t.message.message_id
            for t in self.transfer_engine.pending.values()
            if t.source == node_id
        }
        return tuple(
            m
            for m in buffer.messages.values()
            if m.message_id not in locked and m.message_id not in sending
        )

    def _plan_admission(self, node_id: str, message: MessageView, *, final: bool) -> AdmissionPlan:
        """Receiver-local decision. `final` means the message is addressed to this node."""
        buffer = self.buffers[node_id]
        if message.message_id in self.node_receipts[node_id]:
            return AdmissionPlan(False, "receipt_known")
        if message.message_id in buffer.messages:
            return AdmissionPlan(False, "duplicate")
        if final:
            # Delivered payloads go to the application, not the relay buffer.
            return AdmissionPlan(True, "destination")
        free = buffer.free_bytes()
        if free is None or message.payload_size <= free:
            return AdmissionPlan(True, "fits", message.payload_size)
        if message.payload_size > buffer.capacity_bytes:
            return AdmissionPlan(False, "exceeds_capacity")
        # A policy's own rule wins; otherwise the run's named shared rule (default: reject).
        chooser = getattr(self._get_policy_for_node(node_id), "choose_evictions", None)
        if chooser is None:
            chooser = self._buffer_rule
        if chooser is None:
            return AdmissionPlan(False, "buffer_full")
        needed = message.payload_size - free
        candidates = self._evictable(node_id)
        victims = tuple(
            chooser(LocalState(node_id, candidates), message, needed, self.current_time) or ()
        )
        if not victims:
            return AdmissionPlan(False, "buffer_full")
        allowed = {m.message_id: m for m in candidates}
        if len(set(victims)) != len(victims) or any(v not in allowed for v in victims):
            raise ValueError(f"Eviction plan at {node_id} names a non-evictable message.")
        if sum(allowed[v].payload_size for v in victims) < needed:
            raise ValueError(f"Eviction plan at {node_id} does not free {needed} bytes.")
        return AdmissionPlan(True, "evict", message.payload_size, victims)

    def _execute_evictions(self, node_id: str, victims: tuple[str, ...], incoming: str) -> None:
        for victim in victims:
            removed = self._drop(node_id, victim, "evicted")
            if removed is None:
                continue  # Expired or purged by a receipt while locked.
            self.metrics.record_eviction()
            self._log(f"[EVICTED] {victim} at {node_id} for {incoming}")
            self._emit(
                "evicted",
                node=node_id,
                message_id=victim,
                bytes=removed.payload_size,
                priority=removed.priority,
                reason="admission",
                incoming_message_id=incoming,
            )

    def _note_refusal(self, source: str, target: str, message: MessageView, reason: str) -> None:
        if reason == "duplicate":
            self._update_peer_inventory(source, target, message.message_id)
        key = (source, target, message.message_id, reason)
        if key in self._refusals_noted:
            return
        self._refusals_noted.add(key)
        self.metrics.record_transfer_rejected()
        self._emit(
            "transfer_rejected",
            message_id=message.message_id,
            source=source,
            target=target,
            bytes=message.payload_size,
            priority=message.priority,
            reason=reason,
        )

    # ------------------------------------------------------------------ messages

    def handle_workload_item(self, item: WorkloadItem) -> None:
        self._ensure_node(item.source_id)
        self._ensure_node(item.destination_id)
        expiry = exact_time(item.creation_time) + exact_time(item.ttl_seconds)
        self.message_expiries[item.workload_id] = expiry
        self.node_created_times[item.workload_id] = item.creation_time
        self.node_priorities[item.workload_id] = item.priority
        self.metrics.record_created(item.workload_id, item.priority)
        message = MessageView(
            item.workload_id,
            item.source_id,
            item.destination_id,
            item.payload_size,
            float(expiry),
            item.priority,
        )
        policy = self._get_policy_for_node(item.source_id)
        initial_budget = getattr(policy, "initial_copy_tokens", None)
        if initial_budget is not None:
            message = replace(message, copy_tokens=initial_budget(message, self.current_time))
        self._log(f"[MSG_CREATED] {item.workload_id} ({item.source_id} -> {item.destination_id})")
        self._emit(
            "created",
            message_id=item.workload_id,
            source=item.source_id,
            target=item.destination_id,
            priority=item.priority,
        )
        plan = self._plan_admission(item.source_id, message, final=False)
        if not plan.accepted:
            self.source_rejected_message_ids.add(item.workload_id)
            self.metrics.record_source_rejected(item.priority)
            self._log(f"[SOURCE_REJECTED] {item.workload_id} at {item.source_id} ({plan.reason})")
            self._emit(
                "source_rejected",
                message_id=item.workload_id,
                node=item.source_id,
                bytes=item.payload_size,
                priority=item.priority,
                reason=plan.reason,
            )
            return
        self._execute_evictions(item.source_id, plan.victims, item.workload_id)
        self._store(item.source_id, message, "created")
        self._schedule(expiry, EXPIRE, "MESSAGE_EXPIRE", item.workload_id)
        self._request_dispatch()

    # ------------------------------------------------------------------ dispatch and transfers

    def _request_dispatch(self) -> None:
        if self.active_contacts and self._dispatch_at != self._clock:
            self._dispatch_at = self._clock
            self._schedule(self._clock, DISPATCH, "DISPATCH", None)

    def _dispatch(self) -> None:
        self._dispatch_at = None
        for key, contact in sorted(self.active_contacts.items()):
            if contact.busy_transfer is not None or contact.control is not None:
                continue
            for offset in range(2):
                direction = (contact.next_direction + offset) % 2
                source, target = key if direction == 0 else key[::-1]
                view = self.peer_views.get((source, target))
                if view is None:
                    continue
                locked = self.buffers[source].locked
                pending = tuple(
                    m
                    for m in self.node_buffers[source].values()
                    if self._clock < self.message_expiries[m.message_id]
                    and (source, m.message_id) not in self.transfer_engine.outgoing_tokens
                    and m.message_id not in locked
                )
                if not pending:
                    continue
                decisions = self._get_policy_for_node(source).select_transfers(
                    LocalState(source, pending), view, len(pending), self.current_time
                )
                for index, decision in enumerate(decisions):
                    message = self.node_buffers[source].get(decision.message_id)
                    if (
                        message is None
                        or message.message_id in locked
                        or self._clock >= self.message_expiries[message.message_id]
                        or not self.transfer_engine.available(source, target, message.message_id)
                    ):
                        continue
                    plan = self._plan_admission(
                        target, message, final=target == message.destination_id
                    )
                    if not plan.accepted:
                        self._note_refusal(source, target, message, plan.reason)
                        continue
                    transfer = self.transfer_engine.start(
                        contact, source, target, message, decision, self._clock
                    )
                    self.buffers[target].reserve(
                        transfer.transfer_id, plan.reserve_bytes, plan.victims
                    )
                    contact.next_direction = 1 - direction
                    self.metrics.record_transfer_started()
                    self._schedule(
                        transfer.completes_at, COMPLETE, "TRANSFER_COMPLETE", transfer.transfer_id
                    )
                    self._log(f"[TRANSFER_STARTED] {source} -> {target} | {message.message_id}")
                    self._emit_transfer(
                        "transfer_started",
                        transfer,
                        expected_complete_at=float(transfer.completes_at),
                        planned_wire_bits=transfer.wire_bits,
                        admission=plan.reason,
                        planned_evictions=list(plan.victims),
                        deferred=self._deferred_decisions(
                            source, target, decisions[index + 1 :], locked
                        ),
                    )
                    break
                if contact.busy_transfer is not None:
                    break

    def _deferred_decisions(
        self, source: str, target: str, remaining: list, locked: Any
    ) -> list[list[Any]]:
        """Policy-selected messages passed over because the link went to a higher-ranked one.

        A deferral is counted only for a message the policy itself selected for this peer and
        that was still sendable at this instant (held, unexpired, not locked, not already in
        flight on this pair). Receiver admission is not evaluated, so a deferred message might
        have been refused anyway. Each entry is ``[message_id, priority]``.
        """
        deferred: list[list[Any]] = []
        seen: set[str] = set()
        for decision in remaining:
            message_id = decision.message_id
            message = self.node_buffers[source].get(message_id)
            if (
                message is None
                or message_id in seen
                or message_id in locked
                or self._clock >= self.message_expiries[message_id]
                or not self.transfer_engine.available(source, target, message_id)
            ):
                continue
            seen.add(message_id)
            deferred.append([message_id, message.priority])
        return deferred

    def _emit_transfer(self, kind: str, transfer: InFlightTransfer, **details: Any) -> None:
        self._emit(
            kind,
            transfer_id=transfer.transfer_id,
            message_id=transfer.message.message_id,
            source=transfer.source,
            target=transfer.target,
            bytes=transfer.message.payload_size,
            priority=transfer.message.priority,
            started_at=float(transfer.started_at),
            **details,
        )

    def _abort_transfer(self, transfer_id: str, reason: str) -> None:
        released = self.transfer_engine.release(transfer_id, self._clock)
        if released is None:
            return
        transfer, bits = released
        self.buffers[transfer.target].release(transfer_id)
        self.metrics.record_transfer_aborted(bits)
        self._log(
            f"[TRANSFER_ABORTED] {transfer.source} -> {transfer.target} | "
            f"{transfer.message.message_id} ({reason}, {bits / 8} wire B)"
        )
        self._emit_transfer(
            "transfer_aborted",
            transfer,
            reason=reason,
            wire_bits=bits,
            wire_bytes=bits / 8,
            elapsed=float(self._clock - transfer.started_at),
        )

    def _complete_transfer(self, transfer_id: str) -> None:
        transfer = self.transfer_engine.pending.get(transfer_id)
        if transfer is None:
            return  # A cancelled attempt's old completion event is harmless.
        message_id = transfer.message.message_id
        source, target = transfer.source, transfer.target
        if self._clock >= self.message_expiries[message_id]:
            self._abort_transfer(transfer_id, "message_expired")
            return
        if self.active_contacts.get(transfer.contact.key) is not transfer.contact:
            self._abort_transfer(transfer_id, "contact_down")
            return
        if (
            message_id not in self.node_buffers[source]
            or message_id in self.node_buffers[target]
            or message_id in self.node_receipts[target]
        ):
            self._abort_transfer(transfer_id, "message_unavailable_or_duplicate")
            self._request_dispatch()
            return
        self.transfer_engine.release(transfer_id, self._clock)
        reservation = self.buffers[target].release(transfer_id)
        decision = transfer.decision
        if transfer.budgeted:
            self.buffers[source].replace(
                replace(transfer.message, copy_tokens=decision.copy_tokens_after)
            )
            self._get_policy_for_node(source).on_message_sent(
                message_id, decision.copy_tokens_after
            )
        received = replace(
            transfer.message,
            hop_count=transfer.message.hop_count + 1,
            copy_tokens=decision.copy_tokens_sent
            if transfer.budgeted
            else transfer.message.copy_tokens,
        )
        is_final = target == received.destination_id
        redundant = not is_final and message_id in self.delivered_message_ids
        if reservation is not None and reservation.victims:
            self._execute_evictions(target, tuple(sorted(reservation.victims)), message_id)
        if not is_final:
            self._store(target, received, "received")
        # Both ends observed this transfer: the sender knows the receiver now holds a copy and
        # the receiver knows the sender held one (until the sender learns of delivery).
        self._update_peer_inventory(source, target, message_id)
        if message_id in self.node_buffers[source]:
            self._update_peer_inventory(target, source, message_id)
        transfer.contact.bytes_transferred += received.payload_size
        self.metrics.record_forwarded(
            message_id, received.payload_size, wire_bits=transfer.wire_bits
        )
        if redundant:
            self.metrics.record_redundant()
        self._get_policy_for_node(target).on_message_received(received, source, self.current_time)
        self._log(
            f"[TRANSFER_COMPLETED] {source} -> {target} | "
            f"{message_id} (hops={received.hop_count}, reason='{decision.reason}')"
        )
        self._emit_transfer(
            "transfer_completed",
            transfer,
            hops=received.hop_count,
            reason=decision.reason,
            wire_bits=transfer.wire_bits,
            wire_bytes=transfer.wire_bits / 8,
            elapsed=float(self._clock - transfer.started_at),
            redundant=redundant,
        )
        if is_final:
            self._deliver(received, source)
        self._request_dispatch()

    def _deliver(self, message: MessageView, previous_hop: str) -> None:
        message_id, destination = message.message_id, message.destination_id
        receipt = SimulationReceipt(
            message_id,
            destination,
            self.current_time,
            float(self.message_expiries[message_id]),
        )
        if message_id not in self.delivered_message_ids:
            self.delivered_message_ids.add(message_id)
            delay = float(self._clock - exact_time(self.node_created_times[message_id]))
            self.metrics.record_delivered(message_id, delay, message.hop_count, message.priority)
            self._log(f"[DELIVERED] {message_id} reached {destination} (delay={delay:.9f}s)")
            self._emit(
                "delivered",
                message_id=message_id,
                target=destination,
                priority=message.priority,
                delay=delay,
                hops=message.hop_count,
            )
        # The destination records the receipt; the delivering hop learns it from the transfer's
        # completion acknowledgement. Every other node must learn it through later contacts.
        self._learn_receipt(destination, receipt, destination)
        self._learn_receipt(previous_hop, receipt, destination)

    def _cancel_message(self, message_id: str, reason: str) -> None:
        for transfer_id, transfer in list(self.transfer_engine.pending.items()):
            if transfer.message.message_id == message_id:
                self._abort_transfer(transfer_id, reason)

    def _expire_message(self, message_id: str) -> None:
        # Every holder knows the TTL from the message header, so expiry is a local timer.
        self._cancel_message(message_id, "message_expired")
        for node_id in sorted(self.buffers):
            self._drop(node_id, message_id, "expired")
            self.node_receipts[node_id].pop(message_id, None)
        if (
            message_id not in self.delivered_message_ids
            and message_id not in self.expired_message_ids
        ):
            self.expired_message_ids.add(message_id)
            self.metrics.record_expired(message_id)
            self._log(f"[EXPIRED] {message_id}")
            self._emit("expired", message_id=message_id)
        self._request_dispatch()

    # ------------------------------------------------------------------ main loop

    def run(self, until: float | None = None) -> MetricsCollector:
        """Finish an observation interval; partial sends at its end are aborted, not resumed.

        Without an explicit horizon, the last queued input/custom event is the end, not an
        internal completion or far-future expiry. A later run() call may retry whole messages.
        """
        horizon = (
            exact_time(until)
            if until is not None
            else max(
                (
                    event.time
                    for event in self.event_queue
                    if event.event_type not in INTERNAL_EVENTS
                ),
                default=self._clock,
            )
        )
        if horizon < self._clock:
            raise ValueError("End time cannot precede the current simulation time.")
        # A previous horizon may have cut off a contact's summary exchange; start it again,
        # like a whole-message retry, so the still-open contact can carry payloads.
        for key, contact in sorted(self.active_contacts.items()):
            if contact.control is None and key not in self.peer_views:
                self._start_control(contact)
        self._request_dispatch()
        while self.event_queue and self.event_queue[0].time <= horizon:
            event = heapq.heappop(self.event_queue)
            if event.time < self._clock:
                raise ValueError("Cannot process an event in the past.")
            self._clock = event.time
            self.current_time = float(self._clock)
            if event.event_type == "CONTACT_EVENT":
                self.handle_contact_event(event.data)
            elif event.event_type == "WORKLOAD_ITEM":
                self.handle_workload_item(event.data)
            elif event.event_type == "MESSAGE_EXPIRE":
                self._expire_message(event.data)
            elif event.event_type == "TRANSFER_COMPLETE":
                self._complete_transfer(event.data)
            elif event.event_type == "CONTROL_COMPLETE":
                self._complete_control(*event.data)
            elif event.event_type == "DISPATCH":
                self._dispatch()
            if event.event_type in self._custom_event_handlers:
                self._custom_event_handlers[event.event_type](event)
                self._request_dispatch()
        self._clock = horizon
        self.current_time = float(horizon)
        for transfer_id in list(self.transfer_engine.pending):
            self._abort_transfer(transfer_id, "observation_end")
        for contact in self.active_contacts.values():
            if contact.control is not None:
                self._abort_control(contact, "observation_end")
        return self.metrics

    def reset(self) -> None:
        handlers = self._custom_event_handlers
        self.__init__(
            self.policy_name,
            transfer_overhead_bytes=self.transfer_engine.overhead_bytes,
            buffer_capacity_bytes=self.buffer_capacity_bytes,
            node_buffer_capacities=self.node_buffer_capacities,
            control_model=self.control_model,
            buffer_policy=self.buffer_policy,
        )
        self._custom_event_handlers = handlers

    def resource_configuration(self) -> dict[str, Any]:
        return {
            "buffer_capacity_bytes": self.buffer_capacity_bytes,
            "node_buffer_capacities": dict(sorted(self.node_buffer_capacities.items())),
            "buffer_unit": "payload_bytes",
            "admission": "receiver_local_policy_choose_evictions_else_run_buffer_policy",
            "buffer_policy": self.buffer_policy,
            "eviction_timing": "victims_locked_at_start_removed_at_completion",
            "reacquisition": "allowed_after_eviction_refused_after_receipt_until_expiry",
            "destination_delivery": "consumed_by_application_no_buffer_admission",
            "receipts": "node_local_via_control_exchange_and_delivering_hop_ack",
            "receipt_retention": "until_message_expiry",
            "control": self.control_model.describe(),
            "offer_refusal_cost": "zero_bytes_not_modeled",
        }
