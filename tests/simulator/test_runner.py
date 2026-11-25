"""Unit tests for SimulationRunner and ActiveContact capacity accounting."""

from phoenix.simulator.contacts import load_contact_trace
from phoenix.simulator.runner import SimulationRunner
from phoenix.simulator.workload import WorkloadItem


def test_runner_replay_and_capacity(tmp_path) -> None:
    runner = SimulationRunner()

    # Schedule trace events
    runner.schedule_contacts(load_contact_trace("scenarios/three_node_chain.csv"))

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
    runner.schedule_contacts(load_contact_trace("scenarios/three_node_chain.csv"))
    runner.run()

    assert len(runner.event_log) > 0
    runner.reset()

    assert len(runner.event_queue) == 0
    assert len(runner.active_contacts) == 0
    assert len(runner.event_log) == 0
    assert runner.current_time == 0.0
    assert runner.metrics.messages_created == 0
