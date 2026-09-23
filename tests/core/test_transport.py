import asyncio
from typing import Any

import pytest

from phoenix.core.transport import (
    PeerNotConnectedError,
    TCPTransport,
    TransportError,
)


@pytest.mark.asyncio
async def test_two_transports_exchange_frames() -> None:
    received_by_b: list[tuple[str, dict[str, Any]]] = []

    async def on_b_frame(
        peer_id: str,
        frame: dict[str, Any],
    ) -> None:
        received_by_b.append((peer_id, frame))

    transport_a = TCPTransport("node-A")
    transport_b = TCPTransport("node-B")

    await transport_a.start(lambda _peer, _frame: asyncio.sleep(0))
    await transport_b.start(on_b_frame)

    try:
        await transport_a.connect(
            "node-B",
            "127.0.0.1",
            transport_b.port,
        )

        await transport_a.send(
            "node-B",
            {
                "protocol_version": 1,
                "frame_type": "MESSAGE",
                "sender_id": "node-A",
                "body": {"text": "hello"},
            },
        )

        for _ in range(20):
            if any(frame.get("frame_type") == "MESSAGE" for _, frame in received_by_b):
                break

            await asyncio.sleep(0.01)

        message_frames = [
            (peer, frame) for peer, frame in received_by_b if frame.get("frame_type") == "MESSAGE"
        ]

        assert message_frames == [
            (
                "node-A",
                {
                    "protocol_version": 1,
                    "frame_type": "MESSAGE",
                    "sender_id": "node-A",
                    "body": {"text": "hello"},
                },
            )
        ]
    finally:
        await transport_a.stop()
        await transport_b.stop()


@pytest.mark.asyncio
async def test_sending_without_connection_fails() -> None:
    transport = TCPTransport("node-A")
    await transport.start(lambda _peer, _frame: asyncio.sleep(0))

    try:
        with pytest.raises(PeerNotConnectedError):
            await transport.send(
                "node-B",
                {
                    "protocol_version": 1,
                    "frame_type": "HELLO",
                    "sender_id": "node-A",
                    "body": {},
                },
            )
    finally:
        await transport.stop()


@pytest.mark.asyncio
async def test_invalid_first_frame_closes_connection() -> None:
    received: list[dict[str, Any]] = []

    async def on_frame(
        _peer_id: str,
        frame: dict[str, Any],
    ) -> None:
        received.append(frame)

    transport = TCPTransport("node-B")
    await transport.start(on_frame)

    reader, writer = await asyncio.open_connection(
        "127.0.0.1",
        transport.port,
    )

    try:
        from phoenix.core.framing import write_frame

        await write_frame(
            writer,
            {
                "protocol_version": 1,
                "frame_type": "MESSAGE",
                "sender_id": "node-A",
                "body": {},
            },
        )

        await asyncio.sleep(0.05)
        assert received == []
    finally:
        writer.close()
        await writer.wait_closed()
        await reader.read()
        await transport.stop()


@pytest.mark.asyncio
async def test_transport_rejects_empty_node_id() -> None:
    with pytest.raises(ValueError, match="node_id"):
        TCPTransport("")


@pytest.mark.asyncio
async def test_connect_requires_started_transport() -> None:
    transport = TCPTransport("node-A")

    with pytest.raises(TransportError, match="started"):
        await transport.connect("node-B", "127.0.0.1", 9999)
