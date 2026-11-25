"""Report figures and tables generated only from evaluation-driver artifacts.

Reads every ``manifest.json`` (with its ``summary.csv`` and ``paired.csv``) and every
``sweep.csv`` under an evaluation directory and writes:

* F1 ``f1_tradeoff.png``: urgent vs normal on-time ratio per policy with 95% CI whiskers,
  one panel per scenario/setting.
* F2 ``f2_paired_<scenario>.png``: forest plot of focus − comparator differences with 95% CIs.
* F3 ``f3_sweep_<scenario>_<factor>.png``: urgent and normal on-time ratio across a sweep.
* F4 ``f4_bytes_<scenario>.png``: mean payload / control wire bytes per policy, wasted shown.
* F5 ``f5_phases_<scenario>.png``: before/after contact-change on-time ratios (RQ4).
* T2 ``t2_main_results.csv`` and T4 ``t4_win_tie_loss.csv``.

Each figure caption states scenario, setting, seed count, model version and units. Nothing here
recomputes a metric differently from the CSVs it reads.

Usage::

    uv run python -m phoenix.experiments.figures results/eval/pilot --output-dir results/figures
"""

import argparse
import csv
import json
import sys
import textwrap
from pathlib import Path
from typing import Any

import pandas as pd

CLASS_RATIOS = ("urgent_on_time_ratio", "normal_on_time_ratio")


def _plt():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    return plt


def _load_dir(directory: Path) -> dict[str, Any]:
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    summary = pd.read_csv(directory / "summary.csv")
    paired_path = directory / "paired.csv"
    paired = (
        pd.read_csv(paired_path)
        if paired_path.exists() and paired_path.stat().st_size > 1
        else pd.DataFrame()
    )
    return {"dir": directory, "manifest": manifest, "summary": summary, "paired": paired}


def _setting_text(manifest: dict[str, Any], swept: str | None = None) -> str:
    setting = dict(manifest["setting"])
    if swept is not None:
        setting[swept] = "swept"
    buffer = setting.get("buffer_bytes")
    buffer_text = "unlimited" if buffer is None else buffer if buffer == "swept" else f"{buffer} B"
    parts = [
        f"buffer {buffer_text} ({setting['buffer_policy']})",
        f"{setting['control_model']} control",
    ]
    if setting.get("workload_count") is not None:
        parts.append(f"{setting['workload_count']} msgs")
    if setting.get("urgent_share") is not None:
        parts.append(f"urgent share {setting['urgent_share']}")
    if setting.get("burst_count"):
        parts.append(f"urgent burst {setting['burst_count']} @ {setting['burst_start']} s")
    if setting.get("change_time") is not None:
        parts.append(f"change at {setting['change_time']} s")
    return ", ".join(parts)


def _label(run: dict[str, Any]) -> str:
    relative = run["dir"].name
    scenario = run["manifest"]["scenario"]
    return scenario if relative == scenario else f"{scenario} [{relative}]"


def caption(manifest: dict[str, Any], extra: str = "", *, swept: str | None = None) -> str:
    seeds = manifest["seeds"]
    seed_text = f"seeds {seeds[0]}–{seeds[-1]}" if len(seeds) > 1 else f"seed {seeds[0]}"
    text = (
        f"{manifest['scenario']} · {_setting_text(manifest, swept)} · n={len(seeds)} paired "
        f"{seed_text} · model {manifest['model']}"
    )
    return f"{text} · {extra}" if extra else text


def _footer(fig: Any, lines: list[str], width: int = 150) -> float:
    """Wrap caption lines under the plot; returns the bottom margin fraction they need."""
    wrapped = "\n".join(textwrap.fill(line, width) for line in lines)
    count = wrapped.count("\n") + 1
    height = fig.get_size_inches()[1]
    margin = min(0.45, (0.16 * count + 0.1) / height)
    fig.text(0.01, 0.01, wrapped, fontsize=6.5, va="bottom")
    return margin


def _metric(summary: pd.DataFrame, policy: str, metric: str) -> dict[str, Any] | None:
    rows = summary[(summary["policy"] == policy) & (summary["metric"] == metric)]
    if rows.empty or pd.isna(rows.iloc[0]["mean"]):
        return None
    return rows.iloc[0].to_dict()


def _err(entry: dict[str, Any]) -> tuple[float, float]:
    if pd.isna(entry.get("ci95_low")) or pd.isna(entry.get("ci95_high")):
        return 0.0, 0.0
    return entry["mean"] - entry["ci95_low"], entry["ci95_high"] - entry["mean"]


