"""Phoenix and its ablations run as real policies in the common simulation engine."""

import json

import pytest

from phoenix.routing import PhoenixRouting
from phoenix.simulator.control import CONTROL_MODELS
from phoenix.simulator.engine import (
    PHOENIX_VARIANTS,
    SUPPORTED_POLICIES,
    SimulationRunner,
    create_routing_policy,
)
from phoenix.simulator.runner import main
from phoenix.simulator.scenarios import build_scenario


def _run(policy, scenario, *, buffer_bytes=None):
    runner = SimulationRunner(
        policy_name=policy,
        buffer_capacity_bytes=buffer_bytes,
        control_model=CONTROL_MODELS["compact"],
    )
    runner.schedule_contacts(scenario.contacts)
    runner.schedule_workload(list(scenario.workload))
    runner.run(until=scenario.end_time)
    return runner


def test_every_phoenix_variant_is_registered_with_its_own_configuration():
    assert set(PHOENIX_VARIANTS) <= set(SUPPORTED_POLICIES)
    flags = {
        "phoenix_no_relay_estimates": "use_relay_estimates",
        "phoenix_fixed_copies": "use_adaptive_source_copies",
        "phoenix_no_fairness_credit": "use_fairness_credit",
        "phoenix_shared_eviction": "use_joint_eviction",
    }
    default = create_routing_policy("phoenix")
    assert isinstance(default, PhoenixRouting)
    assert default.config == PHOENIX_VARIANTS["phoenix"]
    for name, flag in flags.items():
        policy = create_routing_policy(name.replace("_", "-").upper())
        assert isinstance(policy, PhoenixRouting)
        assert getattr(policy.config, flag) is False
        others = set(flags.values()) - {flag}
        assert all(getattr(policy.config, other) for other in others)
    # Each node gets an independent instance: no shared mutable history between nodes.
    assert create_routing_policy("phoenix") is not create_routing_policy("phoenix")
    assert create_routing_policy("phoenix").predictability is not default.predictability


def test_aliases_still_work_and_unknown_names_list_phoenix():
    assert type(create_routing_policy("spray-and-wait")).__name__ == "SprayAndWait"
    with pytest.raises(ValueError, match="phoenix_fixed_copies"):
        create_routing_policy("phoenix_turbo")


@pytest.mark.parametrize("policy", sorted(PHOENIX_VARIANTS))
def test_phoenix_variants_run_deterministically_with_consistent_accounting(policy):
    scenario = build_scenario("hub_bottleneck", seed=5, count=60)
    first = _run(policy, scenario, buffer_bytes=4000)
    second = _run(policy, scenario, buffer_bytes=4000)
    assert first.metrics.summary() == second.metrics.summary()
    assert first.events == second.events
    summary = first.metrics.summary()
    assert summary["messages_delivered"] <= summary["messages_created"] == 60
    if policy == "phoenix_no_relay_estimates":
        # Direct delivery only; hub leaves never meet their destinations (Direct also gets 0).
        assert summary["messages_delivered"] == 0
    else:
        assert summary["messages_delivered"] > 0
    assert summary["peak_buffer_bytes"] <= 4000
    # A delivery is logged once per logical message.
    delivered = [e["message_id"] for e in first.events if e["type"] == "delivered"]
    assert len(delivered) == len(set(delivered)) == summary["messages_delivered"]


def test_phoenix_never_delivers_across_the_permanent_partition():
    scenario = build_scenario("partitioned", seed=11, count=40)
    runner = _run("phoenix", scenario, buffer_bytes=8000)
    items = {item.workload_id: item for item in scenario.workload}
    for event in runner.events:
        if event["type"] == "delivered":
            item = items[event["message_id"]]
            assert item.source_id.split("-")[0] == item.destination_id.split("-")[0]


def test_phoenix_copy_tokens_are_never_minted_by_relays():
    scenario = build_scenario("community_ferry", seed=3, count=40)
    runner = _run("phoenix", scenario, buffer_bytes=8000)
    max_source = PHOENIX_VARIANTS["phoenix"].max_source_tokens
    for buffer in runner.node_buffers.values():
        for message in buffer.values():
            assert 0 <= message.copy_tokens <= max_source


def test_runner_cli_runs_phoenix_and_records_its_configuration(tmp_path, capsys):
    out = tmp_path / "bundle"
    assert (
        main(
            [
                "--scenario",
                "hub_bottleneck",
                "--workload-count",
                "30",
                "--policy",
                "phoenix_fixed_copies",
                "--buffer-bytes",
                "4000",
                "--output-dir",
                str(out),
            ]
        )
        == 0
    )
    assert "Policy: phoenix_fixed_copies" in capsys.readouterr().out
    config = json.loads((out / "configuration.json").read_text(encoding="utf-8"))
    recorded = config["policy_configuration"]["phoenix_fixed_copies"]
    assert recorded["use_adaptive_source_copies"] is False
    assert recorded["max_source_tokens"] == PHOENIX_VARIANTS["phoenix"].max_source_tokens
    assert config["policies"] == ["phoenix_fixed_copies"]
