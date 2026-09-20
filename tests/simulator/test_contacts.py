"""Unit tests for contact trace loader and event models."""

import pytest

from phoenix.simulator.contacts import ContactEvent, ContactEventType, load_contact_trace
from phoenix.simulator.workload import generate_workload


def test_contact_event_valid() -> None:
    event = ContactEvent(
        event_id="evt-001",
        event_type=ContactEventType.CONTACT_UP,
        time=10.5,
        node_a="node-A",
        node_b="node-B",
        bandwidth_bps=1000000,
    )
    assert event.event_id == "evt-001"
    assert event.event_type == ContactEventType.CONTACT_UP
    assert event.time == 10.5
    assert event.node_a == "node-A"
    assert event.node_b == "node-B"
    assert event.bandwidth_bps == 1000000


def test_contact_event_invalid_time() -> None:
    with pytest.raises(ValueError, match="negative"):
        ContactEvent("evt-001", ContactEventType.CONTACT_UP, -1.0, "node-A", "node-B", 1000)


def test_contact_event_self_contact() -> None:
    with pytest.raises(ValueError, match="Self-contact"):
        ContactEvent("evt-001", ContactEventType.CONTACT_UP, 5.0, "node-A", "node-A", 1000)


def test_load_three_node_chain_trace() -> None:
    events = load_contact_trace("scenarios/three_node_chain.csv")
    assert len(events) == 4
    assert events[0].event_id == "evt-001"
    assert events[0].event_type == ContactEventType.CONTACT_UP
    assert events[0].time == 0.0
    assert events[3].event_id == "evt-004"
    assert events[3].event_type == ContactEventType.CONTACT_DOWN
    assert events[3].time == 30.0


def test_generate_workload_repeatable() -> None:
    nodes = ["node-A", "node-B", "node-C"]
    w1 = generate_workload(nodes=nodes, count=5, seed=12345)
    w2 = generate_workload(nodes=nodes, count=5, seed=12345)
    assert len(w1) == 5
    assert w1 == w2
