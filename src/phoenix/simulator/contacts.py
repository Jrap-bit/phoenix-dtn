"""Contact trace loader and contact event data structures."""

import csv
import math
from dataclasses import dataclass
from enum import Enum
from pathlib import Path


class ContactEventType(str, Enum):
    CONTACT_UP = "CONTACT_UP"
    CONTACT_DOWN = "CONTACT_DOWN"


@dataclass(frozen=True)
class ContactEvent:
    event_id: str
    event_type: ContactEventType
    time: float
    node_a: str
    node_b: str
    bandwidth_bps: int

    def __post_init__(self) -> None:
        if not self.event_id.strip():
            raise ValueError("Event ID cannot be empty")
        if not math.isfinite(self.time) or self.time < 0:
            raise ValueError(f"Event time cannot be negative: {self.time}")
        if not self.node_a.strip() or not self.node_b.strip():
            raise ValueError("Contact node IDs cannot be empty")
        if self.event_type == ContactEventType.CONTACT_UP and (
            isinstance(self.bandwidth_bps, bool) or not isinstance(self.bandwidth_bps, int)
        ):
            raise TypeError("Bandwidth must be an integer number of bits per second.")
        if self.event_type == ContactEventType.CONTACT_UP and self.bandwidth_bps <= 0:
            raise ValueError(f"Bandwidth must be positive for CONTACT_UP: {self.bandwidth_bps}")
        if self.node_a == self.node_b:
            raise ValueError(f"Self-contact between same node not allowed: {self.node_a}")


def load_contact_trace(filepath: str | Path) -> list[ContactEvent]:
    """Loads and validates a contact trace CSV file.

    Returns a list of ContactEvents sorted deterministically by timestamp,
    then by event_id.
    """
    path = Path(filepath)
    if not path.exists():
        raise FileNotFoundError(f"Contact trace file not found: {path}")

    events: list[ContactEvent] = []
    event_ids: set[str] = set()
    with path.open(mode="r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        required_fields = {"event_id", "event_type", "time", "node_a", "node_b", "bandwidth_bps"}
        if not reader.fieldnames or not required_fields.issubset(set(reader.fieldnames)):
            raise ValueError(
                f"CSV missing required headers {required_fields}. Found: {reader.fieldnames}"
            )

        for row_num, row in enumerate(reader, start=2):
            try:
                event_type = ContactEventType(row["event_type"].strip())
                event = ContactEvent(
                    event_id=row["event_id"].strip(),
                    event_type=event_type,
                    time=float(row["time"]),
                    node_a=row["node_a"].strip(),
                    node_b=row["node_b"].strip(),
                    bandwidth_bps=int(row["bandwidth_bps"]),
                )
                if event.event_id in event_ids:
                    raise ValueError(f"Duplicate event_id: {event.event_id}")
                event_ids.add(event.event_id)
                events.append(event)
            except (KeyError, ValueError) as e:
                raise ValueError(f"Invalid contact event on row {row_num}: {e}") from e

    # Sort deterministically by timestamp, then by event_id
    events.sort(key=lambda ev: (ev.time, ev.event_id))
    return events
