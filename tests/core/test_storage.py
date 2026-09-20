from pathlib import Path

import pytest

from phoenix.core.message import Message, Priority, Receipt
from phoenix.core.storage import BufferFullError, MessageStore


def make_message(
    *,
    payload: str = "hello",
    priority: Priority = Priority.NORMAL,
    now: float = 1000.0,
    ttl_seconds: float = 60.0,
) -> Message:
    return Message.create(
        source_id="node-A",
        destination_id="node-C",
        payload=payload,
        priority=priority,
        ttl_seconds=ttl_seconds,
        now=now,
    )


def test_put_and_get_message(tmp_path: Path) -> None:
    message = make_message()

    with MessageStore(tmp_path / "node.db") as store:
        assert store.put_message(message) is True
        assert store.contains(message.message_id) is True
        assert store.get_message(message.message_id) == message


def test_duplicate_message_is_not_stored_twice(tmp_path: Path) -> None:
    message = make_message()

    with MessageStore(tmp_path / "node.db") as store:
        assert store.put_message(message) is True
        assert store.put_message(message) is False
        assert store.buffer_status().message_count == 1


def test_message_survives_store_restart(tmp_path: Path) -> None:
    database_path = tmp_path / "node.db"
    message = make_message()

    with MessageStore(database_path) as store:
        store.put_message(message)

    with MessageStore(database_path) as reopened_store:
        assert reopened_store.get_message(message.message_id) == message


def test_list_pending_excludes_expired_messages(
    tmp_path: Path,
) -> None:
    active = make_message(
        payload="active",
        now=1000.0,
        ttl_seconds=100.0,
    )
    expired = make_message(
        payload="expired",
        now=900.0,
        ttl_seconds=50.0,
    )

    with MessageStore(tmp_path / "node.db") as store:
        store.put_message(active)
        store.put_message(expired)

        pending = store.list_pending(now=1000.0)

    assert pending == [active]


def test_pending_messages_are_ordered_by_priority(
    tmp_path: Path,
) -> None:
    low = make_message(
        payload="low",
        priority=Priority.LOW,
        now=1000.0,
    )
    high = make_message(
        payload="high",
        priority=Priority.HIGH,
        now=1001.0,
    )

    with MessageStore(tmp_path / "node.db") as store:
        store.put_message(low)
        store.put_message(high)

        pending = store.list_pending(now=1010.0)

    assert pending == [high, low]


def test_delete_expired_retains_seen_history(tmp_path: Path) -> None:
    message = make_message(now=1000.0, ttl_seconds=10.0)

    with MessageStore(tmp_path / "node.db") as store:
        store.put_message(message)

        assert store.delete_expired(now=1010.0) == 1
        assert store.contains(message.message_id) is False
        assert store.has_seen(message.message_id) is True

        assert store.put_message(message) is False


def test_buffer_capacity_is_enforced(tmp_path: Path) -> None:
    first = make_message(payload="12345")
    second = make_message(payload="6")

    with MessageStore(
        tmp_path / "node.db",
        max_buffer_bytes=5,
    ) as store:
        store.put_message(first)

        with pytest.raises(BufferFullError):
            store.put_message(second)


def test_buffer_status(tmp_path: Path) -> None:
    first = make_message(payload="abc")
    second = make_message(payload="Phoenix 🔥")

    with MessageStore(
        tmp_path / "node.db",
        max_buffer_bytes=100,
    ) as store:
        store.put_message(first)
        store.put_message(second)

        status = store.buffer_status()

    expected_bytes = len(b"abc") + len("Phoenix 🔥".encode())

    assert status.message_count == 2
    assert status.used_bytes == expected_bytes
    assert status.max_bytes == 100
    assert status.available_bytes == 100 - expected_bytes


def test_receipt_marks_message_delivered(tmp_path: Path) -> None:
    message = make_message()
    receipt = Receipt.create(
        message_id=message.message_id,
        destination_id="node-C",
        reporting_node_id="node-C",
        delivered_at=1020.0,
    )

    with MessageStore(tmp_path / "node.db") as store:
        store.put_message(message)

        assert store.record_receipt(receipt) is True
        assert store.has_receipt(message.message_id) is True
        assert store.list_pending(now=1010.0) == []

        assert store.remove_delivered(message.message_id) is True
        assert store.contains(message.message_id) is False
        assert store.has_seen(message.message_id) is True


def test_receipt_survives_restart(tmp_path: Path) -> None:
    database_path = tmp_path / "node.db"
    message = make_message()
    receipt = Receipt.create(
        message_id=message.message_id,
        destination_id="node-C",
        reporting_node_id="node-C",
        delivered_at=1020.0,
    )

    with MessageStore(database_path) as store:
        store.put_message(message)
        store.record_receipt(receipt)

    with MessageStore(database_path) as reopened_store:
        assert reopened_store.has_receipt(message.message_id) is True
        assert reopened_store.list_pending(now=1010.0) == []


def test_duplicate_receipt_is_ignored(tmp_path: Path) -> None:
    message = make_message()
    receipt = Receipt.create(
        message_id=message.message_id,
        destination_id="node-C",
        reporting_node_id="node-C",
        delivered_at=1020.0,
    )

    with MessageStore(tmp_path / "node.db") as store:
        store.put_message(message)

        assert store.record_receipt(receipt) is True
        assert store.record_receipt(receipt) is False
