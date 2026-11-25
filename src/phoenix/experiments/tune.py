"""Equal-effort parameter tuning on tuning seeds, then a frozen policy configuration.

Protocol (fixed before any tuning run; see docs/tuning.md):

* Tuning seeds 1–5 only; evaluation seeds 101–120 are never used here.
* Scenarios: every built-in family except the ``partitioned`` negative control.
* Reference setting: 8,000 B buffers, ``reject`` shared rule, compact control.
* Each tunable policy gets exactly one parameter and a grid of four or five values, including its
  default. Policies without a free parameter (Direct, Epidemic, Priority-Epidemic) are not tuned.
* Objective: balanced on-time ratio = mean of urgent and normal on-time ratios, averaged over
  seeds and then over scenarios (each scenario weighs equally).
* Tie-break (objective within 0.005): lower mean normal starved ratio, then the default value,
  then grid order.
* Phoenix ablations inherit the chosen Phoenix value so that each one removes only its component.

Usage::

    uv run python -m phoenix.experiments.tune --output-dir results/tuning \\
        --frozen-file configs/frozen-policies.json
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from phoenix.experiments.evaluate import Setting, _write_csv, evaluate_scenario, parse_seeds
from phoenix.simulator.engine import PHOENIX_VARIANTS, policy_parameters

TUNING_SCENARIOS = (
    "community_ferry",
    "hub_bottleneck",
    "relay_corridor",
    "changing_contacts",
    "random_communities",
)
TUNING_GRID: dict[str, tuple[str, list[Any]]] = {
    "phoenix": ("normal_credit_weight", [0.0, 0.05, 0.1, 0.2, 0.35]),
    "spray_wait": ("initial_tokens", [2, 4, 8, 16]),
    "prophet": ("p_init", [0.5, 0.65, 0.75, 0.9]),
    "priority_spray_wait": ("urgent_tokens", [4, 8, 16, 32]),
    "utility_drop": ("urgent_weight", [2.0, 4.0, 8.0, 16.0]),
}
UNTUNED = ("direct", "epidemic", "priority_epidemic")
TIE_TOLERANCE = 0.005
REFERENCE_SETTING = Setting(buffer_bytes=8000, buffer_policy="reject", control_model="compact")


def _label(base: str, param: str, value: Any) -> str:
    return f"{base}|{param}={value}"


def candidates() -> dict[str, str]:
    """Label -> exact policy spec for every grid point."""
    return {
        _label(base, param, value): f"{base}:{param}={value}"
        for base, (param, values) in TUNING_GRID.items()
        for value in values
    }


def choose(scores: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Pick one value per policy using the pre-declared objective and tie-break."""
    chosen = {}
    for base, (param, values) in TUNING_GRID.items():
        default = policy_parameters(base)[param]
        rows = [s for s in scores if s["policy"] == base]
        best = max(row["objective"] for row in rows)
        tied = [row for row in rows if best - row["objective"] <= TIE_TOLERANCE]
        tied.sort(
            key=lambda row: (
                row["normal_starved_ratio"],
                row["value"] != default,
                values.index(row["value"]),
            )
        )
        chosen[base] = {**tied[0], "default": default, "parameter": param}
    return chosen


def frozen_entries(chosen: dict[str, dict[str, Any]]) -> list[str]:
    """Labelled policy entries for the evaluation, in a stable order."""
    entries = []
    phoenix = chosen["phoenix"]
    for name in PHOENIX_VARIANTS:
        entries.append(f"{name}={name}:{phoenix['parameter']}={phoenix['value']}")
    for base in ("spray_wait", "prophet", "priority_spray_wait", "utility_drop"):
        entries.append(f"{base}={base}:{chosen[base]['parameter']}={chosen[base]['value']}")
    entries.extend(UNTUNED)
    return entries


