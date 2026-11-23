"""Regression tests for simulator capacity and event ordering."""

import heapq

import pytest

from phoenix.simulator.control import ControlModel
from phoenix.simulator.runner import (
    ActiveContact,
    SimulationEvent,
    SimulationRunner,
)
from phoenix.simulator.workload import WorkloadItem


def test_negative_transfer_leaves_capacity_unchanged() -> None:
    contact = ActiveContact(
        node_a="node-A",
        node_b="node-B",
        start_time=0.0,
        bandwidth_bps=800,
    )

    assert contact.consume_bytes(40, 1.0) is True
    assert contact.remaining_bytes(1.0) == 60

    with pytest.raises(ValueError, match="negative"):
        contact.consume_bytes(-10, 1.0)

    assert contact.bytes_transferred == 40
    assert contact.remaining_bytes(1.0) == 60


def test_equal_time_and_priority_preserve_creation_order() -> None:
    runner = SimulationRunner()
    observed: list[int] = []

    def record_event(event: SimulationEvent) -> None:
        observed.append(event.data)

    runner.register_event_handler("TEST_EVENT", record_event)

    for number in range(8):
        event = SimulationEvent(
            time=5.0,
            priority=2,
            event_type="TEST_EVENT",
            data=number,
        )
        heapq.heappush(runner.event_queue, event)

    runner.run()

    assert observed == list(range(8))


def test_capacity_uses_each_messages_actual_size(tmp_path) -> None:
    trace = tmp_path / "contact.csv"
    trace.write_text(
        "event_id,event_type,time,node_a,node_b,bandwidth_bps\n"
        "up,CONTACT_UP,0,node-A,node-B,2400\n"
        "down,CONTACT_DOWN,1,node-A,node-B,2400\n",
        encoding="utf-8",
    )
    # Payload sizing only: the control exchange would otherwise use part of this exact budget.
    runner = SimulationRunner(policy_name="epidemic", control_model=ControlModel.free())
    runner.schedule_contact_events(trace)
    runner.schedule_workload(
        [
            WorkloadItem("large", "node-A", "node-B", 0, 60, 250, 1, 1),
            WorkloadItem("small", "node-A", "node-B", 0, 60, 50, 1, 1),
        ]
    )

    runner.run()

    assert runner.metrics.messages_delivered == 2
    assert runner.metrics.total_bytes_forwarded == 300


def test_delivery_receipt_reaches_only_nodes_that_learn_it(tmp_path) -> None:
    trace = tmp_path / "chain.csv"
    trace.write_text(
        "event_id,event_type,time,node_a,node_b,bandwidth_bps\n"
        "1,CONTACT_UP,0,node-A,node-B,8000\n"
        "2,CONTACT_DOWN,1,node-A,node-B,8000\n"
        "3,CONTACT_UP,2,node-B,node-C,8000\n"
        "4,CONTACT_DOWN,3,node-B,node-C,8000\n",
        encoding="utf-8",
    )
    runner = SimulationRunner(policy_name="epidemic")
    runner.schedule_contact_events(trace)
    runner.schedule_workload([WorkloadItem("m1", "node-A", "node-C", 0, 60, 100, 1, 1)])

    runner.run()

    assert runner.metrics.messages_delivered == 1
    # The delivering relay learns from the completion acknowledgement; the source never met
    # anyone who knew, so it still carries a stale copy.
    assert "m1" not in runner.node_buffers["node-B"]
    assert "m1" not in runner.node_buffers["node-C"]
    assert "m1" in runner.node_buffers["node-A"]
    assert set(runner.node_receipts["node-B"]) == {"m1"}
    assert set(runner.node_receipts["node-C"]) == {"m1"}
    assert not runner.node_receipts["node-A"]


def test_prophet_uses_advertised_peer_predictability(tmp_path) -> None:
    trace = tmp_path / "prophet.csv"
    trace.write_text(
        "event_id,event_type,time,node_a,node_b,bandwidth_bps\n"
        "1,CONTACT_UP,0,node-B,node-C,8000\n"
        "2,CONTACT_DOWN,1,node-B,node-C,8000\n"
        "3,CONTACT_UP,2,node-A,node-B,8000\n"
        "4,CONTACT_DOWN,3,node-A,node-B,8000\n"
        "5,CONTACT_UP,4,node-B,node-C,8000\n"
        "6,CONTACT_DOWN,5,node-B,node-C,8000\n",
        encoding="utf-8",
    )
    runner = SimulationRunner(policy_name="prophet")
    runner.schedule_contact_events(trace)
    runner.schedule_workload([WorkloadItem("m1", "node-A", "node-C", 2, 60, 100, 1, 1)])

    runner.run()

    assert runner.metrics.messages_delivered == 1
    assert runner.metrics.average_hop_count == 2
