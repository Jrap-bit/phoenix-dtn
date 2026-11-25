"""Contact-trace CLI and compatible public exports for the simulation engine."""

import argparse
import math
import sys
from pathlib import Path
from typing import Any

from phoenix.simulator.buffers import BUFFER_POLICIES
from phoenix.simulator.contacts import load_contact_trace
from phoenix.simulator.control import CONTROL_MODELS, ControlModel
from phoenix.simulator.engine import (
    SimulationEvent,
    SimulationReceipt,
    SimulationRunner,
    create_routing_policy,
)
from phoenix.simulator.transfers import ActiveContact
from phoenix.simulator.workload import generate_workload, load_workload

__all__ = [
    "ActiveContact",
    "ControlModel",
    "SimulationEvent",
    "SimulationReceipt",
    "SimulationRunner",
    "create_routing_policy",
    "main",
    "run_comparative_benchmark",
]


def run_comparative_benchmark(
    trace_path: str | Path,
    policies: list[str] | None = None,
    workload_count: int = 5,
    seed: int = 42,
    *,
    transfer_overhead_bytes: int = 0,
    buffer_capacity_bytes: int | None = None,
    control_model: ControlModel | None = None,
    buffer_policy: str = "reject",
) -> list[dict[str, Any]]:
    """Runs the exact same trace and workload across multiple routing policies."""
    policies = policies or ["direct", "epidemic", "spray_wait", "prophet"]
    contacts = load_contact_trace(trace_path)
    nodes = sorted({node for event in contacts for node in (event.node_a, event.node_b)})
    results = []

    for pol in policies:
        runner = SimulationRunner(
            policy_name=pol,
            transfer_overhead_bytes=transfer_overhead_bytes,
            buffer_capacity_bytes=buffer_capacity_bytes,
            control_model=control_model,
            buffer_policy=buffer_policy,
        )
        runner.schedule_contacts(contacts)
        workload = generate_workload(nodes=nodes, count=workload_count, seed=seed)
        runner.schedule_workload(workload)
        metrics = runner.run()

        summary = metrics.summary()
        summary["policy"] = pol
        results.append(summary)

    return results


