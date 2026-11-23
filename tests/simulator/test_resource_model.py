"""Stage 2 invariants: finite buffers, node-local receipts and charged control exchanges."""

import pytest

from phoenix.routing import EpidemicRouting
from phoenix.simulator.contacts import ContactEvent, ContactEventType
from phoenix.simulator.control import ControlModel
from phoenix.simulator.runner import SimulationRunner, main
from phoenix.simulator.scenarios import build_scenario
from phoenix.simulator.workload import WorkloadItem

FREE = ControlModel.free()


def message(name="m", source="A", destination="B", *, created=0, size=100, ttl=100, priority=1):
    return WorkloadItem(name, source, destination, created, ttl, size, priority, 42)


def prepare(windows, workload, *, policy="epidemic", **kwargs):
    runner = SimulationRunner(policy, **kwargs)
    contacts = []
    for i, (a, b, start, end, bps) in enumerate(windows):
        contacts += [
            ContactEvent(f"{i}-up", ContactEventType.CONTACT_UP, start, a, b, bps),
            ContactEvent(f"{i}-down", ContactEventType.CONTACT_DOWN, end, a, b, bps),
        ]
    runner.schedule_contacts(contacts)
    runner.schedule_workload(workload)
    return runner


def events(runner, kind):
    return [e for e in runner.events if e["type"] == kind]


def assert_resource_ledger(runner):
    assert not runner.transfer_engine.pending
    for buffer in runner.buffers.values():
        assert not buffer.reservations
        assert buffer.used_bytes == sum(m.payload_size for m in buffer.messages.values())
        if buffer.capacity_bytes is not None:
            assert buffer.peak_used_bytes <= buffer.capacity_bytes
    for event in events(runner, "buffer_occupancy"):
        if event["capacity_bytes"] is not None:
            assert event["used_bytes"] + event["reserved_bytes"] <= event["capacity_bytes"]
    control_bits = sum(
        e["wire_bits"]
        for e in runner.events
        if e["type"] in {"control_completed", "control_aborted"}
    )
    assert control_bits == runner.metrics.control_wire_bits
    assert runner.metrics.attempted_transmissions == (
        runner.metrics.total_transmissions + runner.metrics.aborted_transmissions
    )


class LowestPriorityEviction(EpidemicRouting):
    """Test-only eviction rule: drop the lowest-priority, then largest, held copies."""

    def choose_evictions(self, local_state, incoming, bytes_needed, now):
        victims, freed = [], 0
        for m in sorted(local_state.messages, key=lambda m: (m.priority, -m.payload_size)):
            if m.priority >= incoming.priority or freed >= bytes_needed:
                break
            victims.append(m.message_id)
            freed += m.payload_size
        return victims if freed >= bytes_needed else []


def install(runner, node, policy):
    runner.node_policies[node] = policy


# ----------------------------------------------------------------------------- buffers


def test_full_relay_buffer_changes_the_outcome():
    windows = [("A", "B", 0, 5, 8000), ("B", "C", 10, 15, 8000)]
    workload = [message("m1", "A", "C"), message("m2", "A", "C")]
    unlimited = prepare(windows, workload, control_model=FREE)
    unlimited.run()
    limited = prepare(windows, workload, control_model=FREE, node_buffer_capacities={"B": 100})
    limited.run()
    assert unlimited.metrics.messages_delivered == 2
    assert limited.metrics.messages_delivered == 1
    rejected = events(limited, "transfer_rejected")
    assert [(e["target"], e["reason"]) for e in rejected] == [("B", "buffer_full")]
    assert limited.metrics.rejected_transfers == 1
    assert limited.metrics.wire_bits_sent == 8 * 100 * 2  # A->B once, B->C once, never m2 to B.
    assert_resource_ledger(limited)


