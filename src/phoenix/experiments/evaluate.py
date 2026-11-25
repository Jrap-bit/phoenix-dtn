"""Paired multi-seed evaluation driver with bootstrap confidence intervals.

For every scenario and seed, all policies run on the identical contact trace and workload
(a paired design). Each policy run is reduced to one metric row (``outcomes.run_outcomes``).
The driver then reports, per scenario and per setting, never pooled across either:

* ``runs.csv``: one row per (seed, policy), including failed runs with their error.
* ``summary.csv``: per policy and metric, mean, sample SD, n and a bootstrap 95% CI of the mean.
* ``paired.csv``: focus-policy minus comparator differences per seed, with the mean, a
  percentile-bootstrap 95% CI of the mean and positive/zero/negative seed counts.
* ``manifest.json``: settings, seeds, revision/dirty state, input hashes, failures and replay
  commands for each seed.

A one-factor sweep (``--sweep buffer_bytes=unlimited,16000,8000``) runs each value in its own
``<factor>-<value>/`` directory and adds a ``sweep.csv`` that joins the per-value summaries.

Usage example (the four baselines on five pilot seeds)::

    uv run python -m phoenix.experiments.evaluate --scenario hub_bottleneck \\
        --seeds 101-105 --buffer-bytes 8000 --output-dir results/eval/pilot
"""

import argparse
import csv
import json
import math
import sys
import traceback
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np

from phoenix.experiments.outcomes import DEFAULT_STARVATION_DEFERRALS, run_outcomes
from phoenix.experiments.results import build_policy_result, export_bundle, git_state, input_hashes
from phoenix.simulator.buffers import BUFFER_POLICIES
from phoenix.simulator.contacts import load_contact_trace
from phoenix.simulator.control import CONTROL_MODELS
from phoenix.simulator.diagnostics import diagnose
from phoenix.simulator.engine import (
    MODEL_VERSION,
    SimulationRunner,
    create_routing_policy,
    policy_parameters,
)
from phoenix.simulator.scenarios import (
    DEFAULT_TTLS,
    SCENARIOS,
    PreparedScenario,
    WorkloadOptions,
    build_scenario,
    build_trace_scenario,
)

SCHEMA_VERSION = "phoenix_evaluation_v1"
BASELINE_POLICIES = ("direct", "epidemic", "spray_wait", "prophet")

# Metrics compared between policies, and whether a larger value is better for that metric.
# Delay metrics are conditional on delivery: a lower value can mean fewer hard messages delivered.
PAIRED_METRICS: dict[str, bool] = {
    "on_time_ratio": True,
    "urgent_on_time_ratio": True,
    "normal_on_time_ratio": True,
    "low_on_time_ratio": True,
    "urgent_delay_median": False,
    "normal_delay_median": False,
    "bytes_per_delivery": False,
    "control_bytes_per_delivery": False,
    "wasted_wire_bytes": False,
    "transfers_aborted": False,
    "evictions": False,
    # Only present when the scenario has a contact-pattern change (RQ4).
    "after_change_urgent_on_time_ratio": True,
    "after_change_normal_on_time_ratio": True,
    # Normal-traffic protection (local service, not a delivery guarantee).
    "normal_service_share": True,
    "normal_mean_deferrals": False,
    "normal_starved_ratio": False,
}
TIE_TOLERANCE = 1e-12


@dataclass(frozen=True)
class Setting:
    """Engine resources and workload knobs shared by every policy in one evaluation."""

    buffer_bytes: int | None = None
    buffer_policy: str = "reject"
    control_model: str = "compact"
    transfer_overhead_bytes: int = 0
    workload_count: int | None = None
    urgent_share: float | None = None
    burst_count: int = 0
    burst_start: float = 300.0
    burst_duration: float = 30.0
    change_time: float | None = None

    def workload_options(self) -> WorkloadOptions:
        return WorkloadOptions(
            urgent_share=self.urgent_share,
            burst_count=self.burst_count,
            burst_start=self.burst_start,
            burst_duration=self.burst_duration,
        )

    def cli_flags(self) -> list[str]:
        flags = ["--control-model", self.control_model, "--buffer-policy", self.buffer_policy]
        if self.buffer_bytes is not None:
            flags += ["--buffer-bytes", str(self.buffer_bytes)]
        if self.transfer_overhead_bytes:
            flags += ["--transfer-overhead-bytes", str(self.transfer_overhead_bytes)]
        if self.workload_count is not None:
            flags += ["--workload-count", str(self.workload_count)]
        if self.urgent_share is not None:
            flags += ["--urgent-share", str(self.urgent_share)]
        if self.burst_count:
            flags += [
                "--burst-count",
                str(self.burst_count),
                "--burst-start",
                str(self.burst_start),
                "--burst-duration",
                str(self.burst_duration),
            ]
        if self.change_time is not None:
            flags += ["--change-time", str(self.change_time)]
        return flags


