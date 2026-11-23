"""Contact-time control exchange: what one node tells a peer, and what that costs on the link.

Sizes are declared synthetic constants, not measured framing. They make control traffic consume
the same half-duplex contact time as payloads so that receipt and inventory knowledge is not free.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from fractions import Fraction
from types import MappingProxyType


@dataclass(frozen=True, slots=True)
class SimulationReceipt:
    """Node-held proof that a message reached its destination.

    `expires_at` is the message's own expiry (seconds). Nodes discard the receipt then: after
    expiry no node may forward the payload, so the receipt has nothing left to suppress.
    """

    message_id: str
    destination_id: str
    delivered_at: float
    expires_at: float = float("inf")


@dataclass(frozen=True, slots=True)
class Advertisement:
    """One node's snapshot, serialized at contact start and received when the exchange ends."""

    node_id: str
    created_at: float
    inventory: frozenset[str]
    receipts: tuple[SimulationReceipt, ...]
    estimates: Mapping[str, float] | None
    free_buffer_bytes: int | None

    def __post_init__(self) -> None:
        if self.estimates is not None:
            object.__setattr__(self, "estimates", MappingProxyType(dict(self.estimates)))


@dataclass(frozen=True, slots=True)
class ControlModel:
    """Declared per-field byte sizes for one advertisement, optionally delta-encoded.

    `header_bytes` covers node ID, timestamp and the advertised free-buffer value. Inventory
    entries model a 128-bit message ID; receipts add an 8-byte delivery time. Estimate entries
    model a node reference plus an 8-byte value (2-byte index into the declared scenario node
    table when compact, 8-byte reference when full).

    With `delta=True`, a node that has completed an exchange with the same peer before sends
    only the difference from what it told that peer last time: inventory additions and removals,
    receipts the peer has not been sent, and estimates that are new, changed or removed. Receipts
    that expire need no entry (both sides drop them at the message's expiry). A first meeting,
    or a meeting after an aborted exchange, sends the full advertisement. Each node keeps one
    last-sent/last-received snapshot per peer; the receiver reconstructs the full state exactly,
    so policies see the same values under every model.
    """

    header_bytes: int = 32
    inventory_entry_bytes: int = 16
    receipt_entry_bytes: int = 24
    estimate_entry_bytes: int = 10
    delta: bool = True

    def __post_init__(self) -> None:
        for name in (
            "header_bytes",
            "inventory_entry_bytes",
            "receipt_entry_bytes",
            "estimate_entry_bytes",
        ):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"ControlModel.{name} must be a non-negative integer.")
        if not isinstance(self.delta, bool):
            raise TypeError("ControlModel.delta must be a boolean.")

    @classmethod
    def compact(cls) -> ControlModel:
        """Default: delta-encoded against the last completed exchange with that peer."""
        return CONTROL_MODELS["compact"]

    @classmethod
    def full(cls) -> ControlModel:
        """Pessimistic sensitivity setting: the complete advertisement at every contact."""
        return CONTROL_MODELS["full"]

    @classmethod
    def free(cls) -> ControlModel:
        """Zero-cost, instantaneous exchange. A diagnostic control, not a realistic default."""
        return CONTROL_MODELS["free"]

    @property
    def name(self) -> str:
        for name, preset in CONTROL_MODELS.items():
            if self == preset:
                return name
        return "custom"

    def entry_counts(
        self, ad: Advertisement, previous: Advertisement | None = None
    ) -> dict[str, int]:
        """Entries actually serialized for `ad`, given what this peer was told last time."""
        if not self.delta or previous is None:
            return {
                "inventory": len(ad.inventory),
                "receipts": len(ad.receipts),
                "estimates": len(ad.estimates or {}),
            }
        old_receipts = {r.message_id for r in previous.receipts}
        old_estimates = previous.estimates or {}
        new_estimates = ad.estimates or {}
        changed = {k for k, v in new_estimates.items() if old_estimates.get(k) != v}
        removed = set(old_estimates) - set(new_estimates)
        return {
            "inventory": len(ad.inventory ^ previous.inventory),
            "receipts": sum(r.message_id not in old_receipts for r in ad.receipts),
            "estimates": len(changed | removed),
        }

    def advertisement_bytes(self, ad: Advertisement, previous: Advertisement | None = None) -> int:
        counts = self.entry_counts(ad, previous)
        return (
            self.header_bytes
            + self.inventory_entry_bytes * counts["inventory"]
            + self.receipt_entry_bytes * counts["receipts"]
            + self.estimate_entry_bytes * counts["estimates"]
        )

    def describe(self) -> dict:
        return {
            "name": self.name,
            "header_bytes": self.header_bytes,
            "inventory_entry_bytes": self.inventory_entry_bytes,
            "receipt_entry_bytes": self.receipt_entry_bytes,
            "estimate_entry_bytes": self.estimate_entry_bytes,
            "encoding": "delta_since_last_completed_exchange_with_peer"
            if self.delta
            else "full_every_contact",
            "timing": "both_advertisements_serialized_once_at_contact_start_before_payloads",
        }


CONTROL_MODELS = {
    "compact": ControlModel(),
    "full": ControlModel(32, 16, 24, 16, delta=False),
    "free": ControlModel(0, 0, 0, 0, delta=False),
}


@dataclass
class ControlExchange:
    """Both directions' advertisements, sent back to back on the half-duplex link."""

    exchange_id: str
    started_at: Fraction
    completes_at: Fraction
    wire_bits: int
    bandwidth_bps: int
    advertisements: dict[str, Advertisement] = field(default_factory=dict)
    # Serialized entry counts per sender (after delta encoding, if any).
    entries: dict[str, dict[str, int]] = field(default_factory=dict)

    def bits_sent_at(self, now: Fraction) -> int:
        elapsed = max(Fraction(0), now - self.started_at)
        return min(self.wire_bits, int(elapsed * self.bandwidth_bps))
