# Phoenix Milestone 1 Interface Contract

Status: frozen for the Milestone 1 implementation.

This document is the boundary between the core, routing, simulator, and experiment modules. All
timestamps are seconds. Core message timestamps are UTC Unix time; simulator timestamps are
offsets from the start of a run. Sizes are bytes unless a name explicitly says `bps`.

## End-to-end flow

1. A node creates an immutable `Message` and persists it in its `MessageStore`.
2. A contact opens. The transport exchanges framed JSON; the simulator emits the equivalent
   `CONTACT_UP` event.
3. The routing policy receives an immutable local view and peer summary, then returns `Transfer`
   decisions. It never opens sockets or writes storage directly.
4. The node or simulator checks TTL, duplicate state, and available byte capacity before executing
   a decision.
5. A relay stores the same message ID with an incremented hop count and carries it after contact
   loss.
6. The destination records delivery and creates a receipt. Receipt propagation marks or removes
   obsolete copies without erasing duplicate-history state.

## Identity and message model

Node IDs are non-empty strings such as `node-A`. Message and receipt IDs are UUID strings in the
core. Scenario workload IDs are deterministic, human-readable simulator identifiers and never
enter the core SQLite or wire-message path.

`Message` fields:

- `version`, `message_id`, `source_id`, `destination_id`
- `created_at`, `expires_at`, `priority`
- `payload`, derived `payload_size`, `copy_tokens`, `hop_count`

Priorities are `0` (low), `1` (normal), and `2` (high). A message is expired when
`now >= expires_at`. Forwarding preserves `message_id` and increments `hop_count`.

`Receipt` fields:

- `receipt_id`, `message_id`, `destination_id`
- `delivered_at`, `reporting_node_id`

The reporting node must be the destination. Receipts are deduplicated by message ID.

## Wire framing

One frame is a four-byte unsigned network-order payload length followed by a UTF-8 JSON object.
The maximum JSON payload is 1 MiB. Every envelope has exactly these common fields:

```json
{
  "protocol_version": 1,
  "frame_type": "MESSAGE",
  "sender_id": "node-A",
  "body": {}
}
```

Supported types are `HELLO`, `INVENTORY`, `MESSAGE`, `RECEIPT`, and `ERROR`. The framing layer
rejects malformed JSON, unsupported versions or types, missing envelope fields, invalid UTF-8,
and oversized frames. A TCP connection begins with `HELLO`, and every later `sender_id` must
match the peer identified by that handshake.

## Storage

`MessageStore` is a per-node SQLite buffer. Its public operations are:

```text
put_message(message) -> bool
get_message(message_id) -> Message | None
contains(message_id) -> bool
has_seen(message_id) -> bool
list_pending(now) -> list[Message]
record_receipt(receipt) -> bool
has_receipt(message_id) -> bool
delete_expired(now) -> int
remove_delivered(message_id) -> bool
buffer_status() -> BufferStatus
```

`put_message` returns `False` for an ID already present in durable seen-history. `list_pending`
returns only undelivered, unexpired messages, ordered by priority, creation time, and ID. The
buffer uses payload bytes for its documented capacity rule and rejects a message that does not
fit. Removing expired or delivered payloads retains seen-history for duplicate suppression.

## Transport

The common asynchronous `Transport` protocol is:

```text
start(on_frame) -> None
connect(peer_id, host, port) -> None
send(peer_id, frame) -> None
close_peer(peer_id) -> None
stop() -> None
```

`TCPTransport` implements this interface with asyncio streams. Routing modules must not import
socket or asyncio networking APIs. The contact-trace simulator currently models the equivalent
contact and transfer events in memory; it is not a second implementation of `Transport`.

## Routing policy

All four baselines implement:

```text
on_contact_up(local_state, peer_summary, now) -> None
select_transfers(local_state, peer_summary, capacity, now) -> list[Transfer]
on_message_received(message, from_peer, now) -> None
on_receipt(receipt, from_peer, now) -> None
on_contact_down(peer_id, now) -> None
```

`capacity` is the maximum number of decisions the policy may return. The simulator remains the
authority for byte capacity and checks each selected message against the contact's remaining
bytes. A `Transfer` contains separate sender-retained and receiver-sent copy-token counts so odd
Spray-and-Wait budgets remain conserved. Selection must not mutate copy-token state; state changes
only after a transfer succeeds.

PRoPHET peer summaries include a snapshot of delivery predictabilities taken before either side's
contact update, preventing call-order-dependent encounter state.

## Contact traces and deterministic ordering

CSV columns are `event_id,event_type,time,node_a,node_b,bandwidth_bps`. IDs and node IDs are
non-empty, event IDs are unique, times are finite and non-negative, and `CONTACT_UP` bandwidth is
positive. At the same timestamp, workload creation runs first, then `CONTACT_DOWN`, then
`CONTACT_UP`; insertion sequence breaks remaining ties. An unmatched down event or a second up
event for an already-active pair is invalid.

The simulator executes policy selections against actual message sizes, records one expiry and one
delivery per message ID, propagates simulated delivery receipts, and resets buffers, policy state,
metrics, and workload-ID state between runs.

## Verification contract

Run the complete gate from the repository root:

```bash
uv sync --locked
uv run pytest -v
uv run ruff check .
uv run ruff format --check .
```

The TCP demo is a separate vertical slice from the in-memory policy comparison:

```bash
uv run python -m phoenix.simulator.tcp_demo
uv run python -m phoenix.simulator.runner --policy all --trace scenarios/three_node_chain.csv
```

Known limitation: the TCP demo uses explicit A-to-B-to-C forwarding and returns the delivery
receipt only to the final relay; routing-policy integration currently lives in the deterministic
simulator. Joining the policy engine to the live TCP node, carrying receipts across later contacts,
and implementing the proposal's adaptive Phoenix policy remain integration work.
