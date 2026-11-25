"""Convert a measured contact-interval trace into the simulator's contact CSV, with provenance.

Many public contact datasets (for example Haggle/CRAWDAD-style Bluetooth sighting traces) list
one contact interval per line as ``node_a node_b start end`` plus optional extra columns. This
tool converts such a file deterministically:

1. Read whitespace- or comma-separated rows; skip blank lines and ``#``/``%`` comments.
2. Select the node and time columns (``--columns``), multiply times by ``--time-unit`` to get
   seconds, and optionally clip to ``--window-start``/``--window-end`` (in output seconds).
3. Drop self-contacts and intervals shorter than ``--min-duration``; count every drop by reason.
4. Merge overlapping or touching intervals of the same unordered pair, because the engine
   requires one open contact per pair at a time.
5. Rebase time so the first contact starts at 0 (unless ``--no-rebase``) and assign the declared
   ``--bandwidth-bps`` to every contact.

The output CSV loads with ``phoenix.simulator.contacts.load_contact_trace``. A provenance JSON
next to it records the source hash, every option, row/drop/merge counts and the assumptions.

Sightings show that two devices were near each other; they do not measure transfer bandwidth.
The assigned rate is an experiment assumption and must be reported with any result.

Usage::

    uv run python -m phoenix.simulator.trace_import raw/contacts.dat \\
        --output scenarios/traces/example.csv --bandwidth-bps 250000 \\
        --source-name "dataset name and version" --license "dataset licence"
"""

import argparse
import csv
import hashlib
import json
import math
import sys
from dataclasses import dataclass, field
from pathlib import Path

PROVENANCE_SCHEMA = "phoenix_trace_import_v1"


@dataclass(frozen=True)
class ImportOptions:
    bandwidth_bps: int
    # node_a, node_b, start, end; or node_a, node_b, time with ``sample_duration`` set.
    columns: tuple[int, ...] = (0, 1, 2, 3)
    time_unit: float = 1.0
    min_duration: float = 0.0
    window_start: float | None = None
    window_end: float | None = None
    rebase: bool = True
    node_prefix: str = "n"
    # For point-sample formats ("i and j were in contact at time t"): each sample becomes a
    # contact [t, t + sample_duration] seconds; consecutive samples merge into one contact.
    sample_duration: float | None = None

    def __post_init__(self) -> None:
        if isinstance(self.bandwidth_bps, bool) or self.bandwidth_bps <= 0:
            raise ValueError("Assigned bandwidth must be a positive number of bits per second.")
        expected = 3 if self.sample_duration is not None else 4
        if (
            len(self.columns) != expected
            or len(set(self.columns)) != expected
            or min(self.columns) < 0
        ):
            raise ValueError(
                f"Columns must be {expected} distinct non-negative indexes "
                + ("(node_a, node_b, time)." if expected == 3 else "(node_a, node_b, start, end).")
            )
        if self.sample_duration is not None and (
            not math.isfinite(self.sample_duration) or self.sample_duration <= 0
        ):
            raise ValueError("Sample duration must be a positive number of seconds.")
        if not math.isfinite(self.time_unit) or self.time_unit <= 0:
            raise ValueError("Time unit must be a positive number of seconds.")
        if not math.isfinite(self.min_duration) or self.min_duration < 0:
            raise ValueError("Minimum duration must be non-negative.")
        if (
            self.window_start is not None
            and self.window_end is not None
            and self.window_end <= self.window_start
        ):
            raise ValueError("The window end must be after the window start.")


@dataclass
class ImportReport:
    rows_read: int = 0
    intervals_kept: int = 0
    dropped: dict[str, int] = field(
        default_factory=lambda: {
            "malformed": 0,
            "self_contact": 0,
            "non_positive_duration": 0,
            "shorter_than_minimum": 0,
            "outside_window": 0,
        }
    )
    merged_intervals: int = 0
    contacts_written: int = 0
    nodes: int = 0
    first_time: float | None = None
    last_time: float | None = None
    time_offset: float = 0.0


def _node(raw: str, prefix: str) -> str:
    text = raw.strip()
    return f"{prefix}{text}" if prefix and text.lstrip("-").isdigit() else text


