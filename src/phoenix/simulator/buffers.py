"""Finite per-node payload buffers with reservations for concurrent incoming transfers.

Capacity is counted in payload bytes, matching the live SQLite store. Metadata (seen history,
receipts, eviction history) is kept separately and does not consume payload capacity.

Invariant, checked on every change when the capacity is finite::

    used_bytes + sum(max(incoming_size - locked_victim_bytes, 0) per reservation) <= capacity

An accepted incoming transfer reserves its bytes at start. Victims chosen by an eviction rule are
locked (not sendable, not chosen again) and removed only when that transfer completes; an abort
returns them untouched. A completed reserved transfer therefore always fits.
"""

from dataclasses import dataclass, field

from phoenix.routing import LocalState, MessageView


def evict_lower_priority(
    local_state: LocalState, incoming: MessageView, bytes_needed: int, now: float
) -> tuple[str, ...]:
    """Shared, named eviction rule usable by any policy for matched comparisons.

    Only copies of strictly lower priority than the incoming message may go, so equal-priority
    traffic never churns. Victims are taken lowest priority first, then soonest expiry, then
    message ID (deterministic). If those copies cannot free `bytes_needed`, nothing is evicted
    and the incoming copy is rejected.
    """
    victims: list[str] = []
    freed = 0
    for message in sorted(
        local_state.messages, key=lambda m: (m.priority, m.expires_at, m.message_id)
    ):
        if freed >= bytes_needed or message.priority >= incoming.priority:
            break
        victims.append(message.message_id)
        freed += message.payload_size
    return tuple(victims) if freed >= bytes_needed else ()


# Engine-level buffer rules applied when a policy has no `choose_evictions` of its own.
# "reject" (drop-tail) is the faithful default for every baseline.
BUFFER_POLICIES: dict[str, object] = {"reject": None, "evict_lower_priority": evict_lower_priority}


def buffer_rule(name: str):
    try:
        return BUFFER_POLICIES[name]
    except KeyError as exc:
        raise ValueError(
            f"Unknown buffer policy {name!r}. Choose from: {', '.join(BUFFER_POLICIES)}"
        ) from exc


__all__ = [
    "BUFFER_POLICIES",
    "NodeBuffer",
    "Reservation",
    "buffer_rule",
    "evict_lower_priority",
]


@dataclass
class Reservation:
    size: int
    victims: set[str]


@dataclass
class NodeBuffer:
    node_id: str
    capacity_bytes: int | None = None
    messages: dict[str, MessageView] = field(default_factory=dict)
    reservations: dict[str, Reservation] = field(default_factory=dict)
    used_bytes: int = 0
    peak_used_bytes: int = 0
    seen: set[str] = field(default_factory=set)
    evicted: dict[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.capacity_bytes is not None and (
            isinstance(self.capacity_bytes, bool)
            or not isinstance(self.capacity_bytes, int)
            or self.capacity_bytes < 0
        ):
            raise ValueError(f"Buffer capacity for {self.node_id} must be a non-negative integer.")

    @property
    def locked(self) -> set[str]:
        return {victim for r in self.reservations.values() for victim in r.victims}

    def _demand(self, reservation: Reservation) -> int:
        victim_bytes = sum(self.messages[v].payload_size for v in reservation.victims)
        return max(reservation.size - victim_bytes, 0)

    @property
    def reserved_bytes(self) -> int:
        return sum(self._demand(r) for r in self.reservations.values())

    def free_bytes(self) -> int | None:
        if self.capacity_bytes is None:
            return None
        return self.capacity_bytes - self.used_bytes - self.reserved_bytes

    def _check(self) -> None:
        if self.capacity_bytes is not None and self.used_bytes + self.reserved_bytes > (
            self.capacity_bytes
        ):
            raise AssertionError(f"Buffer invariant violated at {self.node_id}.")

    def add(self, message: MessageView) -> None:
        if message.message_id in self.messages:
            raise ValueError(f"{self.node_id} already holds {message.message_id}.")
        self.messages[message.message_id] = message
        self.seen.add(message.message_id)
        self.used_bytes += message.payload_size
        self.peak_used_bytes = max(self.peak_used_bytes, self.used_bytes)
        self._check()

    def replace(self, message: MessageView) -> None:
        """Update metadata (tokens) of a held copy; size never changes."""
        self.messages[message.message_id] = message

    def remove(self, message_id: str) -> MessageView | None:
        message = self.messages.pop(message_id, None)
        if message is None:
            return None
        for reservation in self.reservations.values():
            reservation.victims.discard(message_id)
        self.used_bytes -= message.payload_size
        return message

    def evict(self, message_id: str) -> MessageView | None:
        message = self.remove(message_id)
        if message is not None:
            self.evicted[message_id] = self.evicted.get(message_id, 0) + 1
        return message

    def reserve(self, transfer_id: str, size: int, victims: tuple[str, ...]) -> None:
        self.reservations[transfer_id] = Reservation(size, set(victims))
        self._check()

    def release(self, transfer_id: str) -> Reservation | None:
        return self.reservations.pop(transfer_id, None)