def plot_tradeoff(runs: list[dict[str, Any]], path: Path) -> Path:
    """F1: urgent (x) vs normal (y) on-time ratio, one point per policy, CI whiskers."""
    plt = _plt()
    columns = min(3, len(runs))
    rows = (len(runs) + columns - 1) // columns
    fig, axes = plt.subplots(rows, columns, figsize=(5 * columns, 4.6 * rows), squeeze=False)
    for ax, run in zip(axes.flat, runs, strict=False):
        for policy in run["manifest"]["policies"]:
            urgent = _metric(run["summary"], policy, "urgent_on_time_ratio")
            normal = _metric(run["summary"], policy, "normal_on_time_ratio")
            if urgent is None or normal is None:
                continue
            ax.errorbar(
                urgent["mean"],
                normal["mean"],
                xerr=[[v] for v in _err(urgent)],
                yerr=[[v] for v in _err(normal)],
                fmt="o",
                capsize=3,
                label=policy,
            )
        ax.plot([0, 1], [0, 1], color="0.8", linewidth=0.8, zorder=0)
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1)
        ax.set_xlabel("Urgent on-time ratio (of offered)")
        ax.set_ylabel("Normal on-time ratio (of offered)")
        ax.set_title(_label(run), fontsize=10)
        ax.set_aspect("equal")
        ax.legend(fontsize=8, loc="lower right")
    for ax in list(axes.flat)[len(runs) :]:
        ax.axis("off")
    fig.suptitle("F1 · Urgent vs normal on-time delivery (up and right is better)")
    lines = [f"[{_label(run)}] {caption(run['manifest'])}" for run in runs]
    lines.append("Whiskers: 95% bootstrap CI of the mean across paired seeds.")
    margin = _footer(fig, lines, width=60 * columns)
    fig.tight_layout(rect=(0, margin, 1, 1))
    return _save(fig, path)


def plot_paired(run: dict[str, Any], path: Path) -> Path | None:
    """F2: forest plot of focus − comparator differences for per-class on-time ratios."""
    paired = run["paired"]
    if paired.empty:
        return None
    selected = paired[paired["metric"].isin(CLASS_RATIOS)].reset_index(drop=True)
    if selected.empty:
        return None
    plt = _plt()
    fig, ax = plt.subplots(figsize=(7, 0.45 * len(selected) + 1.8))
    labels = []
    for i, row in selected.iterrows():
        mean = row["mean_difference"]
        if pd.isna(mean):
            continue
        low = 0.0 if pd.isna(row["ci95_low"]) else mean - row["ci95_low"]
        high = 0.0 if pd.isna(row["ci95_high"]) else row["ci95_high"] - mean
        ax.errorbar(mean, i, xerr=[[low], [high]], fmt="o", capsize=3, color="C0")
        text = (
            f"vs {row['comparator']} · {row['metric'].replace('_on_time_ratio', '')} "
            f"(+{row['positive_seeds']}/={row['zero_seeds']}/-{row['negative_seeds']})"
        )
        labels.append((i, text))
    ax.axvline(0, color="0.5", linewidth=0.8)
    ax.set_yticks([i for i, _ in labels], [text for _, text in labels], fontsize=8)
    ax.invert_yaxis()
    focus = run["manifest"]["focus"]
    ax.set_xlabel(f"{focus} − comparator, on-time ratio (positive favours {focus})")
    ax.set_title(f"F2 · Paired differences, {_label(run)}", fontsize=10)
    margin = _footer(fig, [caption(run["manifest"], "95% bootstrap CI")], width=110)
    fig.tight_layout(rect=(0, margin, 1, 1))
    return _save(fig, path)


def plot_bytes(run: dict[str, Any], path: Path) -> Path:
    """F4: mean payload and control wire bytes per policy, with the wasted part marked."""
    plt = _plt()
    policies = run["manifest"]["policies"]
    payload, control, wasted = [], [], []
    for policy in policies:
        values = {
            name: (_metric(run["summary"], policy, name) or {"mean": 0.0})["mean"]
            for name in ("payload_wire_bytes", "control_wire_bytes", "wasted_wire_bytes")
        }
        payload.append(values["payload_wire_bytes"] / 1000)
        control.append(values["control_wire_bytes"] / 1000)
        wasted.append(values["wasted_wire_bytes"] / 1000)
    fig, ax = plt.subplots(figsize=(7, 4.2))
    ax.bar(policies, payload, label="payload (incl. aborted)")
    ax.bar(policies, control, bottom=payload, label="control (incl. aborted)")
    ax.scatter(policies, wasted, color="black", marker="_", s=400, zorder=3, label="wasted total")
    ax.set_ylabel("Mean wire kB per run")
    ax.set_title(f"F4 · Bytes by type, {_label(run)}", fontsize=10)
    ax.legend(fontsize=8)
    margin = _footer(fig, [caption(run["manifest"], "1 kB = 1,000 bytes")], width=110)
    fig.tight_layout(rect=(0, margin, 1, 1))
    return _save(fig, path)


