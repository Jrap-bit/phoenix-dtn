# Scenario and results guide

A contact says when two nodes can exchange data. A workload separately says who creates each
message, its destination, creation time, size, priority and TTL. Routing algorithms select which
copies to send; the simulator executes those decisions. None of these commands routes between
physical devices. The live TCP demo is a separate, scripted test.

The `*.csv` files in this folder are small 2–4-node fixtures used by unit and causality tests.
The evaluation scenarios below are generated in code (`src/phoenix/simulator/scenarios.py`).
Readable seed-101 copies of their contacts and messages, with a plain-language explanation of
each scenario, are in [reference/](reference/README.md).

## Larger synthetic experiments

| Scenario | Nodes | What it tests |
| --- | --- | --- |
| `community_ferry` | 12 | Two groups of five, two travelling relays, repeated local and cross-group opportunities |
| `hub_bottleneck` | 16 | Fifteen leaves repeatedly contact one hub over short 8 kbit/s links; messages compete for contact bytes (add `--buffer-bytes` for buffer pressure) |
| `relay_corridor` | 20 | Four groups of five; gateways connect in time order, requiring multiple hops |
| `changing_contacts` | 12 | Half of ten leaves switch from the hub to a new relay after 450 s; old history can become less useful |
| `random_communities` | 20 | Four communities of five; every pair meets at random (exponential gaps, mean 120 s inside and 900 s across communities; mean 8 s contacts at 64 kbit/s). **Contacts change with the seed** |
| `partitioned` | 10 | Two isolated groups; half the workload deliberately crosses an impossible partition |

These experiments use a 900 s observation horizon, a 120 s initial warm-up, message generation
from 120-650 s, and a final drain period. They mix priority classes 0/1/2, payload sizes
256/512/1024/4096 bytes (`hub_bottleneck` uses 256/512/1024 only, because one hub contact carries
1,500 bytes), and TTLs 600/360/180 s for low/normal/high traffic. Size is independent of
priority. Changing the seed changes the workload, not the contact graph, except in
`random_communities`, whose contacts come from their own seeded random stream (independent of
the workload stream), so it is a second synthetic contact family. They are explicit
synthetic assumptions, not measured mobility or representative disaster traces.

```bash
uv run python -m phoenix.simulator.runner --scenario community_ferry --policy all --seed 42 --output-dir results/community_ferry
uv run python -m phoenix.simulator.runner --scenario hub_bottleneck --policy all --seed 42 --output-dir results/hub_bottleneck
uv run python -m phoenix.simulator.runner --scenario relay_corridor --policy all --seed 42 --output-dir results/relay_corridor
uv run python -m phoenix.simulator.runner --scenario changing_contacts --policy all --seed 42 --output-dir results/changing_contacts
uv run python -m phoenix.simulator.runner --scenario partitioned --policy all --seed 42 --output-dir results/partitioned
```

Add `--workload-count 40` to override the scenario's default load, or `--verbose` to inspect every
policy timeline. `--list-scenarios` prints the inventory. `--policy all` means Direct, Epidemic,
Spray-and-Wait and PRoPHET; Phoenix is not silently substituted for a baseline. Phoenix, its
ablations and the priority-aware comparators run by name (`docs/comparators.md`), and any policy
accepts parameters as `name:key=value`.

## Open and inspect the report

On macOS run `open results/community_ferry/report.html`. The report includes exact-value policy
comparisons, cumulative deliveries, per-class delivery, contact replay with a selected message,
message/status/priority search, event search and pagination. All data is embedded, so it opens
without a server or internet connection. Adjacent files remain downloadable as raw evidence.

1. Compare delivery and transmissions before comparing delivered-only delays.
2. Select a policy, choose a message, and move the time slider to see contacts and carriers.
3. Inspect message paths and expired/pending outcomes. Pending means not delivered and not
   expired by the observation horizon; it is not reported as a successful delivery.
4. Read diagnostics. A relaxed possible path ignores competing traffic and storage, and is only
   an optimistic bound. It is computed offline and never passed to policies.
5. Check the model assumptions. Buffer/fairness metrics are not invented when those features
   are not implemented. Priority labels alone do not prove that a baseline prioritizes traffic.

Equal results can be correct. A topology may offer all algorithms the same useful opportunity;
Epidemic and Spray-and-Wait may behave identically on a lightly loaded small network. Never add
artificial delay or alter random inputs by policy just to make curves look different.

## Run artifacts and replay

Each output directory contains:

- `report.html`: interactive offline report.
- `results.json`: versioned structured results and events, with model assumptions.
- `configuration.json`: seed, parameters, horizon, revision/dirty flag, input hashes and versions.
- `summary.csv`: one summary row per policy, including all four with `--policy all`.
- `messages.csv`: one outcome row per offered message per policy.
- `events.jsonl`: complete structured event log; the UI paginates rather than truncating this file.
- `contacts.csv` and `workload.csv`: exact materialized inputs, suitable for replay.

```bash
uv run python -m phoenix.simulator.runner \
  --trace results/community_ferry/contacts.csv \
  --workload results/community_ferry/workload.csv \
  --end-time 900 \
  --policy all \
  --output-dir results/community_ferry-replay
```

Use a separate output directory when keeping experiments. `--workload` cannot be combined with
`--scenario` or `--workload-count`; its rows already specify the offered traffic. The generation
seed flag does not override imported rows' seeds. Workload CSV columns are:

```text
workload_id,source_id,destination_id,creation_time,ttl_seconds,payload_size,priority,seed
```

`--output-csv comparison.csv` and `--output-plot delivery.png` still work without an output bundle.
The simple trace CLI now derives endpoint names from the trace rather than hardcoding A/B/C.
Its legacy random creation window remains 0-100 s; diagnostics identify late injections, but
explicit workloads or built-in scenarios are preferable for controlled demonstrations.

## Current model and research limits

Transfers now start and finish at calculated serialization times, with explicit failed attempts
and wasted wire bytes. Replay shows in-flight sends separately from received copies. Each pair
shares a half-duplex rate; different pairs are independent, including pairs sharing a node.
`--transfer-overhead-bytes` adds a fixed synthetic cost per attempt (default 0); it is not measured
control or framing overhead. The report exports these assumptions under schema version 2.
See `docs/transfer-timing.md` for boundaries, concurrency and horizon finalization.

Buffers in the simulator remain unlimited; the hub example demonstrates contact-capacity
pressure, not queue eviction. Receipts clear all copies globally and peer summaries cost zero.
Shared-radio contention is absent. Every policy starts its encounter history fresh.

The new artifacts use N/A (JSON null, empty CSV cells) for delay/hops/overhead per delivery when
there are no delivered samples. Legacy `MetricsCollector` properties retain their original API
behavior. Delay is conditional on the delivered subset and must not alone determine a winner.
These synthetic cases exercise mechanisms but cannot support a conference performance claim by
themselves. Follow AGENTS.md for bounded buffers, local receipts, relevant
priority-aware comparators, multiple seed/traces, uncertainty estimates and ablations.
