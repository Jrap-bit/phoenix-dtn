"""Comparator A (priority Spray-and-Wait), comparator B (utility drop) and policy parameters."""

import pytest

from phoenix.routing import LocalState, MessageView, PeerSummary
from phoenix.routing.priority_spray import PrioritySprayAndWait, PrioritySprayConfig
from phoenix.routing.utility_drop import UtilityDropConfig, UtilityDropRouting
from phoenix.simulator.control import CONTROL_MODELS
from phoenix.simulator.engine import (
    SUPPORTED_POLICIES,
    SimulationRunner,
    create_routing_policy,
    parse_policy,
    policy_parameters,
)
from phoenix.simulator.scenarios import build_scenario


def view(message_id, priority=1, *, expires=100.0, size=100, tokens=1, destination="D"):
    return MessageView(message_id, "S", destination, size, expires, priority, tokens)


# --------------------------------------------------------------------- comparator A


def test_priority_spray_budgets_follow_class_and_validate():
    policy = PrioritySprayAndWait()
    assert [policy.initial_copy_tokens(view("m", p), 0.0) for p in (0, 1, 2)] == [2, 4, 8]
    custom = PrioritySprayAndWait(
        PrioritySprayConfig(low_tokens=1, normal_tokens=3, urgent_tokens=5)
    )
    assert custom.initial_copy_tokens(view("m", 2), 0.0) == 5
    with pytest.raises(ValueError):
        PrioritySprayConfig(urgent_tokens=0)


def test_priority_spray_orders_by_priority_and_splits_tokens_without_minting():
    local = LocalState(
        "S",
        (
            view("normal", 1, tokens=4),
            view("urgent", 2, tokens=8, expires=50.0),
            view("waiting", 2, tokens=1),  # one token: destination only
            view("held", 2, tokens=6),  # peer already has it
        ),
    )
    peer = PeerSummary("P", inventory=frozenset({"held"}))
    decisions = PrioritySprayAndWait().select_transfers(local, peer, 10, 0.0)
    assert [d.message_id for d in decisions] == ["urgent", "normal"]
    for d in decisions:
        assert d.copy_tokens_after + d.copy_tokens_sent == d.copy_tokens_before
        assert d.copy_tokens_after >= 1
    to_destination = PrioritySprayAndWait().select_transfers(local, PeerSummary("D"), 10, 0.0)
    waiting = next(d for d in to_destination if d.message_id == "waiting")
    assert (waiting.copy_tokens_sent, waiting.copy_tokens_after) == (1, 0)
    assert PrioritySprayAndWait().select_transfers(local, peer, 1, 0.0)[0].message_id == "urgent"


# --------------------------------------------------------------------- comparator B


def test_utility_prefers_urgent_and_fewer_known_copies_and_is_zero_when_expired():
    policy = UtilityDropRouting()
    local = LocalState("S", (view("a"), view("b")))
    for peer in ("P1", "P2", "P3", "P4"):
        policy.on_contact_up(local, PeerSummary(peer, inventory=frozenset({"b"})), 10.0)
    assert policy.utility(view("a", 2), 20.0) > policy.utility(view("a", 1), 20.0)
    # "b" is known at four peers, "a" only here: one more copy of "a" is worth more.
    assert policy.utility(view("a", 1), 20.0) > policy.utility(view("b", 1), 20.0)
    assert policy.utility(view("a", 2, expires=20.0), 20.0) == 0.0


def test_utility_scheduling_is_side_effect_free_and_skips_what_the_peer_has():
    policy = UtilityDropRouting()
    local = LocalState("S", (view("low", 0), view("urgent", 2), view("held", 2)))
    peer = PeerSummary("P", inventory=frozenset({"held"}))
    first = policy.select_transfers(local, peer, 10, 5.0)
    assert [d.message_id for d in first] == ["urgent", "low"]
    assert policy.select_transfers(local, peer, 10, 5.0) == first
    assert policy.select_transfers(local, peer, 0, 5.0) == []


def test_utility_drop_evicts_only_lower_utility_and_is_all_or_nothing():
    policy = UtilityDropRouting(UtilityDropConfig())
    local = LocalState("S", (view("low", 0, size=60), view("normal", 1, size=60), view("u", 2)))
    incoming = view("new", 2)
    assert policy.choose_evictions(local, incoming, 100, 0.0) == ("low", "normal")
    assert policy.choose_evictions(local, incoming, 500, 0.0) == ()
    assert policy.choose_evictions(local, view("new-low", 0), 10, 0.0) == ()
    with pytest.raises(ValueError):
        UtilityDropConfig(urgent_weight=0)


# --------------------------------------------------------------------- registry and parameters


def test_comparators_are_registered_and_run_in_the_engine():
    for name in ("priority_spray_wait", "utility_drop"):
        assert name in SUPPORTED_POLICIES
    scenario = build_scenario("community_ferry", seed=2, count=40)
    for name in ("priority_spray_wait", "utility_drop"):
        runner = SimulationRunner(
            name, buffer_capacity_bytes=8000, control_model=CONTROL_MODELS["compact"]
        )
        runner.schedule_contacts(scenario.contacts)
        runner.schedule_workload(list(scenario.workload))
        runner.run(until=scenario.end_time)
        assert 0 < runner.metrics.messages_delivered <= 40
        assert runner.metrics.peak_buffer_bytes <= 8000


def test_policy_parameters_parse_type_and_validate():
    assert parse_policy("Spray-Wait:initial_tokens=8") == ("spray_wait", {"initial_tokens": 8})
    assert create_routing_policy("spray_wait:initial_tokens=8").initial_tokens == 8
    phoenix = create_routing_policy("phoenix:normal_credit_weight=0.1:use_fairness_credit=false")
    assert phoenix.config.normal_credit_weight == 0.1
    assert phoenix.config.use_fairness_credit is False
    ablation = create_routing_policy("phoenix_fixed_copies:normal_credit_weight=0.2")
    assert ablation.config.use_adaptive_source_copies is False  # variant base is kept
    assert policy_parameters("prophet:beta=0.5")["beta"] == 0.5
    assert policy_parameters("prophet")["p_init"] == 0.75
    assert policy_parameters("direct") == {}
    for bad in (
        "spray_wait:tokens=8",
        "spray_wait:initial_tokens",
        "phoenix:use_fairness_credit=maybe",
    ):
        with pytest.raises(ValueError):
            create_routing_policy(bad)
    with pytest.raises(ValueError):
        create_routing_policy("phoenix:normal_credit_weight=-1")  # config validation still runs
