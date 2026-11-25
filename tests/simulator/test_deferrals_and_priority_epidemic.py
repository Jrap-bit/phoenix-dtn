"""Deferred-send observations in the engine and the Priority-Epidemic baseline."""

import pytest

from phoenix.routing import EpidemicRouting, LocalState, MessageView, PeerSummary
from phoenix.routing.priority_epidemic import PriorityEpidemicRouting
from phoenix.simulator.buffers import evict_lower_priority
from phoenix.simulator.contacts import ContactEvent, ContactEventType
from phoenix.simulator.control import CONTROL_MODELS, ControlModel
from phoenix.simulator.engine import SUPPORTED_POLICIES, SimulationRunner, create_routing_policy
from phoenix.simulator.scenarios import build_scenario
from phoenix.simulator.workload import WorkloadItem


def _item(name, priority, *, created=0.0, ttl=100.0, size=100, destination="B"):
    return WorkloadItem(name, "A", destination, created, ttl, size, priority, 7)


def _run(policy, workload, *, end=10.0, bps=800, buffer_bytes=None):
    # 100 bytes at 800 bit/s = 1 s per send, so only one message is on the link at a time.
    runner = SimulationRunner(
        policy, control_model=ControlModel.free(), buffer_capacity_bytes=buffer_bytes
    )
    runner.schedule_contacts(
        [
            ContactEvent("up", ContactEventType.CONTACT_UP, 0.0, "A", "B", bps),
            ContactEvent("down", ContactEventType.CONTACT_DOWN, end, "A", "B", bps),
        ]
    )
    runner.schedule_workload(workload)
    runner.run(until=end)
    return runner


def _starts(runner):
    return [e for e in runner.events if e["type"] == "transfer_started"]


def test_each_start_records_the_other_selected_sendable_messages_as_deferred():
    runner = _run("epidemic", [_item("m1", 1), _item("m2", 2), _item("m3", 0)])
    starts = _starts(runner)
    assert len(starts) == 3
    # Every start lists exactly the selected messages still waiting, never the one sent.
    for start in starts:
        deferred_ids = [message_id for message_id, _ in start["deferred"]]
        assert start["message_id"] not in deferred_ids
    assert len(starts[0]["deferred"]) == 2
    assert len(starts[1]["deferred"]) == 1
    assert starts[2]["deferred"] == []
    assert all(isinstance(priority, int) for s in starts for _, priority in s["deferred"])


def test_expired_messages_are_not_counted_as_deferred():
    # m-short expires at 0.5 s while m-long is on the link (0-1 s).
    runner = _run("epidemic", [_item("m-long", 1), _item("m-short", 1, ttl=0.5)])
    later = [s for s in _starts(runner) if s["time"] >= 0.5]
    assert all(message_id != "m-short" for s in later for message_id, _ in s["deferred"])


def test_priority_epidemic_is_registered_and_sends_urgent_first():
    assert "priority_epidemic" in SUPPORTED_POLICIES
    assert isinstance(create_routing_policy("priority-epidemic"), PriorityEpidemicRouting)
    runner = _run("priority_epidemic", [_item("low", 0), _item("normal", 1), _item("urgent", 2)])
    order = [s["message_id"] for s in _starts(runner)]
    assert order == ["urgent", "normal", "low"]
    plain = _run("epidemic", [_item("low", 0), _item("normal", 1), _item("urgent", 2)])
    assert [s["message_id"] for s in _starts(plain)] != order  # Epidemic itself is not sorted


def _view(message_id, priority, *, expires=100.0, size=100):
    return MessageView(message_id, "A", "C", size, expires, priority)


def test_priority_epidemic_keeps_epidemic_eligibility_and_breaks_ties_by_expiry():
    local = LocalState(
        "A",
        (
            _view("n-late", 1, expires=90.0),
            _view("n-soon", 1, expires=20.0),
            _view("u", 2),
            _view("peer-has", 2),
            _view("expired", 2, expires=5.0),
        ),
    )
    peer = PeerSummary("B", inventory=frozenset({"peer-has"}))
    chosen = PriorityEpidemicRouting().select_transfers(local, peer, 10, 10.0)
    plain = EpidemicRouting().select_transfers(local, peer, 10, 10.0)
    assert [t.message_id for t in chosen] == ["u", "n-soon", "n-late"]
    assert {t.message_id for t in chosen} == {t.message_id for t in plain}
    assert [
        t.message_id for t in PriorityEpidemicRouting().select_transfers(local, peer, 1, 10.0)
    ] == ["u"]
    assert PriorityEpidemicRouting().select_transfers(local, peer, 0, 10.0) == []


def test_priority_epidemic_uses_the_shared_lower_priority_eviction_rule():
    local = LocalState("B", (_view("low", 0), _view("normal", 1), _view("urgent", 2)))
    incoming = _view("new-urgent", 2)
    policy = PriorityEpidemicRouting()
    assert policy.choose_evictions(local, incoming, 150, 0.0) == ("low", "normal")
    assert policy.choose_evictions(local, incoming, 150, 0.0) == evict_lower_priority(
        local, incoming, 150, 0.0
    )
    # Equal priority never churns.
    assert policy.choose_evictions(local, _view("new-low", 0), 50, 0.0) == ()


def test_priority_epidemic_evicts_even_when_the_run_uses_the_reject_rule():
    # Relay B holds normal traffic; an urgent copy arrives and B's buffer is full.
    runner = SimulationRunner(
        "priority_epidemic", control_model=ControlModel.free(), buffer_capacity_bytes=100
    )
    runner.schedule_contacts(
        [
            ContactEvent("1-up", ContactEventType.CONTACT_UP, 0.0, "A", "B", 800),
            ContactEvent("1-down", ContactEventType.CONTACT_DOWN, 1.5, "A", "B", 800),
            ContactEvent("2-up", ContactEventType.CONTACT_UP, 2.0, "A", "B", 800),
            ContactEvent("2-down", ContactEventType.CONTACT_DOWN, 4.0, "A", "B", 800),
        ]
    )
    runner.schedule_workload(
        [_item("normal", 1, destination="C"), _item("urgent", 2, created=1.6, destination="C")]
    )
    runner.run(until=4.0)
    # Both 100-byte buffers are full of the normal copy: the urgent message evicts it at its
    # source A on creation, then again at relay B on arrival. A "reject" run would refuse both.
    assert runner.metrics.evictions == 2
    assert set(runner.node_buffers["A"]) == {"urgent"}
    assert set(runner.node_buffers["B"]) == {"urgent"}


@pytest.mark.parametrize("policy", ["priority_epidemic", "epidemic", "phoenix"])
def test_scenario_runs_record_deferrals_consistently(policy):
    scenario = build_scenario("hub_bottleneck", seed=3, count=60)
    runner = SimulationRunner(
        policy, buffer_capacity_bytes=4000, control_model=CONTROL_MODELS["compact"]
    )
    runner.schedule_contacts(scenario.contacts)
    runner.schedule_workload(list(scenario.workload))
    runner.run(until=scenario.end_time)
    starts = _starts(runner)
    assert starts and all("deferred" in s for s in starts)
    known = {item.workload_id for item in scenario.workload}
    assert all(message_id in known for s in starts for message_id, _ in s["deferred"])
