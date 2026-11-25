"""Paired multi-seed evaluation driver with bootstrap confidence intervals.

For every scenario and seed, all policies run on the identical contact trace and workload
(a paired design). Each policy run is reduced to one metric row (``outcomes.run_outcomes``).
The driver then reports, per scenario and never pooled across scenarios:

* ``runs.csv``: one row per (seed, policy), including failed runs with their error.
* ``summary.csv``: mean, standard deviation and n across seeds for every metric and policy.
* ``paired.csv``: focus-policy minus comparator differences per seed, with the mean, a
  percentile-bootstrap 95% CI of the mean and positive/zero/negative seed counts.
* ``manifest.json``: settings, seeds, revision/dirty state, input hashes, failures and the
  exact replay command for each seed.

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
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from phoenix.experiments.outcomes import run_outcomes
from phoenix.experiments.results import build_policy_result, export_bundle, git_state, input_hashes
from phoenix.simulator.buffers import BUFFER_POLICIES
from phoenix.simulator.control import CONTROL_MODELS
from phoenix.simulator.diagnostics import diagnose
from phoenix.simulator.engine import MODEL_VERSION, SimulationRunner, create_routing_policy
from phoenix.simulator.scenarios import SCENARIOS, build_scenario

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
}
TIE_TOLERANCE = 1e-12


@dataclass(frozen=True)
class Setting:
    """Engine resources shared by every policy in one evaluation."""

    buffer_bytes: int | None = None
    buffer_policy: str = "reject"
    control_model: str = "compact"
    transfer_overhead_bytes: int = 0
    workload_count: int | None = None

    def cli_flags(self) -> list[str]:
        flags = ["--control-model", self.control_model, "--buffer-policy", self.buffer_policy]
        if self.buffer_bytes is not None:
            flags += ["--buffer-bytes", str(self.buffer_bytes)]
        if self.transfer_overhead_bytes:
            flags += ["--transfer-overhead-bytes", str(self.transfer_overhead_bytes)]
        if self.workload_count is not None:
            flags += ["--workload-count", str(self.workload_count)]
        return flags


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
    """Percentile bootstrap CI of the mean paired difference; deterministic for a given seed."""
    if not differences:
        return None, None
    values = np.asarray(differences, dtype=float)
    if len(values) == 1:
        return None, None
    rng = np.random.default_rng(seed)
    indices = rng.integers(0, len(values), size=(resamples, len(values)))
    means = values[indices].mean(axis=1)
    alpha = (1 - confidence) / 2
    low, high = np.quantile(means, [alpha, 1 - alpha])
    return float(low), float(high)


def run_seed(
    scenario_name: str, seed: int, policies: list[str], setting: Setting, bundle_dir: Path | None
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Run every policy on one identical scenario/workload; failures become recorded rows."""
    scenario = build_scenario(scenario_name, seed=seed, count=setting.workload_count)
    findings, arrivals = diagnose(scenario.contacts, scenario.workload, scenario.end_time)
    contacts_sha, workload_sha = input_hashes(scenario)
    rows: list[dict[str, Any]] = []
    runs: list[dict] = []
    for policy in policies:
        base = {"scenario": scenario_name, "seed": seed, "policy": policy}
        try:
            runner = SimulationRunner(
                policy_name=policy,
                transfer_overhead_bytes=setting.transfer_overhead_bytes,
                buffer_capacity_bytes=setting.buffer_bytes,
                control_model=CONTROL_MODELS[setting.control_model],
                buffer_policy=setting.buffer_policy,
            )
            runner.schedule_contacts(scenario.contacts)
            runner.schedule_workload(list(scenario.workload))
            runner.run(until=scenario.end_time)
            result = build_policy_result(runner, scenario.workload, arrivals)
            rows.append({**base, "status": "ok", "error": None, **run_outcomes(result)})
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
    if bundle_dir is not None and runs:
        export_bundle(bundle_dir / f"seed-{seed}", scenario, scenario.end_time, findings, runs)
    provenance = {
        "seed": seed,
        "contacts_sha256": contacts_sha,
        "workload_sha256": workload_sha,
        "messages": len(scenario.workload),
        "end_time": scenario.end_time,
        "replay_commands": [
            " ".join(
                [
                    "uv run python -m phoenix.simulator.runner",
                    f"--scenario {scenario_name}",
                    f"--policy {replay_policy}",
                    f"--seed {seed}",
                    *setting.cli_flags(),
                ]
            )
            for replay_policy in (["all"] if policies == list(BASELINE_POLICIES) else policies)
        ],
    }
    return rows, provenance


