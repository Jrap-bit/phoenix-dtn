"""Length-prefixed JSON framing for Phoenix network communication."""

from __future__ import annotations

import asyncio
import json
import struct
from enum import StrEnum
from typing import Any

HEADER_SIZE = 4
MAX_FRAME_SIZE = 1024 * 1024
PROTOCOL_VERSION = 1
_HEADER = struct.Struct("!I")


class FrameType(StrEnum):
    """Frame types frozen by the Milestone 1 interface contract."""

    HELLO = "HELLO"
    INVENTORY = "INVENTORY"
    MESSAGE = "MESSAGE"
    RECEIPT = "RECEIPT"
    ERROR = "ERROR"


class FramingError(Exception):
    """Base exception for Phoenix framing failures."""


class InvalidFrameError(FramingError):
    """Raised when a frame cannot be decoded or validated."""


class FrameTooLargeError(FramingError):
    """Raised when a frame exceeds the configured maximum size."""


class ConnectionClosedError(FramingError):
    """Raised when a connection closes before a complete frame arrives."""


def validate_frame(frame: dict[str, Any]) -> dict[str, Any]:
    """Validate the common Phoenix frame envelope.

    Message-specific body validation belongs to the node layer. Keeping the
    envelope check here ensures malformed or unsupported frames are rejected
    consistently for in-memory decoding and streamed TCP reads.
    """

    if not isinstance(frame, dict):
        raise InvalidFrameError("frame must be a dictionary")

    if frame.get("protocol_version") != PROTOCOL_VERSION:
        raise InvalidFrameError(f"unsupported protocol_version: {frame.get('protocol_version')!r}")

    try:
        FrameType(frame.get("frame_type"))
    except (TypeError, ValueError) as exc:
        raise InvalidFrameError(f"unsupported frame_type: {frame.get('frame_type')!r}") from exc

    sender_id = frame.get("sender_id")
    if not isinstance(sender_id, str) or not sender_id.strip():
        raise InvalidFrameError("sender_id must be a non-empty string")

    if not isinstance(frame.get("body"), dict):
        raise InvalidFrameError("frame body must be an object")

    return frame


def encode_frame(frame: dict[str, Any]) -> bytes:
    """Encode a dictionary as length-prefixed UTF-8 JSON."""

    validate_frame(frame)

    try:
        payload = json.dumps(
            frame,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise InvalidFrameError("frame is not valid JSON data") from exc

    if not payload:
        raise InvalidFrameError("frame payload cannot be empty")

    if len(payload) > MAX_FRAME_SIZE:
        raise FrameTooLargeError(f"frame payload exceeds {MAX_FRAME_SIZE} bytes")

    return _HEADER.pack(len(payload)) + payload


def decode_payload(payload: bytes) -> dict[str, Any]:
    """Decode and validate a JSON payload without its length header."""

    if not payload:
        raise InvalidFrameError("frame payload cannot be empty")

    if len(payload) > MAX_FRAME_SIZE:
        raise FrameTooLargeError(f"frame payload exceeds {MAX_FRAME_SIZE} bytes")

    try:
        decoded = payload.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise InvalidFrameError("frame payload is not valid UTF-8") from exc

    try:
        frame = json.loads(decoded)
    except json.JSONDecodeError as exc:
        raise InvalidFrameError("frame payload is not valid JSON") from exc

    if not isinstance(frame, dict):
        raise InvalidFrameError("frame JSON must contain an object")

    return validate_frame(frame)


def decode_frame(data: bytes) -> dict[str, Any]:
    """Decode one complete frame held in memory."""

    if len(data) < HEADER_SIZE:
        raise InvalidFrameError("frame is missing its length header")

    payload_length = _HEADER.unpack(data[:HEADER_SIZE])[0]

    if payload_length == 0:
        raise InvalidFrameError("frame payload cannot be empty")

    if payload_length > MAX_FRAME_SIZE:
        raise FrameTooLargeError(f"frame payload exceeds {MAX_FRAME_SIZE} bytes")

    payload = data[HEADER_SIZE:]

    if len(payload) != payload_length:
        raise InvalidFrameError("frame length does not match the declared payload length")

    return decode_payload(payload)


async def read_frame(
    reader: asyncio.StreamReader,
) -> dict[str, Any]:
    """Read and decode one frame from an asyncio stream."""

    try:
        header = await reader.readexactly(HEADER_SIZE)
    except asyncio.IncompleteReadError as exc:
        raise ConnectionClosedError(
            "connection closed before the frame header was complete"
        ) from exc

    payload_length = _HEADER.unpack(header)[0]

    if payload_length == 0:
        raise InvalidFrameError("frame payload cannot be empty")

    if payload_length > MAX_FRAME_SIZE:
        raise FrameTooLargeError(f"frame payload exceeds {MAX_FRAME_SIZE} bytes")

    try:
        payload = await reader.readexactly(payload_length)
    except asyncio.IncompleteReadError as exc:
        raise ConnectionClosedError(
            "connection closed before the frame payload was complete"
        ) from exc

    return decode_payload(payload)


async def write_frame(
    writer: asyncio.StreamWriter,
    frame: dict[str, Any],
) -> None:
    """Encode and write one frame to an asyncio stream."""

    writer.write(encode_frame(frame))
    await writer.drain()
