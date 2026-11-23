# Phoenix Interface Contract

Status: Milestone 1 core preserved; Milestone 2 transfer-timing contract added 14 November 2026;
resource-model contract (buffers, local receipts, control exchange) added 23 November 2026.

This document is the boundary between the core, routing, simulator, and experiment modules. All
timestamps are seconds. Core message timestamps are UTC Unix time; simulator timestamps are
offsets from the start of a run. Sizes are bytes unless a name explicitly says `bps`.

## End-to-end flow

1. A node creates an immutable `Message` and persists it in its `MessageStore`.
2. A contact opens. The transport exchanges framed JSON; the simulator emits the equivalent
   `CONTACT_UP` event.
3. The routing policy receives an immutable local view and peer summary, then returns `Transfer`
   decisions. It never opens sockets or writes storage directly.
4. The live node checks TTL, duplicate state and storage capacity. The simulator reserves a link
   and starts a timed attempt; it cannot borrow capacity from before that start.
5. A relay stores the same message ID with an incremented hop count and carries it after contact
   loss.
6. The destination records delivery and creates a receipt. The live core stores receipts. In
   the simulator the delivering hop learns it from the completion acknowledgement and other
   nodes learn it only through later contact control exchanges (see `resource-model.md`).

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

`capacity` is the maximum number of decisions the policy may return, not a byte budget. The
simulator owns link time and serialization. It does not reveal future contact closing times or
skip a large candidate using future trace capacity. A `Transfer` contains separate
sender-retained and receiver-sent copy-token counts so odd
Spray-and-Wait budgets remain conserved. Selection must not mutate copy-token state; state changes
only after a transfer succeeds.

Budgeted policies may additionally implement `initial_copy_tokens(message, now) -> int` and
`on_message_sent(message_id, tokens_after) -> None`. Spray-and-Wait uses these hooks to initialize
the source view and commit its private token state. The runner reserves a budgeted source copy
while it is sending; an abort releases the reservation without spending any tokens. Unbudgeted
policies may send replicas on independent links concurrently. Receiver reservations prevent two
concurrent incoming attempts for the same message.

PRoPHET peer summaries include a snapshot of delivery predictabilities taken before either side's
contact update, preventing call-order-dependent encounter state.

Stage 2 (`resource-model.md`): `PeerSummary` is built from the peer's charged contact-start
advertisement and adds `receipts`, `free_buffer_bytes` and `advertised_at`. Policies may
implement `advertised_estimates(now)` (PRoPHET does) and `choose_evictions(local_state,
incoming, bytes_needed, now)` (no baseline does; absent means reject incoming when full).
Admission is the receiver's own decision; the engine executes evictions atomically.

## Contact traces and deterministic ordering

CSV columns are `event_id,event_type,time,node_a,node_b,bandwidth_bps`. IDs and node IDs are
non-empty, event IDs are unique, times are finite and non-negative, and `CONTACT_UP` bandwidth is
positive integral bits/second. At the same timestamp the order is: expiry, transfer completion,
`CONTACT_DOWN`, message creation, `CONTACT_UP`, dispatch. Canonical endpoint ordering and insertion
sequence resolve ties. Thus completion at contact closure succeeds; completion at expiry fails.
An unmatched down, zero-duration window or same-pair overlap is invalid.

The simulator executes policy selections against actual message sizes, records one expiry and one
delivery per message ID, propagates node-local delivery receipts through contacts, enforces
optional per-node payload-byte buffers, and resets buffers, receipts, policy state, metrics, and
workload-ID state between runs.

`simulator/engine.py` owns the event loop; `simulator/transfers.py` owns in-flight reservations.
`runner.py` remains the CLI and re-exports the previous public runner/event/contact classes.
Each pair shares one half-duplex rate; different pairs run independently. Attempts take
`8 * (payload_size + transfer_overhead_bytes) / bandwidth_bps` seconds. Default overhead is zero;
the optional constant is synthetic, not measured control/TCP framing. Internal times use exact
rational arithmetic over decimal input values. Aborts discard partial data and record wasted
wire bits, without making a usable receiver copy or incrementing its hop count.

`run(until=...)` finalizes that observation interval and aborts any partial sends. A later call
retries whole messages rather than resuming those sends. Without an explicit horizon, the last
queued input/custom event is the end; an internal expiry or stale completion cannot extend it.
See `transfer-timing.md` for the complete assumptions and regression cases.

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
simulator. Joining the policy engine to the live TCP node, carrying receipts across later live
contacts, and implementing the proposal's adaptive Phoenix policy remain integration work.

## Scenario and report additions

The larger synthetic experiments are prepared by `simulator/scenarios.py`. Their contact schedule
and message-injection workload are independent inputs. `--scenario` selects a built-in experiment;
`--trace` plus `--workload` replays exported CSV inputs. Trace-generated workloads infer endpoints
from the trace, rather than assuming nodes A/B/C. `--end-time` declares an observation horizon.

`SimulationRunner.events` contains structured observations in addition to the legacy readable
`event_log`. `experiments/results.py` builds per-message outcomes and a versioned run bundle from
those observations. `--output-dir` writes the offline report and exact raw/replay data. This does
not add automatic live routing. Schema version 3 identifies model `milestone_2_resource_model_v1`
and adds `transfer_model.resources` plus the stage-2 events listed in `resource-model.md`;
`--buffer-bytes`, `--buffer-policy reject|evict_lower_priority` (default reject) and
`--control-model compact|full|free` (default compact, delta-encoded per peer) configure it. Schema version 2 identified model
`milestone_2_transfer_timing_v1`, includes the assumptions in `transfer_model`, and emits
`transfer_started`, `transfer_completed`, and `transfer_aborted`. Completed and aborted terminal
events carry `wire_bits`/`wire_bytes`; starts carry the planned size/completion. `bytes` is payload
size, not evidence of a completed receive. Replay adds carriers only on completion.

`total_transmissions` and `total_bytes_forwarded` count completed payload sends. New attempted,
aborted, total-wire-byte and wasted-wire-byte counters expose failures separately. Historical
overhead-per-delivery excludes aborted attempts; use the explicit cost counters alongside it.

Offline diagnostic temporal paths can inspect the full trace for optimistic reachability. They
must not be passed to policies. Delivered-only delay, hop count and overhead-per-delivery use
null/N/A in new artifacts when no delivery sample exists. The legacy MetricsCollector properties
remain compatible. See `scenarios/README.md` for file schemas and `AGENTS.md` for remaining work.
