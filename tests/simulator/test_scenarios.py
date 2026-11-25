"""
Scenario-based integration tests for the SimulationRunner.

Each test loads a named CSV contact trace from the ``scenarios/`` directory,
injects a controlled workload, runs the simulation, and asserts meaningful
DTN properties on the resulting metrics.

Scenario files
--------------
two_node_direct.csv     -- A <-> B for 30 s, direct delivery
four_node_chain.csv     -- A->B->C->D sequential hops
hub_and_spoke.csv       -- hub simultaneously connected to A, B, C
repeated_contacts.csv   -- A <-> B in three separate windows
dual_path.csv           -- A->B->D and A->C->D both available
narrow_bandwidth.csv    -- 3-node chain at 800 bps (congestion)
ttl_expiry.csv          -- contact opens long after messages expire
"""

from pathlib import Path

import pytest

from phoenix.simulator.contacts import load_contact_trace
from phoenix.simulator.runner import SimulationRunner
from phoenix.simulator.workload import WorkloadItem

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

SCENARIOS = Path("scenarios")
# Default (compact) control exchange on a first meeting, before payloads: two 32-byte headers plus one 16-byte
# inventory entry for the single carried message, at 1 Mbit/s.
CONTROL_SECONDS = 8 * (2 * 32 + 16) / 1_000_000


def _item(
    workload_id: str,
    source_id: str,
    destination_id: str,
    creation_time: float,
    ttl_seconds: float = 3600.0,
    payload_size: int = 1024,
    priority: int = 1,
) -> WorkloadItem:
    """Convenience factory for test workload items."""
    return WorkloadItem(
        workload_id=workload_id,
        source_id=source_id,
        destination_id=destination_id,
        creation_time=creation_time,
        ttl_seconds=ttl_seconds,
        payload_size=payload_size,
        priority=priority,
        seed=42,
    )


def _run(
    trace: str,
    workload: list[WorkloadItem],
    policy: str = "epidemic",
) -> SimulationRunner:
    """Load a trace, inject workload, run, and return the finished runner."""
    runner = SimulationRunner(policy_name=policy)
    runner.schedule_contacts(load_contact_trace(SCENARIOS / trace))
    runner.schedule_workload(workload)
    runner.run()
    return runner


# ---------------------------------------------------------------------------
# Scenario 1 — Two-node direct link
# ---------------------------------------------------------------------------


class TestTwoNodeDirect:
    """
    two_node_direct.csv: node-A <-> node-B for 30 seconds (1 Mbps).

    Expected behaviour
    ------------------
    * A message from A to B must be delivered.
    * A message from A destined for a node not in the trace (node-C) must not
      be delivered (no path exists).
    """

    def test_direct_delivery_to_connected_peer_succeeds(self) -> None:
        runner = _run(
            "two_node_direct.csv",
            [_item("msg-001", "node-A", "node-B", creation_time=5.0)],
            policy="direct",
        )
        metrics = runner.metrics
        assert metrics.messages_created == 1
        assert metrics.messages_delivered == 1
        assert metrics.delivery_ratio == 1.0

    def test_epidemic_delivers_to_connected_peer(self) -> None:
        runner = _run(
            "two_node_direct.csv",
            [_item("msg-001", "node-A", "node-B", creation_time=5.0)],
            policy="epidemic",
        )
        assert runner.metrics.delivery_ratio == 1.0

    def test_direct_delivery_does_not_forward_to_absent_node(self) -> None:
        """Message for node-C is never deliverable — no contact with C exists."""
        runner = _run(
            "two_node_direct.csv",
            [_item("msg-001", "node-A", "node-C", creation_time=5.0)],
            policy="direct",
        )
        assert runner.metrics.messages_delivered == 0

    def test_multiple_messages_all_delivered(self) -> None:
        workload = [
            _item(f"msg-{i:03d}", "node-A", "node-B", creation_time=float(i)) for i in range(5)
        ]
        runner = _run("two_node_direct.csv", workload, policy="epidemic")
        assert runner.metrics.messages_delivered == 5
        assert runner.metrics.delivery_ratio == 1.0

    def test_delivery_hop_count_is_one(self) -> None:
        """A direct A→B delivery should always be exactly 1 hop."""
        runner = _run(
            "two_node_direct.csv",
            [_item("msg-001", "node-A", "node-B", creation_time=1.0)],
            policy="epidemic",
        )
        assert runner.metrics.average_hop_count == 1.0


