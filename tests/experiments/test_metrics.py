"""Unit tests for experiment metrics collector."""

from phoenix.experiments.metrics import MetricsCollector


def test_metrics_collector_initial_state() -> None:
    mc = MetricsCollector()
    summary = mc.summary()
    assert summary["messages_created"] == 0
    assert summary["delivery_ratio"] == 0.0
    assert summary["average_delay"] == 0.0


def test_metrics_collector_record_lifecycle(tmp_path) -> None:
    mc = MetricsCollector()
    mc.record_created("m1", priority=2)
    mc.record_created("m2", priority=1)
    mc.record_forwarded("m1", bytes_sent=1024)
    mc.record_forwarded("m1", bytes_sent=1024, is_duplicate=True)
    mc.record_delivered("m1", delay=12.5, hops=2, priority=2)
    mc.record_expired("m2")

    summary = mc.summary()
    assert summary["messages_created"] == 2
    assert summary["messages_delivered"] == 1
    assert summary["messages_expired"] == 1
    assert summary["delivery_ratio"] == 0.5
    assert summary["average_delay"] == 12.5
    assert summary["average_hop_count"] == 2.0
    assert summary["total_transmissions"] == 2
    assert summary["duplicate_transmissions"] == 1
    assert summary["total_bytes_forwarded"] == 2048
    assert summary["overhead_ratio"] == 1.0

    csv_file = tmp_path / "metrics_test.csv"
    mc.export_summary_csv(csv_file)
    assert csv_file.exists()
