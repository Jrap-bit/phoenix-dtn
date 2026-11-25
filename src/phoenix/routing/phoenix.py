from __future__ import annotations

from dataclasses import dataclass, field
from math import exp, isfinite, sqrt

from .base import LocalState, MessageView, PeerSummary, RoutingPolicy, Transfer


@dataclass(frozen=True, slots=True)
class PhoenixConfig:
    """Parameters for the local-information Phoenix routing policy.

    Times are seconds, message sizes are bytes, and copy budgets are integer tokens.
    """

    p_init: float = 0.75
    beta: float = 0.25
    gamma: float = 0.98
    aging_interval: float = 1.0
    freshness_tau: float = 300.0
    confidence_scale: float = 2.0
    stale_advertisement_tau: float = 120.0
    relay_margin: float = 0.01
    minimum_peer_score: float = 0.02
    urgency_horizon: float = 300.0
    byte_cost_reference: float = 1024.0
    normal_credit_step: float = 1.0
    normal_credit_cap: float = 4.0
    normal_credit_weight: float = 0.35
    base_source_tokens: int = 2
    priority_token_bonus: int = 1
    tight_deadline_token_bonus: int = 2
    max_source_tokens: int = 8
    backlog_bytes_per_token: int = 4_096
    max_congestion_token_penalty: int = 2
    use_relay_estimates: bool = True
    use_adaptive_source_copies: bool = True
    use_fairness_credit: bool = True
    use_joint_eviction: bool = True

    def __post_init__(self) -> None:
        probabilities = (self.p_init, self.beta, self.gamma, self.relay_margin)
        if any(not isfinite(value) for value in probabilities):
            raise ValueError("Probability and margin parameters must be finite.")
        if not 0.0 <= self.p_init <= 1.0:
            raise ValueError("p_init must be in [0, 1].")
        if not 0.0 <= self.beta <= 1.0:
            raise ValueError("beta must be in [0, 1].")
        if not 0.0 < self.gamma <= 1.0:
            raise ValueError("gamma must be in (0, 1].")
        if self.relay_margin < 0.0:
            raise ValueError("relay_margin must be non-negative.")
        if not 0.0 <= self.minimum_peer_score <= 1.0:
            raise ValueError("minimum_peer_score must be in [0, 1].")
        for name in (
            "aging_interval",
            "freshness_tau",
            "confidence_scale",
            "stale_advertisement_tau",
            "urgency_horizon",
            "byte_cost_reference",
        ):
            value = getattr(self, name)
            if not isfinite(value) or value <= 0.0:
                raise ValueError(f"{name} must be finite and positive.")
        if not isfinite(self.normal_credit_step) or self.normal_credit_step <= 0:
            raise ValueError("normal_credit_step must be finite and positive.")
        if not isfinite(self.normal_credit_cap) or self.normal_credit_cap < 0:
            raise ValueError("normal_credit_cap must be finite and non-negative.")
        if not isfinite(self.normal_credit_weight) or self.normal_credit_weight < 0:
            raise ValueError("normal_credit_weight must be finite and non-negative.")
        if self.base_source_tokens < 1 or self.max_source_tokens < self.base_source_tokens:
            raise ValueError("Source token bounds are invalid.")
        if self.priority_token_bonus < 0 or self.tight_deadline_token_bonus < 0:
            raise ValueError("Source token bonuses must be non-negative.")
        if self.backlog_bytes_per_token < 1 or self.max_congestion_token_penalty < 0:
            raise ValueError("Congestion token settings are invalid.")


@dataclass(frozen=True, slots=True)
class _Candidate:
    message: MessageView
    relay_benefit: float
    urgency: float
    score: float
    tokens_before: int
    tokens_after: int
    tokens_sent: int
    reason: str


