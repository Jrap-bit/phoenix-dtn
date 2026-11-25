"""Measured-trace conversion: filtering, merging, units and provenance."""

import json

import pytest

from phoenix.simulator.contacts import ContactEventType, load_contact_trace
from phoenix.simulator.trace_import import ImportOptions, convert, import_trace, main

RAW = """# id1 id2 start end count gap
1 2 100 160 1 0
2 1 150 200 1 0
2 1 200 230 1 0
3 3 10 20 1 0
1 3 400 400 1 0
1 3 500 501 1 0
not enough
4 5 x 20 1 0
4 5 300 380 1 0
"""


def test_convert_filters_merges_rebases_and_counts_every_drop():
    rows, report = convert(RAW.splitlines(), ImportOptions(bandwidth_bps=250_000, min_duration=2))
    assert report.rows_read == 9
    assert report.dropped == {
        "malformed": 2,
        "self_contact": 1,
        "non_positive_duration": 1,
        "shorter_than_minimum": 1,
        "outside_window": 0,
    }
    # 1-2 intervals [100,160], [150,200] and the touching [200,230] become one contact.
    assert report.merged_intervals == 2
    assert report.contacts_written == 2
    assert report.time_offset == 100.0
    ups = [r for r in rows if r["event_type"] == "CONTACT_UP"]
    assert [(r["node_a"], r["node_b"], float(r["time"])) for r in ups] == [
        ("n1", "n2", 0.0),
        ("n4", "n5", 200.0),
    ]
    downs = {r["node_a"]: float(r["time"]) for r in rows if r["event_type"] == "CONTACT_DOWN"}
    assert downs == {"n1": 130.0, "n4": 280.0}
    assert {r["bandwidth_bps"] for r in rows} == {250_000}


def test_convert_applies_columns_units_and_window():
    lines = ["0.5,7,a,b", "2.0,9,a,c"]  # start(ms*1000),end,node,node in a different order
    options = ImportOptions(
        bandwidth_bps=1000,
        columns=(2, 3, 0, 1),
        time_unit=1000.0,
        window_end=8000.0,
        rebase=False,
        node_prefix="",
    )
    rows, report = convert(lines, options)
    times = [(r["node_a"], r["node_b"], r["event_type"], float(r["time"])) for r in rows]
    assert times == [
        ("a", "b", "CONTACT_UP", 500.0),
        ("a", "c", "CONTACT_UP", 2000.0),
        ("a", "b", "CONTACT_DOWN", 7000.0),
        ("a", "c", "CONTACT_DOWN", 8000.0),
    ]
    assert report.time_offset == 0.0


def test_import_writes_loadable_csv_and_provenance(tmp_path):
    source = tmp_path / "raw.dat"
    source.write_text(RAW, encoding="utf-8")
    output = tmp_path / "out" / "trace.csv"
    provenance = import_trace(
        source,
        output,
        ImportOptions(bandwidth_bps=64_000),
        source_name="unit-test fixture",
        license_text="CC0",
    )
    events = load_contact_trace(output)
    assert sum(e.event_type == ContactEventType.CONTACT_UP for e in events) == 3
    stored = json.loads((tmp_path / "out" / "trace.csv.provenance.json").read_text("utf-8"))
    assert stored == provenance
    assert stored["license"] == "CC0"
    assert stored["options"]["assigned_bandwidth_bps"] == 64_000
    assert len(stored["source_sha256"]) == 64
    assert any("bandwidth" in assumption for assumption in stored["assumptions"])


def test_invalid_options_and_empty_results_are_rejected(tmp_path):
    for bad in (
        {"bandwidth_bps": 0},
        {"bandwidth_bps": 10, "columns": (0, 0, 1, 2)},
        {"bandwidth_bps": 10, "time_unit": 0},
        {"bandwidth_bps": 10, "window_start": 5.0, "window_end": 5.0},
    ):
        with pytest.raises(ValueError):
            ImportOptions(**bad)
    with pytest.raises(ValueError, match="No usable contacts"):
        convert(["1 1 0 5"], ImportOptions(bandwidth_bps=10))
    source = tmp_path / "raw.dat"
    source.write_text("1 1 0 5\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        main([str(source), "--output", str(tmp_path / "x.csv"), "--bandwidth-bps", "10"])


def test_point_sample_format_merges_consecutive_samples_into_contacts():
    # SocioPatterns-style rows: "time node_a node_b", one row per 20 s proximity sample.
    lines = ["0 1 2", "20 1 2", "40 1 2", "100 1 2", "20 3 4"]
    options = ImportOptions(bandwidth_bps=1000, columns=(1, 2, 0), sample_duration=20.0)
    rows, report = convert(lines, options)
    contacts = [(r["node_a"], r["node_b"], float(r["time"]), r["event_type"]) for r in rows]
    assert ("n1", "n2", 0.0, "CONTACT_UP") in contacts
    assert ("n1", "n2", 60.0, "CONTACT_DOWN") in contacts  # 0-20, 20-40, 40-60 merged
    assert ("n1", "n2", 100.0, "CONTACT_UP") in contacts
    assert report.merged_intervals == 2
    assert report.contacts_written == 3
    with pytest.raises(ValueError):
        ImportOptions(bandwidth_bps=1000, columns=(0, 1, 2, 3), sample_duration=20.0)
    with pytest.raises(ValueError):
        ImportOptions(bandwidth_bps=1000, columns=(0, 1, 2), sample_duration=0.0)
