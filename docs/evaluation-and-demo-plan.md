# Phoenix: evaluation, results report and demo plan

Drafted: 23 November 2026, by Person 1 for team review. Status: **proposal**. Persons 2 and 3
should amend it before they build on it. It refines sections 8–10 of `milestone-2-plan.md`;
where the two disagree, update both rather than silently diverging.

This plan answers three questions:

1. What do we compare Phoenix against (the baselines)?
2. What experiments, numbers and figures go into the results report?
3. What do we show in the demo, and how do we keep it honest and robust?

It distinguishes what **runs today** from what each person still has to build. Commands are
listed only if they work in the current checkout.

---

## 1. Deliverables

| Deliverable | Content | Owner | Reviewers |
| --- | --- | --- | --- |
| D1. Baseline snapshot v0 | Four classic baselines on the stage-2 engine, all scenarios, multiple seeds, frozen bundles | Person 1 (now), then Person 3 | Person 3 |
| D2. Evaluation driver and results bundle | Paired multi-seed runs, CI tables, figures, raw records | Person 3 | Persons 1, 2 |
| D3. Results report (paper-style draft) | Method, setup, results with uncertainty, ablations, limitations | All three; Person 3 edits | All |
| D4. Demo | 8–10 minute walkthrough plus backup recording/screenshots | Person 4 with Person 3 inputs | Persons 1–3 |

---

## 2. What we compare against

A single "baseline" is not enough for a defensible claim. We use five tiers, each answering
a different question.

| Tier | Policy | Question it answers | Status |
| --- | --- | --- | --- |
| Lower bound | **Direct Delivery** | What happens with no relaying at all? | Runs today |
| Cost ceiling | **Epidemic** | Best delivery from flooding, at maximum copies/bytes. Under finite buffers and links it is *not* an upper bound. | Runs today |
| Classic controlled copy | **Spray-and-Wait** (binary, L=4) | Does Phoenix beat a fixed copy budget? | Runs today |
| Classic utility | **PRoPHET** (basic variant) | Does Phoenix beat encounter-history forwarding? | Runs today |
| Naive priority baseline | **Priority-Epidemic** (proposed): Epidemic plus strict priority send order plus the shared `evict_lower_priority` buffer rule | Does Phoenix beat "just sort by priority"? This is the comparison reviewers ask about first. | Runs (`--policy priority_epidemic`, `routing/priority_epidemic.py`) |
| Literature comparator A | A documented **priority-aware controlled-copy** method (e.g. a priority-weighted Spray-and-Wait from the literature) | Is Phoenix's copy allocation better than an existing priority-aware one? | To build (Person 2) |
| Literature comparator B | A **scheduling/drop** method close to Krifa et al. 2012 / Matzakos et al. 2018 | Is Phoenix's joint scheduling/eviction better than the closest prior work? | To build (Person 3) |
| Ablations | Phoenix without relay estimate / fixed copies / no service debt / shared baseline eviction | Which Phoenix component actually helps or hurts? | To build (Person 2 exposes, Person 3 runs) |

Reference points (not competitors):

- **Offline relaxed reachability** (`diagnostics.py`): an optimistic upper bound that ignores
  queues and buffers. Report it next to delivery, never as a policy and never as a denominator.
- **`--control-model free`**: shows how much control overhead costs each policy. Sensitivity
  only; never the headline setting.
- **`partitioned`**: negative control. Cross-partition delivery must be 0 for every policy.

Fairness rules (from `AGENTS.md` §4 and §7):

- Every policy runs on the same engine, contacts, workloads, buffers and control model.
- Baselines keep their textbook behavior. Priority enhancements get new names; we never
  quietly improve or handicap Direct, Epidemic, Spray-and-Wait or PRoPHET.
- Equal tuning effort: if Phoenix is tuned on tuning seeds, comparators' main parameters
  (e.g. Spray L, PRoPHET constants) get the same budget on the same tuning seeds.
- A simplified comparator is labelled "simplified" with the differences listed.

---

## 3. Research questions and their measurements