def test_source_rejection_is_distinct_from_expiry():
    runner = prepare(
        [("A", "B", 0, 5, 8000)],
        [message("big", size=500, ttl=2), message("ok", size=50)],
        control_model=FREE,
        buffer_capacity_bytes=100,
    )
    runner.run(until=10)
    assert runner.source_rejected_message_ids == {"big"}
    assert runner.metrics.source_rejections == 1
    assert events(runner, "source_rejected")[0]["reason"] == "exceeds_capacity"
    assert "big" not in runner.expired_message_ids
    assert runner.metrics.messages_delivered == 1
    assert_resource_ledger(runner)


def test_concurrent_receives_cannot_overbook_a_buffer():
    # A and C both offer B a 100-byte copy at once; B can hold only one.
    runner = prepare(
        [("A", "B", 0, 5, 800), ("B", "C", 0, 5, 800)],
        [message("a", "A", "D"), message("c", "C", "D")],
        control_model=FREE,
        node_buffer_capacities={"B": 150},
    )
    runner.run()
    held = set(runner.node_buffers["B"])
    assert len(held) == 1
    assert [e["reason"] for e in events(runner, "transfer_rejected")] == ["buffer_full"]
    assert_resource_ledger(runner)


def test_destination_delivery_needs_no_relay_buffer_space():
    runner = prepare(
        [("A", "B", 0, 5, 8000)],
        [message()],
        control_model=FREE,
        node_buffer_capacities={"B": 0},
    )
    runner.run()
    assert runner.metrics.messages_delivered == 1
    assert not runner.node_buffers["B"]


def test_policy_eviction_executes_atomically_at_completion():
    runner = prepare(
        [("A", "B", 0, 5, 800)],
        [message("urgent", "A", "C", size=100, priority=2), message("old", "B", "C", size=80)],
        control_model=FREE,
        node_buffer_capacities={"B": 100},
    )
    install(runner, "B", LowestPriorityEviction())
    runner.run()
    start = events(runner, "transfer_started")[0]
    assert start["planned_evictions"] == ["old"]
    evicted = events(runner, "evicted")
    assert [(e["node"], e["message_id"], e["incoming_message_id"]) for e in evicted] == [
        ("B", "old", "urgent")
    ]
    assert evicted[0]["time"] == pytest.approx(1.0)  # at completion, not at start
    assert set(runner.node_buffers["B"]) == {"urgent"}
    assert runner.buffers["B"].evicted == {"old": 1}
    assert runner.metrics.evictions == 1
    assert_resource_ledger(runner)


def test_aborted_transfer_returns_locked_victims_untouched():
    runner = prepare(
        [("A", "B", 0, 0.5, 800)],
        [message("urgent", "A", "C", size=100, priority=2), message("old", "B", "C", size=80)],
        control_model=FREE,
        node_buffer_capacities={"B": 100},
    )
    install(runner, "B", LowestPriorityEviction())
    runner.run()
    assert events(runner, "transfer_aborted")[0]["reason"] == "contact_down"
    assert set(runner.node_buffers["B"]) == {"old"}
    assert not events(runner, "evicted")
    assert_resource_ledger(runner)


def test_invalid_eviction_plan_is_rejected_loudly():
    class Bad(EpidemicRouting):
        def choose_evictions(self, local_state, incoming, bytes_needed, now):
            return ["not-held"]

    runner = prepare(
        [("A", "B", 0, 5, 800)],
        [message("x", "A", "C", size=100), message("y", "B", "C", size=80)],
        control_model=FREE,
        node_buffer_capacities={"B": 100},
    )
    install(runner, "B", Bad())
    with pytest.raises(ValueError, match="non-evictable"):
        runner.run()


