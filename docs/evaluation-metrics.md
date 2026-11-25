# Evaluation driver, metrics, figures and trace import

Status: implemented 25 November 2026 (Person 3 work packages, first part). Code:

| Module | Purpose |
| --- | --- |
| `experiments/outcomes.py` | Per-run metrics from exported per-message records and structured events |
| `experiments/evaluate.py` | Paired multi-seed driver, one-factor sweeps, bootstrap CIs |
| `experiments/figures.py` | F1–F5 figures and T2/T4 tables, from driver artifacts only |
| `simulator/scenarios.py` | Workload knobs (urgent share, urgent burst, change time) and trace scenarios |
| `simulator/trace_import.py` | Measured contact-interval trace → simulator CSV with provenance |

Tests: `tests/experiments/test_evaluate.py`, `test_figures.py`,
`tests/simulator/test_workload_knobs.py`, `test_trace_import.py`.

## Running it

```bash
# Paired comparison, one setting
uv run python -m phoenix.experiments.evaluate --scenario hub_bottleneck partitioned \
  --seeds 101-105 --buffer-bytes 8000 --output-dir results/eval/pilot

# One-factor sweep (each value in its own directory, plus sweep.csv)
uv run python -m phoenix.experiments.evaluate --scenario hub_bottleneck \
  --seeds 101-105 --sweep buffer_bytes=unlimited,16000,8000,4000,2000 --output-dir results/eval/buffers

# Figures and tables from any evaluation directory
uv run python -m phoenix.experiments.figures results/eval/pilot --output-dir results/figures/pilot
```

Driver options:

- `--scenario` takes one or more built-in scenarios; `--trace PATH` instead evaluates an imported
  contact trace (below). Each scenario is written to `<output-dir>/<scenario>/`; nothing is pooled
  across scenarios or settings.
- `--seeds` accepts `101-120`, `1,2,5` or a mix. Default `101-120` (evaluation seeds). Use seeds
  1–5 only for tuning.
- `--policies` is `all` (the four classic baselines) or a comma-separated list of any name the
  engine's `create_routing_policy` accepts. Unknown names are rejected before anything runs.
- `--focus` names the policy whose paired differences are reported (focus − comparator). Default:
  `phoenix` if listed, otherwise the first policy.
- Resource flags (`--buffer-bytes`, `--buffer-policy`, `--control-model`,
  `--transfer-overhead-bytes`, `--workload-count`) match the runner and apply to every policy.
- Workload knobs: `--urgent-share F`, `--burst-count N --burst-start S --burst-duration D`,
  `--change-time T` (changing_contacts only). The runner accepts the same flags, so the replay
  commands in `manifest.json` reproduce each seed exactly.
- `--sweep factor=v1,v2,...` varies one factor: `buffer_bytes` (`unlimited` allowed),
  `workload_count`, `urgent_share`, `burst_count`, `change_time`, `control_model`, `buffer_policy`.
  All values are validated before any run starts.
- `--bundles` also writes a full run bundle (`report.html`, `messages.csv`, `events.jsonl`, …)
  per seed under `bundles/seed-<n>/` for reconciliation and demo screenshots.
- `--starvation-deferrals N` sets the starvation threshold (default 5); it is recorded in the
  manifest and in each row.
- `priority_epidemic` (the naive priority baseline) and the Phoenix variants can be listed in
  `--policies` like any other policy.
- Exit code 1 means at least one run failed; failed runs stay in `runs.csv` and `manifest.json`.
- Terminal output is ASCII-only so it works in Windows consoles and pipes.

## Output files (per scenario and setting)

| File | Content |
| --- | --- |
| `runs.csv` | One row per (seed, policy): status, error and every metric below |
| `summary.csv` | Per policy and metric: mean, sample SD, n, and bootstrap 95% CI of the mean |
| `paired.csv` | Per comparator and metric: n paired seeds, mean focus − comparator difference, 95% bootstrap CI, positive/zero/negative seed counts, `higher_is_better` |
| `manifest.json` | Schema `phoenix_evaluation_v1`, engine model version, full setting, seeds, git revision and dirty flag, per-seed contact/workload SHA-256, replay commands, failures and tracebacks |
| `sweep.csv` (sweeps) | The per-value `summary.csv` rows joined with `factor` and `value` columns |