def summarize(rows: list[dict[str, Any]], policies: list[str]) -> list[dict[str, Any]]:
    """Descriptive mean/SD/n across seeds per policy and metric (not a confidence interval)."""
    ok = [row for row in rows if row["status"] == "ok"]
    metric_names = [k for k in (ok[0] if ok else {}) if k not in _ID_FIELDS]
    summary = []
    for policy in policies:
        policy_rows = [row for row in ok if row["policy"] == policy]
        for metric in metric_names:
            values = [row[metric] for row in policy_rows if row[metric] is not None]
            n = len(values)
            mean = sum(values) / n if n else None
            sd = (
                math.sqrt(sum((v - mean) ** 2 for v in values) / (n - 1))
                if n > 1 and mean is not None
                else None
            )
            summary.append(
                {
                    "policy": policy,
                    "metric": metric,
                    "n": n,
                    "runs": len(policy_rows),
                    "mean": mean,
                    "sd": sd,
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
    seeds = sorted({row["seed"] for row in rows})
    results = []
    for comparator in policies:
        if comparator == focus:
            continue
        for metric, higher_is_better in PAIRED_METRICS.items():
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


_ID_FIELDS = {"scenario", "seed", "policy", "status", "error", "traceback"}


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    fieldnames: list[str] = []
    for row in rows:
        fieldnames.extend(key for key in row if key not in fieldnames)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def evaluate_scenario(
    scenario_name: str,
    seeds: list[int],
    policies: list[str],
    setting: Setting,
    output_dir: Path,
    *,
    focus: str,
    resamples: int = 10_000,
    bootstrap_seed: int = 0,
    bundles: bool = False,
) -> dict[str, Any]:
    """Run one scenario across seeds and policies; write CSV/JSON artifacts; return the manifest."""
    output_dir.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, Any]] = []
    provenance = []
    for seed in seeds:
        seed_rows, seed_provenance = run_seed(
            scenario_name, seed, policies, setting, output_dir / "bundles" if bundles else None
        )
        rows.extend(seed_rows)
        provenance.append(seed_provenance)

    failures = [
        {"seed": row["seed"], "policy": row["policy"], "error": row["error"]}
        for row in rows
        if row["status"] != "ok"
    ]
    summary = summarize(rows, policies)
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
        "scenario": scenario_name,
        "seeds": seeds,
        "policies": policies,
        "focus": focus,
        "setting": {
            "buffer_bytes": setting.buffer_bytes,
            "buffer_policy": setting.buffer_policy,
            "control_model": setting.control_model,
            "transfer_overhead_bytes": setting.transfer_overhead_bytes,
            "workload_count": setting.workload_count,
        },
        "statistics": {
            "design": "paired: every policy sees the identical contacts and workload per seed",
            "interval": "percentile bootstrap of the mean paired difference",
            "confidence": 0.95,
            "resamples": resamples,
            "bootstrap_seed": bootstrap_seed,
            "pooling": "none; one scenario and one setting per manifest",
            "summary_sd": "sample standard deviation across seeds; not a confidence interval",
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


def _format(value: Any, digits: int = 3) -> str:
    if value is None:
        return "N/A"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def _print_report(scenario: str, result: dict[str, Any], policies: list[str]) -> None:
    manifest = result["manifest"]
    n_seeds = len(manifest["seeds"])
    print(f"\n=== {scenario}: {n_seeds} paired seeds, model {manifest['model']} ===")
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
                cells.append(f"{_format(entry['mean'])} ± {_format(entry['sd'])} (n={entry['n']})")
        print(f"{policy:<14}" + "".join(f"{cell:>28}" for cell in cells))
    print(f"\nPaired difference ({manifest['focus']} − comparator), mean [95% bootstrap CI]:")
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
    parser.add_argument(
        "--scenario",
        nargs="+",
        required=True,
        choices=SCENARIOS,
        help="One or more built-in scenarios; each is evaluated and reported separately",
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
    parser.add_argument("--resamples", type=int, default=10_000)
    parser.add_argument("--bootstrap-seed", type=int, default=0)
    parser.add_argument(
        "--bundles",
        action="store_true",
        help="Also export a full report bundle (report.html, events, messages) for every seed",
    )
    parser.add_argument("--output-dir", type=Path, required=True)
    parsed = parser.parse_args(args)

    try:
        seeds = parse_seeds(parsed.seeds)
    except ValueError as exc:
        parser.error(str(exc))
    policies = (
        list(BASELINE_POLICIES)
        if parsed.policies.strip().lower() == "all"
        else [p.strip() for p in parsed.policies.split(",") if p.strip()]
    )
    if len(policies) != len(set(policies)):
        parser.error("--policies lists a policy twice")
    for policy in policies:
        try:
            create_routing_policy(policy)
        except ValueError as exc:
            parser.error(str(exc))
    focus = parsed.focus or ("phoenix" if "phoenix" in policies else policies[0])
    if focus not in policies:
        parser.error(f"--focus {focus!r} is not among --policies")
    if parsed.buffer_bytes is not None and parsed.buffer_bytes < 0:
        parser.error("--buffer-bytes must be non-negative")
    if parsed.transfer_overhead_bytes < 0:
        parser.error("--transfer-overhead-bytes must be non-negative")
    if parsed.resamples < 1:
        parser.error("--resamples must be positive")
    setting = Setting(
        buffer_bytes=parsed.buffer_bytes,
        buffer_policy=parsed.buffer_policy,
        control_model=parsed.control_model,
        transfer_overhead_bytes=parsed.transfer_overhead_bytes,
        workload_count=parsed.workload_count,
    )
    failed = 0
    for scenario in parsed.scenario:
        result = evaluate_scenario(
            scenario,
            seeds,
            policies,
            setting,
            parsed.output_dir / scenario,
            focus=focus,
            resamples=parsed.resamples,
            bootstrap_seed=parsed.bootstrap_seed,
            bundles=parsed.bundles,
        )
        _print_report(scenario, result, policies)
        failed += len(result["manifest"]["failures"])
    print(f"\n[+] Evaluation artifacts: {parsed.output_dir.resolve()}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
