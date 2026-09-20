"""Unit tests for SimulationRunner and ActiveContact capacity accounting."""

from phoenix.simulator.runner import ActiveContact, SimulationRunner
from phoenix.simulator.workload import WorkloadItem


def test_active_contact_capacity() -> None:
    contact = ActiveContact(
        node_a="node-A",
        node_b="node-B",
        start_time=0.0,
        bandwidth_bps=1_000_000,  # 1 Mbps = 125,000 bytes/sec
    )
    # At t = 10.0 seconds, max transfer bytes = 1,250,000 bytes
    assert contact.max_transfer_bytes(10.0) == 1_250_000
    assert contact.remaining_bytes(10.0) == 1_250_000

    # Consume 500,000 bytes
    assert contact.consume_bytes(500_000, 10.0) is True
    assert contact.bytes_transferred == 500_000
    assert contact.remaining_bytes(10.0) == 750_000

    # Over-consuming fails
    assert contact.consume_bytes(1_000_000, 10.0) is False
    assert contact.bytes_transferred == 500_000


def test_runner_replay_and_capacity(tmp_path) -> None:
    runner = SimulationRunner()

    # Schedule trace events
    runner.schedule_contact_events("scenarios/three_node_chain.csv")

    # Schedule a workload item
    workload = [
        WorkloadItem(
            workload_id="msg-001",
            source_id="node-A",
            destination_id="node-C",
            creation_time=2.0,
            ttl_seconds=3600.0,
            payload_size=1024,
            priority=1,
            seed=42,
        )
    ]
    runner.schedule_workload(workload)

    metrics = runner.run()
    assert metrics.messages_created == 1
    assert len(runner.event_log) == 5  # 4 contact events + 1 message creation
    assert "node-A <-> node-B" in runner.event_log[0]


def test_runner_reset() -> None:
    runner = SimulationRunner()
    runner.schedule_contact_events("scenarios/three_node_chain.csv")
    runner.run()

    assert len(runner.event_log) > 0
    runner.reset()

    assert len(runner.event_queue) == 0
    assert len(runner.active_contacts) == 0
    assert len(runner.event_log) == 0
    assert runner.current_time == 0.0
    assert runner.metrics.messages_created == 0
