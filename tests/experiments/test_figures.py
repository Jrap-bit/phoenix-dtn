"""Figures and tables are generated only from evaluation artifacts."""

import csv

import pytest

from phoenix.experiments import evaluate, figures


@pytest.fixture(scope="module")
def evaluation_dir(tmp_path_factory):
    root = tmp_path_factory.mktemp("eval")
    common = ["--seeds", "1-2", "--workload-count", "16", "--resamples", "100"]
    assert (
        evaluate.main(
            [
                "--scenario",
                "changing_contacts",
                "partitioned",
                "--policies",
                "direct,epidemic,prophet",
                *common,
                "--output-dir",
                str(root / "main"),
            ]
        )
        == 0
    )
    assert (
        evaluate.main(
            [
                "--scenario",
                "partitioned",
                "--policies",
                "direct,epidemic",
                "--sweep",
                "buffer_bytes=unlimited,2000",
                *common,
                "--output-dir",
                str(root / "sweep"),
            ]
        )
        == 0
    )
    return root


def test_generate_writes_every_supported_figure_and_table(evaluation_dir, tmp_path):
    written = {p.name for p in figures.generate(evaluation_dir / "main", tmp_path)}
    assert {
        "f1_tradeoff.png",
        "f2_paired_changing_contacts.png",
        "f4_bytes_partitioned.png",
        "f5_phases_changing_contacts.png",
        "t2_main_results.csv",
        "t4_win_tie_loss.csv",
    } <= written
    # Only changing_contacts has a contact change, so only it gets F5.
    assert "f5_phases_partitioned.png" not in written
    assert all((tmp_path / name).stat().st_size > 0 for name in written)


def test_tables_reconcile_with_driver_csvs(evaluation_dir, tmp_path):
    figures.generate(evaluation_dir / "main", tmp_path)
    with (tmp_path / "t2_main_results.csv").open(encoding="utf-8") as handle:
        t2 = list(csv.DictReader(handle))
    with (evaluation_dir / "main" / "partitioned" / "summary.csv").open(encoding="utf-8") as handle:
        summary = list(csv.DictReader(handle))
    expected = next(
        r for r in summary if r["policy"] == "epidemic" and r["metric"] == "urgent_on_time_ratio"
    )
    row = next(r for r in t2 if r["scenario"] == "partitioned" and r["policy"] == "epidemic")
    assert float(row["urgent_on_time_ratio_mean"]) == pytest.approx(float(expected["mean"]))
    with (tmp_path / "t4_win_tie_loss.csv").open(encoding="utf-8") as handle:
        t4 = list(csv.DictReader(handle))
    for row in t4:
        assert int(row["focus_better"]) + int(row["tie"]) + int(row["focus_worse"]) == int(row["n"])


def test_sweep_figure_and_captions_name_the_swept_factor(evaluation_dir, tmp_path):
    written = {p.name for p in figures.generate(evaluation_dir / "sweep", tmp_path)}
    assert "f3_sweep_partitioned_buffer_bytes.png" in written
    manifest = {
        "scenario": "partitioned",
        "seeds": [1, 2],
        "model": "m",
        "setting": {
            "buffer_bytes": 2000,
            "buffer_policy": "reject",
            "control_model": "compact",
        },
    }
    assert "buffer swept" in figures.caption(manifest, swept="buffer_bytes")
    assert "buffer 2000 B" in figures.caption(manifest)
    assert "n=2 paired seeds 1–2" in figures.caption(manifest)


def test_generate_requires_evaluation_artifacts(tmp_path):
    with pytest.raises(ValueError, match="No evaluation manifest"):
        figures.generate(tmp_path, tmp_path / "out")
