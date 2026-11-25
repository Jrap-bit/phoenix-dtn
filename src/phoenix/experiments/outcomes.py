"""Per-class outcome metrics derived from one policy run's exported per-message records.

Every value here is computed from the same ``messages`` and ``summary`` records written to a run
bundle (``messages.csv`` / ``summary.csv``), so it can be reconciled with raw artifacts.

Definitions (see ``docs/evaluation-metrics.md``):

* Offered messages of a class are all workload items of that priority, including ones the source
  rejected and ones no policy could ever deliver. They are the denominator of every ratio.
* On-time delivery means the first logical delivery happened strictly before ``expires_at``
  (TTL is the deadline for Milestone 2). The engine rejects completion at expiry, so
  ``late_deliveries`` is a sanity counter that should always be 0.
* Delay statistics are conditional on delivery and carry their sample count.
* Undefined values (an empty class, delay with no deliveries, bytes per delivery with no
  deliveries) are ``None``, never 0.
"""

import math
from typing import Any

PRIORITY_CLASSES: dict[int, str] = {0: "low", 1: "normal", 2: "urgent"}


def percentile(sorted_values: list[float], fraction: float) -> float | None:
    """Linear-interpolation percentile (the common "type 7" definition); None when empty."""
    if not sorted_values:
        return None
    if not 0.0 <= fraction <= 1.0:
        raise ValueError("Percentile fraction must be within [0, 1].")
    position = (len(sorted_values) - 1) * fraction
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return float(sorted_values[lower])
    weight = position - lower
    return float(sorted_values[lower] * (1 - weight) + sorted_values[upper] * weight)


def _ratio(numerator: float, denominator: float) -> float | None:
    return None if denominator == 0 else numerator / denominator


def _delay_stats(prefix: str, delays: list[float]) -> dict[str, Any]:
    ordered = sorted(delays)
    return {
        f"{prefix}delay_n": len(ordered),
        f"{prefix}delay_mean": sum(ordered) / len(ordered) if ordered else None,
        f"{prefix}delay_median": percentile(ordered, 0.5),
        f"{prefix}delay_p95": percentile(ordered, 0.95),
    }


def _message_counts(prefix: str, messages: list[dict]) -> dict[str, Any]:
    offered = len(messages)
    on_time = [m for m in messages if m["status"] == "delivered" and _is_on_time(m)]
    row: dict[str, Any] = {
        f"{prefix}offered": offered,
        f"{prefix}on_time": len(on_time),
        f"{prefix}on_time_ratio": _ratio(len(on_time), offered),
        f"{prefix}expired": sum(m["status"] == "expired" for m in messages),
        f"{prefix}pending": sum(m["status"] == "pending" for m in messages),
        f"{prefix}source_rejected": sum(m["status"] == "source_rejected" for m in messages),
    }
    row.update(_delay_stats(prefix, [float(m["delay"]) for m in on_time]))
    return row


def _is_on_time(message: dict) -> bool:
    return message["delivered_at"] is not None and message["delivered_at"] < message["expires_at"]


def run_outcomes(run: dict) -> dict[str, Any]:
    """Flat metric row for one policy run (one seed, one setting).

    ``run`` is the dictionary returned by ``phoenix.experiments.results.build_policy_result``.
    Raises ``ValueError`` if the per-message records disagree with the engine summary, so an
    accounting inconsistency surfaces as a recorded failure rather than a silent number.
    """
    messages: list[dict] = run["messages"]
    summary: dict = run["summary"]
    delivered = [m for m in messages if m["status"] == "delivered"]
    if len(delivered) != summary["messages_delivered"]:
        raise ValueError(
            f"{run['policy']}: {len(delivered)} delivered message records but the engine summary "
            f"counts {summary['messages_delivered']} deliveries."
        )
    if len(messages) != summary["messages_created"]:
        raise ValueError(
            f"{run['policy']}: {len(messages)} offered message records but the engine summary "
            f"counts {summary['messages_created']} created messages."
        )

    row: dict[str, Any] = _message_counts("", messages)
    row["late_deliveries"] = sum(not _is_on_time(m) for m in delivered)
    for priority, name in PRIORITY_CLASSES.items():
        row.update(_message_counts(f"{name}_", [m for m in messages if m["priority"] == priority]))

    payload_bytes = float(summary["total_wire_bytes"])
    control_bytes = float(summary["control_wire_bytes"])
    wasted_bytes = float(summary["wasted_wire_bytes"]) + float(summary["wasted_control_bytes"])
    delivered_count = row["on_time"]
    row.update(
        {
            "payload_wire_bytes": payload_bytes,
            "control_wire_bytes": control_bytes,
            "wasted_wire_bytes": wasted_bytes,
            "total_wire_bytes": payload_bytes + control_bytes,
            "bytes_per_delivery": _ratio(payload_bytes + control_bytes, delivered_count),
            "payload_bytes_per_delivery": _ratio(payload_bytes, delivered_count),
            "control_bytes_per_delivery": _ratio(control_bytes, delivered_count),
            "transfers_attempted": summary["attempted_transmissions"],
            "transfers_completed": summary["total_transmissions"],
            "transfers_aborted": summary["aborted_transmissions"],
            "transfers_rejected": summary["rejected_transfers"],
            "transfers_redundant": summary["redundant_transmissions"],
            "evictions": summary["evictions"],
            "peak_buffer_bytes": summary["peak_buffer_bytes"],
        }
    )
    return row
