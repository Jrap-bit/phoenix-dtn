from __future__ import annotations

from .base import (
    LocalState,
    PeerSummary,
    RoutingPolicy,
    Transfer,
)


class DirectDelivery(RoutingPolicy):
    """
    Direct Delivery routing.

    A message is transferred only when the currently connected
    peer is the message destination.

    It never forwards a message through an intermediate relay.
    """

    def on_contact_up(
        self,
        local_state: LocalState,
        peer_summary: PeerSummary,
        now: float,
    ) -> None:
        # Direct Delivery has no policy-specific contact state.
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

            # Core rule:
            # Only send when peer IS the destination.
            if message.destination_id != peer_summary.peer_id:
                continue

            transfers.append(
                Transfer(
                    message_id=message.message_id,
                    peer_id=peer_summary.peer_id,
                    reason="peer_is_destination",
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
        # Direct Delivery does not maintain additional state.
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