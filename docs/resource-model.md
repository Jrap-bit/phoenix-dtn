# Milestone 2 stage 2: finite buffers, local receipts and control exchanges

Implemented: 23 November 2026. Model: `milestone_2_resource_model_v1`. Artifact schema: 3.
Owner: Person 1 (simulator and resource model). Builds on `transfer-timing.md`, whose payload
timing rules are unchanged.

Status: implemented and tested in the simulator. The interface below is a **proposal for
Person 2/3 review**; agree or amend it before Phoenix or new metrics depend on it.

## What changed

| Before (stage 1) | Now (stage 2) |
| --- | --- |
| Unlimited in-memory buffers | Optional per-node payload-byte capacity with reservations |
| Delivery cleared every replica globally and instantly | Receipts are held per node and travel only through contacts |
| Peer inventory and PRoPHET state read directly and for free | Contact-start advertisement, charged on the same half-duplex link |
| No admission outcome | Explicit `transfer_rejected`, `source_rejected`, `evicted` events |

The runner remains the monitor: `delivered_message_ids` is ground truth for measurement only.
No node decision reads it.

## Buffers and admission

- Capacity counts payload bytes, matching the live SQLite store. `None` means unlimited (the
  CLI default; set `--buffer-bytes N`, or `node_buffer_capacities` in code).
- Seen history, receipts and eviction counts are metadata outside payload capacity.
- An offer is decided by the **receiver, from its own state**, when the sender is about to start:
  1. `receipt_known`: the receiver holds a receipt for this message.
  2. `duplicate`: it already holds the payload (the sender then adds it to its peer view).
  3. Addressed to the receiver: accepted. Delivered payloads go to the application and use no
     relay buffer space.
  4. Fits in free space: accepted and reserved.
  5. Larger than the whole capacity: `exceeds_capacity`.
  6. Otherwise, if the receiver's policy implements `choose_evictions`, it may name victims.
     If it does not (all four baselines), the run's shared buffer rule applies
     (`--buffer-policy`): `reject` (default) gives `buffer_full`; `evict_lower_priority` may
     name victims as below. If no victims are named, the result is `buffer_full`.

**Shared buffer rule `evict_lower_priority`** (`buffers.evict_lower_priority`). It is a named
treatment for matched comparisons, never a silent baseline upgrade. Only copies of strictly
lower priority than the incoming message may be evicted, so equal-priority traffic never churns.
Victims are taken lowest priority first, then soonest expiry, then message ID. If those copies
cannot free enough bytes, nothing is evicted and the incoming copy is rejected. A policy's own
`choose_evictions` always takes precedence. Proposal for Person 2: use it as the "shared
baseline eviction" ablation, and with Epidemic as the eviction half of Priority-Epidemic.
- A refused offer costs no payload bytes and is not charged as control traffic (a documented
  simplification). Each `(source, target, message, reason)` refusal is recorded once per
  contact; a `buffer_full` refusal is recorded again only after the target frees space.
- An accepted relay transfer reserves its bytes at start, so two concurrent incoming transfers
  can never overbook. Invariant: `used + Σ max(size − locked_victim_bytes, 0) ≤ capacity`.
- Victims are locked at start (not sendable, not choosable again) and evicted at completion.
  An abort returns them untouched. Messages currently being sent cannot be victims. An eviction
  plan naming a non-evictable message, or freeing too few bytes, raises `ValueError`.
- Source creation uses the same rule. A refused source message is `source_rejected`: offered
  but never admitted, counted separately from expiry.
- **Reacquisition:** an evicted copy may be accepted again later. Only a held receipt (until
  the message expires) causes permanent refusal; seen history alone never does.

## Receipts

- The destination creates a receipt when it completes receiving the message.
- The delivering hop learns the receipt from that transfer's completion acknowledgement.
- Every other node learns it only from a peer's contact-start advertisement.
- Learning a receipt purges the local payload, aborts that node's in-flight sends/receives of
  the message (`receipt_known`, wasted bits counted), and calls `policy.on_receipt`.
- Nodes discard a receipt at the message's expiry. After expiry no payload can be forwarded,
  so retention is bounded by the longest TTL.
- A relay that has not yet heard of delivery may still forward a copy. Such completions carry
  `redundant: true` and increment `redundant_transmissions`.

## Control exchange

At `CONTACT_UP` both nodes snapshot an `Advertisement` (inventory, unexpired receipts,
delivery estimates from `advertised_estimates`, free buffer bytes). Declared sizes:

| Field | `compact` (default) | `full` | `free` |
| --- | --- | --- | --- |
| header: node ID, timestamp, free buffer bytes | 32 B | 32 B | 0 |
| inventory message ID | 16 B | 16 B | 0 |
| receipt (ID + delivery time) | 24 B | 24 B | 0 |
| delivery estimate (node ref + 8-byte value) | 10 B (2-byte node index) | 16 B | 0 |
| encoding | delta per peer | full every contact | — |