| RQ | Question | Primary metric | Secondary metrics |
| --- | --- | --- | --- |
| RQ1 | Does Phoenix improve urgent (priority 2) delivery before expiry? | Urgent on-time delivery ratio, over **all offered** urgent messages | Urgent delay median/p95 with sample count |
| RQ2 | At what cost to normal traffic? | Normal (priority 1) on-time delivery ratio | Low-priority ratio; normal deferrals and service share; starvation indicator |
| RQ3 | At what resource cost? | Bytes per delivered message: payload + control + wasted, reported separately | Completed/aborted/redundant transfers; evictions; source rejections |
| RQ4 | Is the trade-off robust when contacts change or estimates go stale? | RQ1/RQ2 ratios in `changing_contacts`, before vs after the 450 s switch | Recovery time; misdirected-copy count |
| RQ5 | How does it behave under scarce storage? | RQ1/RQ2 ratios across buffer sizes | Peak occupancy, rejects, evictions by priority |

Rules for every number:

- Ratios use offered messages of that class as the denominator. Impossible or source-rejected
  messages stay in it.
- Delivered-only delay is labelled "conditional on delivery" with its sample count. A lower
  mean delay can simply mean fewer hard messages were delivered.
- Undefined values (e.g. delay with zero deliveries) are N/A or JSON null, never 0.
- Every value in the report must reconcile with `messages.csv` / `events.jsonl` of its bundle.

Available today in each bundle: delivered/created by priority, expired, pending,
source-rejected, completed/aborted/rejected/redundant transfers, payload/control/wasted bytes,
evictions, peak buffer occupancy, and per-message status/path/delay.

Implemented 25 November 2026 (`docs/evaluation-metrics.md`): per-class on-time ratios as named
fields, conditional delay median/p95 with sample counts, and bytes per delivery, computed by the
paired evaluation driver. Still to build (Person 3): service share/deferrals, starvation
indicator, time-windowed delivery for RQ4.

---

## 4. Experiment matrix

### 4.1 Contact families

| Family | Source | Role |
| --- | --- | --- |
| `community_ferry` | Synthetic, exists | Store-carry-forward across communities |
| `hub_bottleneck` | Synthetic, exists | Link-capacity and buffer pressure |
| `relay_corridor` | Synthetic, exists | Multi-hop timing, copy exhaustion |
| `changing_contacts` | Synthetic, exists | Stale estimates (RQ4) |
| `partitioned` | Synthetic, exists | Negative control |
| Measured trace | Public dataset (e.g. a CRAWDAD/Haggle-style human contact trace), to import | Real contact timing. Bluetooth sightings are contacts, **not** bandwidth: declare the assigned rate. Record source, license, conversion and hashes. |

### 4.2 Reference setting and one-factor sweeps

Use one reference setting, then vary one factor at a time. A full Cartesian sweep is not needed.

| Factor | Reference | Sweep values | Runs today? |
| --- | --- | --- | --- |
| Offered load (messages) | Scenario default | 0.5×, 1×, 2× (`--workload-count`) | Yes |
| Buffer per node | 8,000 B | unlimited, 16,000, 8,000, 4,000, 2,000 (`--buffer-bytes`) | Yes |
| Control model | compact | compact, full, free (`--control-model`) | Yes |
| Shared buffer rule | reject | reject, evict_lower_priority (`--buffer-policy`) | Yes |
| Urgent share | Current mix 2:5:3 (low:normal:urgent) | 10%, 30%, 50% urgent | Yes (`--urgent-share`) |
| Urgent burst | None | A burst of urgent messages over steady normal traffic | Yes (`--burst-count/-start/-duration`) |
| Contact change time | 450 s | 300, 450, 600 s | Yes (`--change-time`, changing_contacts) |

The evaluation driver runs any row as a one-factor sweep, e.g.
`--sweep urgent_share=0.1,0.3,0.5` (see `docs/evaluation-metrics.md`).

The 8,000 B reference is a placeholder. Pick it from the pilot so that buffers actually bind
(rejections > 0) without making delivery collapse for everyone.

### 4.3 Seeds and statistics

- **Tuning seeds:** 1–5. Used only to choose Phoenix/comparator parameters. Never reported as results.
- **Evaluation seeds:** 101–120 (20 paired seeds). Increase to 40 if CIs are too wide.
- **Paired design:** for each seed, every policy sees identical contacts and workload. Compute the
  per-seed difference (Phoenix − comparator) for each metric.