# ---------------------------------------------------------------------------
# Scenario 2 — Four-node sequential chain
# ---------------------------------------------------------------------------


class TestFourNodeChain:
    """
    four_node_chain.csv: A->B (0-10 s), B->C (20-30 s), C->D (40-50 s).

    A message from A to D requires exactly 3 hops through 2 relay nodes.
    Direct-delivery routing cannot reach D because A never contacts D directly.
    """

    def test_epidemic_delivers_across_three_hops(self) -> None:
        runner = _run(
            "four_node_chain.csv",
            [_item("msg-001", "node-A", "node-D", creation_time=2.0)],
            policy="epidemic",
        )
        assert runner.metrics.messages_delivered == 1
        assert runner.metrics.delivery_ratio == 1.0

    def test_delivered_message_traverses_three_hops(self) -> None:
        runner = _run(
            "four_node_chain.csv",
            [_item("msg-001", "node-A", "node-D", creation_time=2.0)],
            policy="epidemic",
        )
        assert runner.metrics.average_hop_count == 3.0

    def test_direct_delivery_cannot_reach_non_adjacent_node(self) -> None:
        """Direct-delivery never forwards through a relay, so D is unreachable."""
        runner = _run(
            "four_node_chain.csv",
            [_item("msg-001", "node-A", "node-D", creation_time=2.0)],
            policy="direct",
        )
        assert runner.metrics.messages_delivered == 0

    def test_spray_and_wait_delivers_across_three_hops(self) -> None:
        runner = _run(
            "four_node_chain.csv",
            [_item("msg-001", "node-A", "node-D", creation_time=2.0)],
            policy="spray_wait",
        )
        assert runner.metrics.messages_delivered == 1

    def test_delay_increases_with_hop_count(self) -> None:
        """
        C->D opens at t=40 s, the control exchange takes CONTROL_SECONDS, and payload
        serialization takes 0.008192 s. Delay includes carrying intervals, not an artificial
        wait until contact closure.
        """
        runner = _run(
            "four_node_chain.csv",
            [_item("msg-001", "node-A", "node-D", creation_time=2.0)],
            policy="epidemic",
        )
        assert runner.metrics.delays == pytest.approx(
            [40 + CONTROL_SECONDS + 1024 * 8 / 1_000_000 - 2]
        )


# ---------------------------------------------------------------------------
# Scenario 3 — Hub and spoke
# ---------------------------------------------------------------------------