# Factors a one-factor sweep may vary, with their value parsers.
SWEEP_FACTORS: dict[str, Callable[[str], Any]] = {
    "buffer_bytes": lambda v: None if v.lower() in {"unlimited", "none"} else int(v),
    "workload_count": int,
    "urgent_share": float,
    "burst_count": int,
    "change_time": float,
    "control_model": str,
    "buffer_policy": str,
}


def parse_sweep(text: str) -> tuple[str, list[Any]]:
    """Parse ``factor=v1,v2,...`` into a factor name and typed values."""
    if "=" not in text:
        raise ValueError("A sweep must look like factor=value1,value2.")
    factor, raw = text.split("=", 1)
    factor = factor.strip().replace("-", "_")
    if factor not in SWEEP_FACTORS:
        raise ValueError(
            f"Unknown sweep factor {factor!r}. Choose from: {', '.join(SWEEP_FACTORS)}"
        )
    values = [SWEEP_FACTORS[factor](v.strip()) for v in raw.split(",") if v.strip()]
    if not values:
        raise ValueError("A sweep needs at least one value.")
    if len(set(map(str, values))) != len(values):
        raise ValueError("A sweep lists a value twice.")
    return factor, values


def split_label(entry: str) -> tuple[str, str]:
    """``label=spec`` gives a display label for a policy spec; a plain spec labels itself.

    A ``=`` before the first ``:`` separates the label (``phoenix=phoenix:normal_credit_weight=0.1``);
    a ``=`` after it belongs to a parameter (``spray_wait:initial_tokens=8``).
    """
    entry = entry.strip()
    equals, colon = entry.find("="), entry.find(":")
    if equals != -1 and (colon == -1 or equals < colon):
        label, spec = entry[:equals].strip(), entry[equals + 1 :].strip()
        if not label or not spec or ":" in label:
            raise ValueError(f"Invalid labelled policy {entry!r}; use label=name[:key=value...].")
        return label, spec
    return entry, entry


def read_policy_entries(text: str) -> list[str]:
    """``all``, a comma-separated list, or ``@path`` to a JSON list of policy entries."""
    text = text.strip()
    if text.lower() == "all":
        return list(BASELINE_POLICIES)
    if text.startswith("@"):
        data = json.loads(Path(text[1:]).read_text(encoding="utf-8"))
        entries = data["policies"] if isinstance(data, dict) else data
        if not isinstance(entries, list) or not all(isinstance(e, str) for e in entries):
            raise ValueError(f"{text[1:]} must hold a JSON list of policy entries.")
        return [e.strip() for e in entries if e.strip()]
    return [p.strip() for p in text.split(",") if p.strip()]


def parse_seeds(text: str) -> list[int]:
    """Parse ``101-120``, ``1,2,5`` or a mix such as ``1-3,7``; order kept, duplicates removed."""
    seeds: list[int] = []
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            start_text, end_text = part.split("-", 1)
            start, end = int(start_text), int(end_text)
            if end < start:
                raise ValueError(f"Seed range {part!r} is descending.")
            seeds.extend(range(start, end + 1))
        else:
            seeds.append(int(part))
    unique = list(dict.fromkeys(seeds))
    if not unique:
        raise ValueError("At least one seed is required.")
    return unique