@dataclass
class PhoenixRouting(RoutingPolicy):
    """Phoenix: confidence-aware forwarding with bounded replication and fair scheduling.

    The policy reads only the local message view and the connected peer's last advertisement.
    Selection is side-effect free; copy tokens and service credits are committed only by the
    success hooks called by the simulator.
    """

    config: PhoenixConfig = field(default_factory=PhoenixConfig)
    predictability: dict[str, float] = field(default_factory=dict)
    _evidence: dict[str, float] = field(default_factory=dict)
    _last_evidence_at: dict[str, float] = field(default_factory=dict)
    _last_aged_at: float | None = None
    _last_contact_at: dict[str, float] = field(default_factory=dict)
    _mean_intercontact: float | None = None
    _observed_backlog_bytes: int = 0
    _tokens: dict[str, int] = field(default_factory=dict)
    _normal_credit: dict[str, float] = field(default_factory=dict)

    def reset(self) -> None:
        """Clear all per-node policy history between independent simulation runs."""
        self.predictability.clear()
        self._evidence.clear()
        self._last_evidence_at.clear()
        self._last_aged_at = None
        self._last_contact_at.clear()
        self._mean_intercontact = None
        self._observed_backlog_bytes = 0
        self._tokens.clear()
        self._normal_credit.clear()

    def get_predictability(self, node_id: str) -> float:
        return self.predictability.get(node_id, 0.0)

    def advertised_estimates(self, now: float) -> dict[str, float]:
        """Return a decayed snapshot without mutating policy state."""
        if self._last_aged_at is None:
            return dict(self.predictability)
        elapsed = max(0.0, now - self._last_aged_at)
        intervals = int(elapsed / self.config.aging_interval)
        factor = self.config.gamma**intervals
        return {node: probability * factor for node, probability in self.predictability.items()}

    def _age(self, now: float) -> None:
        if self._last_aged_at is None:
            self._last_aged_at = now
            return
        elapsed = now - self._last_aged_at
        if elapsed <= 0.0:
            return
        intervals = int(elapsed / self.config.aging_interval)
        if intervals <= 0:
            return
        factor = self.config.gamma**intervals
        for node_id in tuple(self.predictability):
            self.predictability[node_id] *= factor
        self._last_aged_at += intervals * self.config.aging_interval

    def _confidence(self, node_id: str, now: float) -> float:
        evidence = self._evidence.get(node_id, 0.0)
        last_seen = self._last_evidence_at.get(node_id)
        if evidence <= 0.0 or last_seen is None:
            return 0.0
        age = max(0.0, now - last_seen)
        support = 1.0 - exp(-evidence / self.config.confidence_scale)
        freshness = exp(-age / self.config.freshness_tau)
        return support * freshness

    def _record_evidence(self, node_id: str, amount: float, now: float) -> None:
        if amount <= 0.0:
            return
        self._evidence[node_id] = self._evidence.get(node_id, 0.0) + amount
        self._last_evidence_at[node_id] = now

    def _effective_predictability(self, node_id: str, now: float) -> float:
        probability = self.get_predictability(node_id)
        if self._last_aged_at is None:
            return probability
        elapsed = max(0.0, now - self._last_aged_at)
        intervals = int(elapsed / self.config.aging_interval)
        return probability * self.config.gamma**intervals

    def _direct_update(self, peer_id: str, now: float) -> None:
        old = self.get_predictability(peer_id)
        self.predictability[peer_id] = min(
            1.0, old + (1.0 - old) * self.config.p_init
        )
        self._record_evidence(peer_id, 1.0, now)

    def _advertisement_freshness(self, peer: PeerSummary, now: float) -> float:
        if peer.advertised_at is None:
            return 0.0
        age = max(0.0, now - peer.advertised_at)
        return exp(-age / self.config.stale_advertisement_tau)

    def _transitivity_update(self, peer: PeerSummary, now: float) -> None:
        freshness = self._advertisement_freshness(peer, now)
        peer_to_me = self._effective_predictability(peer.peer_id, now)
        if freshness <= 0.0 or peer_to_me <= 0.0:
            return
        for destination, advertised_probability in (peer.predictability or {}).items():
            if destination == peer.peer_id or not 0.0 <= advertised_probability <= 1.0:
                continue
            current = self.get_predictability(destination)
            increment = (
                (1.0 - current)
                * peer_to_me
                * advertised_probability
                * self.config.beta
                * freshness
            )
            if increment <= 0.0:
                continue
            self.predictability[destination] = min(1.0, current + increment)
            self._record_evidence(destination, freshness * 0.5, now)

    def _local_route_score(self, destination: str, now: float) -> float:
        return self._effective_predictability(destination, now) * self._confidence(destination, now)

    def _peer_route_score(self, peer: PeerSummary, destination: str, now: float) -> float:
        if peer.predictability is None:
            return 0.0
        advertised = peer.predictability.get(destination, 0.0)
        if not 0.0 <= advertised <= 1.0:
            return 0.0
        return advertised * self._advertisement_freshness(peer, now)

    def _route_benefit(self, message: MessageView, peer: PeerSummary, now: float) -> float | None:
        tokens = self._tokens.get(message.message_id, message.copy_tokens)
        if tokens < 1:
            return None
        if message.message_id in peer.receipts:
            return None
        if message.destination_id == peer.peer_id:
            return 1.0
        if peer.has_message(message.message_id) or tokens <= 1:
            return None
        if not self.config.use_relay_estimates:
            return None
        local_score = self._local_route_score(message.destination_id, now)
        peer_score = self._peer_route_score(peer, message.destination_id, now)
        if peer_score < self.config.minimum_peer_score:
            return None
        if peer_score <= local_score + self.config.relay_margin:
            return None
        return min(1.0, max(0.0, (peer_score - local_score) / max(1.0 - local_score, 1e-12)))

    def _urgency(self, message: MessageView, now: float) -> float:
        remaining = max(0.0, message.expires_at - now)
        deadline_pressure = exp(-remaining / self.config.urgency_horizon)
        priority_pressure = min(2, max(0, message.priority)) / 2.0
        return 0.10 + 0.45 * priority_pressure + 0.45 * deadline_pressure

    def _candidate(self, message: MessageView, peer: PeerSummary, now: float) -> _Candidate | None:
        if message.is_expired(now):
            return None
        benefit = self._route_benefit(message, peer, now)
        if benefit is None:
            return None
        tokens = self._tokens.get(message.message_id, message.copy_tokens)
        if tokens < 1:
            return None
        if message.destination_id == peer.peer_id:
            sent, retained = tokens, 0
            reason = "phoenix_destination"
        else:
            sent = tokens // 2
            if sent < 1:
                return None
            retained = tokens - sent
            if retained < 1:
                return None
            reason = "phoenix_better_relay"
        urgency = self._urgency(message, now)
        credit = (
            self._normal_credit.get(message.message_id, 0.0)
            if self.config.use_fairness_credit and message.priority == 1
            else 0.0
        )
        byte_cost = sqrt(max(1, message.payload_size) / self.config.byte_cost_reference)
        score = (
            urgency * (0.5 + 0.5 * benefit)
            + credit * self.config.normal_credit_weight
        ) / max(byte_cost, 1e-12)
        return _Candidate(message, benefit, urgency, score, tokens, retained, sent, reason)

    def initial_copy_tokens(self, message: MessageView, now: float) -> int:
        """Choose a bounded source budget; no message-age term is used at creation."""
        if not self.config.use_adaptive_source_copies:
            return min(self.config.max_source_tokens, self.config.base_source_tokens)
        budget = self.config.base_source_tokens + (
            min(2, max(0, message.priority)) * self.config.priority_token_bonus
        )
        if self._mean_intercontact is not None:
            remaining_ttl = max(0.0, message.expires_at - now)
            # A deadline within roughly two observed encounter intervals is tight.
            interval_window = 2.0 * self._mean_intercontact
            tightness = min(1.0, max(0.0, (interval_window - remaining_ttl) / interval_window))
            budget += round(tightness * self.config.tight_deadline_token_bonus)
        congestion_penalty = min(
            self.config.max_congestion_token_penalty,
            self._observed_backlog_bytes // self.config.backlog_bytes_per_token,
        )
        budget -= congestion_penalty
        return min(self.config.max_source_tokens, max(1, budget))

    def on_contact_up(
        self,
        local_state: LocalState,
        peer_summary: PeerSummary,
        now: float,
    ) -> None:
        self._age(now)
        previous = self._last_contact_at.get(peer_summary.peer_id)
        if previous is not None and now > previous:
            interval = now - previous
            if self._mean_intercontact is None:
                self._mean_intercontact = interval
            else:
                # Exponential moving average; each contact pair contributes locally observed data.
                self._mean_intercontact = 0.75 * self._mean_intercontact + 0.25 * interval
        self._last_contact_at[peer_summary.peer_id] = now
        self._observed_backlog_bytes = sum(
            message.payload_size for message in local_state.pending_messages(now)
        )

        self._direct_update(peer_summary.peer_id, now)
        self._transitivity_update(peer_summary, now)

        candidates = [
            self._candidate(message, peer_summary, now)
            for message in local_state.pending_messages(now)
        ]
        has_urgent_candidate = any(
            candidate is not None and candidate.message.priority > 1 for candidate in candidates
        )
        if self.config.use_fairness_credit and has_urgent_candidate:
            for candidate in candidates:
                if candidate is None or candidate.message.priority != 1:
                    continue
                message_id = candidate.message.message_id
                self._normal_credit[message_id] = min(
                    self.config.normal_credit_cap,
                    self._normal_credit.get(message_id, 0.0) + self.config.normal_credit_step,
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
        candidates = [
            candidate
            for message in local_state.pending_messages(now)
            if (candidate := self._candidate(message, peer_summary, now)) is not None
        ]
        candidates.sort(
            key=lambda candidate: (
                -candidate.score,
                -candidate.message.priority,
                candidate.message.expires_at,
                candidate.message.payload_size,
                candidate.message.message_id,
            )
        )
        return [
            Transfer(
                message_id=candidate.message.message_id,
                peer_id=peer_summary.peer_id,
                reason=candidate.reason,
                copy_tokens_before=candidate.tokens_before,
                copy_tokens_after=candidate.tokens_after,
                copy_tokens_sent=candidate.tokens_sent,
            )
            for candidate in candidates[:capacity]
        ]

    def on_message_sent(self, message_id: str, tokens_remaining: int) -> None:
        """Commit the sender's token balance only after successful transfer completion."""
        if tokens_remaining <= 0:
            self._tokens.pop(message_id, None)
        else:
            self._tokens[message_id] = tokens_remaining
        self._normal_credit.pop(message_id, None)

    def on_message_received(self, message: MessageView, from_peer: str, now: float) -> None:
        self._age(now)
        self._tokens[message.message_id] = max(1, message.copy_tokens)

    def on_receipt(self, receipt: object, from_peer: str, now: float) -> None:
        self._age(now)
        message_id = getattr(receipt, "message_id", None)
        if message_id is not None:
            self._tokens.pop(message_id, None)
            self._normal_credit.pop(message_id, None)

    def on_contact_down(self, peer_id: str, now: float) -> None:
        self._age(now)

    def _admission_utility(self, message: MessageView, now: float) -> float:
        priority = min(2, max(0, message.priority)) / 2.0
        urgency = exp(-max(0.0, message.expires_at - now) / self.config.urgency_horizon)
        return 0.65 * priority + 0.35 * urgency

    def choose_evictions(
        self,
        local_state: LocalState,
        incoming: MessageView,
        bytes_needed: int,
        now: float,
    ) -> tuple[str, ...]:
        """Return a complete, deterministic victim plan; the simulator performs the eviction."""
        if bytes_needed <= 0 or incoming.is_expired(now):
            return ()
        incoming_utility = self._admission_utility(incoming, now)
        if not self.config.use_joint_eviction:
            lower_priority = sorted(
                (message for message in local_state.messages if message.priority < incoming.priority),
                key=lambda message: (message.priority, message.expires_at, message.message_id),
            )
            selected: list[str] = []
            freed = 0
            for victim in lower_priority:
                selected.append(victim.message_id)
                freed += victim.payload_size
                if freed >= bytes_needed:
                    return tuple(selected)
            return ()
        victims = sorted(
            (
                message
                for message in local_state.messages
                if message.message_id != incoming.message_id
                and self._admission_utility(message, now) < incoming_utility
            ),
            key=lambda message: (
                self._admission_utility(message, now),
                message.priority,
                message.expires_at,
                message.message_id,
            ),
        )
        selected: list[str] = []
        freed = 0
        for victim in victims:
            selected.append(victim.message_id)
            freed += victim.payload_size
            if freed >= bytes_needed:
                return tuple(selected)
        # Atomic all-or-nothing behavior: never ask the engine to evict an insufficient subset.
        return ()
