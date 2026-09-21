from __future__ import annotations

from .base import (
    LocalState,
    PeerSummary,
    RoutingPolicy,
    Transfer,
)


class EpidemicRouting(RoutingPolicy):
    """
    Epidemic routing.

    Send messages that the peer does not already have.

    There is no destination restriction:
    an intermediate node can receive and carry a message.
    """

    def on_contact_up(
        self,
        local_state: LocalState,
        peer_summary: PeerSummary,
        now: float,
    ) -> None:
        return None

    def select_transfers(
        self,
        local_state: LocalState,
        peer_summary: PeerSummary,
        capacity: int,
        now: float,
    ) -> list[Transfer]:

        if capacity <= 0:
            return []

        transfers: list[Transfer] = []

        for message in local_state.pending_messages(now):
            # Never send something the peer already owns.
            if peer_summary.has_message(message.message_id):
                continue

            transfers.append(
                Transfer(
                    message_id=message.message_id,
                    peer_id=peer_summary.peer_id,
                    reason="peer_missing_message",
                )
            )

            if len(transfers) >= capacity:
                break

        return transfers

    def on_message_received(
        self,
        message,
        from_peer: str,
        now: float,
    ) -> None:
        return None

    def on_receipt(
        self,
        receipt,
        from_peer: str,
        now: float,
    ) -> None:
        return None

    def on_contact_down(
        self,
        peer_id: str,
        now: float,
    ) -> None:
        return None
