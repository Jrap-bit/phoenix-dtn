# PDF-to-code consistency audit

Sources reviewed:

- `Proposal Team 08.pdf`
- `Phoenix_Eight_Day_Sprint_Work_Plan.pdf`

This audit separates the mandatory Milestone 1 gate from the proposal's Milestone 2 research work.

## Corrected in this review

| PDF requirement or inconsistency | Resolution |
| --- | --- |
| Sprint frames require `protocol_version` and `frame_type`; code and README used `version` and `type`. | Core framing, transport, node code, tests, and documentation now use the sprint names and validate the full envelope. |
| Malformed or unsupported frames must not corrupt the receive loop. | Framing now rejects unsupported versions/types, invalid sender IDs/bodies, malformed JSON, invalid UTF-8, and oversized payloads. TCP closes the offending connection. |
| TTL must be enforced during storage/contact/transfer processing. | `Node` now has an injectable clock, refuses expired incoming messages, and deletes/refuses an expired message before send. Simulator policy views already exclude expired messages. |
| Forwarding must preserve the message ID and increment `hop_count`. | The live node now sends an immutable forwarded copy with `hop_count + 1` while retaining its stored copy. |
| Spray-and-Wait must conserve a fixed copy budget. | Transfer decisions now carry separate sender-retained and receiver-sent token counts, including correct odd-budget splits. Token state changes only after successful execution. |
| Contact capacity must use actual payload sizes. | Removed the hard-coded 1 KiB conversion. Policies select candidates; the runner enforces each candidate against remaining contact bytes and can skip an oversized candidate to consider a smaller one. |
| PRoPHET requires peer encounter history. | Simulator peer summaries now advertise a snapshot of the peer's predictabilities before either contact update; an integration regression proves relay delivery using that state. |
| Receipts should suppress obsolete copies. | A simulated delivery receipt is propagated to every in-memory node and removes all copies once delivery is recorded. |
| Traces and workloads must be deterministic and validated. | Added finite-time, non-empty-ID, duplicate event/workload ID, duplicate contact-up, and unmatched contact-down checks. Event sequence remains a deterministic tie-breaker. |
| Shared documentation must be complete and readable. | Replaced the truncated interface document, added the actual end-to-end flow and units, corrected stale repository paths, and documented commands and limitations. |

## Intentional distinctions

- The sprint permits Python 3.11 or later; this repository deliberately pins Python 3.14 through
  `.python-version` and `pyproject.toml`.
- Core message and receipt IDs are UUIDs. Simulator workload IDs are deterministic labels used only
  by the in-memory experiment path; they never enter core serialization or SQLite storage.
- The policy `capacity` parameter is a maximum decision count. Contact bandwidth is measured in
  bytes and enforced by the simulator runner. This unit boundary is now explicit in
  `docs/interfaces.md`.
- The adaptive Phoenix policy is a Milestone 2 deliverable. Its absence must not block the sprint's
  mandatory four-baseline gate.

## Remaining integration work

These items are not represented as complete:

1. Routing policies are integrated with the deterministic simulator, but not yet with the live TCP
   `Node` path. The live demo uses explicit A-to-B and B-to-C sends.
2. The simulator models contact events in memory but is not a second adapter implementing the
   `Transport` protocol.
3. The live demo returns C's receipt to B. Carrying that receipt to A requires a later B-to-A
   contact plus stored-receipt forwarding support.
4. The proposal's Phoenix adaptive score, copy-budget adaptation, scheduling, starvation
   protection, repeated-seed experiment matrix, failure injection, sensitivity analysis, and
   ablations remain Milestone 2 work.
5. Metrics cover delivery, expiry, delay, hops, transmissions, bytes, duplicates, drops, and
   priority-separated delivery. Time-series buffer occupancy and the normal-traffic fairness
   analysis described in the proposal are not yet implemented.

## Verification gate

```bash
uv sync --locked
uv run pytest -v
uv run ruff check .
uv run ruff format --check .
uv run python -m phoenix.simulator.runner --policy all \
  --trace scenarios/three_node_chain.csv
```

The live TCP vertical slice is covered by `tests/simulator/test_tcp_demo.py`; the default manual
demo intentionally uses the readable 30-second contact trace.
