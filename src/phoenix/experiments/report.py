"""Markdown result tables generated from evaluation artifacts, inserted into a report document.

Every number comes from driver output (``summary.csv``, ``paired.csv``, ``manifest.json``,
``sweep.csv``); nothing is typed by hand. Tables are written between markers in the document:

    <!-- BEGIN GENERATED: name -->
    ...
    <!-- END GENERATED: name -->

so re-running the command after new experiments refreshes them in place.

Usage::

    uv run python -m phoenix.experiments.report results/eval/main \\
        --sweep-dir results/eval/main-buffers --doc docs/results-report.md
"""

import argparse
import csv
import json
import re
import sys
from pathlib import Path
from typing import Any

CLASS_COLUMNS = (
    ("urgent_on_time_ratio", "Urgent"),
    ("normal_on_time_ratio", "Normal"),
    ("low_on_time_ratio", "Low"),
)


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _num(value: str | None) -> float | None:
    return None if value in (None, "") else float(value)


def _fmt(value: float | None, digits: int = 2) -> str:
    return "N/A" if value is None else f"{value:.{digits}f}"


def _ci(entry: dict[str, str], digits: int = 2) -> str:
    mean, low, high = (
        _num(entry.get("mean")),
        _num(entry.get("ci95_low")),
        _num(entry.get("ci95_high")),
    )
    if mean is None:
        return "N/A"
    if low is None or high is None:
        return _fmt(mean, digits)
    return f"{mean:.{digits}f} [{low:.{digits}f}, {high:.{digits}f}]"


def load_runs(eval_dir: Path) -> list[dict[str, Any]]:
    """Every scenario directory directly under ``eval_dir`` (sweep subdirectories excluded)."""
    runs = []
    for manifest_path in sorted(eval_dir.glob("*/manifest.json")):
        directory = manifest_path.parent
        runs.append(
            {
                "dir": directory,
                "manifest": json.loads(manifest_path.read_text(encoding="utf-8")),
                "summary": _read_csv(directory / "summary.csv"),
                "paired": _read_csv(directory / "paired.csv")
                if (directory / "paired.csv").stat().st_size > 1
                else [],
            }
        )
    if not runs:
        raise ValueError(f"No scenario manifests under {eval_dir}")
    return runs


def _summary(run: dict[str, Any], policy: str, metric: str) -> dict[str, str]:
    for entry in run["summary"]:
        if entry["policy"] == policy and entry["metric"] == metric:
            return entry
    return {}


def setup_table(runs: list[dict[str, Any]]) -> str:
    lines = [
        "| Scenario | Seeds | Messages / seed | Buffer | Control | Model | Revision (dirty) |",
        "|---|---|---|---|---|---|---|",
    ]
    for run in runs:
        m = run["manifest"]
        setting = m["setting"]
        buffer = "unlimited" if setting["buffer_bytes"] is None else f"{setting['buffer_bytes']} B"
        seeds = m["seeds"]
        messages = sorted({entry["messages"] for entry in m["inputs"]})
        revision = (m.get("git_revision") or "unknown")[:7]
        lines.append(
            f"| {m['scenario']} | {seeds[0]}–{seeds[-1]} (n={len(seeds)}) | "
            f"{'/'.join(map(str, messages))} | {buffer} ({setting['buffer_policy']}) | "
            f"{setting['control_model']} | {m['model']} | {revision} ({m.get('git_dirty')}) |"
        )
    return "\n".join(lines)


