"""Auditable run bundles and a self-contained, offline HTML report."""

import csv
import hashlib
import json
import platform
import subprocess
from dataclasses import asdict
from importlib.resources import files
from pathlib import Path
from typing import TYPE_CHECKING

from phoenix.simulator.diagnostics import contact_windows
from phoenix.simulator.engine import MODEL_VERSION, PHOENIX_VARIANTS
from phoenix.simulator.scenarios import PreparedScenario
from phoenix.simulator.workload import WORKLOAD_FIELDS, WorkloadItem

if TYPE_CHECKING:
    from phoenix.simulator.runner import SimulationRunner


def model_limitations(resources: dict) -> list[str]:
    """Limitations for this bundle's actual resource configuration, not a fixed default."""
    control = resources["control"]
    capacity = resources["buffer_capacity_bytes"]
    buffers = (
        "Simulator buffers are unlimited in this run; it does not measure buffer congestion."
        if capacity is None and not resources["node_buffer_capacities"]
        else f"Buffers hold {capacity} payload bytes per node"
        + (" (with per-node overrides)" if resources["node_buffer_capacities"] else "")
        + "; metadata is not counted. "
        + (
            "Shared buffer rule: evict strictly lower-priority copies (lowest priority, then "
            "soonest expiry) for policies without their own rule."
            if resources.get("buffer_policy") == "evict_lower_priority"
            else "Policies without their own rule reject incoming copies when full."
        )
    )
    if control["name"] == "free":
        signaling = (
            "Control exchanges are free and instantaneous in this run (diagnostic setting): "
            "inventory, receipt and estimate signaling uses no link time."
        )
    else:
        signaling = (
            "Control exchanges charge declared synthetic sizes, not measured framing "
            f"({control['name']}: {control['encoding'].replace('_', ' ')}). "
            "Offer refusals are not charged."
        )
    return [
        "This is a contact-trace simulation, not a physical-device or wireless-radio test.",
        "Sends serialize on independent half-duplex links; this is not a shared-radio contention model.",
        buffers,
        "Receipts travel only in contact-start control exchanges and the delivering hop's acknowledgement; nodes are not re-informed of changes during an open contact.",
        signaling,
        "One seeded workload has no confidence interval. PRoPHET state starts fresh in every policy run.",
    ]


def build_policy_result(
    runner: SimulationRunner,
    workload: tuple[WorkloadItem, ...] | list[WorkloadItem],
    arrivals: dict[str, float | None],
) -> dict:
    """Derive per-message outcomes from structured observations, without parsing log text."""
    delivered = {}
    paths = {}
    transmissions = {}
    for event in runner.events:
        message_id = event.get("message_id")
        if event["type"] == "created":
            paths[(message_id, event["source"])] = [event["source"]]
        elif event["type"] == "transfer_completed":
            paths[(message_id, event["target"])] = [
                *paths.get((message_id, event["source"]), [event["source"]]),
                event["target"],
            ]
            transmissions[message_id] = transmissions.get(message_id, 0) + 1
        elif event["type"] == "delivered":
            delivered[message_id] = {**event, "path": paths.get((message_id, event["target"]), [])}
    messages = []
    for item in workload:
        receipt = delivered.get(item.workload_id)
        expired = item.workload_id in runner.expired_message_ids
        rejected = item.workload_id in runner.source_rejected_message_ids
        messages.append(
            {
                **asdict(item),
                "expires_at": float(runner.message_expiries[item.workload_id]),
                "status": "delivered"
                if receipt
                else "source_rejected"
                if rejected
                else "expired"
                if expired
                else "pending",
                "delivered_at": receipt["time"] if receipt else None,
                "delay": receipt["delay"] if receipt else None,
                "hops": receipt["hops"] if receipt else None,
                "path": receipt["path"] if receipt else [],
                "transmissions": transmissions.get(item.workload_id, 0),
                "relaxed_earliest_arrival": arrivals[item.workload_id],
                "relaxed_reachable": arrivals[item.workload_id] is not None,
            }
        )
    summary = runner.metrics.summary()
    # Keep the legacy metrics API compatible; undefined values in new artifacts use JSON null / N/A.
    if not summary["messages_delivered"]:
        for name in ("average_delay", "average_hop_count", "overhead_ratio"):
            summary[name] = None
    summary["messages_pending"] = sum(m["status"] == "pending" for m in messages)
    summary["delay_sample_count"] = len(delivered)
    summary["created_by_priority"] = dict(runner.metrics.created_by_priority)
    # Preserve measurement precision in new artifacts; the UI owns rounding.
    if runner.metrics.messages_created:
        summary["delivery_ratio"] = (
            runner.metrics.messages_delivered / runner.metrics.messages_created
        )
    if runner.metrics.delays:
        summary["average_delay"] = sum(runner.metrics.delays) / len(runner.metrics.delays)
        summary["average_hop_count"] = sum(runner.metrics.hop_counts) / len(
            runner.metrics.hop_counts
        )
        summary["overhead_ratio"] = (
            runner.metrics.total_transmissions - runner.metrics.messages_delivered
        ) / runner.metrics.messages_delivered
    return {
        "policy": runner.policy_name,
        "summary": summary,
        "messages": messages,
        "events": list(runner.events),
        "transfer_model": {
            "version": MODEL_VERSION,
            "duplex": "half",
            "concurrency": "independent_contact_pairs",
            "partial_transfer_resume": False,
            "fixed_overhead_bytes": runner.transfer_engine.overhead_bytes,
            "time_arithmetic": "exact_rational_internal_float_exports",
            "completion_at_contact_down": "allowed",
            "completion_at_expiry": "rejected",
            "horizon": "finalizes_and_aborts_partial_attempts",
            "aborted_byte_accounting": "whole_serialized_bits_including_fixed_overhead",
            "resources": runner.resource_configuration(),
        },
    }