def run_tuning(seeds: list[int], output_dir: Path, resamples: int) -> dict[str, Any]:
    specs = candidates()
    labels = list(specs)
    per_scenario: dict[str, dict[str, dict[str, float]]] = {}
    for scenario in TUNING_SCENARIOS:
        result = evaluate_scenario(
            scenario,
            seeds,
            labels,
            REFERENCE_SETTING,
            output_dir / scenario,
            focus=labels[0],
            resamples=resamples,
            policy_specs=specs,
        )
        if result["manifest"]["failures"]:
            raise RuntimeError(
                f"Tuning runs failed in {scenario}: {result['manifest']['failures']}"
            )
        means = {(s["policy"], s["metric"]): s["mean"] for s in result["summary"]}
        per_scenario[scenario] = {
            label: {
                "urgent": means[(label, "urgent_on_time_ratio")] or 0.0,
                "normal": means[(label, "normal_on_time_ratio")] or 0.0,
                "starved": means.get((label, "normal_starved_ratio")) or 0.0,
            }
            for label in labels
        }
    scores = []
    for label in labels:
        base, assignment = label.split("|", 1)
        param = assignment.split("=", 1)[0]
        value = policy_parameters(specs[label])[param]
        balanced = [
            (per_scenario[s][label]["urgent"] + per_scenario[s][label]["normal"]) / 2
            for s in TUNING_SCENARIOS
        ]
        scores.append(
            {
                "policy": base,
                "parameter": param,
                "value": value,
                "objective": sum(balanced) / len(balanced),
                "normal_starved_ratio": sum(
                    per_scenario[s][label]["starved"] for s in TUNING_SCENARIOS
                )
                / len(TUNING_SCENARIOS),
                **{f"balanced_{s}": b for s, b in zip(TUNING_SCENARIOS, balanced, strict=True)},
            }
        )
    chosen = choose(scores)
    _write_csv(output_dir / "tuning.csv", scores)
    return {"scores": scores, "chosen": chosen, "entries": frozen_entries(chosen)}


def main(args: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Equal-effort tuning on tuning seeds")
    parser.add_argument("--seeds", default="1-5", help="Tuning seeds (default 1-5)")
    parser.add_argument("--resamples", type=int, default=1000)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument(
        "--frozen-file", type=Path, help="Write the frozen labelled policy list here (JSON)"
    )
    parsed = parser.parse_args(args)
    seeds = parse_seeds(parsed.seeds)
    if any(101 <= seed <= 120 for seed in seeds):
        parser.error("Tuning must not use evaluation seeds 101-120.")
    outcome = run_tuning(seeds, parsed.output_dir, parsed.resamples)
    print("\nObjective = mean(urgent, normal) on-time ratio, averaged over scenarios")
    for score in sorted(outcome["scores"], key=lambda s: (s["policy"], -s["objective"])):
        mark = "*" if outcome["chosen"][score["policy"]]["value"] == score["value"] else " "
        print(
            f" {mark} {score['policy']:<20} {score['parameter']}={score['value']!s:<6} "
            f"objective {score['objective']:.3f}  normal starved {score['normal_starved_ratio']:.3f}"
        )
    frozen = {
        "protocol": "docs/tuning.md",
        "tuning_seeds": seeds,
        "tuning_scenarios": list(TUNING_SCENARIOS),
        "reference_setting": {
            "buffer_bytes": REFERENCE_SETTING.buffer_bytes,
            "buffer_policy": REFERENCE_SETTING.buffer_policy,
            "control_model": REFERENCE_SETTING.control_model,
        },
        "chosen": {
            base: {
                "parameter": c["parameter"],
                "value": c["value"],
                "default": c["default"],
                "objective": c["objective"],
            }
            for base, c in outcome["chosen"].items()
        },
        "policies": outcome["entries"],
    }
    (parsed.output_dir / "frozen-policies.json").write_text(
        json.dumps(frozen, indent=2) + "\n", encoding="utf-8"
    )
    if parsed.frozen_file:
        parsed.frozen_file.parent.mkdir(parents=True, exist_ok=True)
        parsed.frozen_file.write_text(json.dumps(frozen, indent=2) + "\n", encoding="utf-8")
        print(f"\n[+] Frozen configuration: {parsed.frozen_file}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
