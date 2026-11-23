"""Causality regressions for the completion-based transfer engine."""

import pytest

from phoenix.routing import SprayAndWait
from phoenix.simulator.contacts import ContactEvent, ContactEventType
from phoenix.simulator.control import ControlModel
from phoenix.simulator.runner import SimulationRunner
from phoenix.simulator.workload import WorkloadItem


def message(name="m", source="A", destination="B", *, created=0, size=1024, ttl=100):
    return WorkloadItem(name, source, destination, created, ttl, size, 1, 42)


def prepare(windows, workload, *, policy="direct", **kwargs):
    # These regressions isolate payload serialization; control-exchange cost has its own tests.
    kwargs.setdefault("control_model", ControlModel.free())
    runner = SimulationRunner(policy, **kwargs)
    contacts = []
    for i, (a, b, start, end, bps) in enumerate(windows):
        contacts.extend(
            [
                ContactEvent(f"{i}-up", ContactEventType.CONTACT_UP, start, a, b, bps),
                ContactEvent(f"{i}-down", ContactEventType.CONTACT_DOWN, end, a, b, bps),
            ]
        )
    runner.schedule_contacts(contacts)
    runner.schedule_workload(workload)
    return runner


def test_delivery_uses_serialization_time_not_contact_closure():
    runner = prepare([("A", "B", 0, 10, 1_000_000)], [message()])
    runner.run()
    assert runner.metrics.delays == pytest.approx([0.008192])


def test_late_message_cannot_spend_capacity_from_before_its_creation():
    runner = prepare([("A", "B", 0, 10, 800)], [message(created=9.5, size=100)])
    runner.run()
    assert runner.metrics.messages_delivered == 0


def events(runner, kind):
    return [event for event in runner.events if event["type"] == kind]


def assert_ledger(runner):
    assert runner.metrics.attempted_transmissions == (
        runner.metrics.total_transmissions + runner.metrics.aborted_transmissions
    )
    assert not runner.transfer_engine.pending
    assert not runner.transfer_engine.incoming
    assert not runner.transfer_engine.outgoing_tokens
    assert (
        sum(
            e["wire_bits"]
            for e in runner.events
            if e["type"] in {"transfer_completed", "transfer_aborted"}
        )
        == runner.metrics.wire_bits_sent
    )


def test_abort_counts_partial_bytes_without_hops_or_receiver_copy():
    runner = prepare([("A", "B", 0, 10, 800)], [message(created=9.5, size=100)])
    runner.run()
    assert runner.metrics.total_bytes_forwarded == 0
    assert runner.metrics.wasted_wire_bits == 400
    assert runner.metrics.total_transmissions == 0
    assert not runner.node_buffers["B"]
    assert runner.node_buffers["A"]["m"].hop_count == 0
    assert events(runner, "transfer_aborted")[0]["reason"] == "contact_down"
    assert_ledger(runner)


def test_both_directions_serialize_on_one_shared_contact():
    runner = prepare(
        [("A", "B", 0, 3, 800)], [message("ab", size=100), message("ba", "B", "A", size=100)]
    )
    runner.run()
    assert [e["time"] for e in events(runner, "transfer_started")] == [0, 1]
    assert [e["time"] for e in events(runner, "transfer_completed")] == [1, 2]
    assert runner.metrics.wire_bits_sent == 1600
    assert_ledger(runner)


def test_independent_contacts_may_send_in_parallel():
    runner = prepare(
        [("A", "B", 0, 3, 800), ("C", "D", 0, 3, 800)],
        [message("ab", size=100), message("cd", "C", "D", size=100)],
    )
    runner.run()
    assert [e["time"] for e in events(runner, "transfer_completed")] == [1, 1]
    assert_ledger(runner)


def test_receive_completion_wakes_onward_contact_without_instant_multi_hop():
    runner = prepare(
        [("A", "B", 0, 5, 800), ("B", "C", 0, 5, 800)],
        [message(destination="C", size=100)],
        policy="epidemic",
    )
    runner.run()
    assert [e["time"] for e in events(runner, "transfer_completed")] == [1, 2]
    assert runner.metrics.delays == [2]
    assert runner.metrics.hop_counts == [2]
    assert_ledger(runner)


def test_onward_contact_cannot_use_a_message_before_it_finishes_arriving():
    runner = prepare(
        [("A", "B", 0, 3, 800), ("B", "C", 0, 1, 800)],
        [message(destination="C", size=200)],
        policy="epidemic",
    )
    runner.run()
    assert runner.metrics.messages_delivered == 0
    assert runner.metrics.total_transmissions == 1
    assert not runner.node_buffers["C"]
    assert_ledger(runner)


