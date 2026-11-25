from types import SimpleNamespace

import pytest

from phoenix.routing import (
    LocalState,
    MessageView,
    PeerSummary,
    PhoenixConfig,
    PhoenixRouting,
)


def message(
    message_id: str = "M1",
    destination: str = "C",
    *,
    priority: int = 1,
    expires_at: float = 1_000.0,
    payload_size: int = 100,
    copy_tokens: int = 4,
) -> MessageView:
    return MessageView(
        message_id=message_id,
        source_id="A",
        destination_id=destination,
        payload_size=payload_size,
        expires_at=expires_at,
        priority=priority,
        copy_tokens=copy_tokens,
    )


def local(*messages: MessageView) -> LocalState:
    return LocalState(node_id="A", messages=tuple(messages))


def informed_peer(
    *,
    peer_id: str = "B",
    destination_probability: float = 0.9,
    advertised_at: float = 100.0,
    inventory: frozenset[str] = frozenset(),
    receipts: frozenset[str] = frozenset(),
) -> PeerSummary:
    return PeerSummary(
        peer_id=peer_id,
        inventory=inventory,
        predictability={"C": destination_probability},
        receipts=receipts,
        advertised_at=advertised_at,
    )


def test_phoenix_direct_delivery_is_allowed_with_one_token():
    policy = PhoenixRouting()
    transfers = policy.select_transfers(
        local(message(destination="B", copy_tokens=1)),
        PeerSummary(peer_id="B"),
        capacity=1,
        now=10,
    )

    assert len(transfers) == 1
    transfer = transfers[0]
    assert transfer.reason == "phoenix_destination"
    assert transfer.copy_tokens_before == 1
    assert transfer.copy_tokens_after == 0
    assert transfer.copy_tokens_sent == 1


def test_phoenix_cold_start_does_not_forward_to_unknown_relay():
    policy = PhoenixRouting()
    transfers = policy.select_transfers(
        local(message()), PeerSummary(peer_id="B", advertised_at=100), capacity=5, now=100
    )
    assert transfers == []


def test_phoenix_uses_fresh_peer_estimate_for_better_relay():
    policy = PhoenixRouting()
    peer = informed_peer(advertised_at=100)
    policy.on_contact_up(local(), peer, now=100)

    transfers = policy.select_transfers(local(message()), peer, capacity=1, now=100)

    assert len(transfers) == 1
    assert transfers[0].reason == "phoenix_better_relay"


def test_phoenix_rejects_stale_peer_advertisement():
    policy = PhoenixRouting()
    peer = informed_peer(advertised_at=0)
    policy.on_contact_up(local(), peer, now=1_000)

    assert policy.select_transfers(local(message()), peer, capacity=1, now=1_000) == []


def test_phoenix_does_not_forward_when_local_estimate_is_better():
    policy = PhoenixRouting()
    policy.predictability["C"] = 0.95
    peer = informed_peer(destination_probability=0.5, advertised_at=100)

    assert policy.select_transfers(local(message()), peer, capacity=1, now=100) == []


def test_phoenix_ages_local_predictability():
    policy = PhoenixRouting()
    peer = PeerSummary(peer_id="B")
    policy.on_contact_up(local(), peer, now=100)
    before = policy.get_predictability("B")

    policy.on_contact_down("B", now=105)

    assert before == pytest.approx(0.75)
    assert policy.get_predictability("B") == pytest.approx(0.75 * 0.98**5)


def test_phoenix_advertisement_is_decayed_without_mutating_local_state():
    policy = PhoenixRouting()
    policy.on_contact_up(local(), PeerSummary(peer_id="B"), now=10)
    before = policy.get_predictability("B")

    advertised = policy.advertised_estimates(now=15)

    assert advertised["B"] == pytest.approx(before * 0.98**5)
    assert policy.get_predictability("B") == before


def test_phoenix_initial_source_budget_is_priority_aware_and_bounded():
    policy = PhoenixRouting()

    assert policy.initial_copy_tokens(message(priority=0), now=0) == 2
    assert policy.initial_copy_tokens(message(priority=1), now=0) == 3
    assert policy.initial_copy_tokens(message(priority=2), now=0) == 4

    policy.on_contact_up(local(), PeerSummary(peer_id="B"), now=0)
    policy.on_contact_up(local(), PeerSummary(peer_id="B"), now=10)
    tight = policy.initial_copy_tokens(message(priority=2, expires_at=11), now=10)
    assert tight == 6  # base + high-priority bonus + tight-deadline bonus


def test_phoenix_reduces_new_copy_budget_under_observed_backlog():
    policy = PhoenixRouting()
    baseline = policy.initial_copy_tokens(message(priority=2), now=0)
    backlog = tuple(message(message_id=f"queued-{index}", payload_size=4_096) for index in range(4))
    policy.on_contact_up(local(*backlog), PeerSummary(peer_id="B"), now=0)

    assert policy.initial_copy_tokens(message(priority=2), now=0) == baseline - 2