def bootstrap_mean_ci(
    differences: list[float],
    *,
    resamples: int = 10_000,
    confidence: float = 0.95,
    seed: int = 0,
) -> tuple[float | None, float | None]:
    """Percentile bootstrap CI of the mean; deterministic for a given seed, None below n=2."""
    if len(differences) < 2:
        return None, None
    values = np.asarray(differences, dtype=float)
    rng = np.random.default_rng(seed)
    indices = rng.integers(0, len(values), size=(resamples, len(values)))
    means = values[indices].mean(axis=1)
    alpha = (1 - confidence) / 2
    low, high = np.quantile(means, [alpha, 1 - alpha])
    return float(low), float(high)


@dataclass(frozen=True)
class ScenarioSource:
    """How to prepare one scenario per seed: a built-in name or an imported contact trace."""

    name: str
    trace_path: Path | None = None
    trace_ttl_scale: float = 1.0

    def prepare(self, seed: int, setting: Setting) -> PreparedScenario:
        if self.trace_path is None:
            return build_scenario(
                self.name,
                seed=seed,
                count=setting.workload_count,
                options=setting.workload_options(),
                change_time=setting.change_time,
            )
        if setting.change_time is not None:
            raise ValueError("A contact change time applies only to changing_contacts.")
        return build_trace_scenario(
            self.name,
            load_contact_trace(self.trace_path),
            seed=seed,
            count=setting.workload_count or 120,
            options=setting.workload_options(),
            ttls={p: ttl * self.trace_ttl_scale for p, ttl in DEFAULT_TTLS.items()},
        )

    def replay_commands(
        self, seed: int, policies: list[str], setting: Setting, bundle: Path | None
    ) -> list[str]:
        if self.trace_path is not None:
            if bundle is None:
                return [
                    (
                        "Re-run the driver with --bundles to export this seed's workload.csv, "
                        f"then use --trace {self.trace_path} --workload <bundle>/workload.csv."
                    )
                ]
            return [
                "uv run python -m phoenix.simulator.runner "
                f"--trace {bundle / 'contacts.csv'} --workload {bundle / 'workload.csv'} "
                f"--policy {policy} " + " ".join(_resource_flags(setting))
                for policy in policies
            ]
        return [
            " ".join(
                [
                    "uv run python -m phoenix.simulator.runner",
                    f"--scenario {self.name}",
                    f"--policy {replay_policy}",
                    f"--seed {seed}",
                    *setting.cli_flags(),
                ]
            )
            for replay_policy in (["all"] if policies == list(BASELINE_POLICIES) else policies)
        ]


def _resource_flags(setting: Setting) -> list[str]:
    flags = ["--control-model", setting.control_model, "--buffer-policy", setting.buffer_policy]
    if setting.buffer_bytes is not None:
        flags += ["--buffer-bytes", str(setting.buffer_bytes)]
    if setting.transfer_overhead_bytes:
        flags += ["--transfer-overhead-bytes", str(setting.transfer_overhead_bytes)]
    return flags


