"""Experiment metrics collection and performance analysis."""

import csv
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class MetricsCollector:
    """Tracks DTN routing performance metrics during simulation runs."""

    messages_created: int = 0
    messages_delivered: int = 0
    messages_expired: int = 0
    messages_dropped: int = 0

    total_transmissions: int = 0
    duplicate_transmissions: int = 0
    total_bytes_forwarded: int = 0
    attempted_transmissions: int = 0
    aborted_transmissions: int = 0
    wire_bits_sent: int = 0
    wasted_wire_bits: int = 0

    # Resource model (stage 2). Payload wire counters above exclude control traffic.
    rejected_transfers: int = 0
    redundant_transmissions: int = 0
    evictions: int = 0
    source_rejections: int = 0
    receipts_learned: int = 0
    control_exchanges_completed: int = 0
    control_exchanges_aborted: int = 0
    control_wire_bits: int = 0
    wasted_control_bits: int = 0
    peak_buffer_bytes: int = 0

    delays: list[float] = field(default_factory=list)
    hop_counts: list[int] = field(default_factory=list)

    delivered_by_priority: dict[int, int] = field(default_factory=lambda: {0: 0, 1: 0, 2: 0})
    source_rejected_by_priority: dict[int, int] = field(default_factory=lambda: {0: 0, 1: 0, 2: 0})
    created_by_priority: dict[int, int] = field(default_factory=lambda: {0: 0, 1: 0, 2: 0})

    def record_created(self, message_id: str, priority: int = 1) -> None:
        self.messages_created += 1
        self.created_by_priority[priority] = self.created_by_priority.get(priority, 0) + 1

    def record_forwarded(
        self,
        message_id: str,
        bytes_sent: int,
        is_duplicate: bool = False,
        *,
        wire_bits: int | None = None,
    ) -> None:
        self.total_transmissions += 1
        self.total_bytes_forwarded += bytes_sent
        self.wire_bits_sent += bytes_sent * 8 if wire_bits is None else wire_bits
        if is_duplicate:
            self.duplicate_transmissions += 1

    def record_transfer_started(self) -> None:
        self.attempted_transmissions += 1

    def record_transfer_aborted(self, wire_bits: int) -> None:
        self.aborted_transmissions += 1
        self.wire_bits_sent += wire_bits
        self.wasted_wire_bits += wire_bits

    def record_transfer_rejected(self) -> None:
        self.rejected_transfers += 1

    def record_redundant(self) -> None:
        self.redundant_transmissions += 1

    def record_eviction(self) -> None:
        self.evictions += 1

    def record_source_rejected(self, priority: int = 1) -> None:
        self.source_rejections += 1
        self.source_rejected_by_priority[priority] = (
            self.source_rejected_by_priority.get(priority, 0) + 1
        )

    def record_receipt_learned(self) -> None:
        self.receipts_learned += 1

    def record_control_completed(self, wire_bits: int) -> None:
        self.control_exchanges_completed += 1
        self.control_wire_bits += wire_bits

    def record_control_aborted(self, wire_bits: int) -> None:
        self.control_exchanges_aborted += 1
        self.control_wire_bits += wire_bits
        self.wasted_control_bits += wire_bits

    def record_buffer_peak(self, used_bytes: int) -> None:
        self.peak_buffer_bytes = max(self.peak_buffer_bytes, used_bytes)

    def record_delivered(self, message_id: str, delay: float, hops: int, priority: int = 1) -> None:
        self.messages_delivered += 1
        self.delays.append(delay)
        self.hop_counts.append(hops)
        self.delivered_by_priority[priority] = self.delivered_by_priority.get(priority, 0) + 1

    def record_expired(self, message_id: str) -> None:
        self.messages_expired += 1

    def record_dropped(self, message_id: str) -> None:
        self.messages_dropped += 1

    @property
    def delivery_ratio(self) -> float:
        if self.messages_created == 0:
            return 0.0
        return round(self.messages_delivered / self.messages_created, 4)

    @property
    def average_delay(self) -> float:
        if not self.delays:
            return 0.0
        return round(sum(self.delays) / len(self.delays), 4)

    @property
    def average_hop_count(self) -> float:
        if not self.hop_counts:
            return 0.0
        return round(sum(self.hop_counts) / len(self.hop_counts), 2)

    @property
    def overhead_ratio(self) -> float:
        """Overhead ratio = (Total Transmissions - Delivered Messages) / Delivered Messages."""
        if self.messages_delivered == 0:
            return 0.0
        return round(
            (self.total_transmissions - self.messages_delivered) / self.messages_delivered, 4
        )

    def summary(self) -> dict[str, Any]:
        return {
            "messages_created": self.messages_created,
            "messages_delivered": self.messages_delivered,
            "messages_expired": self.messages_expired,
            "messages_dropped": self.messages_dropped,
            "delivery_ratio": self.delivery_ratio,
            "average_delay": self.average_delay,
            "average_hop_count": self.average_hop_count,
            "total_transmissions": self.total_transmissions,
            "duplicate_transmissions": self.duplicate_transmissions,
            "total_bytes_forwarded": self.total_bytes_forwarded,
            "attempted_transmissions": self.attempted_transmissions,
            "aborted_transmissions": self.aborted_transmissions,
            "total_wire_bytes": self.wire_bits_sent / 8,
            "wasted_wire_bytes": self.wasted_wire_bits / 8,
            "overhead_ratio": self.overhead_ratio,
            "delivered_by_priority": dict(self.delivered_by_priority),
            "rejected_transfers": self.rejected_transfers,
            "redundant_transmissions": self.redundant_transmissions,
            "evictions": self.evictions,
            "source_rejections": self.source_rejections,
            "source_rejected_by_priority": dict(self.source_rejected_by_priority),
            "receipts_learned": self.receipts_learned,
            "control_exchanges_completed": self.control_exchanges_completed,
            "control_exchanges_aborted": self.control_exchanges_aborted,
            "control_wire_bytes": self.control_wire_bits / 8,
            "wasted_control_bytes": self.wasted_control_bits / 8,
            "peak_buffer_bytes": self.peak_buffer_bytes,
        }

    def export_summary_csv(self, filepath: str | Path) -> None:
        path = Path(filepath)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = self.summary()
        # Flatten dictionary for simple CSV representation
        flattened = {k: str(v) for k, v in data.items()}
        with path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(flattened.keys()))
            writer.writeheader()
            writer.writerow(flattened)