def plot_phases(run: dict[str, Any], path: Path) -> Path | None:
    """F5 (phase form): on-time ratio of traffic offered before vs after the contact change."""
    metrics = [
        ("before_change_urgent_on_time_ratio", "urgent, before"),
        ("after_change_urgent_on_time_ratio", "urgent, after"),
        ("before_change_normal_on_time_ratio", "normal, before"),
        ("after_change_normal_on_time_ratio", "normal, after"),
    ]
    if not {name for name, _ in metrics} <= set(run["summary"]["metric"]):
        return None
    plt = _plt()
    policies = run["manifest"]["policies"]
    fig, ax = plt.subplots(figsize=(8, 4.2))
    width = 0.8 / len(metrics)
    for k, (name, label) in enumerate(metrics):
        means, errors = [], [[], []]
        for policy in policies:
            entry = _metric(run["summary"], policy, name)
            means.append(0.0 if entry is None else entry["mean"])
            low, high = (0.0, 0.0) if entry is None else _err(entry)
            errors[0].append(low)
            errors[1].append(high)
        positions = [i + (k - (len(metrics) - 1) / 2) * width for i in range(len(policies))]
        ax.bar(positions, means, width, yerr=errors, capsize=2, label=label)
    ax.set_xticks(range(len(policies)), policies)
    ax.set_ylim(0, 1)
    ax.set_ylabel("On-time ratio (of offered in that phase)")
    change = run["manifest"]["inputs"][0].get("phase_change_time")
    ax.set_title(
        f"F5 · Before vs after the contact change at {change} s, {_label(run)}", fontsize=10
    )
    ax.legend(fontsize=8, ncols=2)
    margin = _footer(
        fig,
        [caption(run["manifest"], "phase = message creation time; error bars: 95% bootstrap CI")],
        width=125,
    )
    fig.tight_layout(rect=(0, margin, 1, 1))
    return _save(fig, path)


def plot_sweep(sweep_csv: Path, manifest: dict[str, Any], path: Path) -> Path:
    """F3: per-class on-time ratio across the values of one swept factor."""
    plt = _plt()
    data = pd.read_csv(sweep_csv, keep_default_na=False, na_values=[""])
    factor = str(data["factor"].iloc[0])
    values = list(dict.fromkeys(data["value"].astype(str)))
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2), sharey=True)
    for ax, metric in zip(axes, CLASS_RATIOS, strict=True):
        for policy in manifest["policies"]:
            subset = data[(data["policy"] == policy) & (data["metric"] == metric)]
            by_value = {str(r["value"]): r for _, r in subset.iterrows()}
            ys, lows, highs = [], [], []
            for value in values:
                row = by_value.get(value)
                mean = None if row is None or pd.isna(row["mean"]) else float(row["mean"])
                ys.append(float("nan") if mean is None else mean)
                lows.append(
                    0.0 if mean is None or pd.isna(row["ci95_low"]) else mean - row["ci95_low"]
                )
                highs.append(
                    0.0 if mean is None or pd.isna(row["ci95_high"]) else row["ci95_high"] - mean
                )
            ax.errorbar(
                range(len(values)), ys, yerr=[lows, highs], marker="o", capsize=3, label=policy
            )
        ax.set_xticks(range(len(values)), values)
        ax.set_xlabel(factor.replace("_", " "))
        ax.set_ylim(0, 1)
        ax.set_title(metric.replace("_", " "), fontsize=10)
    axes[0].set_ylabel("On-time ratio (of offered)")
    axes[1].legend(fontsize=8)
    fig.suptitle(f"F3 · Sweep of {factor} · {manifest['scenario']}")
    margin = _footer(
        fig,
        [caption(manifest, "other settings fixed; 95% bootstrap CI", swept=factor)],
        width=170,
    )
    fig.tight_layout(rect=(0, margin, 1, 1))
    return _save(fig, path)