def test_phoenix_relay_splits_tokens_without_minting_copies():
    policy = PhoenixRouting()
    incoming = message(copy_tokens=3)
    policy.on_contact_up(local(), informed_peer(), now=100)

    transfer = policy.select_transfers(local(incoming), informed_peer(), capacity=1, now=100)[0]

    assert transfer.copy_tokens_before == 3
    assert transfer.copy_tokens_after == 2
    assert transfer.copy_tokens_sent == 1
    assert transfer.copy_tokens_after + transfer.copy_tokens_sent == 3


def test_phoenix_selection_is_side_effect_free_until_success_hook():
    policy = PhoenixRouting()
    incoming = message(copy_tokens=4)
    peer = informed_peer()
    policy.on_contact_up(local(), peer, now=100)

    first = policy.select_transfers(local(incoming), peer, capacity=1, now=100)[0]
    second = policy.select_transfers(local(incoming), peer, capacity=1, now=100)[0]
    assert first == second
    assert first.copy_tokens_before == 4

    policy.on_message_sent("M1", first.copy_tokens_after)
    committed = policy.select_transfers(local(incoming), peer, capacity=1, now=100)[0]
    assert committed.copy_tokens_before == 2
    assert committed.copy_tokens_after + committed.copy_tokens_sent == 2


def test_phoenix_never_sends_to_peer_that_has_message_or_receipt():
    policy = PhoenixRouting()
    peer_has_copy = informed_peer(inventory=frozenset({"M1"}))
    peer_has_receipt = informed_peer(receipts=frozenset({"M1"}))

    assert policy.select_transfers(local(message()), peer_has_copy, 1, 100) == []
    assert policy.select_transfers(local(message()), peer_has_receipt, 1, 100) == []


def test_phoenix_respects_capacity_and_deterministic_tie_breaking():
    policy = PhoenixRouting()
    messages = (
        message(message_id="M2"),
        message(message_id="M1"),
        message(message_id="M3"),
    )
    peer = informed_peer()
    policy.on_contact_up(local(), peer, now=100)

    transfers = policy.select_transfers(local(*messages), peer, capacity=2, now=100)

    assert [transfer.message_id for transfer in transfers] == ["M1", "M2"]


def test_phoenix_normal_service_credit_accumulates_when_urgent_is_eligible():
    policy = PhoenixRouting()
    high = message("urgent", priority=2, expires_at=1_000)
    normal = message("normal", priority=1, expires_at=1_000)
    state = local(high, normal)

    for now in range(5):
        peer = informed_peer(advertised_at=float(now))
        policy.on_contact_up(state, peer, now=float(now))

    assert policy._normal_credit["normal"] == policy.config.normal_credit_cap
    selected = policy.select_transfers(state, informed_peer(advertised_at=5), capacity=1, now=5)
    assert selected[0].message_id == "normal"


def test_phoenix_success_resets_normal_service_credit_but_failed_send_does_not():
    policy = PhoenixRouting()
    policy._normal_credit["M1"] = 3.0

    # Merely selecting a decision does not commit or reset service credit.
    policy.select_transfers(
        local(message(destination="B", priority=1)), PeerSummary(peer_id="B"), 1, 10
    )
    assert policy._normal_credit["M1"] == 3.0

    policy.on_message_sent("M1", 0)
    assert "M1" not in policy._normal_credit


def test_phoenix_eviction_prefers_lower_utility_and_is_all_or_nothing():
    policy = PhoenixRouting()
    incoming = message("incoming", priority=2, expires_at=110, payload_size=150)
    existing = (
        message("low", priority=0, expires_at=1_000, payload_size=100),
        message("normal", priority=1, expires_at=1_000, payload_size=100),
    )

    victims = policy.choose_evictions(local(*existing), incoming, bytes_needed=150, now=100)
    assert victims == ("low", "normal")
    assert policy.choose_evictions(local(existing[0]), incoming, 150, 100) == ()


def test_phoenix_eviction_does_not_evict_equal_or_higher_utility():
    policy = PhoenixRouting()
    incoming = message("incoming", priority=1, expires_at=1_000)
    equal = message("equal", priority=1, expires_at=1_000)
    higher = message("higher", priority=2, expires_at=1_000)

    assert policy.choose_evictions(local(equal, higher), incoming, 1, 100) == ()


def test_phoenix_receipt_clears_token_and_fairness_state():
    policy = PhoenixRouting()
    policy._tokens["M1"] = 3
    policy._normal_credit["M1"] = 2.0

    policy.on_receipt(SimpleNamespace(message_id="M1"), "B", now=100)

    assert "M1" not in policy._tokens
    assert "M1" not in policy._normal_credit


def test_phoenix_received_copy_inherits_transferred_token_budget():
    policy = PhoenixRouting()
    policy.on_message_received(message(copy_tokens=2), "B", now=100)

    assert policy._tokens["M1"] == 2


def test_phoenix_rejects_invalid_configuration():
    with pytest.raises(ValueError, match="gamma"):
        PhoenixConfig(gamma=0)
    with pytest.raises(ValueError, match="urgency_horizon"):
        PhoenixConfig(urgency_horizon=0)


