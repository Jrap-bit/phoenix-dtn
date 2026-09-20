from uuid import UUID

import pytest

from phoenix.core.message import Message, Priority, Receipt


def test_create_message() -> None:
    message = Message.create(
        source_id="node-A",
        destination_id="node-C",
        payload="Hello, Phoenix!",
        ttl_seconds=60,
        priority=Priority.HIGH,
        copy_tokens=4,
        now=1000.0,
    )

    UUID(message.message_id)

    assert message.source_id == "node-A"
    assert message.destination_id == "node-C"
    assert message.created_at == 1000.0
    assert message.expires_at == 1060.0
    assert message.priority is Priority.HIGH
    assert message.copy_tokens == 4
    assert message.hop_count == 0


def test_payload_size_uses_utf8_bytes() -> None:
    message = Message.create(
        source_id="node-A",
        destination_id="node-B",
        payload="Phoenix 🔥",
        ttl_seconds=60,
        now=1000.0,
    )

    assert message.payload_size == len("Phoenix 🔥".encode())


def test_message_expiry_boundary() -> None:
    message = Message.create(
        source_id="node-A",
        destination_id="node-B",
        payload="Test",
        ttl_seconds=60,
        now=1000.0,
    )

    assert message.is_expired(now=1059.9) is False
    assert message.is_expired(now=1060.0) is True
    assert message.is_expired(now=1061.0) is True


def test_message_serialization_round_trip() -> None:
    original = Message.create(
        source_id="node-A",
        destination_id="node-C",
        payload="Store-carry-forward",
        ttl_seconds=300,
        priority=Priority.NORMAL,
        copy_tokens=2,
        now=1000.0,
    )

    restored = Message.from_dict(original.to_dict())

    assert restored == original


def test_message_rejects_non_positive_ttl() -> None:
    with pytest.raises(ValueError, match="greater than zero"):
        Message.create(
            source_id="node-A",
            destination_id="node-B",
            payload="Test",
            ttl_seconds=0,
        )


def test_message_rejects_empty_node_id() -> None:
    with pytest.raises(ValueError, match="source_id cannot be empty"):
        Message.create(
            source_id="",
            destination_id="node-B",
            payload="Test",
            ttl_seconds=60,
        )


def test_message_rejects_invalid_priority() -> None:
    with pytest.raises(ValueError, match="priority"):
        Message.create(
            source_id="node-A",
            destination_id="node-B",
            payload="Test",
            ttl_seconds=60,
            priority=99,
        )


def test_message_rejects_incorrect_payload_size() -> None:
    message = Message.create(
        source_id="node-A",
        destination_id="node-B",
        payload="Test",
        ttl_seconds=60,
        now=1000.0,
    )

    data = message.to_dict()
    data["payload_size"] = message.payload_size + 1

    with pytest.raises(ValueError, match="payload_size"):
        Message.from_dict(data)


def test_receipt_creation_and_round_trip() -> None:
    message = Message.create(
        source_id="node-A",
        destination_id="node-C",
        payload="Test",
        ttl_seconds=60,
        now=1000.0,
    )

    receipt = Receipt.create(
        message_id=message.message_id,
        destination_id="node-C",
        reporting_node_id="node-C",
        delivered_at=1020.0,
    )

    UUID(receipt.receipt_id)

    restored = Receipt.from_dict(receipt.to_dict())

    assert restored == receipt
    assert restored.message_id == message.message_id
    assert restored.delivered_at == 1020.0
