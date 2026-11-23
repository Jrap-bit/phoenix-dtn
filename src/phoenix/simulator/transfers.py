"""Serialization and reservations for independent, half-duplex contact links.

The engine never receives a contact's future closing time. Exact rational internal times avoid
rounding a transfer that fits a boundary into a failure (or vice versa). Exports use float seconds.
"""

import math
from dataclasses import dataclass
from fractions import Fraction
from itertools import count

from phoenix.routing import MessageView, Transfer


def exact_time(value: float | Fraction) -> Fraction:
    if isinstance(value, Fraction):
        return value
    if not math.isfinite(value):
        raise ValueError("Simulation time must be finite.")
    return Fraction(str(value))


@dataclass
class ActiveContact:
    node_a: str
    node_b: str
    start_time: float
    bandwidth_bps: int
    bytes_transferred: int = 0
    wire_bits_sent: int = 0
    busy_transfer: str | None = None
    next_direction: int = 0
    # Contact-start control exchange; payload sends wait until it completes.
    control: object | None = None

    @property
    def key(self) -> tuple[str, str]:
        return tuple(sorted((self.node_a, self.node_b)))

    def duration(self, current_time: float) -> float:
        return max(0.0, current_time - self.start_time)

    def max_transfer_bytes(self, current_time: float) -> int:
        """Theoretical elapsed-byte ceiling, not spendable capacity for a new message."""
        return int(self.duration(current_time) * self.bandwidth_bps / 8)

    def remaining_bytes(self, current_time: float) -> int:
        """Legacy diagnostic helper. Scheduling uses explicit busy intervals instead."""
        return max(0, self.max_transfer_bytes(current_time) - self.bytes_transferred)

    def consume_bytes(self, num_bytes: int, current_time: float) -> bool:
        """Legacy diagnostic helper retained for callers, never used to schedule sends."""
        if num_bytes < 0:
            raise ValueError("Transfer size must not be negative.")
        if num_bytes > self.remaining_bytes(current_time):
            return False
        self.bytes_transferred += num_bytes
        return True


@dataclass(frozen=True)
class InFlightTransfer:
    transfer_id: str
    contact: ActiveContact
    source: str
    target: str
    message: MessageView
    decision: Transfer
    started_at: Fraction
    completes_at: Fraction
    wire_bits: int
    budgeted: bool

    def bits_sent_at(self, now: Fraction) -> int:
        elapsed = max(Fraction(0), now - self.started_at)
        return min(self.wire_bits, int(elapsed * self.contact.bandwidth_bps))


class TransferEngine:
    """Reserve links, receivers and budget owners; commit no policy/storage state here."""

    def __init__(self, overhead_bytes: int = 0) -> None:
        if (
            isinstance(overhead_bytes, bool)
            or not isinstance(overhead_bytes, int)
            or overhead_bytes < 0
        ):
            raise ValueError("Transfer overhead must be a non-negative integer number of bytes.")
        self.overhead_bytes = overhead_bytes
        self.pending: dict[str, InFlightTransfer] = {}
        self.outgoing_tokens: set[tuple[str, str]] = set()
        self.incoming: set[tuple[str, str]] = set()
        self._ids = count(1)

    def available(self, source: str, target: str, message_id: str) -> bool:
        return (source, message_id) not in self.outgoing_tokens and (
            target,
            message_id,
        ) not in self.incoming

    def start(
        self,
        contact: ActiveContact,
        source: str,
        target: str,
        message: MessageView,
        decision: Transfer,
        now: Fraction,
    ) -> InFlightTransfer:
        if contact.busy_transfer is not None:
            raise ValueError("Contact already has an in-flight transfer.")
        if not self.available(source, target, message.message_id):
            raise ValueError("Message already has a conflicting reservation.")
        if decision.peer_id != target or decision.message_id != message.message_id:
            raise ValueError("Transfer decision does not match its message and peer.")
        values = (
            decision.copy_tokens_before,
            decision.copy_tokens_after,
            decision.copy_tokens_sent,
        )
        budgeted = any(value is not None for value in values)
        if budgeted:
            if any(isinstance(value, bool) or not isinstance(value, int) for value in values):
                raise ValueError("A budgeted decision must supply all integer token counts.")
            before, after, sent = values
            if (
                before != message.copy_tokens
                or before < 1
                or sent < 1
                or after < 0
                or after + sent != before
                or (target != message.destination_id and after == 0)
            ):
                raise ValueError("Transfer decision does not conserve the sender's copy budget.")
        wire_bits = 8 * (message.payload_size + self.overhead_bytes)
        transfer = InFlightTransfer(
            f"tx-{next(self._ids):07d}",
            contact,
            source,
            target,
            message,
            decision,
            now,
            now + Fraction(wire_bits, contact.bandwidth_bps),
            wire_bits,
            budgeted,
        )
        contact.busy_transfer = transfer.transfer_id
        self.pending[transfer.transfer_id] = transfer
        self.incoming.add((target, message.message_id))
        if budgeted:
            self.outgoing_tokens.add((source, message.message_id))
        return transfer

    def release(self, transfer_id: str, now: Fraction) -> tuple[InFlightTransfer, int] | None:
        transfer = self.pending.pop(transfer_id, None)
        if transfer is None:
            return None
        self.incoming.discard((transfer.target, transfer.message.message_id))
        if transfer.budgeted:
            self.outgoing_tokens.discard((transfer.source, transfer.message.message_id))
        if transfer.contact.busy_transfer == transfer_id:
            transfer.contact.busy_transfer = None
        bits = transfer.bits_sent_at(now)
        transfer.contact.wire_bits_sent += bits
        return transfer, bits