def test_phoenix_zero_token_copy_cannot_mint_a_new_token():
    policy = PhoenixRouting()
    exhausted = message(destination="B", copy_tokens=0)

    assert (
        policy.select_transfers(local(exhausted), PeerSummary(peer_id="B"), capacity=1, now=100)
        == []
    )


def test_phoenix_ablation_can_disable_relay_estimates():
    policy = PhoenixRouting(PhoenixConfig(use_relay_estimates=False))
    peer = informed_peer()
    policy.on_contact_up(local(), peer, now=100)

    assert policy.select_transfers(local(message()), peer, 1, 100) == []
    assert policy.select_transfers(
        local(message(destination="B")), PeerSummary(peer_id="B"), 1, 100
    )


def test_phoenix_ablation_uses_fixed_source_copy_budget():
    policy = PhoenixRouting(PhoenixConfig(use_adaptive_source_copies=False, base_source_tokens=3))
    policy.on_contact_up(local(), PeerSummary(peer_id="B"), now=0)
    policy.on_contact_up(local(), PeerSummary(peer_id="B"), now=10)

    assert policy.initial_copy_tokens(message(priority=2, expires_at=11), now=10) == 3


def test_phoenix_ablation_disables_normal_service_credit():
    policy = PhoenixRouting(PhoenixConfig(use_fairness_credit=False))
    high = message("urgent", priority=2)
    normal = message("normal", priority=1)
    state = local(high, normal)
    peer = informed_peer()

    policy.on_contact_up(state, peer, now=100)

    assert policy._normal_credit == {}


def test_phoenix_ablation_uses_matched_lower_priority_eviction():
    policy = PhoenixRouting(PhoenixConfig(use_joint_eviction=False))
    incoming = message("incoming", priority=2, payload_size=150)
    existing = (
        message("normal", priority=1, payload_size=100),
        message("low", priority=0, payload_size=100),
    )

    assert policy.choose_evictions(local(*existing), incoming, 150, 100) == ("low", "normal")


def test_phoenix_keeps_a_copy_its_own_direct_history_rates_higher_than_the_peer():
    # Regression: the local estimate was discounted by a confidence factor while the peer's was
    # not, so after one direct encounter (P=0.75) A forwarded to a weaker peer (P=0.39).
    policy = PhoenixRouting()
    policy.on_contact_up(LocalState("A", ()), PeerSummary("C", advertised_at=0.0), 0.0)
    weaker = informed_peer(destination_probability=0.39, advertised_at=1.0)
    assert policy.select_transfers(local(message()), weaker, capacity=1, now=1.0) == []
    stronger = informed_peer(destination_probability=0.95, advertised_at=1.0)
    assert policy.select_transfers(local(message()), stronger, capacity=1, now=1.0)


def test_phoenix_ages_a_peer_snapshot_like_its_own_estimate():
    # Regression: the peer's snapshot only got the freshness discount F while the local estimate
    # decayed by gamma, so 100 s into a contact an old snapshot (0.9 * F = 0.39) outranked the
    # node's own estimate (0.75 * 0.98**100 = 0.099). Aged consistently it is 0.9 * 0.98**100 * F.
    policy = PhoenixRouting()
    policy.on_contact_up(LocalState("A", ()), PeerSummary("C", advertised_at=60.0), 60.0)
    old_snapshot = informed_peer(destination_probability=0.9, advertised_at=60.0)
    assert policy.select_transfers(local(message()), old_snapshot, capacity=1, now=160.0) == []
    fresh_snapshot = informed_peer(destination_probability=0.9, advertised_at=160.0)
    assert policy.select_transfers(local(message()), fresh_snapshot, capacity=1, now=160.0)


def test_phoenix_never_estimates_or_advertises_itself():
    policy = PhoenixRouting()
    policy.on_contact_up(LocalState("A", ()), PeerSummary("B", advertised_at=0.0), 0.0)
    # B advertises an estimate for A (and for C); A must keep C but never itself.
    peer = PeerSummary("B", predictability={"A": 0.9, "C": 0.8}, advertised_at=1.0)
    policy.on_contact_up(LocalState("A", ()), peer, 1.0)
    assert "A" not in policy.predictability
    assert "A" not in policy.advertised_estimates(2.0)
    assert policy.get_predictability("C") > 0


def test_phoenix_matched_eviction_ablation_is_the_engines_shared_rule():
    from phoenix.simulator.buffers import evict_lower_priority

    held = local(
        message("low", priority=0, payload_size=300),
        message("normal", priority=1, payload_size=200),
        message("urgent", priority=2, payload_size=500),
    )
    incoming = message("in", priority=2, payload_size=600)
    ablation = PhoenixRouting(PhoenixConfig(use_joint_eviction=False))
    for needed in (1, 300, 500, 600):
        assert ablation.choose_evictions(held, incoming, needed, 0.0) == evict_lower_priority(
            held, incoming, needed, 0.0
        )
