"""Deterministic workload generator for message injection scenarios."""

import math
import random
from dataclasses import dataclass


@dataclass(frozen=True)
class WorkloadItem:
    workload_id: str
    source_id: str
    destination_id: str
    creation_time: float
    ttl_seconds: float
    payload_size: int
    priority: int  # 0=Low, 1=Normal, 2=High
    seed: int

    def __post_init__(self) -> None:
        if not self.workload_id.strip():
            raise ValueError("Workload ID cannot be empty")
        if not self.source_id.strip() or not self.destination_id.strip():
            raise ValueError("Source and destination IDs cannot be empty")
        if self.source_id == self.destination_id:
            raise ValueError(f"Source and destination cannot be identical: {self.source_id}")
        if not math.isfinite(self.creation_time) or self.creation_time < 0:
            raise ValueError(f"Creation time cannot be negative: {self.creation_time}")
        if not math.isfinite(self.ttl_seconds) or self.ttl_seconds <= 0:
            raise ValueError(f"TTL must be positive: {self.ttl_seconds}")
        if self.payload_size < 0:
            raise ValueError("Payload size must not be negative.")
        if self.priority not in (0, 1, 2):
            raise ValueError(f"Priority must be 0, 1, or 2. Found: {self.priority}")


def generate_workload(
    nodes: list[str],
    count: int,
    start_time: float = 0.0,
    end_time: float = 100.0,
    seed: int = 42,
    default_ttl: float = 3600.0,
    default_payload_size: int = 1024,
    default_priority: int = 1,
) -> list[WorkloadItem]:
    """Generates a deterministic set of message injection events.

    Uses fixed random seed for reproducible benchmark execution.
    """
    if len(nodes) < 2:
        raise ValueError("At least 2 nodes are required to generate a workload.")
    if count <= 0:
        raise ValueError("Message count must be greater than 0.")
    if start_time < 0 or end_time <= start_time:
        raise ValueError(f"Invalid time bounds: start={start_time}, end={end_time}")

    rng = random.Random(seed)
    items: list[WorkloadItem] = []

    for i in range(1, count + 1):
        src, dst = rng.sample(nodes, 2)
        creation_time = round(rng.uniform(start_time, end_time), 2)
        workload_id = f"msg-workload-{i:03d}"

        item = WorkloadItem(
            workload_id=workload_id,
            source_id=src,
            destination_id=dst,
            creation_time=creation_time,
            ttl_seconds=default_ttl,
            payload_size=default_payload_size,
            priority=default_priority,
            seed=seed,
        )
        items.append(item)

    # Sort deterministically by creation_time, then workload_id
    items.sort(key=lambda w: (w.creation_time, w.workload_id))
    return items
