"""Persistent SQLite storage for Phoenix messages and receipts."""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Self

from phoenix.core.message import Message, Receipt

DEFAULT_BUFFER_SIZE = 10 * 1024 * 1024


class StorageError(Exception):
    """Base exception for Phoenix storage failures."""


class BufferFullError(StorageError):
    """Raised when a message cannot fit in the local buffer."""


@dataclass(frozen=True, slots=True)
class BufferStatus:
    """Current utilization of a node's persistent message buffer."""

    message_count: int
    used_bytes: int
    max_bytes: int

    @property
    def available_bytes(self) -> int:
        """Return the number of unused buffer bytes."""

        return max(0, self.max_bytes - self.used_bytes)


class MessageStore:
    """SQLite-backed persistent storage for one Phoenix node."""

    def __init__(
        self,
        database_path: str | Path,
        *,
        max_buffer_bytes: int = DEFAULT_BUFFER_SIZE,
    ) -> None:
        if (
            isinstance(max_buffer_bytes, bool)
            or not isinstance(max_buffer_bytes, int)
            or max_buffer_bytes <= 0
        ):
            raise ValueError("max_buffer_bytes must be a positive integer")

        self.database_path = str(database_path)
        self.max_buffer_bytes = max_buffer_bytes

        if self.database_path != ":memory:":
            Path(self.database_path).parent.mkdir(
                parents=True,
                exist_ok=True,
            )

        self._connection = sqlite3.connect(self.database_path)
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA foreign_keys = ON")
        self._connection.execute("PRAGMA journal_mode = WAL")

        self._initialize_schema()

    def _initialize_schema(self) -> None:
        """Create the storage schema if it does not already exist."""

        with self._connection:
            self._connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    message_id TEXT PRIMARY KEY,
                    version INTEGER NOT NULL,
                    source_id TEXT NOT NULL,
                    destination_id TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    priority INTEGER NOT NULL,
                    payload TEXT NOT NULL,
                    payload_size INTEGER NOT NULL,
                    copy_tokens INTEGER NOT NULL,
                    hop_count INTEGER NOT NULL,
                    delivered INTEGER NOT NULL DEFAULT 0,
                    stored_at REAL NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_messages_expiry
                ON messages(expires_at);

                CREATE INDEX IF NOT EXISTS idx_messages_pending
                ON messages(delivered, expires_at, priority);

                CREATE TABLE IF NOT EXISTS seen_messages (
                    message_id TEXT PRIMARY KEY,
                    first_seen_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS receipts (
                    receipt_id TEXT PRIMARY KEY,
                    message_id TEXT NOT NULL UNIQUE,
                    destination_id TEXT NOT NULL,
                    delivered_at REAL NOT NULL,
                    reporting_node_id TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_receipts_message
                ON receipts(message_id);
                """
            )

    def put_message(self, message: Message) -> bool:
        """Store a message.

        Returns True when the message is inserted. Returns False if its
        identifier has already been seen by this node.
        """

        with self._connection:
            if self.has_seen(message.message_id):
                return False

            status = self.buffer_status()

            if status.used_bytes + message.payload_size > status.max_bytes:
                raise BufferFullError("message does not fit in the local buffer")

            self._connection.execute(
                """
                INSERT INTO messages (
                    message_id,
                    version,
                    source_id,
                    destination_id,
                    created_at,
                    expires_at,
                    priority,
                    payload,
                    payload_size,
                    copy_tokens,
                    hop_count,
                    delivered,
                    stored_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    message.message_id,
                    message.version,
                    message.source_id,
                    message.destination_id,
                    message.created_at,
                    message.expires_at,
                    int(message.priority),
                    message.payload,
                    message.payload_size,
                    message.copy_tokens,
                    message.hop_count,
                    time.time(),
                ),
            )

            self._connection.execute(
                """
                INSERT INTO seen_messages (message_id, first_seen_at)
                VALUES (?, ?)
                """,
                (message.message_id, time.time()),
            )

        return True

    def get_message(self, message_id: str) -> Message | None:
        """Return a stored message, or None when it is not in the buffer."""

        row = self._connection.execute(
            """
            SELECT
                version,
                message_id,
                source_id,
                destination_id,
                created_at,
                expires_at,
                priority,
                payload,
                payload_size,
                copy_tokens,
                hop_count
            FROM messages
            WHERE message_id = ?
            """,
            (message_id,),
        ).fetchone()

        if row is None:
            return None

        return self._message_from_row(row)

    def contains(self, message_id: str) -> bool:
        """Return whether a message is currently stored."""

        row = self._connection.execute(
            """
            SELECT 1
            FROM messages
            WHERE message_id = ?
            """,
            (message_id,),
        ).fetchone()

        return row is not None

    def has_seen(self, message_id: str) -> bool:
        """Return whether this node has previously seen a message ID."""

        row = self._connection.execute(
            """
            SELECT 1
            FROM seen_messages
            WHERE message_id = ?
            """,
            (message_id,),
        ).fetchone()

        return row is not None

    def list_pending(self, now: float) -> list[Message]:
        """Return undelivered, unexpired messages in forwarding order."""

        rows = self._connection.execute(
            """
            SELECT
                version,
                message_id,
                source_id,
                destination_id,
                created_at,
                expires_at,
                priority,
                payload,
                payload_size,
                copy_tokens,
                hop_count
            FROM messages
            WHERE delivered = 0
              AND expires_at > ?
            ORDER BY priority DESC, created_at ASC, message_id ASC
            """,
            (now,),
        ).fetchall()

        return [self._message_from_row(row) for row in rows]

    def record_receipt(self, receipt: Receipt) -> bool:
        """Persist a receipt and mark its message as delivered.

        Returns True for a new receipt and False if a receipt for the
        message was already stored.
        """

        with self._connection:
            cursor = self._connection.execute(
                """
                INSERT OR IGNORE INTO receipts (
                    receipt_id,
                    message_id,
                    destination_id,
                    delivered_at,
                    reporting_node_id
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    receipt.receipt_id,
                    receipt.message_id,
                    receipt.destination_id,
                    receipt.delivered_at,
                    receipt.reporting_node_id,
                ),
            )

            inserted = cursor.rowcount == 1

            self._connection.execute(
                """
                UPDATE messages
                SET delivered = 1
                WHERE message_id = ?
                """,
                (receipt.message_id,),
            )

        return inserted

    def has_receipt(self, message_id: str) -> bool:
        """Return whether a delivery receipt exists for a message."""

        row = self._connection.execute(
            """
            SELECT 1
            FROM receipts
            WHERE message_id = ?
            """,
            (message_id,),
        ).fetchone()

        return row is not None

    def remove_delivered(self, message_id: str) -> bool:
        """Remove a delivered message while retaining its seen history."""

        with self._connection:
            cursor = self._connection.execute(
                """
                DELETE FROM messages
                WHERE message_id = ?
                  AND delivered = 1
                """,
                (message_id,),
            )

        return cursor.rowcount == 1

    def delete_expired(self, now: float) -> int:
        """Delete expired messages while retaining their seen history."""

        with self._connection:
            cursor = self._connection.execute(
                """
                DELETE FROM messages
                WHERE expires_at <= ?
                """,
                (now,),
            )

        return cursor.rowcount

    def buffer_status(self) -> BufferStatus:
        """Return current buffer utilization."""

        row = self._connection.execute(
            """
            SELECT
                COUNT(*) AS message_count,
                COALESCE(SUM(payload_size), 0) AS used_bytes
            FROM messages
            """
        ).fetchone()

        return BufferStatus(
            message_count=int(row["message_count"]),
            used_bytes=int(row["used_bytes"]),
            max_bytes=self.max_buffer_bytes,
        )

    @staticmethod
    def _message_from_row(row: sqlite3.Row) -> Message:
        """Convert a SQLite row into a validated Message."""

        return Message.from_dict(
            {
                "version": row["version"],
                "message_id": row["message_id"],
                "source_id": row["source_id"],
                "destination_id": row["destination_id"],
                "created_at": row["created_at"],
                "expires_at": row["expires_at"],
                "priority": row["priority"],
                "payload": row["payload"],
                "payload_size": row["payload_size"],
                "copy_tokens": row["copy_tokens"],
                "hop_count": row["hop_count"],
            }
        )

    def close(self) -> None:
        """Close the SQLite connection."""

        self._connection.close()

    def __enter__(self) -> Self:
        """Return this store for context-manager use."""

        return self

    def __exit__(
        self,
        exception_type: type[BaseException] | None,
        exception: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Close the store when leaving a context manager."""

        self.close()
