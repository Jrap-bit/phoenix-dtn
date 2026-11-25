# Evaluation driver and metric definitions

Status: implemented 25 November 2026 (Person 3 work package G2, first part). Code:
`src/phoenix/experiments/outcomes.py` (metrics) and `src/phoenix/experiments/evaluate.py`
(driver). Tests: `tests/experiments/test_evaluate.py`.

## Running it

```bash
uv run python -m phoenix.experiments.evaluate --scenario hub_bottleneck partitioned \
  --seeds 101-105 --buffer-bytes 8000 --output-dir results/eval/pilot
```

- `--scenario` takes one or more built-in scenarios. Each is evaluated and written separately
  under `<output-dir>/<scenario>/`; nothing is pooled across scenarios or settings.
- `--seeds` accepts `101-120`, `1,2,5` or a mix. Default `101-120` (the evaluation seeds).
  Use seeds 1–5 only for tuning.
- `--policies` is `all` (the four classic baselines) or a comma-separated list. Any name the
  engine's `create_routing_policy` accepts works, so Phoenix and comparators can be listed once
  they are registered there. Unknown names are rejected before anything runs.
- `--focus` names the policy whose paired differences are reported (focus − comparator). Default:
  `phoenix` if listed, otherwise the first policy.
- Resource flags (`--buffer-bytes`, `--buffer-policy`, `--control-model`,
  `--transfer-overhead-bytes`, `--workload-count`) match the runner CLI and apply identically to
  every policy.
- `--bundles` also writes a full run bundle (`report.html`, `messages.csv`, `events.jsonl`, …) per
  seed under `bundles/seed-<n>/`, so every number can be reconciled with raw records.
- Exit code 1 means at least one run failed; failed runs stay in `runs.csv` and `manifest.json`.

## Output files (per scenario)

| File | Content |
| --- | --- |
| `runs.csv` | One row per (seed, policy): status, error and every metric below |
| `summary.csv` | Per policy and metric: mean, sample SD and n across seeds. Descriptive only, not a CI. |
| `paired.csv` | Per comparator and metric: n paired seeds, mean focus − comparator difference, 95% bootstrap CI, positive/zero/negative seed counts, and whether higher is better |
| `manifest.json` | Schema `phoenix_evaluation_v1`, engine model version, settings, seeds, git revision and dirty flag, per-seed contact/workload SHA-256, replay commands, failures and tracebacks |

## Metric definitions

All metrics come from the per-message records and engine summary that a run bundle exports
(`messages.csv`, `summary.csv`). A row whose message records disagree with the engine summary
is recorded as a failed run, not silently reported.

| Metric | Definition |
| --- | --- |
| `<class>_offered` | All workload messages of that priority (low 0, normal 1, urgent 2), including source-rejected and impossible ones |
| `<class>_on_time` | Messages first delivered strictly before `expires_at`. TTL is the deadline for Milestone 2. |
| `<class>_on_time_ratio` | on_time / offered; empty if the class has no offered messages |
| `<class>_expired`, `_pending`, `_source_rejected` | Final per-message status counts |
| `<class>_delay_n`, `_mean`, `_median`, `_p95` | Delay of on-time deliveries only (**conditional on delivery**) with sample count; percentiles use linear interpolation |
| `late_deliveries` | Deliveries at or after expiry. The engine rejects these, so it must be 0; it is a sanity check |
| `payload_wire_bytes` | Serialized payload bytes on the wire, including aborted attempts and any fixed overhead |
| `control_wire_bytes` | Control-exchange bytes, including aborted exchanges |
| `wasted_wire_bytes` | Aborted payload plus aborted control bytes (a subset of the two above) |
| `bytes_per_delivery` | (payload + control wire bytes) / on-time deliveries; split into payload and control parts |
| `transfers_*`, `evictions`, `peak_buffer_bytes` | Engine counters copied unchanged |

Unprefixed `offered`, `on_time`, `on_time_ratio` and `delay_*` cover all classes together.
Undefined values (no deliveries, empty class) are blank in CSV and `null` in JSON, never 0.

## Statistics

- **Paired design:** for each seed, every policy sees the identical contacts and workload. The
  per-seed difference is computed only on seeds where both runs succeeded and the metric is
  defined for both; `n` reports how many seeds that was.
- **Interval:** percentile bootstrap of the mean paired difference, 10,000 resamples by default,
  deterministic for a given `--bootstrap-seed`. With fewer than 2 paired seeds the interval is
  undefined. Five pilot seeds give wide, unreliable intervals; the main runs use 20.
- **Seed counts:** `positive_seeds`/`zero_seeds`/`negative_seeds` count the sign of the difference
  (|d| ≤ 1e-12 is a tie). Read them with `higher_is_better`: for bytes and delay, a negative
  difference favours the focus policy.
- Seeds vary only the workload. Generality across mobility needs other contact families and the
  measured trace, not more seeds.

## Verified reproduction

The pilot command above reproduces the frozen baseline v0 table in
`evaluation-and-demo-plan.md` §5.1 for `hub_bottleneck` and `partitioned` (same per-class means
and SDs over seeds 101–105, 8,000 B buffers, compact control).

## Not yet implemented (remaining Person 3 work)

- Time-windowed delivery for `changing_contacts` (RQ4) and normal-traffic service share,
  deferral distributions and a starvation indicator (these need new engine events).
- Workload knobs for urgent share, urgent bursts and contact-change time.
- Measured contact trace import, the scheduling/drop comparator (B), and figures F1–F6.
- Phoenix is not yet registered in `create_routing_policy`, so `--policies phoenix` is rejected
  until Person 2 integrates it.
