# run "uv run pytest -v tests/routing/test_routing.py"
# for verification (all passed locally)

from phoenix.routing import (
    DirectDelivery,
    EpidemicRouting,
    LocalState,
    MessageView,
    PeerSummary,
    ProphetRouting,
    SprayAndWait,
)


def make_message(
    destination: str,
    message_id: str = "M1",
) -> MessageView:

    return MessageView(
        message_id=message_id,
        source_id="A",
        destination_id=destination,
        payload_size=100,
        expires_at=1000,
    )


def test_spray_and_wait_sends_message_during_spray():
    policy = SprayAndWait(initial_tokens=4)

    local = LocalState(
        node_id="A",
        messages=(
            MessageView(
                message_id="M1",
                source_id="A",
                destination_id="C",
                payload_size=100,
                expires_at=1000,
                copy_tokens=4,
            ),
        ),
    )

    peer = PeerSummary(
        peer_id="B",
        inventory=frozenset(),
    )

    transfers = policy.select_transfers(
        local_state=local,
        peer_summary=peer,
        capacity=10,
        now=100,
    )

    assert len(transfers) == 1

    transfer = transfers[0]

    assert transfer.message_id == "M1"
    assert transfer.peer_id == "B"
    assert transfer.reason == "spray"
    assert transfer.copy_tokens_before == 4
    assert transfer.copy_tokens_after == 2


def test_spray_and_wait_does_not_send_to_peer_with_message():
    policy = SprayAndWait(initial_tokens=4)

    local = LocalState(
        node_id="A",
        messages=(
            MessageView(
                message_id="M1",
                source_id="A",
                destination_id="C",
                payload_size=100,
                expires_at=1000,
                copy_tokens=4,
            ),
        ),
    )

    peer = PeerSummary(
        peer_id="B",
        inventory=frozenset({"M1"}),
    )

    transfers = policy.select_transfers(
        local_state=local,
        peer_summary=peer,
        capacity=10,
        now=100,
    )

    assert transfers == []


def test_spray_and_wait_wait_phase_sends_only_to_destination():
    policy = SprayAndWait(initial_tokens=1)

    local = LocalState(
        node_id="A",
        messages=(
            MessageView(
                message_id="M1",
                source_id="A",
                destination_id="C",
                payload_size=100,
                expires_at=1000,
                copy_tokens=1,
            ),
        ),
    )

    # B is NOT the destination.
    peer = PeerSummary(
        peer_id="B",
        inventory=frozenset(),
    )

    transfers = policy.select_transfers(
        local_state=local,
        peer_summary=peer,
        capacity=10,
        now=100,
    )

    assert transfers == []


def test_spray_and_wait_wait_phase_delivers_to_destination():
    policy = SprayAndWait(initial_tokens=1)

    local = LocalState(
        node_id="A",
        messages=(
            MessageView(
                message_id="M1",
                source_id="A",
                destination_id="C",
                payload_size=100,
                expires_at=1000,
                copy_tokens=1,
            ),
        ),
    )

    peer = PeerSummary(
        peer_id="C",
        inventory=frozenset(),
    )

    transfers = policy.select_transfers(
        local_state=local,
        peer_summary=peer,
        capacity=10,
        now=100,
    )

    assert len(transfers) == 1

    transfer = transfers[0]

    assert transfer.message_id == "M1"
    assert transfer.peer_id == "C"
    assert transfer.reason == "wait_destination"
    assert transfer.copy_tokens_before == 1
    assert transfer.copy_tokens_after == 0


def test_spray_and_wait_respects_capacity():
    policy = SprayAndWait(initial_tokens=4)

    messages = (
        MessageView(
            message_id="M1",
            source_id="A",
            destination_id="C",
            payload_size=100,
            expires_at=1000,
            copy_tokens=4,
        ),
        MessageView(
            message_id="M2",
            source_id="A",
            destination_id="C",
            payload_size=100,
            expires_at=1000,
            copy_tokens=4,
        ),
        MessageView(
            message_id="M3",
            source_id="A",
            destination_id="C",
            payload_size=100,
            expires_at=1000,
            copy_tokens=4,
        ),
    )

    local = LocalState(
        node_id="A",
        messages=messages,
    )

    peer = PeerSummary(
        peer_id="B",
        inventory=frozenset(),
    )

    transfers = policy.select_transfers(
        local_state=local,
        peer_summary=peer,
        capacity=2,
        now=100,
    )

    assert len(transfers) == 2


def test_spray_and_wait_preserves_odd_copy_budget():
    policy = SprayAndWait(initial_tokens=3)
    local = LocalState(node_id="A", messages=(make_message("C"),))
    peer = PeerSummary(peer_id="B")

    transfer = policy.select_transfers(local, peer, capacity=1, now=100)[0]

    assert transfer.copy_tokens_before == 3
    assert transfer.copy_tokens_after == 2
    assert transfer.copy_tokens_sent == 1
    assert transfer.copy_tokens_after + transfer.copy_tokens_sent == 3


