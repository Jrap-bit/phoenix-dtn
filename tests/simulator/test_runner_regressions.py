"""Regression tests for simulator capacity and event ordering."""

import heapq

import pytest

from phoenix.simulator.runner import (
    ActiveContact,
    SimulationEvent,
    SimulationRunner,
)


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