def test_evicted_copy_may_be_reacquired_later():
    runner = prepare(
        [("A", "B", 0, 2, 800), ("C", "B", 3, 5, 800), ("A", "B", 6, 8, 800)],
        [
            message("n", "A", "Z", size=100, priority=1),
            message("u", "C", "Z", size=100, priority=2, created=2.5),
        ],
        control_model=FREE,
        node_buffer_capacities={"B": 100},
    )
    install(runner, "B", LowestPriorityEviction())
    runner.run()
    assert runner.buffers["B"].evicted == {"n": 1}
    # B now holds "u" (priority 2) and refuses "n" again because it cannot evict higher priority.
    assert set(runner.node_buffers["B"]) == {"u"}
    assert events(runner, "transfer_rejected")[-1]["reason"] == "buffer_full"
    assert_resource_ledger(runner)


def test_evicted_copy_is_reacquired_when_space_exists():
    runner = prepare(
        [("A", "B", 0, 2, 800), ("C", "B", 3, 5, 800), ("A", "B", 6, 8, 800)],
        [
            message("n", "A", "Z", size=100, priority=1),
            message("u", "C", "Y", size=100, priority=2, created=2.5, ttl=4),
        ],
        control_model=FREE,
        node_buffer_capacities={"B": 100},
    )
    install(runner, "B", LowestPriorityEviction())
    runner.run()
    # "u" expired at 6.5 s, freeing space; "n" was evicted once and is accepted again.
    assert runner.buffers["B"].evicted == {"n": 1}
    assert set(runner.node_buffers["B"]) == {"n"}
    assert_resource_ledger(runner)


# ----------------------------------------------------------------------------- receipts


def test_receipt_travels_through_a_later_contact_exchange_and_costs_bytes():
    windows = [("A", "B", 0, 1, 8000), ("B", "C", 2, 3, 8000), ("A", "B", 4, 5, 8000)]
    runner = prepare(windows, [message("m", "A", "C")])
    runner.run(until=3.5)
    assert "m" in runner.node_buffers["A"]  # stale until A meets someone who knows
    runner.run(until=6)
    assert "m" not in runner.node_buffers["A"]
    learned = [e for e in events(runner, "receipt_learned") if e["node"] == "A"]
    # Compact (delta) second A<->B meeting: A's inventory is unchanged since it last told B,
    # so only its header; B sends a header and the one new receipt. Learned on completion.
    control_bits = 8 * (32 + (32 + 24))
    assert learned == [
        {
            "type": "receipt_learned",
            "time": pytest.approx(4 + control_bits / 8000),
            "node": "A",
            "message_id": "m",
            "via": "B",
        }
    ]
    last = events(runner, "control_completed")[-1]
    assert last["wire_bits"] == control_bits
    assert last["receipt_entries"] == 1
    assert_resource_ledger(runner)


def test_relay_wastes_a_redundant_copy_before_learning_of_delivery():
    windows = [("A", "B", 0, 1, 8000), ("A", "D", 2, 3, 8000), ("B", "C", 4, 5, 8000)]
    runner = prepare(windows, [message("m", "A", "D")], control_model=FREE)
    runner.run()
    assert runner.metrics.messages_delivered == 1
    completed = events(runner, "transfer_completed")
    assert [(e["source"], e["target"], e["redundant"]) for e in completed] == [
        ("A", "B", False),
        ("A", "D", False),
        ("B", "C", True),
    ]
    assert runner.metrics.redundant_transmissions == 1


def test_destination_refuses_a_second_copy_and_counts_one_delivery():
    windows = [("A", "C", 0, 1, 8000), ("A", "B", 2, 3, 8000), ("C", "B", 4, 5, 8000)]
    runner = prepare(windows, [message("m", "A", "B")], control_model=FREE)
    runner.run()
    assert runner.metrics.messages_delivered == 1
    assert len(events(runner, "delivered")) == 1
    assert not [e for e in events(runner, "transfer_started") if e["source"] == "C"]
    # C learns the receipt in the B<->C exchange and purges before offering anything.
    assert "m" not in runner.node_buffers["C"]
    assert any(e["node"] == "C" and e["via"] == "B" for e in events(runner, "receipt_learned"))


