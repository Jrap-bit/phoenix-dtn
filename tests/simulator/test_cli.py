"""Integration tests for SimulationRunner CLI."""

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