def read_intervals(
    lines: list[str], options: ImportOptions, report: ImportReport
) -> list[tuple[str, str, float, float]]:
    """Parse, filter and clip raw intervals; every rejected row is counted by reason."""
    a_col, b_col, start_col = options.columns[:3]
    end_col = options.columns[3] if len(options.columns) == 4 else None
    needed = max(options.columns) + 1
    intervals = []
    for line in lines:
        text = line.strip()
        if not text or text[0] in "#%":
            continue
        report.rows_read += 1
        fields = [f for f in (text.split(",") if "," in text else text.split()) if f != ""]
        if len(fields) < needed:
            report.dropped["malformed"] += 1
            continue
        try:
            start = float(fields[start_col]) * options.time_unit
            end = (
                start + options.sample_duration
                if end_col is None and options.sample_duration is not None
                else float(fields[end_col]) * options.time_unit
            )
        except ValueError:
            report.dropped["malformed"] += 1
            continue
        if not (math.isfinite(start) and math.isfinite(end)):
            report.dropped["malformed"] += 1
            continue
        a = _node(fields[a_col], options.node_prefix)
        b = _node(fields[b_col], options.node_prefix)
        if not a or not b:
            report.dropped["malformed"] += 1
            continue
        if a == b:
            report.dropped["self_contact"] += 1
            continue
        if end <= start:
            report.dropped["non_positive_duration"] += 1
            continue
        if options.window_start is not None:
            start = max(start, options.window_start)
        if options.window_end is not None:
            end = min(end, options.window_end)
        if end <= start:
            report.dropped["outside_window"] += 1
            continue
        if end - start < options.min_duration:
            report.dropped["shorter_than_minimum"] += 1
            continue
        intervals.append((*sorted((a, b)), start, end))
    report.intervals_kept = len(intervals)
    return intervals


def merge_intervals(
    intervals: list[tuple[str, str, float, float]], report: ImportReport
) -> list[tuple[str, str, float, float]]:
    """Merge overlapping or touching intervals of the same unordered pair."""
    by_pair: dict[tuple[str, str], list[tuple[float, float]]] = {}
    for a, b, start, end in intervals:
        by_pair.setdefault((a, b), []).append((start, end))
    merged = []
    for (a, b), spans in sorted(by_pair.items()):
        spans.sort()
        current_start, current_end = spans[0]
        for start, end in spans[1:]:
            if start <= current_end:
                current_end = max(current_end, end)
                report.merged_intervals += 1
            else:
                merged.append((a, b, current_start, current_end))
                current_start, current_end = start, end
        merged.append((a, b, current_start, current_end))
    merged.sort(key=lambda item: (item[2], item[3], item[0], item[1]))
    return merged


def convert(lines: list[str], options: ImportOptions) -> tuple[list[dict], ImportReport]:
    """Return contact-event rows in the simulator CSV format and an import report."""
    report = ImportReport()
    contacts = merge_intervals(read_intervals(lines, options, report), report)
    if not contacts:
        raise ValueError("No usable contacts remain after filtering; check columns and units.")
    offset = min(start for _, _, start, _ in contacts) if options.rebase else 0.0
    report.time_offset = offset
    rows = []
    for index, (a, b, start, end) in enumerate(contacts, start=1):
        for kind, time in (("UP", start - offset), ("DOWN", end - offset)):
            rows.append(
                {
                    "event_id": f"trace-{index:06d}-{kind.lower()}",
                    "event_type": f"CONTACT_{kind}",
                    "time": repr(round(time, 9)),
                    "node_a": a,
                    "node_b": b,
                    "bandwidth_bps": options.bandwidth_bps,
                }
            )
    # Same deterministic order the loader uses: time, then event ID.
    rows.sort(key=lambda row: (float(row["time"]), row["event_id"]))
    report.contacts_written = len(contacts)
    report.nodes = len({node for a, b, _, _ in contacts for node in (a, b)})
    report.first_time = min(start for _, _, start, _ in contacts) - offset
    report.last_time = max(end for _, _, _, end in contacts) - offset
    return rows, report