def run_seed(
    source: ScenarioSource | str,
    seed: int,
    policies: list[str],
    setting: Setting,
    bundle_dir: Path | None,
    *,
    starvation_deferrals: int = DEFAULT_STARVATION_DEFERRALS,
    policy_specs: dict[str, str] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Run every policy on one identical scenario/workload; failures become recorded rows.

    ``policies`` are display labels; ``policy_specs`` maps a label to the exact policy spec
    (``name:key=value``) when they differ.
    """
    if isinstance(source, str):
        source = ScenarioSource(source)
    scenario = source.prepare(seed, setting)
    findings, arrivals = diagnose(scenario.contacts, scenario.workload, scenario.end_time)
    contacts_sha, workload_sha = input_hashes(scenario)
    rows: list[dict[str, Any]] = []
    runs: list[dict] = []
    specs = policy_specs or {}
    for policy in policies:
        spec = specs.get(policy, policy)
        base = {"scenario": source.name, "seed": seed, "policy": policy}
        try:
            runner = SimulationRunner(
                policy_name=spec,
                transfer_overhead_bytes=setting.transfer_overhead_bytes,
                buffer_capacity_bytes=setting.buffer_bytes,
                control_model=CONTROL_MODELS[setting.control_model],
                buffer_policy=setting.buffer_policy,
            )
            runner.schedule_contacts(scenario.contacts)
            runner.schedule_workload(list(scenario.workload))
            runner.run(until=scenario.end_time)
            result = build_policy_result(runner, scenario.workload, arrivals)
            # Rows and bundles use the display label; the exact spec stays with the run.
            result["policy"], result["policy_spec"] = policy, spec
            outcome = run_outcomes(
                result,
                split_time=scenario.phase_change_time,
                starvation_deferrals=starvation_deferrals,
            )
            rows.append({**base, "status": "ok", "error": None, **outcome})
            runs.append(result)
        except Exception as exc:  # noqa: BLE001 - a failed run is recorded, never dropped
            rows.append(
                {
                    **base,
                    "status": "failed",
                    "error": f"{type(exc).__name__}: {exc}",
                    "traceback": traceback.format_exc(),
                }
            )
    bundle = None
    if bundle_dir is not None and runs:
        bundle = bundle_dir / f"seed-{seed}"
        export_bundle(bundle, scenario, scenario.end_time, findings, runs)
    provenance = {
        "seed": seed,
        "contacts_sha256": contacts_sha,
        "workload_sha256": workload_sha,
        "messages": len(scenario.workload),
        "end_time": scenario.end_time,
        "phase_change_time": scenario.phase_change_time,
        "replay_commands": source.replay_commands(
            seed, [specs.get(policy, policy) for policy in policies], setting, bundle
        ),
    }
    return rows, provenance


_ID_FIELDS = {"scenario", "seed", "policy", "status", "error", "traceback"}


def summarize(
    rows: list[dict[str, Any]],
    policies: list[str],
    *,
    resamples: int = 10_000,
    bootstrap_seed: int = 0,
) -> list[dict[str, Any]]:
    """Mean, sample SD, n and a bootstrap 95% CI of the mean across seeds, per policy and metric."""
    ok = [row for row in rows if row["status"] == "ok"]
    metric_names: list[str] = []
    for row in ok:
        metric_names.extend(k for k in row if k not in _ID_FIELDS and k not in metric_names)
    summary = []
    for policy in policies:
        policy_rows = [row for row in ok if row["policy"] == policy]
        for metric in metric_names:
            values = [float(row[metric]) for row in policy_rows if row.get(metric) is not None]
            n = len(values)
            mean = sum(values) / n if n else None
            sd = (
                math.sqrt(sum((v - mean) ** 2 for v in values) / (n - 1))
                if n > 1 and mean is not None
                else None
            )
            low, high = bootstrap_mean_ci(values, resamples=resamples, seed=bootstrap_seed)
            summary.append(
                {
                    "policy": policy,
                    "metric": metric,
                    "n": n,
                    "runs": len(policy_rows),
                    "mean": mean,
                    "sd": sd,
                    "ci95_low": low,
                    "ci95_high": high,
                }
            )
    return summary


def paired_differences(
    rows: list[dict[str, Any]],
    focus: str,
    policies: list[str],
    *,
    resamples: int,
    bootstrap_seed: int,
) -> list[dict[str, Any]]:
    """Focus-minus-comparator differences on seeds where both runs succeeded and are defined."""
    by_key = {(row["seed"], row["policy"]): row for row in rows if row["status"] == "ok"}
    present = {key for row in by_key.values() for key in row}
    seeds = sorted({row["seed"] for row in rows})
    results = []
    for comparator in policies:
        if comparator == focus:
            continue
        for metric, higher_is_better in PAIRED_METRICS.items():
            if metric not in present:
                continue
            diffs = []
            for seed in seeds:
                a, b = by_key.get((seed, focus)), by_key.get((seed, comparator))
                if a is None or b is None or a.get(metric) is None or b.get(metric) is None:
                    continue
                diffs.append(float(a[metric]) - float(b[metric]))
            low, high = bootstrap_mean_ci(diffs, resamples=resamples, seed=bootstrap_seed)
            results.append(
                {
                    "focus": focus,
                    "comparator": comparator,
                    "metric": metric,
                    "higher_is_better": higher_is_better,
                    "n": len(diffs),
                    "mean_difference": sum(diffs) / len(diffs) if diffs else None,
                    "ci95_low": low,
                    "ci95_high": high,
                    "positive_seeds": sum(d > TIE_TOLERANCE for d in diffs),
                    "zero_seeds": sum(abs(d) <= TIE_TOLERANCE for d in diffs),
                    "negative_seeds": sum(d < -TIE_TOLERANCE for d in diffs),
                }
            )
    return results


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    fieldnames: list[str] = []
    for row in rows:
        fieldnames.extend(key for key in row if key not in fieldnames)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def evaluate_scenario(
    source: ScenarioSource | str,
    seeds: list[int],
    policies: list[str],
    setting: Setting,
    output_dir: Path,
    *,
    focus: str,
    resamples: int = 10_000,
    bootstrap_seed: int = 0,
    bundles: bool = False,
    starvation_deferrals: int = DEFAULT_STARVATION_DEFERRALS,
    policy_specs: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Run one scenario across seeds and policies; write CSV/JSON artifacts; return the manifest."""
    if isinstance(source, str):
        source = ScenarioSource(source)
    specs = {policy: (policy_specs or {}).get(policy, policy) for policy in policies}
    output_dir.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, Any]] = []
    provenance = []
    for seed in seeds:
        seed_rows, seed_provenance = run_seed(
            source,
            seed,
            policies,
            setting,
            output_dir / "bundles" if bundles else None,
            starvation_deferrals=starvation_deferrals,
            policy_specs=specs,
        )
        rows.extend(seed_rows)
        provenance.append(seed_provenance)

    failures = [
        {"seed": row["seed"], "policy": row["policy"], "error": row["error"]}
        for row in rows
        if row["status"] != "ok"
    ]
    summary = summarize(rows, policies, resamples=resamples, bootstrap_seed=bootstrap_seed)
    paired = paired_differences(
        rows, focus, policies, resamples=resamples, bootstrap_seed=bootstrap_seed
    )
    _write_csv(
        output_dir / "runs.csv", [{k: v for k, v in r.items() if k != "traceback"} for r in rows]
    )
    _write_csv(output_dir / "summary.csv", summary)
    _write_csv(output_dir / "paired.csv", paired)
    revision, dirty = git_state()
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "model": MODEL_VERSION,
        "scenario": source.name,
        "trace_path": None if source.trace_path is None else str(source.trace_path),
        "trace_ttl_scale": None if source.trace_path is None else source.trace_ttl_scale,
        "seeds": seeds,
        "policies": policies,
        "policy_specs": specs,
        "policy_parameters": {label: policy_parameters(spec) for label, spec in specs.items()},
        "focus": focus,
        "setting": asdict(setting),
        "statistics": {
            "design": "paired: every policy sees the identical contacts and workload per seed",
            "interval": "percentile bootstrap of the mean (paired difference or per-policy value)",
            "confidence": 0.95,
            "resamples": resamples,
            "bootstrap_seed": bootstrap_seed,
            "starvation_threshold_deferrals": starvation_deferrals,
            "pooling": "none; one scenario and one setting per manifest",
            "summary_sd": "sample standard deviation across seeds",
        },
        "git_revision": revision,
        "git_dirty": dirty,
        "inputs": provenance,
        "failures": failures,
        "tracebacks": [
            {"seed": r["seed"], "policy": r["policy"], "traceback": r["traceback"]}
            for r in rows
            if r["status"] != "ok"
        ],
    }
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    return {"manifest": manifest, "rows": rows, "summary": summary, "paired": paired}