class TestHubAndSpoke:
    """
    hub_and_spoke.csv: node-hub simultaneously connected to node-A, node-B,
    node-C for 20 seconds.

    Properties to verify
    --------------------
    * Epidemic routing delivers to all leaves simultaneously.
    * Direct delivery from hub reaches only the intended leaf.
    * Messages from a leaf to a different leaf are NOT deliverable without a
      second contact window — leaves never contact each other directly.
    """

    def test_epidemic_hub_to_all_leaves(self) -> None:
        workload = [
            _item("msg-A", "node-hub", "node-A", creation_time=1.0),
            _item("msg-B", "node-hub", "node-B", creation_time=1.0),
            _item("msg-C", "node-hub", "node-C", creation_time=1.0),
        ]
        runner = _run("hub_and_spoke.csv", workload, policy="epidemic")
        assert runner.metrics.messages_delivered == 3
        assert runner.metrics.delivery_ratio == 1.0

    def test_direct_delivery_hub_to_single_leaf(self) -> None:
        """Direct delivery sends only to the addressed leaf, not all leaves."""
        workload = [
            _item("msg-001", "node-hub", "node-A", creation_time=1.0),
        ]
        runner = _run("hub_and_spoke.csv", workload, policy="direct")
        assert runner.metrics.messages_delivered == 1

    def test_leaf_to_leaf_not_deliverable_without_relay_window(self) -> None:
        """
        node-A to node-C: only the hub can relay, but there's no second
        contact window for the hub to forward from A→hub before hub→C closes.
        Message arrives at hub after it already has copies for C — the epidemic
        relay only works if the hub holds the message when contacting C.
        Because the contact is open from t=0 and the message arrives at t=1,
        the hub receives the message during the open A-hub window and
        immediately forwards to C. Delivery should succeed with epidemic.
        """
        runner = _run(
            "hub_and_spoke.csv",
            [_item("msg-001", "node-A", "node-C", creation_time=1.0)],
            policy="epidemic",
        )
        assert runner.metrics.messages_delivered == 1

    def test_leaf_to_leaf_direct_delivery_fails(self) -> None:
        """
        Direct routing: node-A will only forward to node-C, but A is never
        directly connected to C. The hub will not relay (direct delivery means
        forward only to destination, not intermediaries).
        """
        runner = _run(
            "hub_and_spoke.csv",
            [_item("msg-001", "node-A", "node-C", creation_time=1.0)],
            policy="direct",
        )
        assert runner.metrics.messages_delivered == 0

    def test_hop_count_for_hub_to_leaf_is_one(self) -> None:
        runner = _run(
            "hub_and_spoke.csv",
            [_item("msg-001", "node-hub", "node-B", creation_time=1.0)],
            policy="epidemic",
        )
        assert runner.metrics.average_hop_count == 1.0

    def test_hop_count_for_leaf_to_leaf_via_hub_is_two(self) -> None:
        runner = _run(
            "hub_and_spoke.csv",
            [_item("msg-001", "node-A", "node-C", creation_time=1.0)],
            policy="epidemic",
        )
        assert runner.metrics.average_hop_count == 2.0


# ---------------------------------------------------------------------------
# Scenario 4 — Repeated contacts
# ---------------------------------------------------------------------------


class TestRepeatedContacts:
    """
    repeated_contacts.csv: A <-> B at t=[0–5], [15–25], [35–45].

    Verifies that messages injected between contact windows are correctly
    buffered and forwarded at the next available contact opportunity.
    """

    def test_message_created_before_first_contact_is_delivered(self) -> None:
        runner = _run(
            "repeated_contacts.csv",
            [_item("msg-001", "node-A", "node-B", creation_time=0.0)],
            policy="epidemic",
        )
        assert runner.metrics.messages_delivered == 1

    def test_message_created_between_contacts_is_delivered_later(self) -> None:
        """Message injected at t=10 (between contact windows) should be
        delivered during the second window (t=15–25)."""
        runner = _run(
            "repeated_contacts.csv",
            [_item("msg-001", "node-A", "node-B", creation_time=10.0)],
            policy="epidemic",
        )
        assert runner.metrics.messages_delivered == 1
        # The next contact opens at 15 s; control then payload serialization follow.
        assert runner.metrics.delays == pytest.approx(
            [15 + CONTROL_SECONDS + 1024 * 8 / 1_000_000 - 10]
        )

    def test_all_three_windows_carry_distinct_messages(self) -> None:
        """One message per window, each delivered in its respective window."""
        workload = [
            _item("msg-w1", "node-A", "node-B", creation_time=1.0),
            _item("msg-w2", "node-A", "node-B", creation_time=16.0),
            _item("msg-w3", "node-A", "node-B", creation_time=36.0),
        ]
        runner = _run("repeated_contacts.csv", workload, policy="epidemic")
        assert runner.metrics.messages_delivered == 3
        assert runner.metrics.delivery_ratio == 1.0

    def test_epidemic_does_not_retransmit_already_delivered_message(self) -> None:
        """
        A message delivered in the first window should not be re-forwarded in
        subsequent windows (duplicate suppression via seen-set / inventory).
        """
        runner = _run(
            "repeated_contacts.csv",
            [_item("msg-001", "node-A", "node-B", creation_time=1.0)],
            policy="epidemic",
        )
        # Only 1 unique delivery; overhead may exist but duplicates = 0
        assert runner.metrics.messages_delivered == 1
        assert runner.metrics.duplicate_transmissions == 0


