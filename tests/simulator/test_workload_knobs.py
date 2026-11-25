"""Experiment workload knobs and imported-trace scenarios keep defaults reproducible."""

from itertools import pairwise

import pytest

from phoenix.simulator.contacts import ContactEvent, ContactEventType
from phoenix.simulator.runner import main as runner_main
from phoenix.simulator.scenarios import (
    WorkloadOptions,
    build_scenario,
    build_trace_scenario,
)


def test_explicit_default_options_reproduce_the_original_workload_exactly():
    for name in ("community_ferry", "hub_bottleneck", "changing_contacts"):
        default = build_scenario(name, seed=101)
        explicit = build_scenario(name, seed=101, options=WorkloadOptions())
        assert default == explicit
    changing = build_scenario("changing_contacts", seed=101)
    assert changing == build_scenario("changing_contacts", seed=101, change_time=450.0)
    assert changing.phase_change_time == 450.0
    assert build_scenario("hub_bottleneck", seed=101).phase_change_time is None


def test_urgent_share_changes_only_the_class_mix():
    base = build_scenario("community_ferry", seed=7, count=400)
    heavy = build_scenario("community_ferry", seed=7, count=400, options=WorkloadOptions(0.5))
    none = build_scenario("community_ferry", seed=7, count=400, options=WorkloadOptions(0.0))
    share = lambda s: sum(m.priority == 2 for m in s.workload) / len(s.workload)
    assert 0.42 < share(heavy) < 0.58
    assert share(none) == 0
    assert 0.22 < share(base) < 0.38
    # Same random sequence: endpoints and creation times are identical, only classes change.
    assert [(m.source_id, m.creation_time) for m in base.workload] == [
        (m.source_id, m.creation_time) for m in heavy.workload
    ]


def test_urgent_burst_adds_urgent_messages_in_window_and_keeps_background_identical():
    base = build_scenario("hub_bottleneck", seed=3)
    options = WorkloadOptions(burst_count=25, burst_start=400.0, burst_duration=20.0)
    burst = build_scenario("hub_bottleneck", seed=3, options=options)
    extra = [m for m in burst.workload if m.workload_id.startswith("burst-")]
    assert len(extra) == 25
    assert all(m.priority == 2 and 400.0 <= m.creation_time <= 420.0 for m in extra)
    background = [m for m in burst.workload if not m.workload_id.startswith("burst-")]
    assert sorted(background, key=lambda m: m.workload_id) == sorted(
        base.workload, key=lambda m: m.workload_id
    )
    assert list(burst.workload) == sorted(
        burst.workload, key=lambda m: (m.creation_time, m.workload_id)
    )


def test_change_time_moves_the_contact_switch():
    def relay_contacts(scenario):
        return [
            e.time
            for e in scenario.contacts
            if e.event_type == ContactEventType.CONTACT_UP and "new-relay" in (e.node_a, e.node_b)
        ]

    # Leaves 6-10 (index >= 5) move first; leaf 6's slot is 10 s into a 45 s cycle.
    assert min(relay_contacts(build_scenario("changing_contacts", seed=1))) == 460.0
    assert (
        min(relay_contacts(build_scenario("changing_contacts", seed=1, change_time=300))) == 325.0
    )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"name": "hub_bottleneck", "change_time": 300.0},
        {"name": "changing_contacts", "change_time": 900.0},
        {"name": "hub_bottleneck", "options": WorkloadOptions(burst_count=5, burst_start=890.0)},
    ],
)
def test_invalid_knobs_are_rejected(kwargs):
    with pytest.raises(ValueError):
        build_scenario(seed=1, **kwargs)
    for bad in ({"urgent_share": -0.1}, {"burst_count": -1}, {"burst_duration": 0.0}):
        with pytest.raises(ValueError):
            WorkloadOptions(**bad)


def _contact(i, start, end, a="a", b="b"):
    return [
        ContactEvent(f"c{i}-up", ContactEventType.CONTACT_UP, start, a, b, 1000),
        ContactEvent(f"c{i}-down", ContactEventType.CONTACT_DOWN, end, a, b, 1000),
    ]


def test_trace_scenario_generates_a_mixed_workload_inside_the_trace_span():
    contacts = [
        *_contact(1, 0.0, 50.0),
        *_contact(2, 100.0, 150.0, "b", "c"),
        *_contact(3, 900.0, 1000.0, "a", "c"),
    ]
    scenario = build_trace_scenario("toy", contacts, seed=4, count=50)
    assert scenario.end_time == 1000.0
    assert all(200.0 <= m.creation_time <= 700.0 for m in scenario.workload)
    assert {m.source_id for m in scenario.workload} <= {"a", "b", "c"}
    assert {m.priority for m in scenario.workload} == {0, 1, 2}
    longer = build_trace_scenario("toy", contacts, seed=4, count=50, ttls={0: 6, 1: 4, 2: 2})
    assert {m.ttl_seconds for m in longer.workload} == {6, 4, 2}
    with pytest.raises(ValueError):
        build_trace_scenario("toy", [], seed=1)


def test_runner_accepts_knobs_for_scenarios_only(tmp_path, capsys):
    assert (
        runner_main(
            [
                "--scenario",
                "changing_contacts",
                "--workload-count",
                "10",
                "--policy",
                "direct",
                "--urgent-share",
                "0.5",
                "--burst-count",
                "3",
                "--change-time",
                "300",
            ]
        )
        == 0
    )
    assert "messages_created: 13" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        runner_main(["--urgent-share", "0.5"])


def test_random_communities_contacts_vary_by_seed_and_never_overlap_per_pair():
    first = build_scenario("random_communities", seed=1)
    assert first == build_scenario("random_communities", seed=1)
    assert first.contacts != build_scenario("random_communities", seed=2).contacts
    # Workload stays independent of the contact stream: same seed, same message plan.
    assert [m.creation_time for m in first.workload] == [
        m.creation_time for m in build_scenario("random_communities", seed=1).workload
    ]
    windows: dict[tuple[str, str], list[tuple[float, float]]] = {}
    ups = {}
    for event in first.contacts:
        key = tuple(sorted((event.node_a, event.node_b)))
        if event.event_type == ContactEventType.CONTACT_UP:
            ups[event.event_id.removesuffix("-up")] = event.time
        else:
            windows.setdefault(key, []).append(
                (ups[event.event_id.removesuffix("-down")], event.time)
            )
    for spans in windows.values():
        spans.sort()
        for (_, end), (start, _) in pairwise(spans):
            assert end < start
    nodes = {n for e in first.contacts for n in (e.node_a, e.node_b)}
    assert len(nodes) == 20 and all(e.time <= first.end_time for e in first.contacts)
