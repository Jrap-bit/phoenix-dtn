"""Generated report tables come only from driver artifacts and refresh in place."""

import pytest

from phoenix.experiments import evaluate, report


@pytest.fixture(scope="module")
def eval_dirs(tmp_path_factory):
    root = tmp_path_factory.mktemp("report")
    common = ["--seeds", "1-2", "--workload-count", "16", "--resamples", "100"]
    policies = "phoenix,phoenix_fixed_copies,epidemic,big=spray_wait:initial_tokens=8"
    assert (
        evaluate.main(
            [
                "--scenario",
                "partitioned",
                "community_ferry",
                "--policies",
                policies,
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
                "phoenix,epidemic",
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


def test_render_produces_every_section_from_artifacts(eval_dirs):
    sections = report.render(eval_dirs / "main", [eval_dirs / "sweep"])
    assert {"setup", "negative-control", "impossible-deliveries"} <= set(sections)
    for scenario in ("partitioned", "community_ferry"):
        assert f"results-{scenario}" in sections
        assert "| big |" in sections[f"results-{scenario}"]
        # Comparators and ablations are split into separate tables.
        assert "| epidemic |" in sections[f"paired-{scenario}"]
        assert "| phoenix_fixed_copies |" in sections[f"ablations-{scenario}"]
        assert "phoenix_fixed_copies" not in sections[f"paired-{scenario}"]
    assert "buffer_bytes=unlimited" in sections["sweep-buffer_bytes-partitioned"]
    # The negative control lists every partitioned policy, and no delivery lacks a path.
    assert sections["negative-control"].count("| partitioned |") == 4
    assert sections["impossible-deliveries"] == "0"


def test_results_values_match_summary_csv(eval_dirs):
    runs = report.load_runs(eval_dirs / "main")
    run = next(r for r in runs if r["manifest"]["scenario"] == "community_ferry")
    entry = report._summary(run, "epidemic", "urgent_on_time_ratio")
    expected = f"{float(entry['mean']):.2f} [{float(entry['ci95_low']):.2f}, {float(entry['ci95_high']):.2f}]"
    assert expected in report.results_table(run)


def test_fill_document_replaces_known_blocks_and_reports_unknown(tmp_path):
    doc = (
        "Intro\n<!-- BEGIN GENERATED: setup -->\nold\n<!-- END GENERATED: setup -->\n"
        "<!-- BEGIN GENERATED: nope -->\nkeep\n<!-- END GENERATED: nope -->\n"
    )
    text, missing = report.fill_document(doc, {"setup": "| new |"})
    assert "| new |" in text and "old" not in text
    assert "keep" in text and missing == ["nope"]
    # Idempotent: filling again gives the same text.
    assert report.fill_document(text, {"setup": "| new |"})[0] == text


def test_fill_document_fills_a_freshly_created_empty_block():
    doc = "<!-- BEGIN GENERATED: setup -->\n<!-- END GENERATED: setup -->\n"
    text, missing = report.fill_document(doc, {"setup": "| new |"})
    assert text == "<!-- BEGIN GENERATED: setup -->\n| new |\n<!-- END GENERATED: setup -->\n"
    assert missing == []
    assert report.fill_document(text, {"setup": "| new |"})[0] == text
