"""Comparator A: priority-weighted binary Spray-and-Wait (simplified, literature-inspired).

A priority-aware controlled-copy comparator for Phoenix. It answers "is Phoenix's adaptive copy
allocation better than simply giving important classes a larger fixed copy budget?".

Rule (all parameters in ``PrioritySprayConfig``):

* Source budget by class: ``low_tokens`` / ``normal_tokens`` / ``urgent_tokens``
  (defaults 2 / 4 / 8). With the default 2:5:3 class mix the mean budget is 4.8 tokens, close to
  plain Spray-and-Wait's 4, so the comparison is about *where* copies go, not how many.
* Binary spray exactly as ``SprayAndWait``: with ``t >= 2`` tokens, a peer that does not hold
  the message receives ``floor(t / 2)``; with one token, only the destination is served.
* Send order: strictly by priority, then soonest expiry, then message ID.
* Buffer admission: none of its own, so the run's shared rule applies (``reject`` by default).

This is a *simplified* class-based variant in the spirit of priority/utility-weighted
Spray-and-Wait schemes. It is not a reproduction of any specific published method: there is no
encounter-based token split, no dynamic budget, and no published parameter set.
"""

from __future__ import annotations

from dataclasses import dataclass

from .base import LocalState, MessageView, PeerSummary, Transfer
from .spray_wait import SprayAndWait


@dataclass(frozen=True, slots=True)
class PrioritySprayConfig:
    low_tokens: int = 2
    normal_tokens: int = 4
    urgent_tokens: int = 8

    def __post_init__(self) -> None:
        for name in ("low_tokens", "normal_tokens", "urgent_tokens"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} must be an integer >= 1.")

    def tokens_for(self, priority: int) -> int:
        return {0: self.low_tokens, 1: self.normal_tokens}.get(priority, self.urgent_tokens)


class PrioritySprayAndWait(SprayAndWait):
    """Spray-and-Wait with class-dependent copy budgets and priority send order."""

    def __init__(self, config: PrioritySprayConfig | None = None) -> None:
        self.config = config or PrioritySprayConfig()
        super().__init__(initial_tokens=self.config.normal_tokens)

    def initial_copy_tokens(self, message: MessageView, now: float) -> int:
        return self.config.tokens_for(message.priority)

    def select_transfers(
        self,
        local_state: LocalState,
        peer_summary: PeerSummary,
        capacity: int,
        now: float,
    ) -> list[Transfer]:
        if capacity <= 0:
            return []
        decisions: list[tuple[tuple, Transfer]] = []
        for message in local_state.pending_messages(now):
            # The engine stores each copy's budget on the message; the policy's private
            # balance is authoritative only after one of its own successful sends.
            tokens = self._tokens.get(message.message_id, max(1, message.copy_tokens))
            if tokens <= 1:
                if message.destination_id != peer_summary.peer_id:
                    continue
                transfer = Transfer(
                    message_id=message.message_id,
                    peer_id=peer_summary.peer_id,
                    reason="priority_spray_wait_destination",
                    copy_tokens_before=1,
                    copy_tokens_after=0,
                    copy_tokens_sent=1,
                )
            else:
                if peer_summary.has_message(message.message_id):
                    continue
                sent = tokens // 2
                transfer = Transfer(
                    message_id=message.message_id,
                    peer_id=peer_summary.peer_id,
                    reason="priority_spray",
                    copy_tokens_before=tokens,
                    copy_tokens_after=tokens - sent,
                    copy_tokens_sent=sent,
                )
            decisions.append(
                ((-message.priority, message.expires_at, message.message_id), transfer)
            )
        decisions.sort(key=lambda item: item[0])
        return [transfer for _, transfer in decisions[:capacity]]