- **Uncertainty:** 95% bootstrap CI of the mean paired difference (10,000 resamples), plus the
  count of seeds where Phoenix wins, ties or loses. Report n.
- **No pooling** across scenarios or settings. Messages within a run are not independent samples.
- Seeds vary the workload only. Generalizing across mobility comes from different contact
  families and the measured trace, not from more seeds.

### 4.4 Size and runtime

One scenario with four policies takes about 0.6–2 s today. The reference setting plus sweeps is
about (5 families × ~15 settings × 20 seeds × ~10 policies/ablations) ≈ 15,000 policy runs.
That is roughly 1–3 hours on a laptop, so it is practical. Run a pilot (3 seeds, reference
setting only) first to check runtime and pick pressure levels.

---

## 5. Baseline snapshot v0 (do this first, before Phoenix exists)

Purpose: give Persons 2 and 3 a fixed reference on the stage-2 engine, so later changes are
measured against something frozen and so we see early whether scenarios are too easy or too hard.

Today, without a driver, this works:

```bash
for seed in 101 102 103 104 105; do
  for sc in community_ferry hub_bottleneck relay_corridor changing_contacts partitioned; do
    uv run python -m phoenix.simulator.runner --scenario "$sc" --policy all --seed "$seed" \
      --buffer-bytes 8000 --output-dir "results/baseline-v0/$sc/seed-$seed"
  done
done
```

Each bundle records the git revision and dirty flag, so commit the engine before the freeze
run. The paired evaluation driver now replaces this loop and adds the CI tables
(`docs/evaluation-metrics.md`):

```bash
uv run python -m phoenix.experiments.evaluate \
  --scenario community_ferry hub_bottleneck relay_corridor changing_contacts partitioned \
  --seeds 101-105 --buffer-bytes 8000 --bundles --output-dir results/baseline-v0-driver
```

What to check in v0:

- `partitioned`: 0 cross-partition deliveries for all four policies.
- No scenario is saturated (everyone near 100%) or dead (everyone near 0%). Today
  `community_ferry` is close to saturated for Epidemic and PRoPHET with unlimited buffers, and
  Direct delivers 0 in `hub_bottleneck`. Adjust load or buffers so that differences can appear.
- Control bytes compared with payload bytes per policy (PRoPHET pays the most).

### 5.1 Frozen v0 results (re-frozen 24 November 2026)

Revision `580fb87` (clean tree), model `milestone_2_resource_model_v1`, schema 3, compact
control, 8,000 B buffers, buffer policy `reject`, seeds 101–105. Bundles are in
`results/baseline-v0/<scenario>/seed-<n>/` (not committed; regenerate with the §5 loop). Values
are the mean ± standard deviation across 5 seeds of delivered/offered per class. This is **not**
a confidence interval, and 5 seeds is a pilot, not the 20-seed evaluation.

This replaces the 23 November freeze (`851102b`). Only `hub_bottleneck` changed: its payloads
are now capped at 1,024 B, because 4,096 B could never fit a 1,500-byte hub contact. The other
four scenarios give identical numbers.

