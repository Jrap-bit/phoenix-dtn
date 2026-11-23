"""Artifact correctness, replay and safe HTML embedding."""

import csv
import json

import pytest

from phoenix.experiments.results import build_policy_result, export_bundle
from phoenix.simulator.contacts import ContactEvent, ContactEventType
from phoenix.simulator.control import ControlModel
from phoenix.simulator.diagnostics import diagnose
from phoenix.simulator.runner import SimulationRunner, main
from phoenix.simulator.scenarios import PreparedScenario
from phoenix.simulator.workload import WorkloadItem, load_workload


def test_cli_exports_all_policies_and_can_replay_exact_workload(tmp_path):
    directory = tmp_path / "run"
    comparison = tmp_path / "all.csv"
    assert (
        main(
            [
                "--scenario",
                "community_ferry",
                "--workload-count",
                "12",
                "--policy",
                "all",
                "--seed",
                "7",
                "--output-dir",
                str(directory),
                "--output-csv",
                str(comparison),
            ]
        )
        == 0
    )
    assert {p.name for p in directory.iterdir()} == {
        "report.html",
        "results.json",
        "configuration.json",
        "contacts.csv",
        "workload.csv",
        "summary.csv",
        "messages.csv",
        "events.jsonl",
    }
    data = json.loads((directory / "results.json").read_text())
    assert len(data["nodes"]) == 12
    assert len(data["runs"]) == 4
    assert len(list(csv.DictReader(comparison.open()))) == 4
    for run in data["runs"]:
        assert len(run["messages"]) == 12
        assert (
            sum(m["status"] == "delivered" for m in run["messages"])
            == run["summary"]["messages_delivered"]
        )
        assert (
            sum(e["type"] == "transfer_completed" for e in run["events"])
            == run["summary"]["total_transmissions"]
        )
        assert run["summary"]["attempted_transmissions"] == (
            run["summary"]["total_transmissions"] + run["summary"]["aborted_transmissions"]
        )
    workload = load_workload(directory / "workload.csv")
    assert len(workload) == 12
    replay = tmp_path / "replay"
    main(
        [
            "--trace",
            str(directory / "contacts.csv"),
            "--workload",
            str(directory / "workload.csv"),
            "--end-time",
            "900",
            "--policy",
            "all",
            "--output-dir",
            str(replay),
        ]
    )
    replayed = json.loads((replay / "results.json").read_text())
    assert replayed["configuration"]["seed"] is None
    assert replayed["configuration"]["workload_row_seeds"] == [7]
    assert replayed["runs"] == data["runs"]
    assert replayed["configuration"]["workload_sha256"] == data["configuration"]["workload_sha256"]


def test_trace_mode_derives_nodes_and_export_uses_null_for_no_delivery(tmp_path):
    directory = tmp_path / "zero"
    main(
        [
            "--trace",
            "scenarios/two_node_direct.csv",
            "--policy",
            "direct",
            "--seed",
            "42",
            "--workload-count",
            "1",
            "--output-dir",
            str(directory),
        ]
    )
    data = json.loads((directory / "results.json").read_text())
    assert set(data["nodes"]) == {"node-A", "node-B"}
    summary = data["runs"][0]["summary"]
    if summary["messages_delivered"] == 0:
        assert summary["average_delay"] is None
        assert summary["overhead_ratio"] is None


def test_unsafe_node_and_message_text_cannot_terminate_embedded_data(tmp_path):
    unsafe = "</script><img src=x onerror=alert(1)>"
    contacts = (
        ContactEvent("up", ContactEventType.CONTACT_UP, 0, unsafe, "B", 10000),
        ContactEvent("down", ContactEventType.CONTACT_DOWN, 10, unsafe, "B", 10000),
    )
    workload = (WorkloadItem(unsafe, unsafe, "B", 1, 30, 20, 1, 42),)
    scenario = PreparedScenario("unsafe", unsafe, unsafe, contacts, workload, 10, 42)
    findings, arrivals = diagnose(contacts, workload, 10)
    runner = SimulationRunner("direct")
    runner.schedule_contacts(contacts)
    runner.schedule_workload(list(workload))
    runner.run(until=10)
    result = build_policy_result(runner, workload, arrivals)
    report = export_bundle(tmp_path, scenario, 10, findings, [result]).read_text()
    assert unsafe not in report
    assert "\\u003c/script\\u003e" in report
    assert report.count('<script id="run-data"') == 1
    assert 'src="http' not in report