def test_receipts_are_discarded_at_message_expiry():
    runner = prepare([("A", "B", 0, 1, 8000)], [message(ttl=5)], control_model=FREE)
    runner.run(until=4)
    assert set(runner.node_receipts["A"]) == {"m"} and set(runner.node_receipts["B"]) == {"m"}
    runner.run(until=6)
    assert not runner.node_receipts["A"] and not runner.node_receipts["B"]


def test_policy_receipt_hook_fires_only_on_local_knowledge():
    seen = []

    class Recording(EpidemicRouting):
        def __init__(self, name):
            self.name = name

        def on_receipt(self, receipt, from_peer, now):
            seen.append((self.name, receipt.message_id, from_peer, now))

    windows = [("A", "B", 0, 1, 8000), ("B", "C", 2, 3, 8000)]
    runner = prepare(windows, [message("m", "A", "C")], control_model=FREE)
    for node in "ABC":
        install(runner, node, Recording(node))
    runner.run()
    assert sorted(name for name, *_ in seen) == ["B", "C"]


# ----------------------------------------------------------------------------- control


def test_control_exchange_delays_payload_by_calculated_time():
    runner = prepare([("A", "B", 0, 5, 800)], [message(size=100)], policy="direct")
    runner.run()
    control = (32 + 16) + 32  # A advertises one inventory entry; B advertises none.
    assert runner.metrics.delays == pytest.approx([(8 * control + 800) / 800])
    assert runner.metrics.control_wire_bits == 8 * control
    assert_resource_ledger(runner)


def test_contact_too_short_for_control_sends_no_payload_and_wastes_control_bits():
    calls = []

    class Recording(EpidemicRouting):
        def on_contact_up(self, local_state, peer_summary, now):
            calls.append(now)

    runner = prepare([("A", "B", 0, 0.5, 800)], [message(size=10)])
    install(runner, "A", Recording())
    runner.run()
    assert not calls
    assert runner.metrics.attempted_transmissions == 0
    assert runner.metrics.control_exchanges_aborted == 1
    assert runner.metrics.wasted_control_bits == 400
    assert_resource_ledger(runner)


@pytest.mark.parametrize(
    ("model", "estimate_bytes"), [(ControlModel.compact(), 10), (ControlModel.full(), 16)]
)
def test_prophet_estimates_are_charged_in_the_exchange(model, estimate_bytes):
    runner = prepare(
        [("A", "B", 0, 1, 8000), ("A", "B", 2, 3, 8000)], [], policy="prophet", control_model=model
    )
    runner.run()
    first, second = events(runner, "control_completed")
    assert first["estimate_entries"] == 0
    assert second["estimate_entries"] == 2  # each side now advertises P(self, peer)
    assert second["wire_bits"] == 8 * (2 * 32 + 2 * estimate_bytes)


def test_compact_repeat_meeting_sends_only_changes_and_full_resends_everything():
    windows = [("A", "B", 0, 1, 8000), ("A", "B", 2, 3, 8000)]
    workload = [message(f"m{i}", "A", "Z", size=10) for i in range(5)]
    compact = prepare(windows, workload, policy="direct")
    compact.run()
    full = prepare(windows, workload, policy="direct", control_model=ControlModel.full())
    full.run()
    c1, c2 = events(compact, "control_completed")
    f1, f2 = events(full, "control_completed")
    assert c1["wire_bits"] == f1["wire_bits"] == 8 * (32 + 5 * 16 + 32)  # first meeting: full
    assert c2["wire_bits"] == 8 * (32 + 32)  # nothing changed: headers only
    assert f2["wire_bits"] == f1["wire_bits"]
    assert events(compact, "control_started")[1]["delta_encoded"] == {"A": True, "B": True}
    # Policies see identical reconstructed state under both encodings.
    assert compact.peer_views == {} and full.peer_views == {}
    assert compact.last_exchanged[("A", "B")].inventory == {f"m{i}" for i in range(5)}