def main(args: list[str] | None = None) -> int:
    from phoenix.experiments.results import build_policy_result, export_bundle
    from phoenix.simulator.diagnostics import diagnose
    from phoenix.simulator.scenarios import (
        SCENARIOS,
        PreparedScenario,
        WorkloadOptions,
        build_scenario,
    )

    parser = argparse.ArgumentParser(description="Phoenix DTN Contact Trace Emulator CLI")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--trace", help="Path to a CSV contact trace")
    source.add_argument("--scenario", choices=SCENARIOS, help="Built-in multi-node experiment")
    parser.add_argument("--list-scenarios", action="store_true", help="List built-in experiments")
    parser.add_argument("--workload", help="Explicit message-injection CSV; use with --trace")
    parser.add_argument("--end-time", type=float, help="Explicit simulation horizon, in seconds")
    parser.add_argument(
        "--transfer-overhead-bytes",
        type=int,
        default=0,
        help="Fixed extra bytes serialized per attempt (default: 0; not measured wire framing)",
    )
    parser.add_argument(
        "--buffer-bytes",
        type=int,
        default=None,
        help="Per-node payload buffer capacity in bytes (default: unlimited)",
    )
    parser.add_argument(
        "--buffer-policy",
        choices=list(BUFFER_POLICIES),
        default="reject",
        help=(
            "Shared rule when a full buffer receives a copy, for policies without their own: "
            "reject (default, faithful baselines) or evict_lower_priority (matched comparisons)"
        ),
    )
    parser.add_argument(
        "--control-model",
        choices=sorted(CONTROL_MODELS),
        default="compact",
        help=(
            "Contact-start control exchange cost: compact (default, delta-encoded per peer), "
            "full (complete summary every contact) or free (diagnostic, zero cost)"
        ),
    )
    parser.add_argument(
        "--diagnostics", action="store_true", help="Print offline trace diagnostics"
    )
    parser.add_argument(
        "--output-dir", type=Path, help="Export offline report and raw run artifacts"
    )
    parser.add_argument(
        "--policy",
        type=str,
        default="epidemic",
        help="Policy, comma-separated list, @config.json, or all (the four classic baselines); "
        "label=name:key=value sets parameters, e.g. ud=utility_drop:urgent_weight=2",
    )
    parser.add_argument(
        "--workload-count",
        type=int,
        help="Message count (default: scenario setting, or 5 for a trace)",
    )
    parser.add_argument(
        "--seed", type=int, default=42, help="Fixed random seed for deterministic workload"
    )
    parser.add_argument(
        "--urgent-share",
        type=float,
        default=None,
        help="Scenario urgent-traffic fraction (default: 2:5:3 low:normal:urgent mix)",
    )
    parser.add_argument(
        "--burst-count", type=int, default=0, help="Scenario: extra urgent burst messages"
    )
    parser.add_argument("--burst-start", type=float, default=300.0, help="Burst start (s)")
    parser.add_argument("--burst-duration", type=float, default=30.0, help="Burst length (s)")
    parser.add_argument(
        "--change-time",
        type=float,
        default=None,
        help="changing_contacts: time the contact pattern switches (default 450 s)",
    )
    parser.add_argument(
        "--output-csv", type=str, default=None, help="Path to export CSV metrics summary"
    )
    parser.add_argument(
        "--output-plot", type=str, default=None, help="Path to export PNG performance plot"
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="Print detailed event log to console"
    )

    parsed_args = parser.parse_args(args)
    if parsed_args.transfer_overhead_bytes < 0:
        parser.error("--transfer-overhead-bytes must be non-negative")
    if parsed_args.buffer_bytes is not None and parsed_args.buffer_bytes < 0:
        parser.error("--buffer-bytes must be non-negative")
    if parsed_args.list_scenarios:
        for name, info in SCENARIOS.items():
            print(f"{name}: {info.description}")
        return 0
    if parsed_args.workload and (parsed_args.scenario or parsed_args.workload_count is not None):
        parser.error("--workload cannot be combined with --scenario or --workload-count")
    workload_knobs = (
        parsed_args.urgent_share is not None
        or parsed_args.burst_count
        or parsed_args.change_time is not None
    )
    if workload_knobs and not parsed_args.scenario:
        parser.error("--urgent-share, --burst-* and --change-time require --scenario")
    try:
        if parsed_args.scenario:
            scenario = build_scenario(
                parsed_args.scenario,
                seed=parsed_args.seed,
                count=parsed_args.workload_count,
                options=WorkloadOptions(
                    urgent_share=parsed_args.urgent_share,
                    burst_count=parsed_args.burst_count,
                    burst_start=parsed_args.burst_start,
                    burst_duration=parsed_args.burst_duration,
                ),
                change_time=parsed_args.change_time,
            )
        else:
            trace_path = parsed_args.trace or "scenarios/three_node_chain.csv"
            contacts = load_contact_trace(trace_path)
            nodes = sorted({node for event in contacts for node in (event.node_a, event.node_b)})
            workload = (
                load_workload(parsed_args.workload)
                if parsed_args.workload
                else generate_workload(
                    nodes,
                    parsed_args.workload_count if parsed_args.workload_count is not None else 5,
                    seed=parsed_args.seed,
                )
            )
            end_time = max(
                [
                    0.0,
                    *(event.time for event in contacts),
                    *(item.creation_time for item in workload),
                ]
            )
            scenario = PreparedScenario(
                Path(trace_path).stem,
                Path(trace_path).stem,
                "User-supplied contact trace and message workload.",
                tuple(contacts),
                tuple(workload),
                end_time,
                None if parsed_args.workload else parsed_args.seed,
            )
        end_time = scenario.end_time if parsed_args.end_time is None else parsed_args.end_time
        latest_creation = max((w.creation_time for w in scenario.workload), default=0.0)
        if not math.isfinite(end_time) or end_time < latest_creation:
            raise ValueError("--end-time must be finite and cover all message creation times")
        from phoenix.experiments.evaluate import read_policy_entries, split_label

        labelled = [split_label(entry) for entry in read_policy_entries(parsed_args.policy)]
        if not labelled:
            raise ValueError("--policy needs at least one policy name")
        if len({label for label, _ in labelled}) != len(labelled):
            raise ValueError("--policy lists a policy twice")
        for _, spec in labelled:
            create_routing_policy(spec)
        findings, arrivals = diagnose(scenario.contacts, scenario.workload, end_time)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))

    runs = []
    for label, policy in labelled:
        runner = SimulationRunner(
            policy_name=policy,
            transfer_overhead_bytes=parsed_args.transfer_overhead_bytes,
            buffer_capacity_bytes=parsed_args.buffer_bytes,
            control_model=CONTROL_MODELS[parsed_args.control_model],
            buffer_policy=parsed_args.buffer_policy,
        )
        runner.schedule_contacts(scenario.contacts)
        runner.schedule_workload(list(scenario.workload))
        runner.run(until=end_time)
        result = build_policy_result(runner, scenario.workload, arrivals)
        result["policy"], result["policy_spec"] = label, policy
        runs.append(result)
        if parsed_args.verbose:
            print(f"\n--- Simulation Event Timeline ({policy}) ---")
            for line in runner.event_log:
                print(line)

    from phoenix.experiments.plots import generate_summary_table

    df = generate_summary_table([{"policy": run["policy"], **run["summary"]} for run in runs])
    if len(runs) > 1:
        # Expired messages are never delivered, so delivered / created per class is on-time.
        for label, prio in (("urgent_on_time", 2), ("normal_on_time", 1)):
            df[label] = [
                round(r["summary"]["delivered_by_priority"].get(prio, 0) / created, 2)
                if (created := r["summary"]["created_by_priority"].get(prio, 0))
                else None
                for r in runs
            ]
        print("\n=== Comparative Policy Evaluation Results ===")
        print(
            df[
                [
                    "policy",
                    "messages_created",
                    "messages_delivered",
                    "delivery_ratio",
                    "urgent_on_time",
                    "normal_on_time",
                    "average_delay",
                    "total_transmissions",
                    "overhead_ratio",
                ]
            ].to_string(index=False, na_rep="N/A")
        )

    else:
        print(f"\n--- Simulation Summary (Policy: {parsed_args.policy}) ---")
        for key, value in runs[0]["summary"].items():
            print(f"  {key}: {'N/A' if value is None else value}")

    if parsed_args.output_csv:
        output = Path(parsed_args.output_csv)
        output.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(output, index=False)
        print(f"\n[+] Exported comparison CSV to {output}")
    if parsed_args.output_plot:
        from phoenix.experiments.plots import plot_delivery_ratio

        plot_delivery_ratio(df, parsed_args.output_plot)
        print(f"[+] Exported performance plot to {parsed_args.output_plot}")
    if parsed_args.diagnostics or parsed_args.output_dir:
        print("\n--- Offline trace diagnostics (not available to routing policies) ---")
        for finding in findings:
            print(f"  {finding['code']}: {finding['count']} — {finding['message']}")
        if not findings:
            print(
                "  No structural workload/contact warnings. This does not prove policy correctness."
            )
    if parsed_args.output_dir:
        report = export_bundle(parsed_args.output_dir, scenario, end_time, findings, runs)
        print(f"\n[+] Browser report: {report.resolve()}")
        capacity = (
            "unlimited buffers"
            if parsed_args.buffer_bytes is None
            else f"{parsed_args.buffer_bytes}-byte buffers ({parsed_args.buffer_policy})"
        )
        print(
            f"    Completion-based timing; {capacity}; node-local receipts; "
            f"{parsed_args.control_model} control exchange."
        )

    return 0


if __name__ == "__main__":
    sys.exit(main())