def _save(fig: Any, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)
    import matplotlib.pyplot as plt

    plt.close(fig)
    return path


def main_results_table(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """T2: per-class on-time ratio and bytes per delivery, mean with 95% CI, per policy."""
    rows = []
    for run in runs:
        for policy in run["manifest"]["policies"]:
            row: dict[str, Any] = {
                "scenario": _label(run),
                "policy": policy,
                "n_seeds": len(run["manifest"]["seeds"]),
                "model": run["manifest"]["model"],
            }
            for metric in (
                "on_time_ratio",
                "urgent_on_time_ratio",
                "normal_on_time_ratio",
                "low_on_time_ratio",
                "bytes_per_delivery",
            ):
                entry = _metric(run["summary"], policy, metric)
                row[f"{metric}_mean"] = None if entry is None else entry["mean"]
                row[f"{metric}_ci95_low"] = None if entry is None else _nan_none(entry["ci95_low"])
                row[f"{metric}_ci95_high"] = (
                    None if entry is None else _nan_none(entry["ci95_high"])
                )
            rows.append(row)
    return rows


def win_tie_loss_table(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """T4: seeds where the focus policy is better, tied or worse, per comparator and metric."""
    rows = []
    for run in runs:
        paired = run["paired"]
        if paired.empty:
            continue
        for _, row in paired.iterrows():
            higher = bool(row["higher_is_better"])
            positive, negative = int(row["positive_seeds"]), int(row["negative_seeds"])
            rows.append(
                {
                    "scenario": _label(run),
                    "focus": row["focus"],
                    "comparator": row["comparator"],
                    "metric": row["metric"],
                    "n": int(row["n"]),
                    "focus_better": positive if higher else negative,
                    "tie": int(row["zero_seeds"]),
                    "focus_worse": negative if higher else positive,
                    "mean_difference": _nan_none(row["mean_difference"]),
                    "ci95_low": _nan_none(row["ci95_low"]),
                    "ci95_high": _nan_none(row["ci95_high"]),
                }
            )
    return rows


def _nan_none(value: Any) -> Any:
    return None if value is None or (isinstance(value, float) and pd.isna(value)) else value


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _slug(text: str) -> str:
    return "".join(c if c.isalnum() or c in "-_." else "_" for c in text)


def generate(input_dir: Path, output_dir: Path) -> list[Path]:
    """Write every figure/table that the artifacts under ``input_dir`` support."""
    manifests = sorted(input_dir.rglob("manifest.json"))
    if not manifests:
        raise ValueError(f"No evaluation manifest.json found under {input_dir}")
    runs = [_load_dir(path.parent) for path in manifests]
    written: list[Path] = [plot_tradeoff(runs, output_dir / "f1_tradeoff.png")]
    for run in runs:
        slug = _slug(_label(run))
        for result in (
            plot_paired(run, output_dir / f"f2_paired_{slug}.png"),
            plot_bytes(run, output_dir / f"f4_bytes_{slug}.png"),
            plot_phases(run, output_dir / f"f5_phases_{slug}.png"),
        ):
            if result is not None:
                written.append(result)
    for sweep_csv in sorted(input_dir.rglob("sweep.csv")):
        child = next(iter(sorted(sweep_csv.parent.glob("*/manifest.json"))), None)
        if child is None:
            continue
        manifest = json.loads(child.read_text(encoding="utf-8"))
        factor = pd.read_csv(sweep_csv)["factor"].iloc[0]
        written.append(
            plot_sweep(
                sweep_csv,
                manifest,
                output_dir / f"f3_sweep_{_slug(manifest['scenario'])}_{factor}.png",
            )
        )
    t2 = output_dir / "t2_main_results.csv"
    _write_csv(t2, main_results_table(runs))
    written.append(t2)
    t4_rows = win_tie_loss_table(runs)
    if t4_rows:
        t4 = output_dir / "t4_win_tie_loss.csv"
        _write_csv(t4, t4_rows)
        written.append(t4)
    return written


def main(args: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Figures and tables from evaluation artifacts")
    parser.add_argument(
        "input_dir", type=Path, help="Directory produced by phoenix.experiments.evaluate"
    )
    parser.add_argument("--output-dir", type=Path, required=True)
    parsed = parser.parse_args(args)
    try:
        written = generate(parsed.input_dir, parsed.output_dir)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    for path in written:
        print(f"[+] {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
