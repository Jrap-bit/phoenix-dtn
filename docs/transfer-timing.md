# Milestone 2: transfer timing and causality

Implemented: 14 November 2026. Model: `milestone_2_transfer_timing_v1`. Artifact schema: 2.

This first implementation package fixes execution timing for the four existing routing policies.
It does not implement the adaptive Phoenix policy or finish the Milestone 2 resource model.

## What changed

Previously, sends could consume capacity accumulated before a message existed and delivery could
be recorded at a later contact event rather than actual completion. Transfers now have explicit
start, completion and abort events. A receiver can forward a message only after receiving it in
full. Every baseline uses the same execution engine.

For a payload of S bytes, a configured fixed overhead of H bytes and a link rate of R bits/s:

```text
duration = 8 * (S + H) / R
completion = start + duration
```

For example, 1,024 bytes at 1,000,000 bits/s takes 0.008192 s with H=0. If created at 9.999 s
on a contact ending at 10 s, it aborts after sending 1,000 bits (125 wire bytes). There is no
receiver copy and no token charge. The old model could incorrectly deliver it instantly.

## Frozen assumptions for this package

| Question | Rule |
| --- | --- |
| Link direction | Each contact pair shares one half-duplex rate. Only one attempt per pair runs at once. Successful starts alternate preferred direction; canonical node order breaks the first tie. |
| Concurrent contacts | Different pairs run independently, even when they share a node. This is not a single-radio interference model. |
| Fragmentation | Whole-message transfers. Abort discards partial data; retry sends the complete message. |
| Overhead | `--transfer-overhead-bytes H`, default 0. H is a nonnegative integer per attempt, not measured TCP/control traffic. |
| Future knowledge | Policies do not see closing times or future capacity. An oversized selected message may occupy a contact and abort; the runner does not use the trace to choose a smaller one. |
| Time | Internal rational arithmetic over decimal input values; exported times are floating-point seconds. No tolerance silently permits late completion. |
| Equal-time order | Expiry, completion, contact down, creation, contact up, dispatch; deterministic insertion order resolves remaining ties. |
| Boundaries | Completion exactly at closure succeeds. Completion exactly at expiry fails. A new message created at closure cannot use the closed contact. |
| Copy accounting | Reserve budgeted outgoing copies and all incoming message slots. Commit tokens/hops/copies/counters only on successful receive. Unbudgeted replicas can travel on independent links concurrently. |
| Observation horizon | Process events through the horizon, then abort partial sends. Calling run again retries whole messages. The implicit horizon uses queued input/custom events, not internal expiry/completion. |
| Source injection | Binary Spray-and-Wait initializes the source view with its configured budget (default four). Token partitions must conserve the previous budget. |

An expiry is recorded once per logical undelivered message, not once per replica. Successful
delivery still triggers instantaneous global receipt cleanup; if another attempt is in progress,
its cancellation is recorded as an abort with its consumed bits. That remains an explicit model
shortcut until the local-control stage.

## Events, counters and replay

- `transfer_started`: attempt ID, source, target, message ID, planned bits and expected completion.
- `transfer_completed`: elapsed time, consumed wire bits/bytes and received hop count.
- `transfer_aborted`: elapsed time, consumed wire bits/bytes and reason (`contact_down`,
  `message_expired`, `observation_end`, `global_receipt`, or unavailable/duplicate message).
- Attempted sends = completed sends + aborted sends after a finalized run. Reservations must be
  empty. Wire bits include both completed and aborted attempts; wasted bits are aborted bits.
- Partial accounting uses complete serialized bits, so wire-byte totals may be multiples of 1/8.
- Legacy `total_transmissions` counts completed sends. Legacy overhead per delivery excludes
  aborted attempts; the report shows aborted sends and wasted wire bytes alongside it.
- JSON preserves delay sample precision. Display rounding does not determine event ordering.
- Replay shows dashed in-flight sends and adds a receiver carrier only on completion.

Each bundle includes the model and assumptions. Older timing bundles remain historical data;
do not pool them with schema-2 measurements or overwrite them when comparing engines.

## Files and verification

`engine.py` executes events; `transfers.py` owns reservations and bit accounting; `runner.py`
provides CLI/re-exports. `metrics.py` counts outcomes; `results.py` and the report consume the same
structured events. The baseline selection rules are preserved; Spray-and-Wait adds a source
budget hook to synchronize its immutable view and private state.

`tests/simulator/test_transfer_timing.py` covers serialization, causal multi-hop forwarding,
same-pair sharing, independent contacts, contact/expiry boundaries, lost partial sends, horizon
finalization/retry, overhead, concurrent incoming duplicates, odd token budgets, global-receipt
cancellation, reset and deterministic execution. The first two regressions failed against the
old model. Scenario assertions now use calculated completion times rather than contact closure.

```bash
uv run pytest -q
uv run ruff check .
uv run ruff format --check .
uv run python -m phoenix.simulator.runner \
  --scenario community_ferry --policy all --seed 42 \
  --output-dir results/timing-community_ferry
```

## Next package and limits

Finite in-memory buffers, admission/eviction, paid inventories and local receipt propagation
remain next. Current buffers are unlimited, peer summaries cost zero and reflect current peer
state, and delivery cleanup is global. Encounter history remains per-run memory. The simulated
link rate is a declared input, not a measured radio rate. The live TCP demo remains scripted and
does not use this policy event engine. These results test the implementation under stated
assumptions; they do not establish publication novelty or real-device performance.