def test_spray_and_wait_does_not_transfer_expired_message():
    policy = SprayAndWait(initial_tokens=4)

    local = LocalState(
        node_id="A",
        messages=(
            MessageView(
                message_id="M1",
                source_id="A",
                destination_id="B",
                payload_size=100,
                expires_at=100,
                copy_tokens=4,
            ),
        ),
    )

    peer = PeerSummary(
        peer_id="B",
        inventory=frozenset(),
    )

    transfers = policy.select_transfers(
        local_state=local,
        peer_summary=peer,
        capacity=10,
        now=100,
    )

    assert transfers == []


# ============================================================
# PRoPHET TESTS
# ============================================================


def test_prophet_direct_encounter_increases_predictability():
    policy = ProphetRouting()

    local = LocalState(
        node_id="A",
        messages=(),
    )

    peer = PeerSummary(
        peer_id="B",
        inventory=frozenset(),
        predictability={},
    )

    assert policy.get_predictability("B") == 0.0

    policy.on_contact_up(
        local_state=local,
        peer_summary=peer,
        now=100,
    )

    assert policy.get_predictability("B") == 0.75


def test_prophet_repeated_encounter_increases_predictability():
    policy = ProphetRouting()

    local = LocalState(
        node_id="A",
        messages=(),
    )

    peer = PeerSummary(
        peer_id="B",
        inventory=frozenset(),
        predictability={},
    )

    policy.on_contact_up(
        local_state=local,
        peer_summary=peer,
        now=100,
    )

    first_probability = policy.get_predictability("B")

    policy.on_contact_up(
        local_state=local,
        peer_summary=peer,
        now=101,
    )

    second_probability = policy.get_predictability("B")

    assert first_probability == 0.75
    assert second_probability > first_probability


def test_prophet_aging_reduces_predictability():
    policy = ProphetRouting()

    local = LocalState(
        node_id="A",
        messages=(),
    )

    peer = PeerSummary(
        peer_id="B",
        inventory=frozenset(),
        predictability={},
    )

    # First contact establishes P(A,B).
    policy.on_contact_up(
        local_state=local,
        peer_summary=peer,
        now=100,
    )

    before_aging = policy.get_predictability("B")

    assert before_aging == 0.75

    # Advance time beyond one aging interval.
    policy.on_contact_down(
        peer_id="B",
        now=101,
    )

    # Trigger another policy operation at the later time.
    policy.select_transfers(
        local_state=local,
        peer_summary=peer,
        capacity=0,
        now=101,
    )

    after_aging = policy.get_predictability("B")

    assert after_aging < before_aging


def test_prophet_forwards_when_peer_has_better_destination_predictability():
    policy = ProphetRouting()

    local = LocalState(
        node_id="A",
        messages=(
            MessageView(
                message_id="M1",
                source_id="A",
                destination_id="C",
                payload_size=100,
                expires_at=1000,
            ),
        ),
    )

    # B has a much better probability of reaching C.
    peer = PeerSummary(
        peer_id="B",
        inventory=frozenset(),
        predictability={
            "C": 0.80,
        },
    )

    # Give A a lower probability for C.
    policy.predictability["C"] = 0.20

    transfers = policy.select_transfers(
        local_state=local,
        peer_summary=peer,
        capacity=10,
        now=100,
    )

    assert len(transfers) == 1

    transfer = transfers[0]

    assert transfer.message_id == "M1"
    assert transfer.peer_id == "B"
    assert transfer.reason == "peer_has_better_destination_predictability"


def test_prophet_does_not_forward_when_peer_has_worse_predictability():
    policy = ProphetRouting()

    local = LocalState(
        node_id="A",
        messages=(
            MessageView(
                message_id="M1",
                source_id="A",
                destination_id="C",
                payload_size=100,
                expires_at=1000,
            ),
        ),
    )

    # B has a worse probability of reaching C.
    peer = PeerSummary(
        peer_id="B",
        inventory=frozenset(),
        predictability={
            "C": 0.20,
        },
    )

    # A has a better probability for C.
    policy.predictability["C"] = 0.80

    transfers = policy.select_transfers(
        local_state=local,
        peer_summary=peer,
        capacity=10,
        now=100,
    )

    assert transfers == []


def test_prophet_sends_directly_to_destination():
    policy = ProphetRouting()

    local = LocalState(
        node_id="A",
        messages=(
            MessageView(
                message_id="M1",
                source_id="A",
                destination_id="C",
                payload_size=100,
                expires_at=1000,
            ),
        ),
    )

    peer = PeerSummary(
        peer_id="C",
        inventory=frozenset(),
        predictability={},
    )

    transfers = policy.select_transfers(
        local_state=local,
        peer_summary=peer,
        capacity=10,
        now=100,
    )

    assert len(transfers) == 1

    transfer = transfers[0]

    assert transfer.message_id == "M1"
    assert transfer.peer_id == "C"
    assert transfer.reason == "peer_is_destination"