def test_waiting_message_starts_only_when_link_becomes_idle():
    runner = prepare(
        [("A", "B", 0, 3, 800)],
        [message("first", size=100), message("second", created=0.5, size=100)],
    )
    runner.run()
    assert [e["time"] for e in events(runner, "transfer_started")] == [0, 1]
    assert runner.metrics.delays == [1, 1.5]
    assert_ledger(runner)


@pytest.mark.parametrize("created,end,size,bps", [(0, 1, 100, 800), (0.1, 0.3, 2, 80)])
def test_completion_exactly_at_contact_end_succeeds_without_rounding_tolerance(
    created, end, size, bps
):
    runner = prepare([("A", "B", 0, end, bps)], [message(created=created, size=size)])
    runner.run()
    assert runner.metrics.messages_delivered == 1
    assert events(runner, "transfer_completed")[0]["time"] == end
    assert_ledger(runner)


@pytest.mark.parametrize("ttl,wasted_bytes", [(0.5, 50), (1, 100)])
def test_expiry_during_or_exactly_at_completion_aborts(ttl, wasted_bytes):
    runner = prepare([("A", "B", 0, 3, 800)], [message(size=100, ttl=ttl)])
    runner.run()
    assert runner.metrics.messages_delivered == 0
    assert runner.metrics.messages_expired == 1
    assert runner.metrics.wasted_wire_bits == wasted_bytes * 8
    assert events(runner, "transfer_aborted")[0]["time"] == ttl
    assert events(runner, "transfer_aborted")[0]["reason"] == "message_expired"
    assert not runner.node_buffers["A"] and not runner.node_buffers["B"]
    assert_ledger(runner)


def test_message_created_exactly_at_contact_closure_cannot_start_there():
    runner = prepare([("A", "B", 0, 1, 800)], [message(created=1, size=100)])
    runner.run()
    assert runner.metrics.attempted_transmissions == 0
    assert runner.metrics.messages_delivered == 0


def test_reconnect_restarts_whole_message_and_ignores_old_completion():
    runner = prepare([("A", "B", 0, 0.5, 800), ("A", "B", 0.5, 2, 800)], [message(size=100)])
    runner.run()
    assert [e["time"] for e in events(runner, "transfer_completed")] == [1.5]
    assert runner.metrics.messages_delivered == 1
    assert runner.metrics.total_transmissions == 1
    assert runner.metrics.wasted_wire_bits == 400
    assert runner.metrics.wire_bits_sent == 1200
    assert_ledger(runner)


def test_horizon_finalizes_partial_send_and_a_later_call_retries_whole_payload():
    runner = prepare([("A", "B", 0, 10, 800)], [message(size=100)])
    runner.run(until=0.25)
    assert runner.metrics.messages_delivered == 0
    assert events(runner, "transfer_aborted")[0]["reason"] == "observation_end"
    assert runner.metrics.wasted_wire_bits == 200
    assert_ledger(runner)
    runner.run(until=2)
    assert runner.metrics.delays == [1.25]
    assert runner.metrics.attempted_transmissions == 2
    assert_ledger(runner)


def test_source_copy_tokens_cannot_be_spent_by_simultaneous_contacts():
    runner = prepare(
        [("A", "B", 0, 4, 800), ("A", "C", 0, 4, 800), ("A", "D", 0, 4, 800)],
        [message(destination="Z", size=100)],
        policy="spray_wait",
    )
    runner.node_policies["A"] = SprayAndWait(initial_tokens=3)
    runner.run()
    assert (
        sum(buffer["m"].copy_tokens for buffer in runner.node_buffers.values() if "m" in buffer)
        == 3
    )
    assert runner.node_buffers["A"]["m"].copy_tokens == 1
    assert runner.metrics.total_transmissions == 2
    assert [e["time"] for e in events(runner, "transfer_started")] == [0, 1]
    assert_ledger(runner)


def test_failed_send_does_not_commit_tokens_and_retry_retains_odd_budget():
    runner = prepare(
        [("A", "B", 0, 0.5, 800), ("A", "B", 1, 3, 800)],
        [message(destination="Z", size=100)],
        policy="spray_wait",
    )
    runner.node_policies["A"] = SprayAndWait(initial_tokens=3)
    runner.run(until=0.5)
    assert runner.node_buffers["A"]["m"].copy_tokens == 3
    assert runner.node_policies["A"]._tokens_for("m") == 3
    assert not runner.node_buffers["B"]
    runner.run(until=3)
    assert runner.node_buffers["A"]["m"].copy_tokens == 2
    assert runner.node_buffers["B"]["m"].copy_tokens == 1
    assert runner.metrics.total_transmissions == 1
    assert_ledger(runner)