def sweep_label(factor: str, value: Any) -> str:
    return f"{factor}-{'unlimited' if value is None else value}"


def evaluate_sweep(
    source: ScenarioSource | str,
    seeds: list[int],
    policies: list[str],
    base: Setting,
    factor: str,
    values: list[Any],
    output_dir: Path,
    **kwargs: Any,
) -> list[dict[str, Any]]:
    """One-factor sweep: each value runs in its own directory; ``sweep.csv`` joins summaries."""
    if isinstance(source, str):
        source = ScenarioSource(source)
    results = []
    joined = []
    for value in values:
        setting = replace(base, **{factor: value})
        result = evaluate_scenario(
            source, seeds, policies, setting, output_dir / sweep_label(factor, value), **kwargs
        )
        results.append(result)
        joined.extend(
            {"factor": factor, "value": "unlimited" if value is None else value, **row}
            for row in result["summary"]
        )
    output_dir.mkdir(parents=True, exist_ok=True)
    _write_csv(output_dir / "sweep.csv", joined)
    return results


def _format(value: Any, digits: int = 3) -> str:
    if value is None:
        return "N/A"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def _print_report(title: str, result: dict[str, Any], policies: list[str]) -> None:
    manifest = result["manifest"]
    n_seeds = len(manifest["seeds"])
    print(f"\n=== {title}: {n_seeds} paired seeds, model {manifest['model']} ===")
    means = {(s["policy"], s["metric"]): s for s in result["summary"]}
    columns = [
        "on_time_ratio",
        "urgent_on_time_ratio",
        "normal_on_time_ratio",
        "bytes_per_delivery",
    ]
    print(f"{'policy':<14}" + "".join(f"{c:>28}" for c in columns))
    for policy in policies:
        cells = []
        for column in columns:
            entry = means.get((policy, column))
            if entry is None or entry["mean"] is None:
                cells.append("N/A")
            else:
                # Terminal output stays ASCII so Windows cp1252 consoles and pipes never fail.
                cells.append(
                    f"{_format(entry['mean'])} +/- {_format(entry['sd'])} (n={entry['n']})"
                )
        print(f"{policy:<14}" + "".join(f"{cell:>28}" for cell in cells))
    print(f"\nPaired difference ({manifest['focus']} - comparator), mean [95% bootstrap CI]:")
    for row in result["paired"]:
        if row["metric"] not in ("urgent_on_time_ratio", "normal_on_time_ratio"):
            continue
        print(
            f"  vs {row['comparator']:<12} {row['metric']:<22} "
            f"{_format(row['mean_difference'])} [{_format(row['ci95_low'])}, "
            f"{_format(row['ci95_high'])}]  +{row['positive_seeds']}/="
            f"{row['zero_seeds']}/-{row['negative_seeds']}  n={row['n']}"
        )
    if manifest["failures"]:
        print(f"\n[!] {len(manifest['failures'])} failed runs recorded in manifest.json")


