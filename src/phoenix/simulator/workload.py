"""Deterministic workload generator for message injection scenarios."""

import csv
import math
import random
from dataclasses import dataclass
from pathlib import Path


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
        if isinstance(self.payload_size, bool) or not isinstance(self.payload_size, int):
            raise TypeError("Payload size must be an integer number of bytes.")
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


WORKLOAD_FIELDS = (
    "workload_id",
    "source_id",
    "destination_id",
    "creation_time",
    "ttl_seconds",
    "payload_size",
    "priority",
    "seed",
)


def load_workload(filepath: str | Path) -> list[WorkloadItem]:
    """Read explicit injection events, independently of the contact schedule."""
    items = []
    seen = set()
    with Path(filepath).open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or not set(WORKLOAD_FIELDS).issubset(reader.fieldnames):
            raise ValueError(f"Workload CSV requires columns: {', '.join(WORKLOAD_FIELDS)}")
        for row_number, row in enumerate(reader, start=2):
            try:
                item = WorkloadItem(
                    workload_id=row["workload_id"].strip(),
                    source_id=row["source_id"].strip(),
                    destination_id=row["destination_id"].strip(),
                    creation_time=float(row["creation_time"]),
                    ttl_seconds=float(row["ttl_seconds"]),
                    payload_size=int(row["payload_size"]),
                    priority=int(row["priority"]),
                    seed=int(row["seed"]),
                )
                if item.workload_id in seen:
                    raise ValueError(f"Duplicate workload_id: {item.workload_id}")
                seen.add(item.workload_id)
                items.append(item)
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"Invalid workload row {row_number}: {exc}") from exc
    if not items:
        raise ValueError("Workload must contain at least one message.")
    return sorted(items, key=lambda item: (item.creation_time, item.workload_id))