def import_trace(
    source: Path,
    output: Path,
    options: ImportOptions,
    *,
    source_name: str | None = None,
    license_text: str | None = None,
    url: str | None = None,
) -> dict:
    """Convert ``source`` into ``output`` and write ``<output>.provenance.json``."""
    raw = source.read_bytes()
    rows, report = convert(raw.decode("utf-8", errors="strict").splitlines(), options)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["event_id", "event_type", "time", "node_a", "node_b", "bandwidth_bps"],
        )
        writer.writeheader()
        writer.writerows(rows)
    provenance = {
        "schema": PROVENANCE_SCHEMA,
        "source_file": source.name,
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "source_name": source_name,
        "source_url": url,
        "license": license_text,
        "output_file": output.name,
        "output_sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
        "options": {
            "columns": {
                "node_a": options.columns[0],
                "node_b": options.columns[1],
                "start": options.columns[2],
                "end": options.columns[3] if len(options.columns) == 4 else None,
            },
            "sample_duration_seconds": options.sample_duration,
            "time_unit_seconds": options.time_unit,
            "min_duration_seconds": options.min_duration,
            "window_start_seconds": options.window_start,
            "window_end_seconds": options.window_end,
            "rebased_to_zero": options.rebase,
            "numeric_node_prefix": options.node_prefix,
            "assigned_bandwidth_bps": options.bandwidth_bps,
        },
        "report": {
            "rows_read": report.rows_read,
            "intervals_kept": report.intervals_kept,
            "dropped": report.dropped,
            "merged_overlapping_or_touching": report.merged_intervals,
            "contacts_written": report.contacts_written,
            "nodes": report.nodes,
            "first_time_seconds": report.first_time,
            "last_time_seconds": report.last_time,
            "time_offset_seconds": report.time_offset,
        },
        "assumptions": [
            "Each interval is treated as one continuous contact; sampling gaps are not modelled.",
            "Overlapping or touching intervals of the same pair are merged into one contact.",
            "Every contact is assigned the same declared bandwidth; sightings do not measure it.",
            "Contacts are independent half-duplex links in the simulator, not a shared radio.",
        ],
    }
    provenance_path = output.with_suffix(output.suffix + ".provenance.json")
    provenance_path.write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")
    return provenance


def main(args: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Convert a contact-interval trace to Phoenix CSV")
    parser.add_argument("source", type=Path, help="Raw interval file: node_a node_b start end ...")
    parser.add_argument("--output", type=Path, required=True, help="Output contact CSV")
    parser.add_argument(
        "--bandwidth-bps",
        type=int,
        required=True,
        help="Assumed link rate for every contact (an assumption, not a measurement)",
    )
    parser.add_argument(
        "--columns",
        default=None,
        help="Zero-based indexes of node_a,node_b,start,end (default 0,1,2,3), or "
        "node_a,node_b,time with --sample-duration (default 0,1,2)",
    )
    parser.add_argument(
        "--time-unit", type=float, default=1.0, help="Seconds per source time unit (default 1)"
    )
    parser.add_argument("--min-duration", type=float, default=0.0, help="Drop shorter contacts (s)")
    parser.add_argument("--window-start", type=float, help="Clip: keep time after this (s)")
    parser.add_argument("--window-end", type=float, help="Clip: keep time before this (s)")
    parser.add_argument("--no-rebase", action="store_true", help="Keep original time origin")
    parser.add_argument(
        "--sample-duration",
        type=float,
        help="Point-sample format: rows are 'node_a node_b time'; each lasts this many seconds "
        "(use with --columns a,b,t)",
    )
    parser.add_argument(
        "--node-prefix", default="n", help="Prefix for numeric node IDs (default 'n'; '' for none)"
    )
    parser.add_argument("--source-name", help="Dataset name and version, for provenance")
    parser.add_argument("--license", dest="license_text", help="Dataset licence, for provenance")
    parser.add_argument("--url", help="Where the dataset was obtained, for provenance")
    parsed = parser.parse_args(args)
    try:
        default_columns = "0,1,2" if parsed.sample_duration is not None else "0,1,2,3"
        columns = tuple(int(c) for c in (parsed.columns or default_columns).split(","))
        options = ImportOptions(
            bandwidth_bps=parsed.bandwidth_bps,
            columns=columns,  # type: ignore[arg-type]
            time_unit=parsed.time_unit,
            min_duration=parsed.min_duration,
            window_start=parsed.window_start,
            window_end=parsed.window_end,
            rebase=not parsed.no_rebase,
            node_prefix=parsed.node_prefix,
            sample_duration=parsed.sample_duration,
        )
        provenance = import_trace(
            parsed.source,
            parsed.output,
            options,
            source_name=parsed.source_name,
            license_text=parsed.license_text,
            url=parsed.url,
        )
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        parser.error(str(exc))
    report = provenance["report"]
    print(
        f"[+] {report['contacts_written']} contacts among {report['nodes']} nodes "
        f"({report['rows_read']} rows read, {sum(report['dropped'].values())} dropped, "
        f"{report['merged_overlapping_or_touching']} merged) -> {parsed.output}"
    )
    if not provenance["license"]:
        print("[!] No --license recorded; add the dataset licence before publishing results.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