| Scenario | Policy | All delivered | Urgent (p2) | Normal (p1) | Low (p0) | Transfers | Aborted | Payload KB | Control KB | Source rejects |
|---|---|---|---|---|---|---|---|---|---|---|
| changing_contacts | direct | 0.00±0.00 | 0.00±0.00 | 0.00±0.00 | 0.00±0.00 | 0 | 0 | 0 | 16 | 24 |
| changing_contacts | epidemic | 0.78±0.03 | 0.76±0.06 | 0.76±0.06 | 0.84±0.09 | 587 | 11 | 571 | 99 | 26 |
| changing_contacts | prophet | 0.89±0.01 | 0.89±0.05 | 0.88±0.03 | 0.90±0.07 | 245 | 3 | 292 | 142 | 10 |
| changing_contacts | spray_wait | 0.68±0.05 | 0.68±0.07 | 0.70±0.02 | 0.65±0.15 | 281 | 9 | 333 | 82 | 14 |
| community_ferry | direct | 0.39±0.03 | 0.29±0.05 | 0.49±0.03 | 0.30±0.10 | 47 | 0 | 58 | 140 | 14 |
| community_ferry | epidemic | 0.81±0.03 | 0.82±0.05 | 0.81±0.02 | 0.79±0.13 | 651 | 10 | 659 | 315 | 23 |
| community_ferry | prophet | 0.90±0.02 | 0.90±0.03 | 0.91±0.02 | 0.88±0.12 | 519 | 2 | 593 | 434 | 12 |
| community_ferry | spray_wait | 0.67±0.06 | 0.63±0.05 | 0.68±0.09 | 0.68±0.11 | 322 | 2 | 336 | 234 | 22 |
| hub_bottleneck | direct | 0.00±0.00 | 0.00±0.00 | 0.00±0.00 | 0.00±0.00 | 0 | 0 | 0 | 24 | 3 |
| hub_bottleneck | epidemic | 0.24±0.04 | 0.07±0.03 | 0.28±0.06 | 0.42±0.08 | 406 | 240 | 286 | 90 | 3 |
| hub_bottleneck | prophet | 0.32±0.07 | 0.22±0.08 | 0.34±0.07 | 0.45±0.06 | 125 | 207 | 194 | 169 | 3 |
| hub_bottleneck | spray_wait | 0.51±0.03 | 0.32±0.07 | 0.55±0.03 | 0.72±0.06 | 291 | 200 | 240 | 112 | 2 |
| partitioned | direct | 0.45±0.05 | 0.51±0.10 | 0.43±0.07 | 0.40±0.15 | 36 | 0 | 42 | 41 | 7 |
| partitioned | epidemic | 0.34±0.05 | 0.37±0.17 | 0.30±0.06 | 0.38±0.14 | 186 | 3 | 160 | 50 | 23 |
| partitioned | prophet | 0.45±0.05 | 0.51±0.10 | 0.43±0.07 | 0.40±0.15 | 80 | 1 | 83 | 70 | 7 |
| partitioned | spray_wait | 0.36±0.06 | 0.42±0.13 | 0.33±0.06 | 0.35±0.12 | 156 | 0 | 133 | 48 | 21 |
| relay_corridor | direct | 0.21±0.04 | 0.17±0.03 | 0.23±0.06 | 0.19±0.05 | 33 | 0 | 35 | 116 | 18 |
| relay_corridor | epidemic | 0.49±0.08 | 0.44±0.12 | 0.52±0.08 | 0.51±0.09 | 957 | 3 | 652 | 295 | 73 |
| relay_corridor | prophet | 0.62±0.07 | 0.51±0.13 | 0.66±0.06 | 0.70±0.11 | 477 | 1 | 364 | 484 | 36 |
| relay_corridor | spray_wait | 0.18±0.04 | 0.15±0.05 | 0.19±0.05 | 0.18±0.08 | 279 | 0 | 244 | 130 | 61 |

What v0 tells us:

- **Negative control passes:** 0 cross-partition deliveries for all policies over 5 seeds. In
  `partitioned` at most about 50% is deliverable, and Direct/PRoPHET reach 0.45. The offline
  diagnostics report no oversized payloads in any scenario.
- **The baselines are priority-blind, as expected:** urgent ≈ normal delivery almost everywhere.
- **`hub_bottleneck` is the clearest opportunity, and it is now clean:** urgent delivery
  (0.07–0.32) is far below normal (0.28–0.55) for every policy, because urgent TTL is short
  (180 s) and hub contact time is scarce. About 200–240 sends per run still abort, because a
  1,024 B message needs about 1.0 s plus control on a 1.5 s contact, and policies cannot know
  when a contact ends. That is genuine contact pressure, not impossible messages. Recommended
  headline scenario.
- **Flooding hurts under finite buffers:** in `partitioned` Epidemic (0.34) is below Direct (0.45),
  and in `relay_corridor` Spray-and-Wait (0.18) is below Direct (0.21). Buffers fill with relay
  copies. Epidemic is therefore not an upper bound in this model.
- **PRoPHET is the strongest classic baseline** in 3 of 5 families, but pays the most control
  bytes (estimates change at every contact). In `hub_bottleneck`, Spray-and-Wait is strongest.
