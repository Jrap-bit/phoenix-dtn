from __future__ import annotations

from .base import (
    LocalState,
    PeerSummary,
    RoutingPolicy,
    Transfer,
)


class SprayAndWait(RoutingPolicy):
    """
    Fixed-copy Spray-and-Wait baseline.

    A message has a fixed copy-token budget.

    During spray:
        tokens are divided between sender and receiver.

    During wait:
        a node forwards only when the peer is the destination.
    """

    def __init__(self, initial_tokens: int = 4) -> None:
        if initial_tokens < 1:
            raise ValueError("initial_tokens must be >= 1")

        self.initial_tokens = initial_tokens

        # Policy-local token state.
        self._tokens: dict[str, int] = {}

    def reset(self) -> None:
        self._tokens.clear()

    def _tokens_for(self, message_id: str) -> int:
        return self._tokens.get(
            message_id,
            self.initial_tokens,
        )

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

            tokens = self._tokens_for(message.message_id)

            # Wait phase:
            # if only one copy remains, only deliver to destination.
            if tokens == 1:
                if message.destination_id != peer_summary.peer_id:
                    continue

                transfers.append(
                    Transfer(
                        message_id=message.message_id,
                        peer_id=peer_summary.peer_id,
                        reason="wait_destination",
                        copy_tokens_before=1,
                        copy_tokens_after=0,
                    )
                )

                continue

            # Spray phase:
            # avoid sending to a peer that already has the message.
            if peer_summary.has_message(message.message_id):
                continue

            send_tokens = tokens // 2

            # Sender must retain at least one token.
            if send_tokens < 1:
                send_tokens = 1

            remaining_tokens = tokens - send_tokens

            transfers.append(
                Transfer(
                    message_id=message.message_id,
                    peer_id=peer_summary.peer_id,
                    reason="spray",
                    copy_tokens_before=tokens,
                    copy_tokens_after=remaining_tokens,
                )
            )

            # Record sender's remaining tokens.
            self._tokens[message.message_id] = remaining_tokens

            if len(transfers) >= capacity:
                break

        return transfers

    def on_message_received(
        self,
        message,
        from_peer: str,
        now: float,
    ) -> None:

        # If the message object already carries a token count,
        # preserve that count for the new node.
        self._tokens[message.message_id] = max(
            1,
            message.copy_tokens,
        )

    def on_receipt(
        self,
        receipt,
        from_peer: str,
        now: float,
    ) -> None:
        message_id = getattr(receipt, "message_id", None)

        if message_id is not None:
            self._tokens.pop(message_id, None)

    def on_contact_down(
        self,
        peer_id: str,
        now: float,
    ) -> None:
        return None