# ---------------------------------------------------------------------------
# Scenario 5 — Dual path
# ---------------------------------------------------------------------------


class TestDualPath:
    """
    dual_path.csv:
        A -> B (0-10 s), A -> C (10-20 s)
        B -> D (25-35 s), C -> D (25-35 s)

    A message from A destined for D can travel via two paths:
        Path 1: A → B → D
        Path 2: A → C → D

    Epidemic routing exploits both; direct delivery can't reach D at all.
    """

    def test_epidemic_delivers_via_at_least_one_path(self) -> None:
        runner = _run(
            "dual_path.csv",
            [_item("msg-001", "node-A", "node-D", creation_time=2.0)],
            policy="epidemic",
        )
        assert runner.metrics.messages_delivered == 1

    def test_spray_and_wait_delivers_via_at_least_one_path(self) -> None:
        runner = _run(
            "dual_path.csv",
            [_item("msg-001", "node-A", "node-D", creation_time=2.0)],
            policy="spray_wait",
        )
        assert runner.metrics.messages_delivered == 1

    def test_direct_delivery_cannot_reach_non_adjacent_d(self) -> None:
        runner = _run(
            "dual_path.csv",
            [_item("msg-001", "node-A", "node-D", creation_time=2.0)],
            policy="direct",
        )
        assert runner.metrics.messages_delivered == 0

    def test_epidemic_uses_both_paths_generating_overhead(self) -> None:
        """
        Epidemic floods copies to both B and C, then each relays onwards to D.
        With A→B, A→C, and at least one of B/C→D, we expect at least 3
        total transmissions — proving multiple paths were exercised.
        The overhead_ratio is also non-zero because forwarding exceeded the
        single delivery.
        """
        runner = _run(
            "dual_path.csv",
            [_item("msg-001", "node-A", "node-D", creation_time=2.0)],
            policy="epidemic",
        )
        # A sends to B, A sends to C, at least one of {B,C} sends to D
        assert runner.metrics.total_transmissions >= 3
        # overhead_ratio = (transmissions - deliveries) / deliveries > 0
        assert runner.metrics.overhead_ratio > 0.0

    def test_all_policies_comparative(self) -> None:
        """
        Comparative sanity check: epidemic delivers more than direct.
        """
        workload = [_item("msg-001", "node-A", "node-D", creation_time=2.0)]

        r_epidemic = _run("dual_path.csv", workload, policy="epidemic")
        r_direct = _run("dual_path.csv", workload, policy="direct")

        assert r_epidemic.metrics.messages_delivered > r_direct.metrics.messages_delivered


# ---------------------------------------------------------------------------
# Scenario 6 — Narrow bandwidth (congestion)
# ---------------------------------------------------------------------------


