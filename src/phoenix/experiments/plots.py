"""Plots and visualization generator for experiment metrics comparison."""

from pathlib import Path
from typing import Any

import pandas as pd


def plot_delivery_ratio(data: pd.DataFrame, output_path: str | Path) -> None:
    """Generates a bar plot comparing delivery ratio across routing policies."""
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(8, 5))
    ax.bar(data["policy"], data["delivery_ratio"], color="skyblue")
    ax.set_xlabel("Routing Policy")
    ax.set_ylabel("Delivery Ratio")
    ax.set_title("Delivery Ratio by Policy")
    ax.set_ylim(0, 1.0)
    plt.tight_layout()
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(path)
    plt.close(fig)


def generate_summary_table(results: list[dict[str, Any]]) -> pd.DataFrame:
    """Converts a list of metric summary dictionaries into a Pandas DataFrame."""
    return pd.DataFrame(results)