- **Direct delivers 0** in `hub_bottleneck` and `changing_contacts`: leaves never meet their
  destinations directly. This is a property of the topology, not a bug.
- **Still open for scenarios (Person 3):** contact timing is perfectly periodic and does not
  vary with any seed; priority is tied to TTL; there is no urgent-burst workload. See the
  scenario review before the main matrix is frozen.
- **Next for Person 3:** move to 20 seeds with CIs, and add reasons to rejection counts.

---

### 5.2 Pilot buffer sweep (25 November 2026)

Exploratory pilot to inform open decision 4, not a result. Four baselines, seeds 101–105, compact
control, buffer policy `reject`, buffer per node unlimited / 16,000 / 8,000 / 4,000 / 2,000 B.
Run on an uncommitted working tree on branch `feat/p3-evaluation-driver` (the manifests record
the dirty flag); regenerate with:

```bash
uv run python -m phoenix.experiments.evaluate \
  --scenario community_ferry hub_bottleneck relay_corridor changing_contacts partitioned \
  --seeds 101-105 --sweep buffer_bytes=unlimited,16000,8000,4000,2000 \
  --output-dir results/eval/pilot-buffer-sweep
uv run python -m phoenix.experiments.figures results/eval/pilot-buffer-sweep \
  --output-dir results/figures/pilot-buffer-sweep
```

Urgent / normal on-time ratio (mean over 5 seeds) and distinct `buffer_full` refusals:

| Scenario | Policy | Unlimited | 16,000 B | 8,000 B | 4,000 B | 2,000 B |
|---|---|---|---|---|---|---|
| community_ferry | epidemic | 1.00 / 1.00 · 0 | 0.98 / 0.96 · 18 | 0.82 / 0.81 · 80 | 0.68 / 0.66 · 48 | 0.50 / 0.43 · 90 |
| community_ferry | prophet | 1.00 / 1.00 · 0 | 0.99 / 0.99 · 9 | 0.90 / 0.91 · 70 | 0.74 / 0.73 · 23 | 0.59 / 0.53 · 87 |
| hub_bottleneck | epidemic | 0.06 / 0.27 · 0 | 0.06 / 0.27 · 0 | 0.07 / 0.28 · 168 | 0.22 / 0.39 · 594 | 0.29 / 0.37 · 327 |
| hub_bottleneck | spray_wait | 0.32 / 0.54 · 0 | 0.32 / 0.54 · 0 | 0.32 / 0.55 · 0 | 0.36 / 0.60 · 147 | 0.40 / 0.51 · 215 |
| hub_bottleneck | prophet | 0.22 / 0.34 · 0 | 0.22 / 0.34 · 0 | 0.22 / 0.34 · 0 | 0.26 / 0.36 · 53 | 0.33 / 0.44 · 199 |
| relay_corridor | epidemic | 0.95 / 1.00 · 0 | 0.68 / 0.73 · 169 | 0.44 / 0.52 · 397 | 0.34 / 0.41 · 185 | 0.20 / 0.24 · 221 |
| relay_corridor | prophet | 0.95 / 1.00 · 0 | 0.66 / 0.86 · 212 | 0.51 / 0.66 · 306 | 0.32 / 0.50 · 276 | 0.16 / 0.28 · 290 |
| changing_contacts | prophet | 1.00 / 1.00 · 0 | 1.00 / 1.00 · 13 | 0.89 / 0.88 · 79 | 0.76 / 0.73 · 22 | 0.59 / 0.56 · 99 |
| partitioned | epidemic | 0.55 / 0.49 · 0 | 0.47 / 0.43 · 16 | 0.37 / 0.30 · 37 | 0.24 / 0.25 · 26 | 0.14 / 0.16 · 98 |

Full numbers for every policy are in each scenario's `sweep.csv`.

What the pilot suggests (to confirm with 20 seeds):

- **8,000 B is a reasonable reference.** It binds (`buffer_full` > 0) in four of five families
  without collapsing delivery, and it removes the saturation at unlimited buffers (Epidemic and
  PRoPHET reach 1.00 for both classes in three families). Recommend keeping it.
- **`hub_bottleneck` is limited by contact time, not storage, until about 4,000 B.** Spray-and-Wait
  and PRoPHET never fill an 8,000 B buffer there. Use 4,000 B when hub buffer pressure is the question.
