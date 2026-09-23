import asyncio
import struct

import pytest

from phoenix.core.framing import (
    MAX_FRAME_SIZE,
    ConnectionClosedError,
    FrameTooLargeError,
    InvalidFrameError,
    decode_frame,
    encode_frame,
    read_frame,
    write_frame,
)


def test_encode_and_decode_frame() -> None:
    original = {
        "protocol_version": 1,
        "frame_type": "HELLO",
        "sender_id": "node-A",
        "body": {},
    }

    encoded = encode_frame(original)
    decoded = decode_frame(encoded)

    assert decoded == original


def test_unicode_round_trip() -> None:
    original = {
        "protocol_version": 1,
        "frame_type": "MESSAGE",
        "sender_id": "node-A",
        "body": {"payload": "Phoenix 🔥"},
    }

    assert decode_frame(encode_frame(original)) == original


def test_rejects_invalid_json() -> None:
    payload = b"{not valid json}"
    data = struct.pack("!I", len(payload)) + payload

    with pytest.raises(InvalidFrameError, match="valid JSON"):
        decode_frame(data)


def test_rejects_non_object_json() -> None:
    payload = b'["not", "an", "object"]'
    data = struct.pack("!I", len(payload)) + payload

    with pytest.raises(InvalidFrameError, match="object"):
        decode_frame(data)


def test_rejects_incorrect_declared_length() -> None:
    payload = b'{"frame_type":"HELLO"}'
    data = struct.pack("!I", len(payload) + 10) + payload

    with pytest.raises(InvalidFrameError, match="does not match"):
        decode_frame(data)


def test_rejects_oversized_outgoing_frame() -> None:
    frame = {
        "protocol_version": 1,
        "frame_type": "MESSAGE",
        "sender_id": "node-A",
        "body": {"payload": "x" * (MAX_FRAME_SIZE + 1)},
    }

    with pytest.raises(FrameTooLargeError):
        encode_frame(frame)


def test_rejects_unsupported_protocol_version() -> None:
    frame = {
        "protocol_version": 99,
        "frame_type": "HELLO",
        "sender_id": "node-A",
        "body": {},
    }

    with pytest.raises(InvalidFrameError, match="protocol_version"):
        encode_frame(frame)


@pytest.mark.asyncio
async def test_reads_fragmented_frame() -> None:
    frame = {
        "protocol_version": 1,
        "frame_type": "HELLO",
        "sender_id": "node-A",
        "body": {},
    }
    encoded = encode_frame(frame)
    reader = asyncio.StreamReader()

    task = asyncio.create_task(read_frame(reader))

    reader.feed_data(encoded[:2])
    await asyncio.sleep(0)
    assert not task.done()

    reader.feed_data(encoded[2:7])
    await asyncio.sleep(0)
    assert not task.done()

    reader.feed_data(encoded[7:])

    assert await task == frame


@pytest.mark.asyncio
async def test_reads_consecutive_frames() -> None:
    first = {
        "protocol_version": 1,
        "frame_type": "HELLO",
        "sender_id": "node-A",
        "body": {"node": "A"},
    }
    second = {
        "protocol_version": 1,
        "frame_type": "HELLO",
        "sender_id": "node-B",
        "body": {"node": "B"},
    }

    reader = asyncio.StreamReader()
    reader.feed_data(encode_frame(first) + encode_frame(second))

    assert await read_frame(reader) == first
    assert await read_frame(reader) == second


@pytest.mark.asyncio
async def test_detects_disconnect_during_payload() -> None:
    declared_length = 100
    reader = asyncio.StreamReader()
    reader.feed_data(struct.pack("!I", declared_length) + b"short")
    reader.feed_eof()

    with pytest.raises(ConnectionClosedError, match="payload"):
        await read_frame(reader)


@pytest.mark.asyncio
async def test_rejects_oversized_incoming_frame() -> None:
    reader = asyncio.StreamReader()
    reader.feed_data(struct.pack("!I", MAX_FRAME_SIZE + 1))

    with pytest.raises(FrameTooLargeError):
        await read_frame(reader)


@pytest.mark.asyncio
async def test_write_frame() -> None:
    frame = {
        "protocol_version": 1,
        "frame_type": "HELLO",
        "sender_id": "node-A",
        "body": {},
    }
    writer = FakeWriter()

    await write_frame(writer, frame)  # type: ignore[arg-type]

    assert writer.drained is True
    assert decode_frame(bytes(writer.buffer)) == frame


class FakeWriter:
    """Small StreamWriter replacement used by the unit test."""

    def __init__(self) -> None:
        self.buffer = bytearray()
        self.drained = False

    def write(self, data: bytes) -> None:
        self.buffer.extend(data)

    async def drain(self) -> None:
        self.drained = True