def results_table(run: dict[str, Any]) -> str:
    header = "| Policy | " + " | ".join(label for _, label in CLASS_COLUMNS)
    header += " | Bytes / delivery | Normal starved |"
    lines = [header, "|" + "---|" * (len(CLASS_COLUMNS) + 3)]
    for policy in run["manifest"]["policies"]:
        cells = [_ci(_summary(run, policy, metric)) for metric, _ in CLASS_COLUMNS]
        cells.append(_ci(_summary(run, policy, "bytes_per_delivery"), 0))
        cells.append(_ci(_summary(run, policy, "normal_starved_ratio")))
        lines.append(f"| {policy} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def _paired_rows(run: dict[str, Any], comparators: list[str]) -> list[str]:
    rows = []
    for comparator in comparators:
        cells = []
        for metric in ("urgent_on_time_ratio", "normal_on_time_ratio"):
            entry = next(
                (
                    p
                    for p in run["paired"]
                    if p["comparator"] == comparator and p["metric"] == metric
                ),
                None,
            )
            if entry is None or entry["mean_difference"] == "":
                cells.append("N/A")
                continue
            mean = float(entry["mean_difference"])
            low, high = _num(entry["ci95_low"]), _num(entry["ci95_high"])
            interval = "" if low is None else f" [{low:+.2f}, {high:+.2f}]"
            cells.append(
                f"{mean:+.2f}{interval} ({entry['positive_seeds']}/{entry['zero_seeds']}/"
                f"{entry['negative_seeds']})"
            )
        rows.append(f"| {comparator} | " + " | ".join(cells) + " |")
    return rows


def paired_table(run: dict[str, Any], *, ablations: bool) -> str:
    focus = run["manifest"]["focus"]
    comparators = [
        p
        for p in run["manifest"]["policies"]
        if p != focus and (p.startswith("phoenix_") == ablations)
    ]
    lines = [
        f"| {focus} minus | Urgent on-time, mean [95% CI] (+/=/−) | Normal on-time, mean [95% CI] (+/=/−) |",
        "|---|---|---|",
        *_paired_rows(run, comparators),
    ]
    return "\n".join(lines)


def negative_control_table(runs: list[dict[str, Any]]) -> str:
    lines = [
        "| Scenario | Policy | On-time (all) | Relaxed-reachable upper bound | Deliveries without any path |",
        "|---|---|---|---|---|",
    ]
    for run in runs:
        for policy in run["manifest"]["policies"]:
            reach = _summary(run, policy, "relaxed_reachable_ratio")
            impossible = _summary(run, policy, "delivered_without_relaxed_path")
            if not reach:
                continue
            if run["manifest"]["scenario"] != "partitioned" and _num(impossible.get("mean")) in (
                0.0,
                None,
            ):
                continue
            lines.append(
                f"| {run['manifest']['scenario']} | {policy} | "
                f"{_ci(_summary(run, policy, 'on_time_ratio'))} | {_ci(reach)} | "
                f"{_fmt(_num(impossible.get('mean')), 0)} |"
            )
    return "\n".join(lines)


def total_impossible_deliveries(runs: list[dict[str, Any]]) -> float:
    total = 0.0
    for run in runs:
        for entry in run["summary"]:
            if entry["metric"] == "delivered_without_relaxed_path" and entry["mean"]:
                total += float(entry["mean"]) * int(entry["n"])
    return total


def sweep_table(sweep_csv: Path, policies: list[str]) -> str:
    rows = _read_csv(sweep_csv)
    factor = rows[0]["factor"]
    values = list(dict.fromkeys(r["value"] for r in rows))
    means = {(r["policy"], r["metric"], r["value"]): _num(r["mean"]) for r in rows}
    lines = [
        "| Policy (urgent / normal on-time) | "
        + " | ".join(f"{factor}={v}" for v in values)
        + " |",
        "|---|" + "---|" * len(values),
    ]
    for policy in policies:
        cells = [
            f"{_fmt(means.get((policy, 'urgent_on_time_ratio', value)))} / "
            f"{_fmt(means.get((policy, 'normal_on_time_ratio', value)))}"
            for value in values
        ]
        lines.append(f"| {policy} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def render(eval_dir: Path, sweep_dirs: list[Path]) -> dict[str, str]:
    runs = load_runs(eval_dir)
    sections = {"setup": setup_table(runs), "negative-control": negative_control_table(runs)}
    for run in runs:
        name = run["manifest"]["scenario"]
        sections[f"results-{name}"] = results_table(run)
        sections[f"paired-{name}"] = paired_table(run, ablations=False)
        sections[f"ablations-{name}"] = paired_table(run, ablations=True)
    for sweep_dir in sweep_dirs:
        for sweep_csv in sorted(sweep_dir.glob("*/sweep.csv")):
            scenario = sweep_csv.parent.name
            manifest_path = next(iter(sorted(sweep_csv.parent.glob("*/manifest.json"))))
            policies = json.loads(manifest_path.read_text(encoding="utf-8"))["policies"]
            factor = _read_csv(sweep_csv)[0]["factor"]
            sections[f"sweep-{factor}-{scenario}"] = sweep_table(sweep_csv, policies)
    sections["impossible-deliveries"] = f"{total_impossible_deliveries(runs):.0f}"
    return sections


_MARKER = re.compile(
    r"(<!-- BEGIN GENERATED: (?P<name>[\w.-]+) -->\n)(?P<body>.*?)(\n<!-- END GENERATED: (?P=name) -->)",
    re.DOTALL,
)


def fill_document(document: str, sections: dict[str, str]) -> tuple[str, list[str]]:
    """Replace every marked block whose name is known; return the text and unknown names."""
    missing: list[str] = []

    def replace(match: re.Match[str]) -> str:
        name = match.group("name")
        if name not in sections:
            missing.append(name)
            return match.group(0)
        return f"{match.group(1)}{sections[name]}{match.group(4)}"

    return _MARKER.sub(replace, document), missing


def main(args: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate report tables from evaluation output")
    parser.add_argument("eval_dir", type=Path)
    parser.add_argument("--sweep-dir", type=Path, action="append", default=[])
    parser.add_argument("--doc", type=Path, help="Markdown document with GENERATED markers")
    parser.add_argument("--tables-out", type=Path, help="Also write every table to this file")
    parsed = parser.parse_args(args)
    try:
        sections = render(parsed.eval_dir, parsed.sweep_dir)
    except (OSError, ValueError, StopIteration) as exc:
        parser.error(str(exc))
    if parsed.tables_out:
        parsed.tables_out.parent.mkdir(parents=True, exist_ok=True)
        parsed.tables_out.write_text(
            "\n\n".join(f"## {name}\n\n{body}" for name, body in sections.items()) + "\n",
            encoding="utf-8",
        )
    if parsed.doc:
        text, missing = fill_document(parsed.doc.read_text(encoding="utf-8"), sections)
        parsed.doc.write_text(text, encoding="utf-8")
        if missing:
            print(f"[!] No data for marked sections: {', '.join(missing)}")
    print(f"[+] {len(sections)} generated sections")
    return 0


if __name__ == "__main__":
    sys.exit(main())