- **In `hub_bottleneck`, smaller buffers *raise* urgent delivery** for Epidemic (0.06 → 0.29)
  and PRoPHET (0.22 → 0.33). A plausible explanation is that refused relay copies free scarce hub
  contact time. This is a hypothesis to check against transfer/abort counts, not an established cause.
- **`transfers_rejected` is mostly duplicate/receipt-known refusals for PRoPHET** (about 1,300
  per run in community_ferry with unlimited buffers, where `buffer_full` is 0). Use
  `rejected_buffer_full` for buffer pressure.

## 6. Figures and tables for the report

Every figure states scenario, setting, n seeds, model version and units, and is generated from
exported records by `experiments/plots.py`. Nothing is drawn by hand.

| # | Figure/table | Answers |
| --- | --- | --- |
| T1 | Setup: contact families, nodes, horizon, load, buffers, control model, seeds | Reproducibility |
| T2 | Main results: per-class on-time delivery, bytes per delivery, mean with 95% CI, per policy, reference setting | RQ1–RQ3 |
| F1 | **Trade-off plot:** urgent on-time ratio (x) vs normal on-time ratio (y), one point per policy with CI whiskers, one panel per family | The headline result: RQ1 vs RQ2 |
| F2 | Paired difference (Phoenix − each comparator) with 95% CI, forest plot | Is the gain real? |
| F3 | Delivery by class vs buffer size | RQ5 |
| F4 | Stacked bytes: payload / control / wasted, per policy | RQ3 |
| F5 | `changing_contacts`: delivery over time, switch at 450 s marked | RQ4 |
| F6 | Ablations: change in urgent and normal delivery when each component is removed | Which parts matter |
| T3 | Negative control and diagnostics: partition results, relaxed-reachable fraction | Sanity |
| T4 | Win/tie/loss counts per comparator and family | Honest summary |

---

## 7. Results report outline

Target: a paper-style draft of about 8 pages plus appendix.

1. **Introduction** (P2): problem, research question, what is actually new compared with the closest prior work.
2. **Related work** (P2): Matzakos 2018, Krifa 2012, Rosas et al., priority-aware Spray, PRoPHET (RFC 6693). State exactly what differs.
3. **System and simulation model** (P1): engine, timing, buffers, receipts, control exchange and their limitations. Mostly from `transfer-timing.md` and `resource-model.md`.
4. **Phoenix method** (P2): equations, defaults, tie breaks, cold start. Must match the code.
5. **Experimental setup** (P3): families, measured trace, workloads, comparators, seeds, statistics, tuning/evaluation split.
6. **Results** (P3): T2, F1–F6, T3–T4. Report losses and trade-offs.
7. **Discussion and limitations** (all): what the evidence does and does not support. No claims of radio realism, energy, or optimality.
8. **Reproducibility** (P1/P3): exact commands, revision, input hashes, where the bundles are.

Writing rule: decide the claim *after* seeing the results. If Phoenix does not win on urgent
delivery, the report says so and reports where it helps (e.g. normal-traffic protection or
bytes) or where it fails.

---

## 8. Demo plan

### 8.1 Goal

In 8–10 minutes, show that the system works end to end and how we evaluate it. Not to "show
Phoenix winning". Everything shown is either real live output or a clearly labelled pre-run
results bundle.

### 8.2 Script

| Time | Segment | What is shown | Source |
| --- | --- | --- | --- |
| 0:00–1:00 | Problem | One slide: intermittent contacts, store-carry-forward, urgent vs normal traffic | Slide |
| 1:00–2:30 | Live store-carry-forward over real TCP | `uv run python -m phoenix.simulator.tcp_demo`: A→B→C delivery with no A–C connection, receipt back to B. Say it is scripted forwarding, not policy-driven. | Live |
| 2:30–4:00 | Simulator run | One scenario, `--policy all`, with buffers; the terminal comparison table | Live (about 2 s) |
| 4:00–7:00 | Report walkthrough | Policy comparison; contact replay of one urgent message; a `buffer_full` rejection; a receipt learned through a later contact; the limitations panel | Pre-generated `report.html` (works offline) |
| 7:00–9:00 | Results | F1 trade-off plot and F2 CI plot; one sentence per comparator | Slides from Person 3's figures |
| 9:00–10:00 | Limitations and next steps | What is not modelled; what is future work | Slide |