## Metric definitions

Metrics come from the per-message records, engine summary and structured events that a run
bundle exports. A run whose records disagree with the engine summary (offered, delivered or
rejection counts) is recorded as a failed run, not silently reported.

| Metric | Definition |
| --- | --- |
| `<class>_offered` | All workload messages of that priority (low 0, normal 1, urgent 2), including source-rejected and impossible ones |
| `<class>_on_time` | Messages first delivered strictly before `expires_at`. TTL is the deadline for Milestone 2. |
| `<class>_on_time_ratio` | on_time / offered; empty if the class has no offered messages |
| `<class>_expired`, `_pending`, `_source_rejected` | Final per-message status counts |
| `<class>_delay_n`, `_mean`, `_median`, `_p95` | Delay of on-time deliveries only (**conditional on delivery**) with sample count; linear-interpolation percentiles |
| `late_deliveries` | Deliveries at or after expiry; the engine rejects these, so it must be 0 (sanity check) |
| `payload_wire_bytes` | Serialized payload bytes, including aborted attempts and any fixed overhead |
| `control_wire_bytes` | Control-exchange bytes, including aborted exchanges |
| `wasted_wire_bytes` | Aborted payload plus aborted control bytes (a subset of the two above) |
| `bytes_per_delivery` | (payload + control wire bytes) / on-time deliveries; also split into payload and control parts |
| `transfers_*`, `evictions`, `peak_buffer_bytes` | Engine counters copied unchanged |
| `rejected_<reason>` | Admission refusals by engine reason: `buffer_full`, `duplicate`, `receipt_known`, `exceeds_capacity`. The engine counts each (sender, receiver, message, reason) once. `transfers_rejected` is their sum, so it is **not** a buffer-pressure measure on its own. |
| `before_change_*`, `after_change_*` | changing_contacts only (RQ4): on-time ratio overall/urgent/normal for messages *created* before vs at/after the change time |
| `<class>_service_bytes`, `_service_share` | Payload bytes of completed transfers (every hop) of that class, and its share of all classes. Local forwarding service, not delivery. |
| `<class>_deferrals` | Times a message of that class was **deferred**: selected by its policy and still sendable, but the link went to another message (`deferred` on `transfer_started`) |
| `<class>_deferrals_by_higher_priority` | Deferrals where the message that got the link had strictly higher priority |
| `<class>_mean_deferrals`, `_p95_deferrals`, `_max_deferrals` | Distribution of per-message deferral counts over all offered messages of the class (never-deferred messages count as 0) |
| `<class>_starved`, `_starved_ratio` | Offered messages deferred at least `--starvation-deferrals` times (default 5) **and** not delivered on time; ratio over offered. An indicator, not a guarantee or a proof of cause. |

Unprefixed `offered`, `on_time`, `on_time_ratio` and `delay_*` cover all classes. Undefined values
(no deliveries, empty class) are blank in CSV and `null` in JSON, never 0. A reason count of 0 is
a measured zero.

## Statistics

- **Paired design:** for each seed, every policy sees identical contacts and workload. A paired
  difference uses only seeds where both runs succeeded and the metric is defined for both; `n`
  says how many.
- **Intervals:** percentile bootstrap of the mean (of paired differences in `paired.csv`, of
  per-seed values in `summary.csv`), 10,000 resamples by default, deterministic for a given
  `--bootstrap-seed`. Undefined below 2 seeds. Five pilot seeds give wide intervals; main runs use 20.
- **Seed counts:** positive/zero/negative count the sign of each difference (|d| ≤ 1e-12 is a tie).
  T4 converts them to focus better/tie/worse using `higher_is_better`.
