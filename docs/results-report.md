# Phoenix: results report (Milestone 2 draft)

Status: draft generated from the main evaluation run. All numbers between `GENERATED` markers
are written by `python -m phoenix.experiments.report` from the evaluation artifacts and must not
be edited by hand. Prose interpretations were written after reading those numbers. This report
claims nothing beyond the simulated model described in `docs/resource-model.md`.

## 1. Question

Under intermittent contacts, finite storage, finite bandwidth and imperfect encounter
information, can a policy that uses only locally observable information improve **urgent**
on-time delivery while limiting harm to **normal** traffic and controlling overhead?

## 2. System and model (summary)

A deterministic contact-trace simulator executes every policy under identical assumptions:
whole-message, non-resumable transfers serialized at the contact's rate on independent
half-duplex links (`docs/transfer-timing.md`); finite per-node payload buffers; node-local
delivery receipts that travel only through contacts; and a charged contact-start control
exchange (`docs/resource-model.md`). Policies see only their own node's state and the peer's last
advertisement. Limitations: no radio contention or interference model, declared rather than
measured control sizes, synthetic mobility (plus a measured trace once one is imported), no
energy model.

## 3. Methods compared

See `docs/comparators.md` and `docs/phoenix-method.md`. Four classic baselines (Direct,
Epidemic, Spray-and-Wait, PRoPHET), a naive priority baseline (Priority-Epidemic), two
simplified literature-inspired priority-aware comparators (A: priority-weighted Spray-and-Wait;
B: class-weighted utility scheduling and drop), and Phoenix with four one-component ablations.
All tunable policies were tuned with equal effort on seeds 1–5 (`docs/tuning.md`); the frozen
configuration is `configs/frozen-policies.json`.

## 4. Experimental setup

Paired design: every policy sees identical contacts and workload per seed. Evaluation seeds
101–120 (never used for tuning). Uncertainty: 95% percentile bootstrap of the mean (10,000
resamples); paired comparisons report the mean focus-minus-comparator difference, its interval
and the number of seeds where Phoenix was better / tied / worse. Nothing is pooled across
scenarios or settings. Ratios use all offered messages of a class as the denominator.

<!-- BEGIN GENERATED: setup -->
<!-- END GENERATED: setup -->

## 5. Results

### 5.1 Per-class on-time delivery and cost (reference setting)

Mean [95% CI] over seeds. "Normal starved" is the share of offered normal messages deferred at
least 5 times and not delivered on time.

#### community_ferry
<!-- BEGIN GENERATED: results-community_ferry -->
<!-- END GENERATED: results-community_ferry -->

#### hub_bottleneck
<!-- BEGIN GENERATED: results-hub_bottleneck -->
<!-- END GENERATED: results-hub_bottleneck -->

#### relay_corridor
<!-- BEGIN GENERATED: results-relay_corridor -->
<!-- END GENERATED: results-relay_corridor -->

#### changing_contacts
<!-- BEGIN GENERATED: results-changing_contacts -->
<!-- END GENERATED: results-changing_contacts -->

#### random_communities
<!-- BEGIN GENERATED: results-random_communities -->
<!-- END GENERATED: results-random_communities -->

### 5.2 Phoenix versus each comparator (paired)

#### community_ferry
<!-- BEGIN GENERATED: paired-community_ferry -->
<!-- END GENERATED: paired-community_ferry -->

#### hub_bottleneck
<!-- BEGIN GENERATED: paired-hub_bottleneck -->
<!-- END GENERATED: paired-hub_bottleneck -->

#### relay_corridor
<!-- BEGIN GENERATED: paired-relay_corridor -->
<!-- END GENERATED: paired-relay_corridor -->

#### changing_contacts
<!-- BEGIN GENERATED: paired-changing_contacts -->
<!-- END GENERATED: paired-changing_contacts -->

#### random_communities
<!-- BEGIN GENERATED: paired-random_communities -->
<!-- END GENERATED: paired-random_communities -->

### 5.3 Ablations (Phoenix minus Phoenix-without-one-component)

A positive difference means the removed component helped that class.

#### community_ferry
<!-- BEGIN GENERATED: ablations-community_ferry -->
<!-- END GENERATED: ablations-community_ferry -->