def main(args: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Paired multi-seed Phoenix evaluation with bootstrap confidence intervals"
    )
    source_group = parser.add_mutually_exclusive_group(required=True)
    source_group.add_argument(
        "--scenario",
        nargs="+",
        choices=SCENARIOS,
        help="One or more built-in scenarios; each is evaluated and reported separately",
    )
    source_group.add_argument(
        "--trace",
        type=Path,
        help="Imported contact-trace CSV (see phoenix.simulator.trace_import) with a seeded workload",
    )
    parser.add_argument(
        "--trace-ttl-scale",
        type=float,
        default=1.0,
        help="Multiply the default 600/360/180 s TTLs for an imported trace (default 1)",
    )
    parser.add_argument("--seeds", default="101-120", help="Seeds, e.g. 101-120 or 1,2,5")
    parser.add_argument(
        "--policies",
        default="all",
        help="Comma-separated policies, or 'all' for the four classic baselines",
    )
    parser.add_argument(
        "--focus",
        help="Policy whose paired differences are reported (default: phoenix if run, else first)",
    )
    parser.add_argument("--buffer-bytes", type=int, default=None)
    parser.add_argument("--buffer-policy", choices=list(BUFFER_POLICIES), default="reject")
    parser.add_argument("--control-model", choices=sorted(CONTROL_MODELS), default="compact")
    parser.add_argument("--transfer-overhead-bytes", type=int, default=0)
    parser.add_argument("--workload-count", type=int, default=None)
    parser.add_argument(
        "--urgent-share", type=float, default=None, help="Urgent fraction (default mix 2:5:3)"
    )
    parser.add_argument("--burst-count", type=int, default=0, help="Extra urgent burst messages")
    parser.add_argument("--burst-start", type=float, default=300.0, help="Burst start (s)")
    parser.add_argument("--burst-duration", type=float, default=30.0, help="Burst length (s)")
    parser.add_argument(
        "--change-time", type=float, default=None, help="changing_contacts switch time (s)"
    )
    parser.add_argument(
        "--sweep",
        help=f"One-factor sweep, e.g. buffer_bytes=unlimited,16000,8000. Factors: "
        f"{', '.join(SWEEP_FACTORS)}",
    )
    parser.add_argument("--resamples", type=int, default=10_000)
    parser.add_argument("--bootstrap-seed", type=int, default=0)
    parser.add_argument(
        "--starvation-deferrals",
        type=int,
        default=DEFAULT_STARVATION_DEFERRALS,
        help="A message deferred at least this many times and not delivered on time is starved",
    )
    parser.add_argument(
        "--bundles",
        action="store_true",
        help="Also export a full report bundle (report.html, events, messages) for every seed",
    )
    parser.add_argument("--output-dir", type=Path, required=True)
    parsed = parser.parse_args(args)

    try:
        seeds = parse_seeds(parsed.seeds)
        sweep = parse_sweep(parsed.sweep) if parsed.sweep else None
    except ValueError as exc:
        parser.error(str(exc))
    try:
        entries = read_policy_entries(parsed.policies)
        labelled = [split_label(entry) for entry in entries]
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    policies = [label for label, _ in labelled]
    policy_specs = dict(labelled)
    if len(policies) != len(set(policies)):
        parser.error("--policies lists a policy twice")
    for label, spec in labelled:
        try:
            create_routing_policy(spec)
        except ValueError as exc:
            parser.error(f"{label}: {exc}")
    focus = parsed.focus or ("phoenix" if "phoenix" in policies else policies[0])
    if focus not in policies:
        parser.error(f"--focus {focus!r} is not among --policies")
    if parsed.buffer_bytes is not None and parsed.buffer_bytes < 0:
        parser.error("--buffer-bytes must be non-negative")
    if parsed.transfer_overhead_bytes < 0:
        parser.error("--transfer-overhead-bytes must be non-negative")
    if parsed.starvation_deferrals < 1:
        parser.error("--starvation-deferrals must be at least 1")
    if parsed.resamples < 1:
        parser.error("--resamples must be positive")
    if not math.isfinite(parsed.trace_ttl_scale) or parsed.trace_ttl_scale <= 0:
        parser.error("--trace-ttl-scale must be positive")
    if sweep is not None:
        factor, values = sweep
        if factor == "control_model" and any(v not in CONTROL_MODELS for v in values):
            parser.error(f"control_model sweep values must be among {sorted(CONTROL_MODELS)}")
        if factor == "buffer_policy" and any(v not in BUFFER_POLICIES for v in values):
            parser.error(f"buffer_policy sweep values must be among {list(BUFFER_POLICIES)}")
    setting = Setting(
        buffer_bytes=parsed.buffer_bytes,
        buffer_policy=parsed.buffer_policy,
        control_model=parsed.control_model,
        transfer_overhead_bytes=parsed.transfer_overhead_bytes,
        workload_count=parsed.workload_count,
        urgent_share=parsed.urgent_share,
        burst_count=parsed.burst_count,
        burst_start=parsed.burst_start,
        burst_duration=parsed.burst_duration,
        change_time=parsed.change_time,
    )
    sources = (
        [ScenarioSource(name) for name in parsed.scenario]
        if parsed.scenario
        else [ScenarioSource(parsed.trace.stem, parsed.trace, parsed.trace_ttl_scale)]
    )
    # Validate workload knobs and scenario combinations once, before any long run starts.
    try:
        for source in sources:
            settings = [replace(setting, **{sweep[0]: v}) for v in sweep[1]] if sweep else [setting]
            for candidate in settings:
                source.prepare(seeds[0], candidate)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))

    kwargs = {
        "focus": focus,
        "resamples": parsed.resamples,
        "bootstrap_seed": parsed.bootstrap_seed,
        "bundles": parsed.bundles,
        "starvation_deferrals": parsed.starvation_deferrals,
        "policy_specs": policy_specs,
    }
    failed = 0
    for source in sources:
        directory = parsed.output_dir / source.name
        if sweep is None:
            results = [
                (
                    source.name,
                    evaluate_scenario(source, seeds, policies, setting, directory, **kwargs),
                )
            ]
        else:
            factor, values = sweep
            results = [
                (f"{source.name} [{sweep_label(factor, v)}]", r)
                for v, r in zip(
                    values,
                    evaluate_sweep(
                        source, seeds, policies, setting, factor, values, directory, **kwargs
                    ),
                    strict=True,
                )
            ]
        for title, result in results:
            _print_report(title, result, policies)
            failed += len(result["manifest"]["failures"])
    print(f"\n[+] Evaluation artifacts: {parsed.output_dir.resolve()}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