def test_compact_delta_counts_additions_and_removals():
    windows = [("A", "B", 0, 1, 8000), ("A", "B", 3, 4, 8000)]
    workload = [
        message("old", "A", "Z", size=10, ttl=2),  # expires before the second meeting
        message("new", "A", "Z", size=10, created=2.5),
    ]
    runner = prepare(windows, workload, policy="direct")
    runner.run()
    second = events(runner, "control_completed")[1]
    assert second["inventory_entries"] == 2  # "old" removed, "new" added
    assert second["wire_bits"] == 8 * (32 + 2 * 16 + 32)


def test_aborted_exchange_does_not_advance_the_delta_baseline():
    windows = [("A", "B", 0, 1, 8000), ("A", "B", 2, 2.001, 8000), ("A", "B", 3, 4, 8000)]
    workload = [message("m1", "A", "Z", size=10), message("m2", "A", "Z", size=10, created=1.5)]
    runner = prepare(windows, workload, policy="direct")
    runner.run()
    assert len(events(runner, "control_aborted")) == 1
    third = events(runner, "control_completed")[-1]
    # Still relative to the first completed exchange: only "m2" is new.
    assert third["inventory_entries"] == 1


def test_peer_view_is_the_advertised_snapshot_not_live_remote_state():
    # A gives C a copy of "m". Later A is busy sending "x" to B while C delivers "m" to B
    # on a faster link. A's view of B stays stale until B refuses A's offer of "m".
    runner = prepare(
        [("A", "C", 0, 1, 8000), ("A", "B", 2, 9, 800), ("C", "B", 2, 9, 8000)],
        [message("x", "A", "Z", size=200), message("m", "A", "Z", size=100)],
        control_model=FREE,
    )
    runner.run(until=3)
    assert "m" in runner.node_buffers["B"]  # ground truth: B already holds m (from C)
    assert "m" not in runner.peer_views[("A", "B")].inventory  # A has not been told
    assert runner.peer_views[("A", "B")].advertised_at == 2
    runner.run(until=8)
    refusals = [e for e in events(runner, "transfer_rejected") if e["message_id"] == "m"]
    assert [(e["source"], e["target"], e["reason"]) for e in refusals] == [("A", "B", "duplicate")]
    assert "m" in runner.peer_views[("A", "B")].inventory
    into_b = [
        e["source"]
        for e in events(runner, "transfer_completed")
        if e["message_id"] == "m" and e["target"] == "B"
    ]
    assert into_b == ["C"]
    assert_resource_ledger(runner)


def test_free_buffer_bytes_are_advertised():
    runner = prepare(
        [("A", "B", 0, 1, 8000)], [message(size=30)], control_model=FREE, buffer_capacity_bytes=100
    )
    runner.run(until=0)
    assert runner.peer_views[("B", "A")].free_buffer_bytes == 70
    assert runner.peer_views[("A", "B")].free_buffer_bytes == 100


# ----------------------------------------------------------------------------- integration


@pytest.mark.parametrize("policy", ["direct", "epidemic", "spray_wait", "prophet"])
def test_scenario_resource_invariants_hold_under_pressure(policy):
    scenario = build_scenario("hub_bottleneck", seed=7)
    runner = SimulationRunner(policy, buffer_capacity_bytes=4000)
    runner.schedule_contacts(scenario.contacts)
    runner.schedule_workload(list(scenario.workload))
    runner.run(until=scenario.end_time)
    assert_resource_ledger(runner)
    for node, buffer in runner.buffers.items():
        for m in buffer.messages.values():
            assert m.message_id not in runner.node_receipts[node]
    if policy == "spray_wait":
        for message_id in runner.message_expiries:
            held = [
                b[message_id].copy_tokens for b in runner.node_buffers.values() if message_id in b
            ]
            assert sum(held) <= 4