def test_prophet_does_not_transfer_expired_message():
    policy = ProphetRouting()

    local = LocalState(
        node_id="A",
        messages=(
            MessageView(
                message_id="M1",
                source_id="A",
                destination_id="C",
                payload_size=100,
                expires_at=100,
            ),
        ),
    )

    peer = PeerSummary(
        peer_id="B",
        inventory=frozenset(),
        predictability={
            "C": 0.99,
        },
    )

    policy.predictability["C"] = 0.01

    transfers = policy.select_transfers(
        local_state=local,
        peer_summary=peer,
        capacity=10,
        now=100,
    )

    assert transfers == []


def test_prophet_respects_capacity():
    policy = ProphetRouting()

    policy.predictability["C"] = 0.10

    messages = (
        MessageView(
            message_id="M1",
            source_id="A",
            destination_id="C",
            payload_size=100,
            expires_at=1000,
        ),
        MessageView(
            message_id="M2",
            source_id="A",
            destination_id="C",
            payload_size=100,
            expires_at=1000,
        ),
        MessageView(
            message_id="M3",
            source_id="A",
            destination_id="C",
            payload_size=100,
            expires_at=1000,
        ),
    )

    local = LocalState(
        node_id="A",
        messages=messages,
    )

    peer = PeerSummary(
        peer_id="B",
        inventory=frozenset(),
        predictability={
            "C": 0.90,
        },
    )

    transfers = policy.select_transfers(
        local_state=local,
        peer_summary=peer,
        capacity=2,
        now=100,
    )

    assert len(transfers) == 2


def test_direct_delivery_does_not_send_to_relay():
    policy = DirectDelivery()

    local = LocalState(
        node_id="A",
        messages=(make_message("C"),),
    )

    peer = PeerSummary(
        peer_id="B",
        inventory=frozenset(),
    )

    transfers = policy.select_transfers(
        local_state=local,
        peer_summary=peer,
        capacity=10,
        now=100,
    )

    assert transfers == []


def test_direct_delivery_sends_to_destination():
    policy = DirectDelivery()

    local = LocalState(
        node_id="A",
        messages=(make_message("B"),),
    )

    peer = PeerSummary(
        peer_id="B",
        inventory=frozenset(),
    )

    transfers = policy.select_transfers(
        local_state=local,
        peer_summary=peer,
        capacity=10,
        now=100,
    )

    assert len(transfers) == 1
    assert transfers[0].message_id == "M1"
    assert transfers[0].peer_id == "B"
    assert transfers[0].reason == "peer_is_destination"


def test_direct_delivery_respects_capacity():
    policy = DirectDelivery()

    messages = (
        make_message("B", "M1"),
        make_message("B", "M2"),
        make_message("B", "M3"),
    )

    local = LocalState(
        node_id="A",
        messages=messages,
    )

    peer = PeerSummary(
        peer_id="B",
        inventory=frozenset(),
    )

    transfers = policy.select_transfers(
        local_state=local,
        peer_summary=peer,
        capacity=2,
        now=100,
    )

    assert len(transfers) == 2


def test_expired_message_is_not_transferred():
    policy = DirectDelivery()

    message = MessageView(
        message_id="M1",
        source_id="A",
        destination_id="B",
        payload_size=100,
        expires_at=100,
    )

    local = LocalState(
        node_id="A",
        messages=(message,),
    )

    peer = PeerSummary(
        peer_id="B",
        inventory=frozenset(),
    )

    transfers = policy.select_transfers(
        local_state=local,
        peer_summary=peer,
        capacity=10,
        now=100,
    )

    assert transfers == []


def test_epidemic_sends_missing_message():

    policy = EpidemicRouting()

    local = LocalState(
        node_id="A",
        messages=(
            make_message("C", "M1"),
            make_message("C", "M2"),
            make_message("C", "M3"),
        ),
    )

    peer = PeerSummary(
        peer_id="B",
        inventory=frozenset({"M2"}),
    )

    transfers = policy.select_transfers(
        local_state=local,
        peer_summary=peer,
        capacity=10,
        now=100,
    )

    ids = {transfer.message_id for transfer in transfers}

    assert ids == {"M1", "M3"}


def test_epidemic_does_not_send_duplicate():

    policy = EpidemicRouting()

    local = LocalState(
        node_id="A",
        messages=(make_message("C", "M1"),),
    )

    peer = PeerSummary(
        peer_id="B",
        inventory=frozenset({"M1"}),
    )

    transfers = policy.select_transfers(
        local_state=local,
        peer_summary=peer,
        capacity=10,
        now=100,
    )

    assert transfers == []
