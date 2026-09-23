from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class MessageView:
    """
    Immutable view of a message exposed to routing policies.

    Carries every field needed for forwarding decisions. Priority uses the
    shared values 0=Low, 1=Normal, and 2=High.
    """

    message_id: str
    source_id: str
    destination_id: str
    payload_size: int
    expires_at: float
    priority: int = 1
    copy_tokens: int = 1
    hop_count: int = 0

    def is_expired(self, now: float) -> bool:
        return now >= self.expires_at


@dataclass(frozen=True, slots=True)
class PeerSummary:
    """
    Information known about the currently connected peer.
    """

    peer_id: str

    # Message IDs currently known to be held by the peer.
    inventory: frozenset[str] = frozenset()

    # PRoPHET delivery predictability values.
    predictability: dict[str, float] | None = None

    def has_message(self, message_id: str) -> bool:
        return message_id in self.inventory

    def probability_for(self, node_id: str) -> float:
        if self.predictability is None:
            return 0.0

        return self.predictability.get(node_id, 0.0)


@dataclass(frozen=True, slots=True)
class LocalState:
    """
    Read-only state supplied to routing policies.

    The routing policy must not directly modify storage.
    """

    node_id: str
    messages: tuple[MessageView, ...]

    def pending_messages(self, now: float) -> tuple[MessageView, ...]:
        return tuple(message for message in self.messages if not message.is_expired(now))


@dataclass(frozen=True, slots=True)
class Transfer:
    """
    Routing decision.

    The routing layer says WHAT should be transferred.
    Node/transport code performs the actual transfer.
    """

    message_id: str
    peer_id: str
    reason: str
    copy_tokens_before: int | None = None
    # These values are separate because an odd Spray-and-Wait budget cannot
    # be divided evenly between sender and receiver.
    copy_tokens_after: int | None = None
    copy_tokens_sent: int | None = None


class RoutingPolicy(Protocol):
    """
    Common interface required by all four routing baselines.
    """

    def on_contact_up(
        self,
        local_state: LocalState,
        peer_summary: PeerSummary,
        now: float,
    ) -> None: ...

    def select_transfers(
        self,
        local_state: LocalState,
        peer_summary: PeerSummary,
        capacity: int,
        now: float,
    ) -> list[Transfer]: ...

    def on_message_received(
        self,
        message: MessageView,
        from_peer: str,
        now: float,
    ) -> None: ...

    def on_receipt(
        self,
        receipt: object,
        from_peer: str,
        now: float,
    ) -> None: ...

    def on_contact_down(
        self,
        peer_id: str,
        now: float,
    ) -> None: ...