def test_cli_accepts_buffer_and_control_options(tmp_path, capsys):
    out = tmp_path / "run"
    main(
        [
            "--scenario",
            "hub_bottleneck",
            "--policy",
            "epidemic",
            "--buffer-bytes",
            "3000",
            "--control-model",
            "free",
            "--output-dir",
            str(out),
        ]
    )
    assert "3000-byte buffers" in capsys.readouterr().out
    import json

    data = json.loads((out / "results.json").read_text())
    resources = data["runs"][0]["transfer_model"]["resources"]
    assert resources["buffer_capacity_bytes"] == 3000
    assert resources["control"]["name"] == "free"


def test_second_run_restarts_a_control_exchange_cut_off_by_the_first_horizon():
    def make():
        return prepare([("A", "B", 0, 10, 800)], [message(size=100)], policy="direct")

    single = make()
    single.run(until=10)
    split = make()
    split.run(until=0.05)  # inside the 0.8 s exchange (80 bytes at 800 bit/s)
    assert events(split, "control_aborted")[0]["reason"] == "observation_end"
    split.run(until=10)
    assert single.metrics.messages_delivered == split.metrics.messages_delivered == 1
    # The retried exchange starts again from 0.05 s and is charged in full again.
    assert split.metrics.delays == pytest.approx([0.05 + 0.8 + 1.0])
    assert split.metrics.wasted_control_bits == 40
    assert_resource_ledger(split)


# ----------------------------------------------------------------------------- shared rule


def test_shared_rule_lets_a_baseline_evict_only_lower_priority_copies():
    windows = [("A", "B", 0, 5, 800)]
    workload = [
        message("urgent", "A", "C", size=100, priority=2),
        message("low", "B", "C", size=60, priority=0),
        message("normal", "B", "C", size=40, priority=1),
    ]
    reject = prepare(windows, workload, control_model=FREE, node_buffer_capacities={"B": 100})
    reject.run()
    shared = prepare(
        windows,
        workload,
        control_model=FREE,
        node_buffer_capacities={"B": 100},
        buffer_policy="evict_lower_priority",
    )
    shared.run()
    assert "urgent" not in reject.node_buffers["B"]
    assert not events(reject, "evicted")
    # Needs 100 bytes: "low" (priority 0) then "normal" (priority 1), both below urgent.
    assert [e["message_id"] for e in events(shared, "evicted")] == ["low", "normal"]
    assert set(shared.node_buffers["B"]) == {"urgent"}
    assert_resource_ledger(shared)


def test_shared_rule_never_evicts_equal_priority_and_rejects_if_not_enough():
    windows = [("A", "B", 0, 5, 800)]
    workload = [
        message("in", "A", "C", size=100, priority=1),
        message("low", "B", "C", size=30, priority=0),
        message("same", "B", "C", size=70, priority=1),
    ]
    runner = prepare(
        windows,
        workload,
        control_model=FREE,
        node_buffer_capacities={"B": 100},
        buffer_policy="evict_lower_priority",
    )
    runner.run()
    assert not events(runner, "evicted")
    assert set(runner.node_buffers["B"]) == {"low", "same"}
    assert events(runner, "transfer_rejected")[0]["reason"] == "buffer_full"


def test_policy_own_eviction_rule_takes_precedence_over_the_shared_rule():
    class KeepAll(EpidemicRouting):
        def choose_evictions(self, local_state, incoming, bytes_needed, now):
            return ()

    runner = prepare(
        [("A", "B", 0, 5, 800)],
        [message("urgent", "A", "C", size=100, priority=2), message("low", "B", "C", size=80)],
        control_model=FREE,
        node_buffer_capacities={"B": 100},
        buffer_policy="evict_lower_priority",
    )
    install(runner, "B", KeepAll())
    runner.run()
    assert not events(runner, "evicted")
    assert set(runner.node_buffers["B"]) == {"low"}


def test_unknown_buffer_policy_is_rejected():
    with pytest.raises(ValueError, match="Unknown buffer policy"):
        SimulationRunner("epidemic", buffer_policy="drop_random")
