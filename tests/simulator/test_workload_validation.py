"""Tests for workload payload-size validation."""

import pytest

from phoenix.simulator.workload import WorkloadItem, generate_workload


@pytest.mark.parametrize("payload_size", [-1, -1024])
def test_workload_item_rejects_negative_payload_size(payload_size: int) -> None:
    with pytest.raises(ValueError, match="Payload size must not be negative"):
        WorkloadItem(
            workload_id="test-message",
            source_id="node-A",
            destination_id="node-C",
            creation_time=0.0,
            ttl_seconds=60.0,
            payload_size=payload_size,
            priority=1,
            seed=42,
        )


def test_generator_rejects_negative_payload_size() -> None:
    with pytest.raises(ValueError, match="Payload size must not be negative"):
        generate_workload(
            nodes=["node-A", "node-C"],
            count=1,
            default_payload_size=-1,
        )


@pytest.mark.parametrize("payload_size", [0, 1024])
def test_generator_preserves_valid_payload_size(payload_size: int) -> None:
    workload = generate_workload(
        nodes=["node-A", "node-C"],
        count=3,
        default_payload_size=payload_size,
    )

    assert len(workload) == 3
    assert all(item.payload_size == payload_size for item in workload)
