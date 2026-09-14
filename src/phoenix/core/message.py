from __future__ import annotations

import math
import time
from dataclasses import dataclass
from enum import IntEnum
from typing import Any, Self
from uuid import UUID, uuid4

PROTOCOL_VERSION = 1


class Priority(IntEnum):
    LOW = 0
    NORMAL = 1
    HIGH = 2


def _validate_uuid(value: str, field_name: str) -> None:
    """Validate that a value is a correctly formatted UUID string."""

    if not isinstance(value, str):
        raise TypeError(f"{field_name} must be a string")

    try:
        UUID(value)
    except ValueError as exc:
        raise ValueError(f"{field_name} must be a valid UUID") from exc


def _validate_node_id(value: str, field_name: str) -> None:
    """Validate a Phoenix node identifier."""

    if not isinstance(value, str):
        raise TypeError(f"{field_name} must be a string")

    if not value.strip():
        raise ValueError(f"{field_name} cannot be empty")


def _validate_timestamp(value: float, field_name: str) -> None:
    """Validate a Unix timestamp."""

    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError(f"{field_name} must be a number")

    if not math.isfinite(value):
        raise ValueError(f"{field_name} must be finite")


@dataclass(frozen=True, slots=True)
class Message:
    """A message stored and forwarded by Phoenix nodes."""

    version: int
    message_id: str
    source_id: str
    destination_id: str
    created_at: float
    expires_at: float
    priority: Priority
    payload: str
    copy_tokens: int
    hop_count: int

    def __post_init__(self) -> None:
        """Validate and normalize a newly constructed message."""

        if self.version != PROTOCOL_VERSION:
            raise ValueError(f"unsupported protocol version: {self.version}")

        _validate_uuid(self.message_id, "message_id")
        _validate_node_id(self.source_id, "source_id")
        _validate_node_id(self.destination_id, "destination_id")
        _validate_timestamp(self.created_at, "created_at")
        _validate_timestamp(self.expires_at, "expires_at")

        if self.expires_at <= self.created_at:
            raise ValueError("expires_at must be later than created_at")

        try:
            normalized_priority = Priority(self.priority)
        except (TypeError, ValueError) as exc:
            raise ValueError("priority must be LOW, NORMAL, or HIGH") from exc

        object.__setattr__(self, "priority", normalized_priority)

        if not isinstance(self.payload, str):
            raise TypeError("payload must be a string")

        if (
            isinstance(self.copy_tokens, bool)
            or not isinstance(self.copy_tokens, int)
            or self.copy_tokens < 1
        ):
            raise ValueError("copy_tokens must be a positive integer")

        if (
            isinstance(self.hop_count, bool)
            or not isinstance(self.hop_count, int)
            or self.hop_count < 0
        ):
            raise ValueError("hop_count must be a non-negative integer")

    @property
    def payload_size(self) -> int:
        """Return the UTF-8 payload size in bytes."""

        return len(self.payload.encode("utf-8"))

    @classmethod
    def create(
        cls,
        *,
        source_id: str,
        destination_id: str,
        payload: str,
        ttl_seconds: float,
        priority: Priority = Priority.NORMAL,
        copy_tokens: int = 1,
        now: float | None = None,
    ) -> Self:
        """Create a new message with a generated UUID."""

        if isinstance(ttl_seconds, bool) or not isinstance(ttl_seconds, int | float):
            raise TypeError("ttl_seconds must be a number")

        if not math.isfinite(ttl_seconds) or ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be greater than zero")

        created_at = time.time() if now is None else float(now)

        return cls(
            version=PROTOCOL_VERSION,
            message_id=str(uuid4()),
            source_id=source_id,
            destination_id=destination_id,
            created_at=created_at,
            expires_at=created_at + float(ttl_seconds),
            priority=priority,
            payload=payload,
            copy_tokens=copy_tokens,
            hop_count=0,
        )

    def is_expired(self, now: float | None = None) -> bool:
        """Return whether the message has reached its expiry time."""

        current_time = time.time() if now is None else float(now)
        return current_time >= self.expires_at

    def to_dict(self) -> dict[str, Any]:
        """Convert the message into a JSON-compatible dictionary."""

        return {
            "version": self.version,
            "message_id": self.message_id,
            "source_id": self.source_id,
            "destination_id": self.destination_id,
            "created_at": self.created_at,
            "expires_at": self.expires_at,
            "priority": int(self.priority),
            "payload": self.payload,
            "payload_size": self.payload_size,
            "copy_tokens": self.copy_tokens,
            "hop_count": self.hop_count,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Self:
        """Construct and validate a message from decoded JSON data."""

        message = cls(
            version=data["version"],
            message_id=data["message_id"],
            source_id=data["source_id"],
            destination_id=data["destination_id"],
            created_at=data["created_at"],
            expires_at=data["expires_at"],
            priority=data["priority"],
            payload=data["payload"],
            copy_tokens=data["copy_tokens"],
            hop_count=data["hop_count"],
        )

        supplied_size = data.get("payload_size")

        if supplied_size is not None and supplied_size != message.payload_size:
            raise ValueError("payload_size does not match the encoded payload")

        return message


@dataclass(frozen=True, slots=True)
class Receipt:
    """Proof that a message reached its final destination."""

    receipt_id: str
    message_id: str
    destination_id: str
    delivered_at: float
    reporting_node_id: str

    def __post_init__(self) -> None:
        """Validate a receipt."""

        _validate_uuid(self.receipt_id, "receipt_id")
        _validate_uuid(self.message_id, "message_id")
        _validate_node_id(self.destination_id, "destination_id")
        _validate_node_id(self.reporting_node_id, "reporting_node_id")
        _validate_timestamp(self.delivered_at, "delivered_at")

    @classmethod
    def create(
        cls,
        *,
        message_id: str,
        destination_id: str,
        reporting_node_id: str,
        delivered_at: float | None = None,
    ) -> Self:
        """Create a delivery receipt with a generated UUID."""

        delivery_time = time.time() if delivered_at is None else float(delivered_at)

        return cls(
            receipt_id=str(uuid4()),
            message_id=message_id,
            destination_id=destination_id,
            delivered_at=delivery_time,
            reporting_node_id=reporting_node_id,
        )

    def to_dict(self) -> dict[str, Any]:
        """Convert the receipt into a JSON-compatible dictionary."""

        return {
            "receipt_id": self.receipt_id,
            "message_id": self.message_id,
            "destination_id": self.destination_id,
            "delivered_at": self.delivered_at,
            "reporting_node_id": self.reporting_node_id,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Self:
        """Construct and validate a receipt from decoded JSON data."""

        return cls(
            receipt_id=data["receipt_id"],
            message_id=data["message_id"],
            destination_id=data["destination_id"],
            delivered_at=data["delivered_at"],
            reporting_node_id=data["reporting_node_id"],
        )
