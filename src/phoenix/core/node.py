"""Phoenix node lifecycle and message handling."""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from dataclasses import replace
from typing import Any

from phoenix.core.framing import PROTOCOL_VERSION, FrameType, validate_frame
from phoenix.core.message import Message, Receipt
from phoenix.core.storage import MessageStore
from phoenix.core.transport import Transport


class NodeError(Exception):
    """Base exception for node failures."""


class MessageNotFoundError(NodeError):
    """Raised when a requested message is not stored."""


class MessageExpiredError(NodeError):
    """Raised when code attempts to forward an expired message."""


FrameObserver = Callable[
    [str, dict[str, Any]],
    Awaitable[None],
]


class Node:
    """A Phoenix node combining storage and transport."""

    def __init__(
        self,
        node_id: str,
        *,
        store: MessageStore,
        transport: Transport,
        observer: FrameObserver | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        if not node_id.strip():
            raise ValueError("node_id cannot be empty")

        self.node_id = node_id
        self.store = store
        self.transport = transport
        self.observer = observer
        self.clock = clock
        self._started = False

    async def start(self) -> None:
        """Start this node's transport."""

        if self._started:
            return

        await self.transport.start(self._handle_frame)
        self._started = True

    async def stop(self) -> None:
        """Stop the node transport and close storage."""

        if self._started:
            await self.transport.stop()
            self._started = False

        self.store.close()

    def create_message(
        self,
        *,
        destination_id: str,
        payload: str,
        ttl_seconds: float,
        priority: int = 1,
        copy_tokens: int = 1,
    ) -> Message:
        """Create and persist a message originating at this node."""

        message = Message.create(
            source_id=self.node_id,
            destination_id=destination_id,
            payload=payload,
            ttl_seconds=ttl_seconds,
            priority=priority,
            copy_tokens=copy_tokens,
            now=self.clock(),
        )

        self.store.put_message(message)
        return message

    async def send_stored_message(
        self,
        peer_id: str,
        message_id: str,
    ) -> None:
        """Send one locally stored message to a connected peer."""

        message = self.store.get_message(message_id)

        if message is None:
            raise MessageNotFoundError(message_id)

        now = self.clock()
        if message.is_expired(now):
            self.store.delete_expired(now)
            raise MessageExpiredError(message_id)

        forwarded = replace(message, hop_count=message.hop_count + 1)
        await self.transport.send(
            peer_id,
            self._message_frame(forwarded),
        )

    async def _handle_frame(
        self,
        peer_id: str,
        frame: dict[str, Any],
    ) -> None:
        """Handle one frame received from a peer."""

        validate_frame(frame)
        frame_type = frame.get("frame_type")

        if frame_type == "HELLO":
            return

        if frame_type == "MESSAGE":
            await self._handle_message_frame(peer_id, frame)
        elif frame_type == "RECEIPT":
            self._handle_receipt_frame(frame)
        elif frame_type in ("INVENTORY", "ERROR"):
            # Control frames carry no core state yet, but observers may use
            # them for discovery, routing, or diagnostics.
            pass
        else:
            raise NodeError(f"unsupported frame type: {frame_type}")

        if self.observer is not None:
            await self.observer(peer_id, frame)

    async def _handle_message_frame(
        self,
        peer_id: str,
        frame: dict[str, Any],
    ) -> None:
        """Store an incoming message and acknowledge final delivery."""

        body = frame.get("body")

        if not isinstance(body, dict):
            raise NodeError("MESSAGE frame body must be an object")

        message_data = body.get("message")

        if not isinstance(message_data, dict):
            raise NodeError("MESSAGE frame must contain a message")

        message = Message.from_dict(message_data)

        if message.is_expired(self.clock()):
            return

        if self.store.has_seen(message.message_id):
            return

        self.store.put_message(message)

        if message.destination_id == self.node_id:
            receipt = Receipt.create(
                message_id=message.message_id,
                destination_id=self.node_id,
                reporting_node_id=self.node_id,
                delivered_at=self.clock(),
            )

            self.store.record_receipt(receipt)

            await self.transport.send(
                peer_id,
                self._receipt_frame(receipt),
            )

    def _handle_receipt_frame(
        self,
        frame: dict[str, Any],
    ) -> None:
        """Persist an incoming delivery receipt."""

        body = frame.get("body")

        if not isinstance(body, dict):
            raise NodeError("RECEIPT frame body must be an object")

        receipt_data = body.get("receipt")

        if not isinstance(receipt_data, dict):
            raise NodeError("RECEIPT frame must contain a receipt")

        receipt = Receipt.from_dict(receipt_data)
        message = self.store.get_message(receipt.message_id)
        if message is not None and receipt.destination_id != message.destination_id:
            raise NodeError("receipt destination does not match the stored message")
        if receipt.reporting_node_id != receipt.destination_id:
            raise NodeError("receipt must be reported by the destination node")
        self.store.record_receipt(receipt)

    def _message_frame(
        self,
        message: Message,
    ) -> dict[str, Any]:
        """Build a network frame containing a message."""

        return {
            "protocol_version": PROTOCOL_VERSION,
            "frame_type": FrameType.MESSAGE,
            "sender_id": self.node_id,
            "body": {"message": message.to_dict()},
        }

    def _receipt_frame(
        self,
        receipt: Receipt,
    ) -> dict[str, Any]:
        """Build a network frame containing a receipt."""

        return {
            "protocol_version": PROTOCOL_VERSION,
            "frame_type": FrameType.RECEIPT,
            "sender_id": self.node_id,
            "body": {"receipt": receipt.to_dict()},
        }
