"""Priority-Epidemic: the naive priority-aware baseline (evaluation-and-demo-plan.md, section 2).

Epidemic flooding with exactly two changes, so it answers "does Phoenix beat just sorting by
priority?":

1. Send order: strictly by priority (urgent first), then soonest expiry, then message ID.
   Epidemic itself sends in buffer order.
2. Buffer admission: the shared ``evict_lower_priority`` rule (only strictly lower-priority
   copies may be evicted, lowest priority and soonest expiry first), applied regardless of the
   run's ``--buffer-policy``.

Eligibility is unchanged from Epidemic: every unexpired message the peer has not advertised.
There is no copy limit, no encounter estimate and no fairness mechanism.
"""

from __future__ import annotations

from phoenix.simulator.buffers import evict_lower_priority

from .base import LocalState, MessageView, PeerSummary, Transfer
from .epidemic import EpidemicRouting


class PriorityEpidemicRouting(EpidemicRouting):
    """Epidemic with strict priority send order and lower-priority-first eviction."""

    def select_transfers(
        self,
        local_state: LocalState,
        peer_summary: PeerSummary,
        capacity: int,
        now: float,
    ) -> list[Transfer]:
        if capacity <= 0:
            return []
        eligible = sorted(
            (
                message
                for message in local_state.pending_messages(now)
                if not peer_summary.has_message(message.message_id)
            ),
            key=lambda message: (-message.priority, message.expires_at, message.message_id),
        )
        return [
            Transfer(
                message_id=message.message_id,
                peer_id=peer_summary.peer_id,
                reason="priority_peer_missing_message",
            )
            for message in eligible[:capacity]
        ]

    def choose_evictions(
        self,
        local_state: LocalState,
        incoming: MessageView,
        bytes_needed: int,
        now: float,
    ) -> tuple[str, ...]:
        return evict_lower_priority(local_state, incoming, bytes_needed, now)
