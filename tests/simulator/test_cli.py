"""Integration tests for SimulationRunner CLI."""

import json

import pytest

from phoenix.simulator.runner import main


def test_cli_execution_basic(tmp_path) -> None:
    csv_out = str(tmp_path / "metrics.csv")
    plot_out = str(tmp_path / "plot.png")

    exit_code = main(
        [
            "--trace",
            "scenarios/three_node_chain.csv",
            "--workload-count",
            "3",
            "--seed",
            "123",
            "--output-csv",
            csv_out,
            "--output-plot",
            plot_out,
            "--verbose",
        ]
    )

    assert exit_code == 0


def test_cli_policy_list_with_labels(tmp_path, capsys) -> None:
    out = tmp_path / "bundle"
    args = ["--trace", "scenarios/three_node_chain.csv", "--workload-count", "3", "--seed", "1"]
    policies = "fast=spray_wait:initial_tokens=8,phoenix,direct"
    assert main([*args, "--policy", policies, "--output-dir", str(out)]) == 0
    runs = json.loads((out / "results.json").read_text())["runs"]
    assert [r["policy"] for r in runs] == ["fast", "phoenix", "direct"]
    assert runs[0]["policy_spec"] == "spray_wait:initial_tokens=8"
    assert "urgent_on_time" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main([*args, "--policy", "direct,direct"])
