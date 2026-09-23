"""Transport interfaces and asyncio TCP transport for Phoenix."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any, Protocol

from phoenix.core.framing import (
    PROTOCOL_VERSION,
    ConnectionClosedError,
    FrameType,
    FramingError,
    read_frame,
    write_frame,
)

FrameHandler = Callable[[str, dict[str, Any]], Awaitable[None]]


class TransportError(Exception):
    """Base exception for transport failures."""


class PeerNotConnectedError(TransportError):
    """Raised when sending to a peer without an active connection."""


class Transport(Protocol):
    """Common interface implemented by real and emulated transports."""

    async def start(self, on_frame: FrameHandler) -> None:
        """Start accepting connections."""

    async def connect(
        self,
        peer_id: str,
        host: str,
        port: int,
    ) -> None:
        """Connect to a peer."""

    async def send(
        self,
        peer_id: str,
        frame: dict[str, Any],
    ) -> None:
        """Send one frame to a peer."""

    async def close_peer(self, peer_id: str) -> None:
        """Close one peer connection."""

    async def stop(self) -> None:
        """Stop the transport."""


class TCPTransport:
    """Length-prefixed JSON transport over asyncio TCP."""

    def __init__(
        self,
        node_id: str,
        *,
        host: str = "127.0.0.1",
        port: int = 0,
    ) -> None:
        if not node_id.strip():
            raise ValueError("node_id cannot be empty")

        self.node_id = node_id
        self.host = host
        self.port = port

        self._server: asyncio.Server | None = None
        self._on_frame: FrameHandler | None = None
        self._writers: dict[str, asyncio.StreamWriter] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._tasks: set[asyncio.Task[None]] = set()

    async def start(self, on_frame: FrameHandler) -> None:
        """Start the TCP listener."""

        if self._server is not None:
            raise TransportError("transport is already running")

        self._on_frame = on_frame
        self._server = await asyncio.start_server(
            self._accept_connection,
            self.host,
            self.port,
        )

        socket = self._server.sockets[0]
        self.port = int(socket.getsockname()[1])

    async def connect(
        self,
        peer_id: str,
        host: str,
        port: int,
    ) -> None:
        """Connect to a peer and send the initial HELLO frame."""

        if self._on_frame is None:
            raise TransportError("transport has not been started")

        if peer_id in self._writers:
            return

        try:
            reader, writer = await asyncio.open_connection(host, port)
        except OSError as exc:
            raise TransportError(f"could not connect to peer {peer_id}") from exc

        self._writers[peer_id] = writer
        self._locks[peer_id] = asyncio.Lock()

        task = asyncio.create_task(self._read_loop(peer_id, reader, writer))
        self._track_task(task)

        await self._send_raw(
            peer_id,
            writer,
            {
                "protocol_version": PROTOCOL_VERSION,
                "frame_type": FrameType.HELLO,
                "sender_id": self.node_id,
                "body": {"node_id": self.node_id},
            },
        )

    async def send(
        self,
        peer_id: str,
        frame: dict[str, Any],
    ) -> None:
        """Send a frame to an already connected peer."""

        if frame.get("sender_id") != self.node_id:
            raise TransportError("outgoing frame sender_id must match this transport's node_id")

        writer = self._writers.get(peer_id)

        if writer is None:
            raise PeerNotConnectedError(f"peer is not connected: {peer_id}")

        lock = self._locks.setdefault(peer_id, asyncio.Lock())

        async with lock:
            await write_frame(writer, frame)

    async def close_peer(self, peer_id: str) -> None:
        """Close one peer connection."""

        writer = self._writers.pop(peer_id, None)
        self._locks.pop(peer_id, None)

        if writer is None:
            return

        writer.close()
        await writer.wait_closed()

    async def stop(self) -> None:
        """Stop the listener and close all peer connections."""

        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

        writers = list(self._writers.values())
        self._writers.clear()
        self._locks.clear()

        for writer in writers:
            writer.close()

        await asyncio.gather(
            *(writer.wait_closed() for writer in writers),
            return_exceptions=True,
        )

        tasks = list(self._tasks)

        for task in tasks:
            task.cancel()

        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

        self._tasks.clear()

    @property
    def connected_peers(self) -> frozenset[str]:
        """Return the currently known peer identifiers."""

        return frozenset(self._writers)

    async def _accept_connection(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        """Handle an incoming TCP connection."""

        task = asyncio.create_task(self._read_loop(None, reader, writer))
        self._track_task(task)

    async def _read_loop(
        self,
        peer_id: str | None,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        """Read frames until a peer disconnects."""

        identified_peer = peer_id

        try:
            while True:
                frame = await read_frame(reader)

                if identified_peer is None:
                    identified_peer = self._identify_peer(frame)

                    old_writer = self._writers.get(identified_peer)

                    if old_writer is not None and old_writer is not writer:
                        old_writer.close()

                    self._writers[identified_peer] = writer
                    self._locks.setdefault(
                        identified_peer,
                        asyncio.Lock(),
                    )

                if frame.get("sender_id") != identified_peer:
                    raise TransportError("frame sender_id does not match the connected peer")

                if self._on_frame is not None:
                    await self._on_frame(identified_peer, frame)

        except (
            ConnectionClosedError,
            FramingError,
            ConnectionError,
            asyncio.IncompleteReadError,
            TransportError,
        ):
            pass
        except asyncio.CancelledError:
            raise
        finally:
            if identified_peer is not None and self._writers.get(identified_peer) is writer:
                self._writers.pop(identified_peer, None)
                self._locks.pop(identified_peer, None)

            writer.close()

            try:
                await writer.wait_closed()
            except ConnectionError:
                pass

    async def _send_raw(
        self,
        peer_id: str,
        writer: asyncio.StreamWriter,
        frame: dict[str, Any],
    ) -> None:
        """Write a frame using the peer-specific lock."""

        lock = self._locks.setdefault(peer_id, asyncio.Lock())

        async with lock:
            await write_frame(writer, frame)

    @staticmethod
    def _identify_peer(frame: dict[str, Any]) -> str:
        """Extract a peer ID from the first HELLO frame."""

        if frame.get("frame_type") != FrameType.HELLO:
            raise TransportError("first frame from a peer must be HELLO")

        body = frame.get("body")

        if not isinstance(body, dict):
            raise TransportError("HELLO body must be an object")

        peer_id = body.get("node_id")

        if not isinstance(peer_id, str) or not peer_id.strip():
            raise TransportError("HELLO must contain a non-empty node_id")

        return peer_id

    def _track_task(self, task: asyncio.Task[None]) -> None:
        """Track a background reader task."""

        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
