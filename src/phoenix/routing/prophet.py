from __future__ import annotations

from dataclasses import dataclass, field

from .base import (
    LocalState,
    PeerSummary,
    RoutingPolicy,
    Transfer,
)


@dataclass
class ProphetConfig:
    """
    PRoPHET parameters.

    These values should remain configurable rather than being
    scattered throughout the implementation.
    """

    p_init: float = 0.75
    beta: float = 0.25
    gamma: float = 0.98

    # Aging interval in seconds.
    aging_interval: float = 1.0


@dataclass
class ProphetRouting(RoutingPolicy):
    """
    Basic PRoPHET routing.

    Maintains delivery predictability P(a,b).

    Direct encounter:
        P(a,b) = P(a,b) + (1 - P(a,b)) * P_init

    Aging:
        P(a,b) = P(a,b) * gamma^k

    Transitivity:
        P(a,c) = P(a,c) +
                 (1 - P(a,c)) *
                 P(a,b) *
                 P(b,c) *
                 beta

    Forward when peer has higher predictability
    toward the message destination.
    """

    config: ProphetConfig = field(
        default_factory=ProphetConfig
    )

    predictability: dict[str, float] = field(
        default_factory=dict
    )

    _last_aged_at: float | None = None

    def reset(self) -> None:
        self.predictability.clear()
        self._last_aged_at = None

    def get_predictability(self, node_id: str) -> float:
        return self.predictability.get(node_id, 0.0)

    def _age(self, now: float) -> None:
        if self._last_aged_at is None:
            self._last_aged_at = now
            return

        elapsed = now - self._last_aged_at

        if elapsed < self.config.aging_interval:
            return

        intervals = int(
            elapsed / self.config.aging_interval
        )

        if intervals <= 0:
            return

        factor = self.config.gamma ** intervals

        for node_id in list(self.predictability):
            self.predictability[node_id] *= factor

        self._last_aged_at += (
            intervals * self.config.aging_interval
        )

    def _direct_encounter_update(
        self,
        peer_id: str,
    ) -> None:

        old_probability = self.get_predictability(peer_id)

        updated_probability = (
            old_probability
            + (1.0 - old_probability)
            * self.config.p_init
        )

        self.predictability[peer_id] = min(
            1.0,
            updated_probability,
        )

    def _transitivity_update(
        self,
        peer_summary: PeerSummary,
    ) -> None:

        peer_probability = self.get_predictability(
            peer_summary.peer_id
        )

        if peer_probability <= 0:
            return

        for destination, peer_to_destination in (
            (peer_summary.predictability or {}).items()
        ):
            current = self.get_predictability(destination)

            candidate = (
                current
                + (1.0 - current)
                * peer_probability
                * peer_to_destination
                * self.config.beta
            )

            self.predictability[destination] = min(
                1.0,
                candidate,
            )

    def on_contact_up(
        self,
        local_state: LocalState,
        peer_summary: PeerSummary,
        now: float,
    ) -> None:

        self._age(now)

        # Encounter update.
        self._direct_encounter_update(
            peer_summary.peer_id
        )

        # Transitivity update.
        self._transitivity_update(
            peer_summary
        )

    def select_transfers(
        self,
        local_state: LocalState,
        peer_summary: PeerSummary,
        capacity: int,
        now: float,
    ) -> list[Transfer]:

        if capacity <= 0:
            return []

        self._age(now)

        transfers: list[Transfer] = []

        for message in local_state.pending_messages(now):

            destination = message.destination_id

            # Direct delivery is always valid.
            if destination == peer_summary.peer_id:
                transfers.append(
                    Transfer(
                        message_id=message.message_id,
                        peer_id=peer_summary.peer_id,
                        reason="peer_is_destination",
                    )
                )

            else:
                local_probability = (
                    self.get_predictability(destination)
                )

                peer_probability = (
                    peer_summary.probability_for(destination)
                )

                # Forward only if peer has better
                # delivery predictability.
                if peer_probability > local_probability:
                    transfers.append(
                        Transfer(
                            message_id=message.message_id,
                            peer_id=peer_summary.peer_id,
                            reason=(
                                "peer_has_better_destination"
                                "_predictability"
                            ),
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
        # PRoPHET forwarding does not require additional
        # message-specific state here.
        self._age(now)

    def on_receipt(
        self,
        receipt,
        from_peer: str,
        now: float,
    ) -> None:
        self._age(now)

    def on_contact_down(
        self,
        peer_id: str,
        now: float,
    ) -> None:
        self._age(now)