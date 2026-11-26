"""Meaningful scenarios and trace diagnostics, independent of policy rankings."""

import pytest

from phoenix.simulator.contacts import ContactEvent, ContactEventType, load_contact_trace
from phoenix.simulator.diagnostics import contact_windows, relaxed_arrivals
from phoenix.simulator.scenarios import SCENARIOS, build_scenario
from phoenix.simulator.workload import WorkloadItem, load_workload


@pytest.mark.parametrize("name", SCENARIOS)
def test_reference_csv_copies_match_the_generator(name):
    # scenarios/reference/ holds readable seed-101 copies; regenerate them if this fails.
    scenario = build_scenario(name, seed=101)
    folder = f"scenarios/reference/{name}"
    assert tuple(load_contact_trace(f"{folder}/contacts.csv")) == scenario.contacts
    assert tuple(load_workload(f"{folder}/workload.csv")) == scenario.workload


@pytest.mark.parametrize("name", SCENARIOS)
def test_scenario_is_reproducible_and_uses_its_contact_nodes(name):
    scenario = build_scenario(name, seed=7)
    assert scenario == build_scenario(name, seed=7)
    if name == "random_communities":
        # The stochastic family draws contacts from its own seeded stream by design.
        assert scenario.contacts != build_scenario(name, seed=8).contacts
    else:
        assert scenario.contacts == build_scenario(name, seed=8).contacts
    assert scenario.workload != build_scenario(name, seed=8).workload
    windows = contact_windows(scenario.contacts)
    nodes = {node for window in windows for node in (window.a, window.b)}
    assert len(nodes) >= 10
    assert all(
        item.source_id in nodes and item.destination_id in nodes for item in scenario.workload
    )
    assert {item.priority for item in scenario.workload} == {0, 1, 2}
    assert len({item.payload_size for item in scenario.workload}) > 1
    assert min(item.creation_time for item in scenario.workload) >= 120
    assert max(window.end for window in windows) <= scenario.end_time


def test_partitioned_control_has_exactly_half_unreachable_messages():
    scenario = build_scenario("partitioned", seed=42, count=40)
    arrivals = relaxed_arrivals(
        contact_windows(scenario.contacts), scenario.workload, scenario.end_time
    )
    assert sum(arrival is None for arrival in arrivals.values()) == 20


def test_relaxed_path_respects_transfer_time_ttl_and_contact_order():
    windows = contact_windows(
        [
            ContactEvent("1", ContactEventType.CONTACT_UP, 0, "A", "B", 8),
            ContactEvent("2", ContactEventType.CONTACT_DOWN, 5, "A", "B", 8),
            ContactEvent("3", ContactEventType.CONTACT_UP, 4, "B", "C", 8),
            ContactEvent("4", ContactEventType.CONTACT_DOWN, 10, "B", "C", 8),
        ]
    )
    workload = [
        WorkloadItem("possible", "A", "C", 0, 20, 2, 1, 42),
        WorkloadItem("too-late", "A", "C", 4, 20, 2, 1, 42),
        WorkloadItem("expires", "A", "C", 0, 6, 2, 1, 42),
    ]
    assert relaxed_arrivals(windows, workload, 10) == {
        "possible": 6,
        "too-late": None,
        "expires": None,
    }


def test_unclosed_contact_is_rejected():
    with pytest.raises(ValueError, match="Unclosed"):
        contact_windows([ContactEvent("up", ContactEventType.CONTACT_UP, 0, "A", "B", 100)])


def test_hub_bottleneck_has_no_payload_larger_than_one_hub_contact():
    from phoenix.simulator.diagnostics import diagnose
    from phoenix.simulator.scenarios import build_scenario

    for seed in (42, 101, 105):
        scenario = build_scenario("hub_bottleneck", seed=seed)
        assert max(item.payload_size for item in scenario.workload) <= 1024
        findings, _ = diagnose(scenario.contacts, scenario.workload, scenario.end_time)
        assert "oversized_payload" not in {finding["code"] for finding in findings}
