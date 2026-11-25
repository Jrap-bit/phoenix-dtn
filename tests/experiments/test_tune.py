"""Tuning objective, tie-break and frozen policy entries; labelled policy parsing."""

import json

import pytest

from phoenix.experiments import evaluate, tune
from phoenix.simulator.engine import PHOENIX_VARIANTS, create_routing_policy


def _score(policy, value, objective, starved=0.0):
    return {
        "policy": policy,
        "value": value,
        "objective": objective,
        "normal_starved_ratio": starved,
    }


def _all_scores(overrides):
    scores = []
    for base, (_, values) in tune.TUNING_GRID.items():
        for value in values:
            scores.append(overrides.get((base, value), _score(base, value, 0.1)))
    return scores


def test_choose_takes_best_objective_then_lower_starvation_then_default():
    scores = _all_scores(
        {
            ("spray_wait", 8): _score("spray_wait", 8, 0.60),
            ("spray_wait", 16): _score("spray_wait", 16, 0.50),
            # Tie within 0.005: lower starvation wins.
            ("prophet", 0.5): _score("prophet", 0.5, 0.700, starved=0.2),
            ("prophet", 0.9): _score("prophet", 0.9, 0.698, starved=0.1),
            # Tie with equal starvation: the default (0.35) wins.
            ("phoenix", 0.0): _score("phoenix", 0.0, 0.501),
            ("phoenix", 0.35): _score("phoenix", 0.35, 0.500),
        }
    )
    chosen = tune.choose(scores)
    assert chosen["spray_wait"]["value"] == 8
    assert chosen["prophet"]["value"] == 0.9
    assert chosen["phoenix"]["value"] == 0.35
    assert chosen["phoenix"]["default"] == 0.35


def test_frozen_entries_are_valid_labelled_specs_and_ablations_inherit_phoenix_value():
    chosen = tune.choose(_all_scores({("phoenix", 0.1): _score("phoenix", 0.1, 0.9)}))
    entries = tune.frozen_entries(chosen)
    labels = [evaluate.split_label(e)[0] for e in entries]
    assert len(labels) == len(set(labels))
    assert set(PHOENIX_VARIANTS) <= set(labels)
    for entry in entries:
        label, spec = evaluate.split_label(entry)
        policy = create_routing_policy(spec)
        if label in PHOENIX_VARIANTS:
            assert policy.config.normal_credit_weight == 0.1
    assert {"direct", "epidemic", "priority_epidemic"} <= set(labels)


def test_tuning_grids_include_defaults_and_refuse_evaluation_seeds(tmp_path):
    for base, (param, values) in tune.TUNING_GRID.items():
        from phoenix.simulator.engine import policy_parameters

        assert policy_parameters(base)[param] in values
        assert 4 <= len(values) <= 5
    with pytest.raises(SystemExit):
        tune.main(["--seeds", "101-102", "--output-dir", str(tmp_path)])


def test_split_label_and_policy_file(tmp_path):
    assert evaluate.split_label("spray_wait:initial_tokens=8") == (
        "spray_wait:initial_tokens=8",
        "spray_wait:initial_tokens=8",
    )
    assert evaluate.split_label("phoenix=phoenix:normal_credit_weight=0.1") == (
        "phoenix",
        "phoenix:normal_credit_weight=0.1",
    )
    for bad in ("=phoenix", "phoenix=", "a:b=c=d:e"):
        if bad == "a:b=c=d:e":
            assert evaluate.split_label(bad)[0] == bad  # '=' after ':' is a parameter
            continue
        with pytest.raises(ValueError):
            evaluate.split_label(bad)
    path = tmp_path / "frozen.json"
    path.write_text(json.dumps({"policies": ["direct", "fast=spray_wait:initial_tokens=8"]}))
    assert evaluate.read_policy_entries(f"@{path}") == [
        "direct",
        "fast=spray_wait:initial_tokens=8",
    ]
    assert evaluate.read_policy_entries("all") == list(evaluate.BASELINE_POLICIES)


def test_driver_uses_labels_in_rows_and_specs_in_manifest_and_bundles(tmp_path):
    code = evaluate.main(
        [
            "--scenario",
            "partitioned",
            "--seeds",
            "1",
            "--workload-count",
            "10",
            "--policies",
            "direct,big=spray_wait:initial_tokens=8",
            "--resamples",
            "50",
            "--bundles",
            "--output-dir",
            str(tmp_path),
        ]
    )
    assert code == 0
    manifest = json.loads((tmp_path / "partitioned" / "manifest.json").read_text("utf-8"))
    assert manifest["policies"] == ["direct", "big"]
    assert manifest["policy_specs"]["big"] == "spray_wait:initial_tokens=8"
    assert manifest["policy_parameters"]["big"] == {"initial_tokens": 8}
    assert any(
        "--policy spray_wait:initial_tokens=8" in c
        for c in manifest["inputs"][0]["replay_commands"]
    )
    config = json.loads(
        (tmp_path / "partitioned" / "bundles" / "seed-1" / "configuration.json").read_text("utf-8")
    )
    assert config["policy_configuration"]["big"] == {"initial_tokens": 8}
