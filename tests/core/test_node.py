from pathlib import Path
from typing import Any

import pytest

from phoenix.core.message import Message
from phoenix.core.node import MessageExpiredError, Node
from phoenix.core.storage import MessageStore


class FakeTransport:
    def __init__(self) -> None:
        self.callback = None
        self.sent: list[tuple[str, dict[str, Any]]] = []
        self.started = False

    async def start(self, on_frame) -> None:
        self.callback = on_frame
        self.started = True

    async def send(
        self,
        peer_id: str,
        frame: dict[str, Any],
    ) -> None:
        self.sent.append((peer_id, frame))

    async def connect(
        self,
        peer_id: str,
        host: str,
        port: int,
    ) -> None:
        del peer_id, host, port

    async def close_peer(self, peer_id: str) -> None:
        del peer_id

    async def stop(self) -> None:
        self.started = False


def make_node(tmp_path: Path, node_id: str) -> tuple[Node, FakeTransport]:
    transport = FakeTransport()
    store = MessageStore(tmp_path / f"{node_id}.db")

    node = Node(
        node_id,
        store=store,
        transport=transport,
        clock=lambda: 1000.0,
    )

    return node, transport


def test_node_creates_and_stores_message(tmp_path: Path) -> None:
    node, transport = make_node(tmp_path, "node-A")

    message = node.create_message(
        destination_id="node-C",
        payload="hello",
        ttl_seconds=60,
    )

    assert transport.sent == []
    assert node.store.get_message(message.message_id) == message

    node.store.close()


@pytest.mark.asyncio
async def test_node_sends_stored_message(tmp_path: Path) -> None:
    node, transport = make_node(tmp_path, "node-A")

    await node.start()

    try:
        message = node.create_message(
            destination_id="node-C",
            payload="hello",
            ttl_seconds=60,
        )

        await node.send_stored_message(
            "node-B",
            message.message_id,
        )

        assert transport.sent[0][0] == "node-B"
        assert transport.sent[0][1]["frame_type"] == "MESSAGE"
        assert transport.sent[0][1]["body"]["message"]["message_id"] == message.message_id
        assert transport.sent[0][1]["body"]["message"]["hop_count"] == 1
        assert node.store.get_message(message.message_id).hop_count == 0
    finally:
        await node.stop()


@pytest.mark.asyncio
async def test_destination_creates_receipt(tmp_path: Path) -> None:
    node, transport = make_node(tmp_path, "node-C")
    incoming_message = Message.create(
        source_id="node-A",
        destination_id="node-C",
        payload="hello",
        ttl_seconds=60,
        now=1000.0,
    )

    await node.start()

    try:
        await node._handle_frame(
            "node-A",
            {
                "protocol_version": 1,
                "frame_type": "MESSAGE",
                "sender_id": "node-A",
                "body": {"message": incoming_message.to_dict()},
            },
        )

        assert node.store.has_receipt(incoming_message.message_id)
        assert transport.sent[0][0] == "node-A"
        assert transport.sent[0][1]["frame_type"] == "RECEIPT"
    finally:
        await node.stop()


@pytest.mark.asyncio
async def test_duplicate_message_is_ignored(tmp_path: Path) -> None:
    node, transport = make_node(tmp_path, "node-B")
    incoming_message = Message.create(
        source_id="node-A",
        destination_id="node-C",
        payload="hello",
        ttl_seconds=60,
        now=1000.0,
    )

    await node.start()

    try:
        frame = {
            "protocol_version": 1,
            "frame_type": "MESSAGE",
            "sender_id": "node-A",
            "body": {"message": incoming_message.to_dict()},
        }

        await node._handle_frame("node-A", frame)
        await node._handle_frame("node-A", frame)

        assert node.store.contains(incoming_message.message_id)
        assert transport.sent == []
    finally:
        await node.stop()


@pytest.mark.asyncio
async def test_node_does_not_send_expired_message(tmp_path: Path) -> None:
    node, _transport = make_node(tmp_path, "node-A")
    message = node.create_message(destination_id="node-B", payload="late", ttl_seconds=1)
    node.clock = lambda: 1001.0

    with pytest.raises(MessageExpiredError):
        await node.send_stored_message("node-B", message.message_id)

    assert not node.store.contains(message.message_id)
    node.store.close()