def test_unbudgeted_copies_can_use_independent_links_concurrently():
    runner = prepare(
        [("A", "B", 0, 3, 800), ("A", "C", 0, 3, 800)],
        [message(destination="Z", size=100)],
        policy="epidemic",
    )
    runner.run()
    assert [e["time"] for e in events(runner, "transfer_completed")] == [1, 1]
    assert_ledger(runner)


def test_receiver_reservation_prevents_two_incoming_copies_of_one_message():
    runner = prepare(
        [
            ("A", "B", 0, 1, 8000),
            ("A", "C", 0, 1, 8000),
            ("B", "D", 1, 3, 800),
            ("C", "D", 1, 3, 800),
        ],
        [message(destination="Z", size=100)],
        policy="epidemic",
    )
    runner.run()
    assert len([e for e in events(runner, "transfer_started") if e["target"] == "D"]) == 1
    assert runner.node_buffers["D"]["m"].hop_count == 2
    assert_ledger(runner)


def test_configured_overhead_consumes_serialization_time_and_wire_bytes():
    runner = prepare([("A", "B", 0, 3, 800)], [message(size=100)], transfer_overhead_bytes=28)
    runner.run()
    assert runner.metrics.delays == [1.28]
    assert runner.metrics.total_bytes_forwarded == 100
    assert runner.metrics.wire_bits_sent == 1024
    assert_ledger(runner)


def test_partial_wire_accounting_has_bit_precision():
    runner = prepare([("A", "B", 0, 0.25, 8)], [message(size=10)])
    runner.run()
    assert runner.metrics.wasted_wire_bits == 2
    assert runner.metrics.summary()["wasted_wire_bytes"] == 0.25
    assert_ledger(runner)


def test_scheduler_does_not_use_future_contact_end_to_skip_a_large_candidate():
    runner = prepare(
        [("A", "B", 0, 1, 800)], [message("large", size=200), message("small", size=50)]
    )
    runner.run()
    assert runner.metrics.messages_delivered == 0
    assert events(runner, "transfer_started")[0]["message_id"] == "large"
    assert_ledger(runner)


def test_delivering_hop_ack_cancels_its_own_other_inflight_copy_honestly():
    # A learns delivery from B's completion acknowledgement, so it stops its send to C;
    # the partial bits already sent to C are counted as wasted.
    runner = prepare(
        [("A", "B", 0, 3, 800), ("A", "C", 0, 3, 400)], [message(size=100)], policy="epidemic"
    )
    runner.run()
    assert runner.metrics.messages_delivered == 1
    assert events(runner, "transfer_aborted")[0]["reason"] == "receipt_known"
    assert runner.metrics.wire_bits_sent == 1200
    assert_ledger(runner)


def test_default_horizon_is_last_input_not_future_expiry_or_cancelled_completion():
    runner = prepare([("A", "B", 0, 1, 8)], [message(size=100, ttl=10000)])
    runner.run()
    assert runner.current_time == 1
    assert runner.metrics.messages_expired == 0
    assert_ledger(runner)


def test_reset_clears_execution_state_and_preserves_observers_and_overhead():
    runner = prepare([("A", "B", 0, 0.5, 800)], [message(size=100)], transfer_overhead_bytes=10)
    seen = []
    runner.register_event_handler("CONTACT_EVENT", lambda event: seen.append(event.data.event_id))
    runner.run()
    runner.reset()
    assert runner.current_time == 0 and not runner.event_queue and not runner.events
    assert runner.transfer_engine.overhead_bytes == 10
    assert not runner.node_policies and not runner.message_expiries
    runner.schedule_contacts(
        [
            ContactEvent("up", ContactEventType.CONTACT_UP, 0, "A", "B", 800),
            ContactEvent("down", ContactEventType.CONTACT_DOWN, 1, "A", "B", 800),
        ]
    )
    runner.run()
    assert seen == ["0-up", "0-down", "up", "down"]


@pytest.mark.parametrize("policy", ["direct", "epidemic", "spray_wait", "prophet"])
def test_repeated_runs_are_deterministic_for_each_baseline(policy):
    observations = []
    for _ in range(2):
        runner = prepare(
            [("A", "B", 0, 0.5, 800), ("A", "B", 1, 4, 800)], [message(size=100)], policy=policy
        )
        runner.run()
        observations.append((runner.events, runner.metrics.summary()))
        assert_ledger(runner)
    assert observations[0] == observations[1]