def test_zero_delivery_outcomes_distinguish_expired_and_pending():
    runner = SimulationRunner("direct")
    workload = [
        WorkloadItem("expired", "A", "B", 0, 1, 10, 1, 42),
        WorkloadItem("pending", "A", "B", 0, 100, 10, 1, 42),
    ]
    runner.schedule_workload(workload)
    runner.run(until=10)
    result = build_policy_result(runner, workload, {"expired": None, "pending": None})
    assert result["summary"]["average_delay"] is None
    assert [m["status"] for m in result["messages"]] == ["expired", "pending"]


def test_cli_rejects_short_horizon_and_conflicting_workloads():
    with pytest.raises(SystemExit):
        main(["--scenario", "community_ferry", "--end-time", "20"])
    with pytest.raises(SystemExit):
        main(["--scenario", "community_ferry", "--workload", "anything.csv"])


def test_report_exports_new_timing_model_aborts_and_exact_delay_samples(tmp_path):
    contacts = (
        ContactEvent("up", ContactEventType.CONTACT_UP, 0, "A", "B", 800),
        ContactEvent("down", ContactEventType.CONTACT_DOWN, 1, "A", "B", 800),
    )
    workload = (WorkloadItem("too-large", "A", "B", 0, 30, 200, 1, 42),)
    scenario = PreparedScenario(
        "abort", "Abort example", "An interrupted message.", contacts, workload, 1, 42
    )
    findings, arrivals = diagnose(contacts, workload, 1)
    runner = SimulationRunner(
        "direct", transfer_overhead_bytes=10, control_model=ControlModel.free()
    )
    runner.schedule_contacts(contacts)
    runner.schedule_workload(list(workload))
    runner.run(until=1)
    result = build_policy_result(runner, workload, arrivals)
    report = export_bundle(tmp_path, scenario, 1, findings, [result])
    data = json.loads((tmp_path / "results.json").read_text())
    assert data["configuration"]["schema_version"] == 3
    assert data["configuration"]["model"] == "milestone_2_resource_model_v1"
    assert data["configuration"]["transfer_model"]["resources"]["control"]["name"] == "free"
    assert data["configuration"]["transfer_model"]["fixed_overhead_bytes"] == 10
    assert result["summary"]["aborted_transmissions"] == 1
    assert result["summary"]["wasted_wire_bytes"] == 100
    assert result["messages"][0]["transmissions"] == 0
    assert result["summary"]["average_delay"] is None
    assert "Aborted sends" in report.read_text()
    assert "Timing is coarse" not in report.read_text()


def test_cli_can_finalize_during_an_open_contact_and_replay_overhead(tmp_path):
    original = tmp_path / "original"
    main(
        [
            "--scenario",
            "hub_bottleneck",
            "--workload-count",
            "4",
            "--policy",
            "epidemic",
            "--transfer-overhead-bytes",
            "28",
            "--output-dir",
            str(original),
        ]
    )
    data = json.loads((original / "results.json").read_text())
    replay = tmp_path / "replay"
    main(
        [
            "--trace",
            str(original / "contacts.csv"),
            "--workload",
            str(original / "workload.csv"),
            "--policy",
            "epidemic",
            "--transfer-overhead-bytes",
            "28",
            "--end-time",
            "900",
            "--output-dir",
            str(replay),
        ]
    )
    assert json.loads((replay / "results.json").read_text())["runs"] == data["runs"]
    # A shorter horizon can end before later contact events (but after all offered messages).
    truncated = tmp_path / "truncated"
    main(
        [
            "--trace",
            str(original / "contacts.csv"),
            "--workload",
            str(original / "workload.csv"),
            "--policy",
            "epidemic",
            "--end-time",
            "700",
            "--output-dir",
            str(truncated),
        ]
    )
    assert json.loads((truncated / "results.json").read_text())["configuration"]["end_time"] == 700


@pytest.mark.parametrize(
    ("args", "expected", "absent"),
    [
        (["--control-model", "free"], "free and instantaneous", "charge declared"),
        (["--buffer-bytes", "3000"], "3000 payload bytes", "unlimited in this run"),
        ([], "unlimited in this run", "free and instantaneous"),
    ],
)
def test_report_limitations_follow_the_run_configuration(tmp_path, args, expected, absent):
    main(["--scenario", "partitioned", "--policy", "direct", "--output-dir", str(tmp_path), *args])
    limitations = " ".join(json.loads((tmp_path / "configuration.json").read_text())["limitations"])
    assert expected in limitations
    assert absent not in limitations