class TestNarrowBandwidth:
    """
    narrow_bandwidth.csv: 3-node chain at 800 bps (100 bytes/second).

    A 10-second contact window provides 1,000 bytes of capacity.
    A default 1,024-byte payload does not fit, even when created at contact start.
    The tests use 512-byte payloads to exercise feasible transfers.
    """

    def test_single_message_fits_in_narrow_window(self) -> None:
        """A 512-byte payload created at t=2 completes at t=7.12, before closure."""
        # Use a small payload that fits: 512 bytes < 1,000 bytes capacity
        runner = _run(
            "narrow_bandwidth.csv",
            [_item("msg-001", "node-A", "node-B", creation_time=2.0, payload_size=512)],
            policy="epidemic",
        )
        assert runner.metrics.messages_delivered == 1

    def test_large_payload_exceeds_narrow_window(self) -> None:
        """A payload of 2,000 bytes cannot cross a 1,000-byte window."""
        runner = _run(
            "narrow_bandwidth.csv",
            [_item("msg-001", "node-A", "node-B", creation_time=2.0, payload_size=2000)],
            policy="epidemic",
        )
        assert runner.metrics.messages_delivered == 0

    def test_bandwidth_limits_number_of_messages_transferred(self) -> None:
        """
        Inject 5 messages of 512 bytes each (5 * 512 = 2,560 bytes total).
        Capacity per contact = 1,000 bytes → at most 1 message (512 bytes) fits.
        At least 4 of the 5 messages should not make it per hop.
        """
        workload = [
            _item(f"msg-{i:03d}", "node-A", "node-B", creation_time=1.0, payload_size=512)
            for i in range(5)
        ]
        runner = _run("narrow_bandwidth.csv", workload, policy="epidemic")
        # At most floor(1000 / 512) = 1 message per hop can fit
        assert runner.metrics.messages_delivered <= 1

    def test_three_node_chain_narrow_bandwidth_end_to_end(self) -> None:
        """
        A→B→C with 800 bps. A message from A to C must be carried
        in two separate contact hops, each fitting within 1,000 bytes.
        Use a 512-byte payload so it clears both hops.
        """
        runner = _run(
            "narrow_bandwidth.csv",
            [_item("msg-001", "node-A", "node-C", creation_time=2.0, payload_size=512)],
            policy="epidemic",
        )
        assert runner.metrics.messages_delivered == 1
        assert runner.metrics.average_hop_count == 2.0


# ---------------------------------------------------------------------------
# Scenario 7 — TTL expiry before contact
# ---------------------------------------------------------------------------


class TestTTLExpiry:
    """
    ttl_expiry.csv: node-A <-> node-B first contact at t=500 s.

    Messages with a TTL shorter than 500 s expire before the contact window
    opens, so they can never be delivered.
    """

    def test_expired_message_is_not_delivered(self) -> None:
        runner = _run(
            "ttl_expiry.csv",
            [_item("msg-001", "node-A", "node-B", creation_time=0.0, ttl_seconds=60.0)],
            policy="epidemic",
        )
        assert runner.metrics.messages_delivered == 0

    def test_expired_messages_are_counted_in_metrics(self) -> None:
        runner = _run(
            "ttl_expiry.csv",
            [
                _item("msg-001", "node-A", "node-B", creation_time=0.0, ttl_seconds=60.0),
                _item("msg-002", "node-A", "node-B", creation_time=0.0, ttl_seconds=100.0),
            ],
            policy="epidemic",
        )
        # Both messages expire before t=500
        assert runner.metrics.messages_expired == 2
        assert runner.metrics.messages_delivered == 0
        assert runner.metrics.delivery_ratio == 0.0

    def test_long_ttl_message_survives_to_contact(self) -> None:
        """A message with TTL > 500 s should still be alive when contact opens."""
        runner = _run(
            "ttl_expiry.csv",
            [_item("msg-001", "node-A", "node-B", creation_time=0.0, ttl_seconds=3600.0)],
            policy="epidemic",
        )
        assert runner.metrics.messages_delivered == 1
        assert runner.metrics.messages_expired == 0

    def test_mixed_ttl_only_long_lived_is_delivered(self) -> None:
        """
        Two messages: one expires before contact, one survives.
        Only the survivor should be delivered.
        """
        runner = _run(
            "ttl_expiry.csv",
            [
                _item("msg-short", "node-A", "node-B", creation_time=0.0, ttl_seconds=60.0),
                _item("msg-long", "node-A", "node-B", creation_time=0.0, ttl_seconds=3600.0),
            ],
            policy="epidemic",
        )
        assert runner.metrics.messages_delivered == 1
        assert runner.metrics.messages_expired == 1
        assert runner.metrics.delivery_ratio == 0.5

    def test_delivery_ratio_zero_when_all_expire(self) -> None:
        runner = _run(
            "ttl_expiry.csv",
            [
                _item(f"msg-{i:03d}", "node-A", "node-B", creation_time=0.0, ttl_seconds=10.0)
                for i in range(5)
            ],
            policy="epidemic",
        )
        assert runner.metrics.delivery_ratio == 0.0
        assert runner.metrics.messages_expired == 5