- Seeds vary only the workload. Mobility generality needs other contact families and the measured
  trace, not more seeds.

## Workload knobs

Defaults are unchanged: a default build gives byte-identical workloads and contacts to the code
that produced baseline v0 (checked by test and by re-running the pilot).

- `urgent_share`: urgent fraction; the remainder keeps the default 2:5 low:normal ratio. Endpoints
  and creation times are identical to the default for the same seed; only classes change.
- Urgent burst: `burst_count` extra urgent messages (`burst-00001`, …) created uniformly in
  `[burst_start, burst_start + burst_duration]`, drawn from an independent random stream, so the
  background traffic is identical with and without a burst. The burst must end before the horizon.
- `change_time` (changing_contacts): the first 45 s cycle starting at or after this time is the
  first changed cycle. Default 450 s. `phase_change_time` is recorded in the manifest.

Priority is still tied to TTL (urgent 180 s, normal 360 s, low 600 s) and contact timing is still
fixed per scenario; both remain open scenario-design items.

## Figures and tables

`phoenix.experiments.figures` reads every `manifest.json`, `summary.csv`, `paired.csv` and
`sweep.csv` under a directory. It never re-derives a metric. Every caption gives scenario,
setting, seed count and range, model version and units.

| Output | Content |
| --- | --- |
| `f1_tradeoff.png` | Urgent (x) vs normal (y) on-time ratio per policy, 95% CI whiskers, one panel per scenario/setting |
| `f2_paired_<scenario>.png` | Forest plot of focus − comparator differences with CIs and seed counts |
| `f3_sweep_<scenario>_<factor>.png` | Urgent and normal on-time ratio across sweep values |
| `f4_bytes_<scenario>.png` | Mean payload and control wire bytes per policy, wasted total marked |
| `f5_phases_<scenario>.png` | Before/after-change on-time ratios (a phase form of F5; a time-binned curve still needs bundles) |
| `t2_main_results.csv` | Per-class on-time ratios and bytes per delivery, mean with 95% CI |
| `t4_win_tie_loss.csv` | Focus better/tie/worse seed counts per comparator and metric |

## Importing a measured contact trace

```bash
uv run python -m phoenix.simulator.trace_import raw/contacts.dat \
  --output scenarios/traces/<name>.csv --bandwidth-bps 250000 \
  --source-name "<dataset and version>" --license "<licence>" --url "<where obtained>"
uv run python -m phoenix.experiments.evaluate --trace scenarios/traces/<name>.csv \
  --seeds 101-120 --trace-ttl-scale 10 --buffer-bytes 8000 --output-dir results/eval/<name>
```

The converter reads `node_a node_b start end [...]` rows (whitespace or comma separated;
`--columns` reorders them), converts times with `--time-unit`, optionally clips a window, drops
self-contacts, non-positive and too-short intervals (each counted by reason), merges overlapping
or touching intervals per pair, rebases time to 0 and assigns the declared bandwidth. It writes
`<output>.provenance.json` with the source SHA-256, every option, counts and assumptions.

A trace scenario creates messages during 20–70% of the trace span. Default TTLs (600/360/180 s)
are usually too short for multi-day traces; `--trace-ttl-scale` multiplies them and is recorded
in the manifest. Bluetooth sightings are contact evidence, not bandwidth: always report the
assigned rate. **No dataset is downloaded or committed yet**: choosing one, checking its licence
and recording its source is open decision 1 in `evaluation-and-demo-plan.md`.

## Not yet implemented (remaining Person 3 work)

- Selecting and importing the actual measured dataset (needs a team decision and licence check).
- Comparator B (scheduling/drop, close to Krifa et al. 2012 / Matzakos et al. 2018). Requires
  reading the full paper before implementing; it must be labelled "simplified" if it is.
- A time-binned delivery curve for F5 and F6 ablation plots (ablations need Person 2's switches).
- Comparator A (a documented priority-aware controlled-copy method) still needs its source paper.
