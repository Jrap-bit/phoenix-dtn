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
# Admission-refusal reasons the engine emits on ``transfer_rejected`` events (engine.py).
REJECTION_REASONS = ("buffer_full", "duplicate", "exceeds_capacity", "receipt_known")
# A message deferred this many times and not delivered on time counts as starved (configurable).
DEFAULT_STARVATION_DEFERRALS = 5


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


def _phase_ratios(messages: list[dict], split_time: float) -> dict[str, Any]:
    """On-time ratios for messages created before versus at/after a contact-pattern change.

    Phases are assigned by creation time. A message created just before the change may still be
    carried after it; the phase states when the traffic was offered, not where it travelled.
    """
    row: dict[str, Any] = {}
    for phase, selected in (
        ("before_change", [m for m in messages if m["creation_time"] < split_time]),
        ("after_change", [m for m in messages if m["creation_time"] >= split_time]),
    ):
        for prefix, subset in (
            ("", selected),
            ("urgent_", [m for m in selected if m["priority"] == 2]),
            ("normal_", [m for m in selected if m["priority"] == 1]),
        ):
            on_time = sum(m["status"] == "delivered" and _is_on_time(m) for m in subset)
            row[f"{phase}_{prefix}offered"] = len(subset)
            row[f"{phase}_{prefix}on_time_ratio"] = _ratio(on_time, len(subset))
    return row


def run_outcomes(
    run: dict,
    *,
    split_time: float | None = None,
    starvation_deferrals: int = DEFAULT_STARVATION_DEFERRALS,
) -> dict[str, Any]:
    """Flat metric row for one policy run (one seed, one setting).

    ``run`` is the dictionary returned by ``phoenix.experiments.results.build_policy_result``.
    With ``split_time`` (e.g. the ``changing_contacts`` switch), before/after-change on-time
    ratios are added for RQ4.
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
    # Offline oracle diagnostics (never policy inputs). A delivery without even a relaxed
    # temporal path would be an engine bug, so this must always be 0. The reachable ratio is an
    # optimistic upper bound that ignores queues, buffers and control traffic.
    if messages and "relaxed_reachable" in messages[0]:
        row["delivered_without_relaxed_path"] = sum(not m["relaxed_reachable"] for m in delivered)
        row["relaxed_reachable_ratio"] = _ratio(
            sum(bool(m["relaxed_reachable"]) for m in messages), len(messages)
        )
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
    # ``transfers_rejected`` counts every refusal, including "receiver already has it"; split it
    # by the engine's structured reason so buffer pressure is not confused with duplicates.
    # Known engine admission-refusal reasons always appear (0 is a measured zero, not N/A).
    reasons: dict[str, int] = {reason: 0 for reason in REJECTION_REASONS}
    for event in run.get("events", ()):
        if event.get("type") == "transfer_rejected":
            reason = str(event.get("reason", "unknown"))
            reasons[reason] = reasons.get(reason, 0) + 1
    if run.get("events") is not None and sum(reasons.values()) != row["transfers_rejected"]:
        raise ValueError(
            f"{run['policy']}: {sum(reasons.values())} transfer_rejected events but the engine "
            f"summary counts {row['transfers_rejected']} rejected transfers."
        )
    if run.get("events") is not None:
        for reason in sorted(reasons):
            row[f"rejected_{reason}"] = reasons[reason]
    if run.get("events") is not None:
        row.update(_service_metrics(messages, run["events"], starvation_deferrals))
    if split_time is not None:
        row.update(_phase_ratios(messages, split_time))
    return row


def _service_metrics(
    messages: list[dict], events: list[dict], starvation_deferrals: int
) -> dict[str, Any]:
    """Class service shares, deferrals and a starvation indicator from structured events.

    * Service bytes: payload bytes of completed transfers (relay and final hops) per class;
      the share is over all classes. It measures local forwarding service, not delivery.
    * A deferral is one ``deferred`` entry on a ``transfer_started`` event: the policy selected
      the message and it was still sendable, but the link went to a higher-ranked message.
      A message can be deferred many times. ``deferrals_by_higher_priority`` counts deferrals
      where the message that got the link had a strictly higher priority.
    * Starved: an offered message deferred at least ``starvation_deferrals`` times that was not
      delivered on time. The ratio is over all offered messages of the class.

    Returns ``None`` values when the events carry no deferral information (older bundles).
    """
    starts = [e for e in events if e.get("type") == "transfer_started"]
    available = all("deferred" in e for e in starts)
    service: dict[str, float] = {name: 0.0 for name in PRIORITY_CLASSES.values()}
    deferrals: dict[str, int] = {name: 0 for name in PRIORITY_CLASSES.values()}
    by_higher: dict[str, int] = {name: 0 for name in PRIORITY_CLASSES.values()}
    per_message: dict[str, int] = {}
    for event in events:
        if event.get("type") == "transfer_completed":
            name = PRIORITY_CLASSES.get(int(event.get("priority", 1)))
            if name is not None:
                service[name] += float(event.get("bytes", 0))
    for event in starts:
        served = int(event.get("priority", 1))
        for message_id, priority in event.get("deferred", ()):
            name = PRIORITY_CLASSES.get(int(priority))
            if name is None:
                continue
            per_message[message_id] = per_message.get(message_id, 0) + 1
            deferrals[name] += 1
            if served > int(priority):
                by_higher[name] += 1
    total_service = sum(service.values())
    row: dict[str, Any] = {"starvation_threshold_deferrals": starvation_deferrals}
    for priority, name in PRIORITY_CLASSES.items():
        row[f"{name}_service_bytes"] = service[name]
        row[f"{name}_service_share"] = _ratio(service[name], total_service)
        offered = [m for m in messages if m["priority"] == priority]
        if not available:
            for metric in (
                "deferrals",
                "deferrals_by_higher_priority",
                "mean_deferrals",
                "p95_deferrals",
                "max_deferrals",
                "starved",
                "starved_ratio",
            ):
                row[f"{name}_{metric}"] = None
            continue
        counts = sorted(per_message.get(m["workload_id"], 0) for m in offered)
        starved = sum(
            per_message.get(m["workload_id"], 0) >= starvation_deferrals
            and not (m["status"] == "delivered" and _is_on_time(m))
            for m in offered
        )
        row[f"{name}_deferrals"] = deferrals[name]
        row[f"{name}_deferrals_by_higher_priority"] = by_higher[name]
        row[f"{name}_mean_deferrals"] = sum(counts) / len(counts) if counts else None
        row[f"{name}_p95_deferrals"] = percentile([float(c) for c in counts], 0.95)
        row[f"{name}_max_deferrals"] = counts[-1] if counts else None
        row[f"{name}_starved"] = starved
        row[f"{name}_starved_ratio"] = _ratio(starved, len(offered))
    return row
