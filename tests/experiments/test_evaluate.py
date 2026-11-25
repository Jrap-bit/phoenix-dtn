"""Per-class outcome metrics, paired statistics and the multi-seed evaluation driver."""

import csv
import json

import pytest

from phoenix.experiments import evaluate
from phoenix.experiments.evaluate import (
    bootstrap_mean_ci,
    paired_differences,
    parse_seeds,
)
from phoenix.experiments.outcomes import percentile, run_outcomes


def _message(mid, priority, status, *, delay=None, created=0.0, ttl=100.0):
    delivered_at = None if delay is None else created + delay
    return {
        "workload_id": mid,
        "priority": priority,
        "status": status,
        "creation_time": created,
        "expires_at": created + ttl,
        "delivered_at": delivered_at,
        "delay": delay,
    }


def _run(messages, **summary_overrides):
    summary = {
        "messages_created": len(messages),
        "messages_delivered": sum(m["status"] == "delivered" for m in messages),
        "total_wire_bytes": 3000.0,
        "control_wire_bytes": 1000.0,
        "wasted_wire_bytes": 200.0,
        "wasted_control_bytes": 50.0,
        "attempted_transmissions": 5,
        "total_transmissions": 4,
        "aborted_transmissions": 1,
        "rejected_transfers": 0,
        "redundant_transmissions": 0,
        "evictions": 0,
        "peak_buffer_bytes": 2048,
        **summary_overrides,
    }
    return {"policy": "test", "summary": summary, "messages": messages}


def test_percentile_uses_linear_interpolation_and_none_when_empty():
    assert percentile([], 0.5) is None
    assert percentile([4.0], 0.95) == 4.0
    assert percentile([1.0, 2.0, 3.0, 4.0], 0.5) == 2.5
    assert percentile([0.0, 10.0], 0.95) == pytest.approx(9.5)
    with pytest.raises(ValueError):
        percentile([1.0], 1.5)


def test_run_outcomes_uses_all_offered_messages_of_each_class_as_denominator():
    messages = [
        _message("u1", 2, "delivered", delay=10.0),
        _message("u2", 2, "expired"),
        _message("u3", 2, "source_rejected"),
        _message("n1", 1, "delivered", delay=30.0),
        _message("n2", 1, "pending"),
    ]
    row = run_outcomes(_run(messages))

    assert row["offered"] == 5
    assert row["on_time"] == 2
    assert row["on_time_ratio"] == pytest.approx(0.4)
    # Source-rejected and expired urgent messages stay in the urgent denominator.
    assert row["urgent_offered"] == 3
    assert row["urgent_on_time_ratio"] == pytest.approx(1 / 3)
    assert row["urgent_expired"] == 1
    assert row["urgent_source_rejected"] == 1
    assert row["normal_on_time_ratio"] == pytest.approx(0.5)
    assert row["normal_pending"] == 1
    # An empty class has undefined ratios and delays, never 0.
    assert row["low_offered"] == 0
    assert row["low_on_time_ratio"] is None
    assert row["low_delay_median"] is None
    assert row["low_delay_n"] == 0
    assert row["urgent_delay_n"] == 1
    assert row["urgent_delay_median"] == 10.0
    assert row["delay_median"] == 20.0
    assert row["late_deliveries"] == 0
    # Payload and control bytes are separate; wasted bytes are a subset of both.
    assert row["total_wire_bytes"] == 4000.0
    assert row["wasted_wire_bytes"] == 250.0
    assert row["bytes_per_delivery"] == pytest.approx(2000.0)
    assert row["payload_bytes_per_delivery"] == pytest.approx(1500.0)
    assert row["control_bytes_per_delivery"] == pytest.approx(500.0)


def test_run_outcomes_reports_undefined_cost_when_nothing_is_delivered():
    row = run_outcomes(_run([_message("u1", 2, "expired"), _message("n1", 1, "pending")]))
    assert row["on_time_ratio"] == 0.0
    assert row["bytes_per_delivery"] is None
    assert row["delay_mean"] is None
    assert row["delay_p95"] is None


def test_run_outcomes_counts_a_delivery_at_expiry_as_late_not_on_time():
    late = _message("u1", 2, "delivered", delay=100.0, ttl=100.0)
    row = run_outcomes(_run([late]))
    assert row["on_time"] == 0
    assert row["late_deliveries"] == 1


def test_run_outcomes_rejects_records_that_disagree_with_engine_summary():
    messages = [_message("u1", 2, "delivered", delay=1.0)]
    with pytest.raises(ValueError, match="delivered message records"):
        run_outcomes(_run(messages, messages_delivered=2))
    with pytest.raises(ValueError, match="offered message records"):
        run_outcomes(_run(messages, messages_created=3))


def test_parse_seeds_accepts_ranges_lists_and_removes_duplicates():
    assert parse_seeds("101-104") == [101, 102, 103, 104]
    assert parse_seeds("1,3, 2-3") == [1, 3, 2]
    with pytest.raises(ValueError):
        parse_seeds("5-1")
    with pytest.raises(ValueError):
        parse_seeds(" , ")