#### hub_bottleneck
<!-- BEGIN GENERATED: ablations-hub_bottleneck -->
<!-- END GENERATED: ablations-hub_bottleneck -->

#### relay_corridor
<!-- BEGIN GENERATED: ablations-relay_corridor -->
<!-- END GENERATED: ablations-relay_corridor -->

#### changing_contacts
<!-- BEGIN GENERATED: ablations-changing_contacts -->
<!-- END GENERATED: ablations-changing_contacts -->

#### random_communities
<!-- BEGIN GENERATED: ablations-random_communities -->
<!-- END GENERATED: ablations-random_communities -->

### 5.4 Sensitivity to buffer size

Urgent / normal on-time ratio (mean over evaluation seeds) as the per-node buffer changes, all
else at the reference setting.

#### hub_bottleneck
<!-- BEGIN GENERATED: sweep-buffer_bytes-hub_bottleneck -->
<!-- END GENERATED: sweep-buffer_bytes-hub_bottleneck -->

#### random_communities
<!-- BEGIN GENERATED: sweep-buffer_bytes-random_communities -->
<!-- END GENERATED: sweep-buffer_bytes-random_communities -->

### 5.5 Sensitivity to urgent traffic share

#### hub_bottleneck
<!-- BEGIN GENERATED: sweep-urgent_share-hub_bottleneck -->
<!-- END GENERATED: sweep-urgent_share-hub_bottleneck -->

### 5.6 Negative control and sanity checks

`partitioned` must show zero cross-partition deliveries; every policy's on-time ratio must stay at
or below the relaxed-reachable bound (an optimistic oracle that ignores queues and buffers and is
never a policy input). Deliveries with no temporal path at all, over every run:
<!-- BEGIN GENERATED: impossible-deliveries -->
<!-- END GENERATED: impossible-deliveries -->

<!-- BEGIN GENERATED: negative-control -->
<!-- END GENERATED: negative-control -->

## 6. Discussion

Written after the main run; see below.

## 7. Limitations

- Synthetic contact families; no measured contact trace has been imported yet (the converter and
  `--trace` evaluation path exist; a dataset and its licence must be chosen).
- Comparators A and B are simplified, local-estimate versions of published ideas, not
  reproductions; results against them do not establish superiority over the published methods.
- Independent half-duplex links: no shared-radio contention, interference or energy model.
- Control-message sizes are declared, not measured; offer refusals are not charged.
- Priority is tied to TTL in the generated workloads (urgent 180 s, normal 360 s, low 600 s).
- Seeds vary the workload; only `random_communities` also varies contacts. Twenty seeds per
  setting; intervals describe seed-to-seed variation within this model, not real-world
  generalization.
- Delivered-only delay is conditional on delivery and is reported separately in the CSV
  artifacts, not as a headline metric.

## 8. Reproducibility

```bash
uv sync --locked
uv run python -m phoenix.experiments.tune --output-dir results/tuning --frozen-file configs/frozen-policies.json
uv run python -m phoenix.experiments.evaluate --scenario community_ferry hub_bottleneck relay_corridor changing_contacts random_communities partitioned --seeds 101-120 --buffer-bytes 8000 --policies @configs/frozen-policies.json --output-dir results/eval/main
uv run python -m phoenix.experiments.evaluate --scenario hub_bottleneck random_communities --seeds 101-120 --sweep buffer_bytes=unlimited,16000,8000,4000,2000 --policies @configs/frozen-policies.json --output-dir results/eval/main-buffers
uv run python -m phoenix.experiments.evaluate --scenario hub_bottleneck --seeds 101-120 --buffer-bytes 8000 --sweep urgent_share=0.1,0.3,0.5 --policies @configs/frozen-policies.json --output-dir results/eval/main-urgent-share
uv run python -m phoenix.experiments.report results/eval/main --sweep-dir results/eval/main-buffers --sweep-dir results/eval/main-urgent-share --doc docs/results-report.md
uv run python -m phoenix.experiments.figures results/eval/main --output-dir results/figures/main
```

Every manifest records the git revision, dirty flag, input hashes, the exact policy parameters
and per-seed replay commands.