Until Phoenix exists, the same script runs with the four baselines. The 7:00–9:00 segment shows
baseline snapshot v0 and is labelled "baselines only".

### 8.3 Robustness

- Pre-generate all reports and keep them in a folder; the live steps are optional extras.
- Record a backup screen capture of the full demo.
- Screenshots (Person 4) carry captions: scenario, policy, seed, model version, units.
- Rehearse twice on the presenting laptop, including from a fresh clone (`uv sync --locked`).
- If socket permission blocks the TCP demo, show its recorded output and say why.

### 8.4 Demo commands (verified 26 November 2026)

One command runs the whole live part (about 30 s plus pauses; press Enter between steps):

```bash
scripts/demo.sh
```

It runs, in order, and before each step prints the source file of every class or function it
uses (resolved from the imports at run time, so the listing cannot drift from the code):

1. `phoenix.simulator.tcp_demo`: real TCP store-carry-forward A→B→C with a receipt back to B.
   Forwarding choices are scripted, not made by a policy.
2. `hub_bottleneck`, seed 101, 8,000 B buffers, with Phoenix, Priority-Epidemic, comparators A
   and B, Epidemic and Direct. Their tuned settings are read from `configs/frozen-policies.json`.
   Only the comparison table is printed; it includes `urgent_on_time` and `normal_on_time`.

Seed 101 on the bottleneck, for orientation (one seed, not evidence):

| Policy | Urgent on-time | Normal on-time |
| --- | --- | --- |
| Phoenix | 0.54 | 0.70 |
| Priority-Epidemic | 0.46 | 0.08 |
| Priority Spray (A) | 0.57 | 0.40 |
| Utility drop (B) | 0.31 | 0.12 |
| Epidemic | 0.06 | 0.22 |
| Direct | 0.00 | 0.00 |

Say out loud: one seed, one scenario, chosen because it is Phoenix's strongest setting. The
20-seed results, including where Phoenix loses, are in `docs/results-report.md` and
`notebooks/results.ipynb`. The run still writes `results/demo/hub/report.html` if a browser view
is wanted.

`DEMO_BATCH=1 scripts/demo.sh` runs without pauses (rehearsal or backup recording).

---

## 9. Order of work and gates

| Gate | Done when | Who |
| --- | --- | --- |
| G0 Interface agreed | Persons 2 and 3 accept `resource-model.md` and this plan, or amend them | All |
| G1 Baseline v0 frozen | §5 bundles exist for a committed revision; sanity checks pass | P1 → P3 |
| G2 Metrics and driver | Per-class on-time ratios, bytes per delivery, CI script; pilot runs | P3 |
| G3 Policies ready | Phoenix, Priority-Epidemic, comparators A/B and ablations run via `--policy` | P2, P3 |
| G4 Configuration frozen | Parameters chosen on tuning seeds 1–5 only, written down, committed | P2, P3 |
| G5 Main runs | Evaluation seeds 101–120 for the matrix; bundles plus figures | P3 |
| G6 Report draft | §7 sections written; every number reconciles with raw records | All |
| G7 Demo ready | Rehearsed twice; backups in place | P4 with P3 |

G1 and G2 can proceed now, in parallel with Person 2 building Phoenix.

---

## 10. Open decisions for the team

1. Which measured contact trace, and what assigned bandwidth? (P3 proposes; P1/P2 review.)
2. Which published method is comparator A, and which is comparator B? Read the full papers first.
3. Do we add Priority-Epidemic as the naive priority baseline? (Recommended: yes. Implemented
   25 November 2026 as `priority_epidemic`; the team can still drop it.)
4. Reference buffer size and load, chosen from the pilot. (Pilot §5.2 suggests keeping 8,000 B;
   4,000 B for hub buffer pressure. Load not yet piloted.)
5. Is TTL the deadline, or do we add a separate deadline field? (Recommendation: TTL for Milestone 2.)
6. Do we report low priority (0) as a third class or fold it into "non-urgent"?