def test_bootstrap_ci_is_deterministic_and_degenerate_cases_are_undefined():
    assert bootstrap_mean_ci([]) == (None, None)
    assert bootstrap_mean_ci([0.3]) == (None, None)
    assert bootstrap_mean_ci([0.2] * 6) == pytest.approx((0.2, 0.2))
    diffs = [0.1, -0.05, 0.2, 0.0, 0.15, 0.05]
    first = bootstrap_mean_ci(diffs, resamples=2000, seed=7)
    assert first == bootstrap_mean_ci(diffs, resamples=2000, seed=7)
    low, high = first
    assert low < sum(diffs) / len(diffs) < high


def test_paired_differences_skip_failed_and_undefined_seeds():
    rows = [
        {"seed": 1, "policy": "a", "status": "ok", "urgent_on_time_ratio": 0.5},
        {"seed": 1, "policy": "b", "status": "ok", "urgent_on_time_ratio": 0.4},
        {"seed": 2, "policy": "a", "status": "ok", "urgent_on_time_ratio": 0.3},
        {"seed": 2, "policy": "b", "status": "ok", "urgent_on_time_ratio": 0.3},
        {"seed": 3, "policy": "a", "status": "ok", "urgent_on_time_ratio": None},
        {"seed": 3, "policy": "b", "status": "ok", "urgent_on_time_ratio": 0.9},
        {"seed": 4, "policy": "a", "status": "failed"},
        {"seed": 4, "policy": "b", "status": "ok", "urgent_on_time_ratio": 0.9},
    ]
    result = paired_differences(rows, "a", ["a", "b"], resamples=100, bootstrap_seed=0)
    urgent = next(r for r in result if r["metric"] == "urgent_on_time_ratio")
    assert urgent["comparator"] == "b"
    assert urgent["n"] == 2
    assert urgent["mean_difference"] == pytest.approx(0.05)
    assert (urgent["positive_seeds"], urgent["zero_seeds"], urgent["negative_seeds"]) == (1, 1, 0)
    assert all(r["comparator"] != "a" for r in result)


def _read_csv(path):
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def test_driver_writes_paired_artifacts_that_reconcile_with_run_bundles(tmp_path, capsys):
    out = tmp_path / "eval"
    code = evaluate.main(
        [
            "--scenario",
            "partitioned",
            "--seeds",
            "3-4",
            "--workload-count",
            "20",
            "--buffer-bytes",
            "8000",
            "--resamples",
            "200",
            "--bundles",
            "--output-dir",
            str(out),
        ]
    )
    assert code == 0
    scenario_dir = out / "partitioned"
    assert {"runs.csv", "summary.csv", "paired.csv", "manifest.json", "bundles"} <= {
        p.name for p in scenario_dir.iterdir()
    }
    manifest = json.loads((scenario_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["schema_version"] == evaluate.SCHEMA_VERSION
    assert manifest["seeds"] == [3, 4]
    assert manifest["focus"] == "direct"
    assert manifest["failures"] == []
    assert len(manifest["inputs"]) == 2
    assert all(entry["replay_commands"] for entry in manifest["inputs"])

    runs = _read_csv(scenario_dir / "runs.csv")
    assert len(runs) == 2 * len(evaluate.BASELINE_POLICIES)
    for row in runs:
        bundle = scenario_dir / "bundles" / f"seed-{row['seed']}" / "messages.csv"
        records = [m for m in _read_csv(bundle) if m["policy"] == row["policy"]]
        assert int(row["offered"]) == len(records) == 20
        assert int(row["on_time"]) == sum(m["status"] == "delivered" for m in records)

    paired = _read_csv(scenario_dir / "paired.csv")
    comparators = {row["comparator"] for row in paired}
    assert comparators == set(evaluate.BASELINE_POLICIES) - {"direct"}
    assert "Paired difference (direct − comparator)" in capsys.readouterr().out


def test_driver_records_failed_runs_instead_of_dropping_them(tmp_path, monkeypatch):
    real = evaluate.run_outcomes

    def flaky(run):
        if run["policy"] == "epidemic":
            raise RuntimeError("synthetic accounting failure")
        return real(run)

    monkeypatch.setattr(evaluate, "run_outcomes", flaky)
    code = evaluate.main(
        [
            "--scenario",
            "partitioned",
            "--seeds",
            "1",
            "--workload-count",
            "10",
            "--policies",
            "direct,epidemic",
            "--resamples",
            "50",
            "--output-dir",
            str(tmp_path),
        ]
    )
    assert code == 1
    manifest = json.loads((tmp_path / "partitioned" / "manifest.json").read_text("utf-8"))
    assert manifest["failures"] == [
        {"seed": 1, "policy": "epidemic", "error": "RuntimeError: synthetic accounting failure"}
    ]
    statuses = {r["policy"]: r["status"] for r in _read_csv(tmp_path / "partitioned" / "runs.csv")}
    assert statuses == {"direct": "ok", "epidemic": "failed"}


def test_driver_rejects_unknown_policy_and_focus(tmp_path):
    with pytest.raises(SystemExit):
        evaluate.main(["--scenario", "partitioned", "--policies", "nope", "--output-dir", "x"])
    with pytest.raises(SystemExit):
        evaluate.main(
            [
                "--scenario",
                "partitioned",
                "--policies",
                "direct",
                "--focus",
                "prophet",
                "--output-dir",
                str(tmp_path),
            ]
        )
