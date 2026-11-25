"""Comparator B: class-weighted utility scheduling and drop (simplified, local estimates).

A scheduling/drop comparator in the style of history-based scheduling and drop (Krifa,
Barakat, Spyropoulos 2012) with per-class weights as in joint class-aware scheduling and buffer
management (Matzakos, Spyropoulos, Bonnet 2018). It answers "is Phoenix's joint scheduling and
eviction better than ranking copies by an estimated marginal delivery utility?".

For a held message ``i`` at local time ``t`` the policy computes

    R_i = max(0, expires_at_i - t)                 remaining time to live (s)
    n_i = |known holders of i|                     copies this node knows of (itself included)
    N   = 1 + |distinct peers this node has met|   local estimate of the node population
    lam = contacts observed / (elapsed time * max(1, distinct peers))   per-pair meeting rate
    U_i = w_class * (1 - min(n_i, N - 1) / (N - 1)) * lam * R_i * exp(-lam * n_i * R_i)

which is the delivery-rate marginal utility of one more copy under exponential inter-meeting
times, with the "nodes that have seen the message" term approximated by ``n_i``. Class weights
default to low 1, normal 2, urgent 4.

* Scheduling: Epidemic eligibility (every unexpired message the peer has not advertised),
  ordered by descending ``U_i``, then priority, expiry and message ID.
* Drop: when the buffer is full, evict the lowest-utility held copies whose utility is strictly
  below the incoming copy's, all-or-nothing; otherwise refuse the incoming copy.
* Holders are learned only locally: the node itself, the peer a copy came from, and peers whose
  contact-start advertisement listed the message.

Simplified, not a reproduction: the published methods estimate ``n_i`` and ``m_i`` from
disseminated network-wide statistics; here only this node's own observations are used, ``m_i`` is
approximated by ``n_i``, and the class weights are fixed rather than derived from a target
service differentiation. Before the first observed contact ``lam`` is undefined and the policy
falls back to a small rate (``cold_start_rate``), which ranks by weighted remaining TTL.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from math import exp, isfinite

from .base import LocalState, MessageView, PeerSummary, RoutingPolicy, Transfer


@dataclass(frozen=True, slots=True)
class UtilityDropConfig:
    low_weight: float = 1.0
    normal_weight: float = 2.0
    urgent_weight: float = 4.0
    cold_start_rate: float = 1e-4

    def __post_init__(self) -> None:
        for name in ("low_weight", "normal_weight", "urgent_weight", "cold_start_rate"):
            value = getattr(self, name)
            if not isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be finite and positive.")

    def weight(self, priority: int) -> float:
        return {0: self.low_weight, 1: self.normal_weight}.get(priority, self.urgent_weight)


@dataclass
class UtilityDropRouting(RoutingPolicy):
    config: UtilityDropConfig = field(default_factory=UtilityDropConfig)
    _node_id: str | None = None
    _holders: dict[str, set[str]] = field(default_factory=dict)
    _peers: set[str] = field(default_factory=set)
    _contacts: int = 0
    _first_contact_at: float | None = None

    def reset(self) -> None:
        self._node_id = None
        self._holders.clear()
        self._peers.clear()
        self._contacts = 0
        self._first_contact_at = None

    # ------------------------------------------------------------------ estimates

    def _rate(self, now: float) -> float:
        if self._first_contact_at is None or self._contacts == 0:
            return self.config.cold_start_rate
        elapsed = now - self._first_contact_at
        if elapsed <= 0:
            return self.config.cold_start_rate
        return max(
            self.config.cold_start_rate, self._contacts / (elapsed * max(1, len(self._peers)))
        )

    def _copies(self, message_id: str) -> int:
        holders = self._holders.get(message_id, set())
        if self._node_id is not None:
            holders = holders | {self._node_id}
        return max(1, len(holders))

    def utility(self, message: MessageView, now: float) -> float:
        remaining = max(0.0, message.expires_at - now)
        if remaining <= 0.0:
            return 0.0
        population = 1 + len(self._peers)
        copies = self._copies(message.message_id)
        unseen = 1.0 if population <= 1 else 1.0 - min(copies, population - 1) / (population - 1)
        rate = self._rate(now)
        marginal = unseen * rate * remaining * exp(-rate * copies * remaining)
        return self.config.weight(message.priority) * marginal

    # ------------------------------------------------------------------ policy hooks

    def on_contact_up(self, local_state: LocalState, peer_summary: PeerSummary, now: float) -> None:
        self._node_id = local_state.node_id
        if self._first_contact_at is None:
            self._first_contact_at = now
        self._contacts += 1
        self._peers.add(peer_summary.peer_id)
        for message in local_state.messages:
            if peer_summary.has_message(message.message_id):
                self._holders.setdefault(message.message_id, set()).add(peer_summary.peer_id)

    def select_transfers(
        self,
        local_state: LocalState,
        peer_summary: PeerSummary,
        capacity: int,
        now: float,
    ) -> list[Transfer]:
        if capacity <= 0:
            return []
        self._node_id = local_state.node_id
        eligible = [
            message
            for message in local_state.pending_messages(now)
            if not peer_summary.has_message(message.message_id)
        ]
        eligible.sort(
            key=lambda m: (-self.utility(m, now), -m.priority, m.expires_at, m.message_id)
        )
        return [
            Transfer(
                message_id=message.message_id,
                peer_id=peer_summary.peer_id,
                reason="utility_schedule",
            )
            for message in eligible[:capacity]
        ]

    def on_message_received(self, message: MessageView, from_peer: str, now: float) -> None:
        holders = self._holders.setdefault(message.message_id, set())
        holders.add(from_peer)

    def on_receipt(self, receipt: object, from_peer: str, now: float) -> None:
        message_id = getattr(receipt, "message_id", None)
        if message_id is not None:
            self._holders.pop(message_id, None)

    def on_contact_down(self, peer_id: str, now: float) -> None:
        return None

    def choose_evictions(
        self,
        local_state: LocalState,
        incoming: MessageView,
        bytes_needed: int,
        now: float,
    ) -> tuple[str, ...]:
        """Evict strictly lower-utility copies, lowest first, only if enough space is freed."""
        if bytes_needed <= 0 or incoming.is_expired(now):
            return ()
        self._node_id = local_state.node_id
        incoming_utility = self.utility(incoming, now)
        victims = sorted(
            (
                m
                for m in local_state.messages
                if m.message_id != incoming.message_id and self.utility(m, now) < incoming_utility
            ),
            key=lambda m: (self.utility(m, now), m.priority, m.expires_at, m.message_id),
        )
        selected: list[str] = []
        freed = 0
        for victim in victims:
            selected.append(victim.message_id)
            freed += victim.payload_size
            if freed >= bytes_needed:
                return tuple(selected)
        return ()