**Compact (delta) encoding.** Both ends keep the advertisement from their last *completed*
exchange with that peer (`SimulationRunner.last_exchanged`). On a repeat meeting a node sends
its header plus only: inventory IDs added or removed since then, receipts not sent to that peer
before, and estimates that are new, changed or removed. Receipts that expire cost nothing (both
sides drop them at the message's expiry). A first meeting, or one following an aborted exchange,
sends the full advertisement; an aborted exchange never advances the baseline. The receiver
reconstructs the full state exactly, so policies see identical peer views under every model;
only link time differs. The per-peer memory is node-local and bounded by peers × inventory.
PRoPHET estimates age continuously, so they are usually all "changed"; the delta mostly saves
inventory and receipt entries. Node-index estimate entries assume a declared scenario node table.

`full` is the pessimistic sensitivity setting (complete summary every contact).
`control_completed` reports the serialized (post-delta) entry counts; `control_started`
reports `delta_encoded` per side.

Both advertisements are serialized back to back on the contact's half-duplex link:
`duration = 8 · (bytes_A + bytes_B) / bandwidth_bps`. Payload sends wait until it completes.
Completion at contact closure succeeds (same ordering as payload completion). If the contact
closes first, the exchange aborts: bits sent are wasted control bits, no peer view is created,
`on_contact_up` is not called and no payload is sent in that contact. The same happens at an
observation horizon (`run(until=...)`). The next `run()` call starts a fresh, fully charged
exchange on every still-open contact that has no completed one, just as payloads retry whole.

Snapshots are taken before either side processes the other's, so PRoPHET encounter updates are
call-order independent, as before. Each node's peer view is then the advertisement, updated
only with what that node itself observes during the contact (its completed sends/receives with
the peer, and the peer's `duplicate` refusals). Changes elsewhere during an open contact are
**not** re-advertised.

Select with `--control-model compact|full|free` or `ControlModel.compact()/full()/free()`.
`free` makes the exchange zero-byte and instantaneous: a diagnostic control for isolating
payload timing, not a realistic setting. All sizes are synthetic, not measured framing.

## Policy interface additions

`PeerSummary` gains `receipts`, `free_buffer_bytes` and `advertised_at` (seconds; freshness).
`inventory` and `predictability` now come from the advertisement.

Optional policy hooks (detected with `getattr`; baselines implement only the first):

```text
advertised_estimates(now) -> Mapping[str, float] | None
choose_evictions(local_state, incoming, bytes_needed, now) -> Sequence[str]
```

`choose_evictions` receives only evictable local copies and must be side-effect free; the engine
executes the plan atomically. Returning an empty sequence means reject.

## Events and counters for Person 3

New structured events: `control_started`, `control_completed`, `control_aborted`,
`buffer_occupancy` (node, used/reserved/capacity bytes, cause), `transfer_rejected` (reason),
`source_rejected`, `evicted` (victim, bytes, priority, incoming message), `receipt_learned`
(node, via), `receipt_purged`. `transfer_started` adds `admission` and `planned_evictions`;
`transfer_completed` adds `redundant`.

`transfer_started` also carries `deferred`: a list of `[message_id, priority]` for every other
message the sender's policy selected for this peer at the same instant that was still sendable
(held, unexpired, not locked, not already in flight on this pair) but did not get the link.
Receiver admission is not evaluated for them, so a deferred message might have been refused
anyway. This is a passive observation; it changes no decision and no timing. Service share,
deferral and starvation metrics are computed from it (`docs/evaluation-metrics.md`).

New summary counters: `rejected_transfers`, `redundant_transmissions`, `evictions`,
`source_rejections`, `source_rejected_by_priority`, `receipts_learned`,
`control_exchanges_completed/aborted`, `control_wire_bytes`, `wasted_control_bytes`,
`peak_buffer_bytes`. Existing `total_wire_bytes`/`wasted_wire_bytes` remain payload-only.
Per-message status adds `source_rejected`. The bundle's `transfer_model.resources` records the
buffer, admission, receipt and control configuration.

## Remaining limitations

- Independent links, not a shared radio; control sizes are declared, not measured.
- Offer refusals are free. Mid-contact receipts are not pushed to already-connected peers.
- Baselines never evict by default. `evict_lower_priority` is the only shared rule so far; it is
  a proposal until Person 2 confirms it is the right matched treatment for Phoenix.
- One advertisement per contact; long contacts do not refresh it.
- Delta encoding assumes both ends keep the per-peer snapshot reliably; there is no loss or
  resynchronization model beyond "an aborted exchange does not count".

## Regression tests

`tests/simulator/test_resource_model.py` covers: a full relay buffer changing delivery; source
rejection versus expiry; concurrent receives not overbooking; destination delivery without
buffer space; atomic eviction at completion; locked victims surviving an abort; invalid eviction
plans; reacquisition after eviction; receipts crossing a later contact and costing bytes;
redundant relay copies; one delivery per message; bounded receipt retention; `on_receipt` only
on local knowledge; calculated control delay; contacts too short for control; an exchange cut off
by an observation horizon restarting on the next run; the shared `evict_lower_priority` rule
(lower priority only, all-or-nothing, policy precedence, unknown names); charged PRoPHET
estimates under compact and full; delta repeat meetings, additions/removals and aborted-exchange
baselines; stale peer snapshots; advertised free space; and buffer/ledger/token invariants for
all four baselines on `hub_bottleneck` with 4,000-byte buffers.