def git_state() -> tuple[str | None, bool | None]:
    """Current revision and dirty flag; a HEAD hash alone does not identify uncommitted code."""
    try:
        revision = subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        dirty = bool(
            subprocess.check_output(
                ["git", "status", "--porcelain"],
                stderr=subprocess.DEVNULL,
                text=True,
            ).strip()
        )
    except OSError, subprocess.CalledProcessError:
        return None, None
    return revision, dirty


def input_hashes(scenario: PreparedScenario) -> tuple[str, str]:
    """SHA-256 of the exact contact and workload inputs, as exported in every bundle."""
    contacts = [
        {**asdict(event), "event_type": event.event_type.value} for event in scenario.contacts
    ]
    workload = [asdict(item) for item in scenario.workload]
    return (
        hashlib.sha256(json.dumps(contacts, sort_keys=True).encode()).hexdigest(),
        hashlib.sha256(json.dumps(workload, sort_keys=True).encode()).hexdigest(),
    )


def _write_csv(path: Path, rows: list[dict], fieldnames: list[str] | tuple[str, ...]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    key: json.dumps(value) if isinstance(value, (dict, list)) else value
                    for key, value in row.items()
                }
            )


def export_bundle(
    output_dir: Path,
    scenario: PreparedScenario,
    end_time: float,
    diagnostics: list[dict],
    runs: list[dict],
) -> Path:
    """Write all observed values plus exact replay inputs; HTML never fetches adjacent files."""
    output_dir.mkdir(parents=True, exist_ok=True)
    contacts = [
        {**asdict(event), "event_type": event.event_type.value} for event in scenario.contacts
    ]
    workload = [asdict(item) for item in scenario.workload]
    contact_hash, workload_hash = input_hashes(scenario)
    revision, dirty = git_state()
    config = {
        "schema_version": 3,
        "scenario": scenario.name,
        "title": scenario.title,
        "description": scenario.description,
        "seed": scenario.seed,
        "seed_source": "explicit_workload_rows" if scenario.seed is None else "workload_generator",
        "workload_row_seeds": sorted({item.seed for item in scenario.workload}),
        "end_time": end_time,
        "python_version": platform.python_version(),
        "git_revision": revision,
        "git_dirty": dirty,
        "contacts_sha256": contact_hash,
        "workload_sha256": workload_hash,
        "policies": [run["policy"] for run in runs],
        "model": MODEL_VERSION,
        "transfer_model": runs[0]["transfer_model"],
        "limitations": model_limitations(runs[0]["transfer_model"]["resources"]),
        "policy_configuration": {
            "spray_wait": {"initial_tokens": 4},
            "prophet": {"p_init": 0.75, "beta": 0.25, "gamma": 0.98, "aging_interval_seconds": 1.0},
            # Exact Phoenix parameters for every variant in this bundle (method: phoenix-method.md).
            **{
                run["policy"]: asdict(PHOENIX_VARIANTS[key])
                for run in runs
                if (key := run["policy"].lower().replace("-", "_")) in PHOENIX_VARIANTS
            },
        },
    }
    windows = [asdict(window) for window in contact_windows(scenario.contacts)]
    nodes = sorted(
        {node for event in scenario.contacts for node in (event.node_a, event.node_b)}
        | {node for item in scenario.workload for node in (item.source_id, item.destination_id)}
    )
    data = {
        "configuration": config,
        "nodes": nodes,
        "contacts": windows,
        "diagnostics": diagnostics,
        "runs": runs,
    }
    serialized = json.dumps(data, indent=2, allow_nan=False)
    (output_dir / "results.json").write_text(serialized + "\n", encoding="utf-8")
    (output_dir / "configuration.json").write_text(
        json.dumps(config, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    _write_csv(
        output_dir / "contacts.csv",
        contacts,
        ["event_id", "event_type", "time", "node_a", "node_b", "bandwidth_bps"],
    )
    _write_csv(output_dir / "workload.csv", workload, WORKLOAD_FIELDS)
    summaries = [{"policy": run["policy"], **run["summary"]} for run in runs]
    _write_csv(output_dir / "summary.csv", summaries, list(summaries[0]))
    messages = [{"policy": run["policy"], **message} for run in runs for message in run["messages"]]
    _write_csv(output_dir / "messages.csv", messages, list(messages[0]))
    with (output_dir / "events.jsonl").open("w", encoding="utf-8") as handle:
        for run in runs:
            for event in run["events"]:
                handle.write(json.dumps({"policy": run["policy"], **event}, allow_nan=False) + "\n")
    template = (
        files("phoenix.experiments").joinpath("templates/report.html").read_text(encoding="utf-8")
    )
    # JSON is embedded as data, never HTML. Escape script terminators even inside arbitrary node IDs.
    embedded = serialized.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
    report = output_dir / "report.html"
    report.write_text(template.replace("__PHOENIX_DATA__", embedded), encoding="utf-8")
    return report
