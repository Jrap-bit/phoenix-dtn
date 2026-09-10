# Phoenix Milestone 1 Interface Contract

Status: Proposed for Day 1 freeze

All timestamps use UTC Unix time in seconds.

## Node Identity

Each node has a unique string identifier.

Examples:

- `node-A`
- `node-B`
- `node-C`

## Message Model

A message contains:

- `version: int`
- `message_id: str`
- `source_id: str`
- `destination_id: str`
- `created_at: float`
- `expires_at: float`
- `priority: int`
- `payload: str`
- `payload_size: int`
- `copy_tokens: int`
- `hop_count: int`

Priority values:

- `0`: Low
- `1`: Normal
- `2`: High

A message is expired when:

`current_time >= expires_at`

Message IDs use UUID strings.

## Receipt Model

A receipt contains:

- `receipt_id: str`
- `message_id: str`
- `destination_id: str`
- `delivered_at: float`
- `reporting_node_id: str`

Receipt IDs use UUID strings.

## Wire Framing

Every network frame consists of:

1. Four-byte unsigned big-endian payload length.
2. UTF-8 encoded JSON payload.

Maximum JSON payload size: 1 MiB.

Supported frame types:

- `HELLO`
- `INVENTORY`
- `MESSAGE`
- `RECEIPT`
- `ERROR`

General frame structure:

```json
{
  "version": 1,
  "type": "MESSAGE",
  "sender_id": "node-A",
  "body": {}
}
