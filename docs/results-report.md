# Phoenix: results report (Milestone 2 draft)

Status: complete Milestone 2 draft from the frozen 20-seed evaluation (seeds 101–120). All numbers between `GENERATED` markers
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
advertisement. Contact families: five built-in synthetic scenarios (four with fixed schedules,
one stochastic), plus one measured human-proximity trace (`docs/real-trace.md`). Limitations: no
radio contention or interference model, declared rather than measured control sizes, no energy
model.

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
| Scenario | Seeds | Messages / seed | Buffer | Control | Model | Revision (dirty) |
|---|---|---|---|---|---|---|
| changing_contacts | 101–120 (n=20) | 120 | 8000 B (reject) | compact | milestone_2_resource_model_v1 | b8c315d (True) |
| community_ferry | 101–120 (n=20) | 120 | 8000 B (reject) | compact | milestone_2_resource_model_v1 | b8c315d (True) |
| hs2013_block1 | 101–120 (n=20) | 120 | 8000 B (reject) | compact | milestone_2_resource_model_v1 | b8c315d (True) |
| hub_bottleneck | 101–120 (n=20) | 180 | 8000 B (reject) | compact | milestone_2_resource_model_v1 | b8c315d (True) |
| partitioned | 101–120 (n=20) | 80 | 8000 B (reject) | compact | milestone_2_resource_model_v1 | b8c315d (True) |
| random_communities | 101–120 (n=20) | 140 | 8000 B (reject) | compact | milestone_2_resource_model_v1 | b8c315d (True) |
| relay_corridor | 101–120 (n=20) | 160 | 8000 B (reject) | compact | milestone_2_resource_model_v1 | b8c315d (True) |
<!-- END GENERATED: setup -->

## 5. Results

### 5.1 Per-class on-time delivery and cost (reference setting)

Mean [95% CI] over seeds. "Normal starved" is the share of offered normal messages deferred at
least 5 times and not delivered on time.

#### community_ferry
<!-- BEGIN GENERATED: results-community_ferry -->
| Policy | Urgent | Normal | Low | Bytes / delivery | Normal starved |
|---|---|---|---|---|---|
| phoenix | 0.97 [0.96, 0.98] | 0.90 [0.88, 0.92] | 0.73 [0.67, 0.77] | 6626 [6493, 6769] | 0.00 [0.00, 0.00] |
| phoenix_no_relay_estimates | 0.41 [0.37, 0.45] | 0.41 [0.38, 0.44] | 0.36 [0.31, 0.41] | 6677 [6539, 6816] | 0.00 [0.00, 0.00] |
| phoenix_fixed_copies | 0.95 [0.94, 0.97] | 0.90 [0.88, 0.92] | 0.87 [0.84, 0.89] | 5865 [5784, 5952] | 0.00 [0.00, 0.00] |
| phoenix_no_fairness_credit | 0.97 [0.96, 0.98] | 0.90 [0.88, 0.92] | 0.73 [0.67, 0.77] | 6626 [6493, 6769] | 0.00 [0.00, 0.00] |
| phoenix_shared_eviction | 0.98 [0.97, 0.99] | 0.92 [0.91, 0.94] | 0.74 [0.69, 0.79] | 6555 [6432, 6688] | 0.00 [0.00, 0.00] |
| spray_wait | 0.85 [0.83, 0.88] | 0.86 [0.84, 0.87] | 0.85 [0.81, 0.88] | 8872 [8684, 9074] | 0.00 [0.00, 0.00] |
| prophet | 0.90 [0.88, 0.92] | 0.90 [0.89, 0.91] | 0.90 [0.86, 0.93] | 9377 [9175, 9592] | 0.00 [0.00, 0.00] |
| priority_spray_wait | 0.83 [0.80, 0.85] | 0.70 [0.67, 0.72] | 0.61 [0.56, 0.67] | 7784 [7507, 8083] | 0.00 [0.00, 0.00] |
| utility_drop | 0.96 [0.95, 0.97] | 0.91 [0.89, 0.92] | 0.81 [0.77, 0.86] | 13768 [13223, 14369] | 0.02 [0.02, 0.03] |
| direct | 0.37 [0.34, 0.40] | 0.40 [0.36, 0.43] | 0.37 [0.32, 0.42] | 4166 [4074, 4269] | 0.00 [0.00, 0.00] |
| epidemic | 0.81 [0.78, 0.84] | 0.82 [0.81, 0.84] | 0.81 [0.76, 0.85] | 10124 [9914, 10347] | 0.00 [0.00, 0.00] |
| priority_epidemic | 0.94 [0.92, 0.96] | 0.81 [0.79, 0.83] | 0.73 [0.69, 0.77] | 10847 [10557, 11153] | 0.00 [0.00, 0.00] |
<!-- END GENERATED: results-community_ferry -->

#### hub_bottleneck
<!-- BEGIN GENERATED: results-hub_bottleneck -->
| Policy | Urgent | Normal | Low | Bytes / delivery | Normal starved |
|---|---|---|---|---|---|
| phoenix | 0.59 [0.57, 0.62] | 0.61 [0.59, 0.63] | 0.32 [0.28, 0.35] | 3750 [3656, 3852] | 0.31 [0.29, 0.33] |
| phoenix_no_relay_estimates | 0.00 [0.00, 0.00] | 0.00 [0.00, 0.00] | 0.00 [0.00, 0.00] | N/A | 0.00 [0.00, 0.00] |
| phoenix_fixed_copies | 0.59 [0.57, 0.62] | 0.61 [0.59, 0.63] | 0.36 [0.32, 0.40] | 3715 [3621, 3815] | 0.31 [0.29, 0.33] |
| phoenix_no_fairness_credit | 0.62 [0.60, 0.65] | 0.59 [0.58, 0.61] | 0.34 [0.31, 0.38] | 3719 [3638, 3807] | 0.34 [0.33, 0.36] |
| phoenix_shared_eviction | 0.59 [0.57, 0.62] | 0.61 [0.59, 0.63] | 0.32 [0.28, 0.36] | 3748 [3650, 3852] | 0.31 [0.29, 0.33] |
| spray_wait | 0.25 [0.23, 0.27] | 0.50 [0.47, 0.52] | 0.66 [0.64, 0.69] | 4464 [4358, 4586] | 0.42 [0.40, 0.45] |
| prophet | 0.21 [0.18, 0.23] | 0.35 [0.33, 0.37] | 0.47 [0.44, 0.51] | 6240 [5864, 6661] | 0.49 [0.46, 0.51] |
| priority_spray_wait | 0.63 [0.60, 0.66] | 0.45 [0.43, 0.48] | 0.25 [0.22, 0.29] | 4284 [4147, 4422] | 0.40 [0.37, 0.44] |
| utility_drop | 0.35 [0.32, 0.38] | 0.16 [0.14, 0.18] | 0.01 [0.00, 0.02] | 11540 [10685, 12457] | 0.75 [0.72, 0.78] |
| direct | 0.00 [0.00, 0.00] | 0.00 [0.00, 0.00] | 0.00 [0.00, 0.00] | N/A | 0.00 [0.00, 0.00] |
| epidemic | 0.09 [0.07, 0.11] | 0.26 [0.23, 0.28] | 0.42 [0.38, 0.46] | 9044 [8585, 9535] | 0.58 [0.54, 0.61] |
| priority_epidemic | 0.54 [0.50, 0.59] | 0.10 [0.08, 0.12] | 0.01 [0.00, 0.01] | 9823 [9319, 10310] | 0.79 [0.76, 0.81] |
<!-- END GENERATED: results-hub_bottleneck -->

#### relay_corridor
<!-- BEGIN GENERATED: results-relay_corridor -->
| Policy | Urgent | Normal | Low | Bytes / delivery | Normal starved |
|---|---|---|---|---|---|
| phoenix | 0.53 [0.51, 0.55] | 0.28 [0.26, 0.31] | 0.25 [0.22, 0.29] | 10327 [9960, 10704] | 0.00 [0.00, 0.00] |
| phoenix_no_relay_estimates | 0.21 [0.19, 0.24] | 0.22 [0.20, 0.24] | 0.21 [0.18, 0.25] | 10857 [10324, 11391] | 0.00 [0.00, 0.00] |
| phoenix_fixed_copies | 0.32 [0.29, 0.35] | 0.28 [0.26, 0.31] | 0.28 [0.24, 0.31] | 11179 [10698, 11704] | 0.00 [0.00, 0.00] |
| phoenix_no_fairness_credit | 0.53 [0.51, 0.55] | 0.28 [0.26, 0.31] | 0.25 [0.22, 0.29] | 10315 [9952, 10690] | 0.00 [0.00, 0.01] |
| phoenix_shared_eviction | 0.53 [0.51, 0.56] | 0.30 [0.28, 0.32] | 0.26 [0.22, 0.29] | 9892 [9630, 10164] | 0.01 [0.00, 0.01] |
| spray_wait | 0.17 [0.14, 0.20] | 0.22 [0.20, 0.25] | 0.24 [0.20, 0.28] | 13896 [13008, 14971] | 0.02 [0.01, 0.03] |
| prophet | 0.52 [0.46, 0.58] | 0.66 [0.62, 0.70] | 0.69 [0.65, 0.73] | 8673 [8458, 8911] | 0.03 [0.01, 0.04] |
| priority_spray_wait | 0.37 [0.34, 0.41] | 0.22 [0.20, 0.24] | 0.21 [0.18, 0.25] | 11201 [10532, 11937] | 0.01 [0.00, 0.01] |
| utility_drop | 0.77 [0.74, 0.81] | 0.52 [0.49, 0.55] | 0.32 [0.28, 0.36] | 22030 [21052, 23035] | 0.28 [0.25, 0.31] |
| direct | 0.19 [0.17, 0.21] | 0.21 [0.19, 0.23] | 0.21 [0.18, 0.25] | 4668 [4535, 4795] | 0.00 [0.00, 0.00] |
| epidemic | 0.45 [0.40, 0.50] | 0.55 [0.50, 0.59] | 0.54 [0.50, 0.59] | 12056 [11703, 12409] | 0.01 [0.01, 0.02] |
| priority_epidemic | 0.79 [0.76, 0.81] | 0.49 [0.47, 0.51] | 0.25 [0.21, 0.29] | 14467 [14110, 14838] | 0.05 [0.04, 0.06] |
<!-- END GENERATED: results-relay_corridor -->

#### changing_contacts
<!-- BEGIN GENERATED: results-changing_contacts -->
| Policy | Urgent | Normal | Low | Bytes / delivery | Normal starved |
|---|---|---|---|---|---|
| phoenix | 0.85 [0.83, 0.88] | 0.66 [0.63, 0.68] | 0.36 [0.30, 0.42] | 4721 [4569, 4881] | 0.01 [0.00, 0.01] |
| phoenix_no_relay_estimates | 0.00 [0.00, 0.00] | 0.00 [0.00, 0.00] | 0.00 [0.00, 0.00] | N/A | 0.00 [0.00, 0.00] |
| phoenix_fixed_copies | 0.71 [0.67, 0.75] | 0.63 [0.60, 0.66] | 0.52 [0.46, 0.57] | 4530 [4366, 4712] | 0.00 [0.00, 0.00] |
| phoenix_no_fairness_credit | 0.85 [0.83, 0.88] | 0.66 [0.63, 0.69] | 0.36 [0.30, 0.42] | 4721 [4568, 4882] | 0.01 [0.00, 0.01] |
| phoenix_shared_eviction | 0.87 [0.84, 0.89] | 0.70 [0.68, 0.72] | 0.39 [0.33, 0.44] | 4500 [4385, 4610] | 0.01 [0.00, 0.01] |
| spray_wait | 0.65 [0.61, 0.68] | 0.67 [0.65, 0.69] | 0.67 [0.62, 0.72] | 5880 [5696, 6062] | 0.01 [0.00, 0.01] |
| prophet | 0.88 [0.86, 0.90] | 0.90 [0.88, 0.91] | 0.90 [0.88, 0.93] | 3909 [3794, 4032] | 0.00 [0.00, 0.00] |
| priority_spray_wait | 0.70 [0.68, 0.73] | 0.68 [0.65, 0.70] | 0.66 [0.62, 0.70] | 5311 [5081, 5552] | 0.00 [0.00, 0.00] |
| utility_drop | 0.81 [0.77, 0.83] | 0.77 [0.75, 0.79] | 0.77 [0.72, 0.83] | 8265 [7960, 8576] | 0.01 [0.00, 0.02] |
| direct | 0.00 [0.00, 0.00] | 0.00 [0.00, 0.00] | 0.00 [0.00, 0.00] | N/A | 0.00 [0.00, 0.00] |
| epidemic | 0.77 [0.75, 0.79] | 0.76 [0.74, 0.78] | 0.81 [0.77, 0.85] | 7440 [7202, 7692] | 0.00 [0.00, 0.01] |
| priority_epidemic | 0.93 [0.91, 0.95] | 0.77 [0.75, 0.79] | 0.65 [0.59, 0.70] | 8104 [7831, 8396] | 0.00 [0.00, 0.01] |
<!-- END GENERATED: results-changing_contacts -->

#### random_communities
<!-- BEGIN GENERATED: results-random_communities -->
| Policy | Urgent | Normal | Low | Bytes / delivery | Normal starved |
|---|---|---|---|---|---|
| phoenix | 0.63 [0.59, 0.66] | 0.62 [0.61, 0.64] | 0.47 [0.42, 0.51] | 8055 [7885, 8210] | 0.00 [0.00, 0.00] |
| phoenix_no_relay_estimates | 0.32 [0.30, 0.35] | 0.44 [0.41, 0.46] | 0.46 [0.40, 0.52] | 6808 [6591, 7007] | 0.00 [0.00, 0.00] |
| phoenix_fixed_copies | 0.51 [0.48, 0.53] | 0.60 [0.58, 0.62] | 0.56 [0.50, 0.61] | 7477 [7285, 7651] | 0.00 [0.00, 0.00] |
| phoenix_no_fairness_credit | 0.63 [0.59, 0.66] | 0.62 [0.61, 0.64] | 0.47 [0.42, 0.51] | 8053 [7884, 8206] | 0.00 [0.00, 0.00] |
| phoenix_shared_eviction | 0.63 [0.60, 0.66] | 0.65 [0.63, 0.67] | 0.49 [0.44, 0.54] | 7912 [7733, 8085] | 0.00 [0.00, 0.00] |
| spray_wait | 0.60 [0.57, 0.63] | 0.69 [0.66, 0.72] | 0.72 [0.68, 0.76] | 9473 [9241, 9679] | 0.01 [0.00, 0.01] |
| prophet | 0.65 [0.62, 0.68] | 0.73 [0.71, 0.76] | 0.75 [0.71, 0.79] | 11813 [11423, 12176] | 0.00 [0.00, 0.00] |
| priority_spray_wait | 0.72 [0.69, 0.75] | 0.64 [0.61, 0.67] | 0.58 [0.53, 0.63] | 8722 [8484, 8956] | 0.02 [0.01, 0.03] |
| utility_drop | 0.88 [0.84, 0.90] | 0.79 [0.77, 0.82] | 0.34 [0.29, 0.39] | 22239 [21279, 23157] | 0.09 [0.07, 0.11] |
| direct | 0.31 [0.28, 0.34] | 0.44 [0.42, 0.46] | 0.50 [0.44, 0.55] | 4225 [4089, 4364] | 0.00 [0.00, 0.00] |
| epidemic | 0.59 [0.56, 0.62] | 0.63 [0.60, 0.65] | 0.62 [0.58, 0.67] | 14291 [13827, 14763] | 0.00 [0.00, 0.00] |
| priority_epidemic | 0.85 [0.82, 0.88] | 0.57 [0.54, 0.60] | 0.34 [0.30, 0.37] | 16191 [15728, 16644] | 0.03 [0.02, 0.04] |
<!-- END GENERATED: results-random_communities -->

#### hs2013_block1 (measured trace, `docs/real-trace.md`)
<!-- BEGIN GENERATED: results-hs2013_block1 -->
| Policy | Urgent | Normal | Low | Bytes / delivery | Normal starved |
|---|---|---|---|---|---|
| phoenix | 0.01 [0.00, 0.01] | 0.03 [0.02, 0.03] | 0.02 [0.01, 0.03] | 23603396 [17892100, 30025716] | 0.00 [0.00, 0.00] |
| phoenix_no_relay_estimates | 0.01 [0.00, 0.01] | 0.02 [0.01, 0.03] | 0.02 [0.01, 0.03] | 30436083 [22552302, 38523811] | 0.00 [0.00, 0.00] |
| phoenix_fixed_copies | 0.01 [0.00, 0.01] | 0.02 [0.02, 0.03] | 0.02 [0.01, 0.03] | 25030816 [18514008, 31931190] | 0.00 [0.00, 0.00] |
| phoenix_no_fairness_credit | 0.01 [0.00, 0.01] | 0.03 [0.02, 0.03] | 0.02 [0.01, 0.03] | 23603396 [17892100, 30025716] | 0.00 [0.00, 0.00] |
| phoenix_shared_eviction | 0.01 [0.00, 0.01] | 0.03 [0.02, 0.03] | 0.02 [0.01, 0.03] | 23603396 [17892100, 30025716] | 0.00 [0.00, 0.00] |
| spray_wait | 0.02 [0.01, 0.02] | 0.05 [0.04, 0.06] | 0.07 [0.04, 0.09] | 377744 [274235, 525363] | 0.00 [0.00, 0.01] |
| prophet | 0.02 [0.01, 0.03] | 0.09 [0.07, 0.11] | 0.15 [0.11, 0.20] | 6309750 [5110368, 7879629] | 0.26 [0.23, 0.29] |
| priority_spray_wait | 0.02 [0.02, 0.03] | 0.04 [0.03, 0.05] | 0.03 [0.02, 0.05] | 400260 [287382, 543774] | 0.00 [0.00, 0.00] |
| utility_drop | 0.05 [0.04, 0.07] | 0.14 [0.12, 0.16] | 0.19 [0.15, 0.25] | 516435 [461753, 581441] | 0.39 [0.37, 0.42] |
| direct | 0.01 [0.00, 0.01] | 0.02 [0.01, 0.03] | 0.02 [0.01, 0.03] | 452629 [340851, 562694] | 0.00 [0.00, 0.00] |
| epidemic | 0.04 [0.03, 0.06] | 0.12 [0.11, 0.14] | 0.24 [0.19, 0.28] | 390734 [345075, 448559] | 0.35 [0.32, 0.37] |
| priority_epidemic | 0.06 [0.05, 0.07] | 0.13 [0.11, 0.15] | 0.19 [0.14, 0.23] | 419716 [371005, 474603] | 0.33 [0.30, 0.35] |
<!-- END GENERATED: results-hs2013_block1 -->

### 5.2 Phoenix versus each comparator (paired)

#### community_ferry
<!-- BEGIN GENERATED: paired-community_ferry -->
| phoenix minus | Urgent on-time, mean [95% CI] (+/=/−) | Normal on-time, mean [95% CI] (+/=/−) |
|---|---|---|
| spray_wait | +0.12 [+0.09, +0.14] (19/1/0) | +0.05 [+0.02, +0.07] (15/3/2) |
| prophet | +0.07 [+0.05, +0.09] (19/1/0) | +0.00 [-0.02, +0.02] (11/3/6) |
| priority_spray_wait | +0.15 [+0.12, +0.17] (20/0/0) | +0.21 [+0.17, +0.24] (20/0/0) |
| utility_drop | +0.01 [-0.00, +0.02] (9/8/3) | -0.00 [-0.03, +0.02] (8/5/7) |
| direct | +0.60 [+0.57, +0.63] (20/0/0) | +0.51 [+0.47, +0.54] (20/0/0) |
| epidemic | +0.16 [+0.14, +0.19] (20/0/0) | +0.08 [+0.06, +0.10] (18/1/1) |
| priority_epidemic | +0.03 [+0.01, +0.05] (12/6/2) | +0.09 [+0.07, +0.12] (19/0/1) |
<!-- END GENERATED: paired-community_ferry -->

#### hub_bottleneck
<!-- BEGIN GENERATED: paired-hub_bottleneck -->
| phoenix minus | Urgent on-time, mean [95% CI] (+/=/−) | Normal on-time, mean [95% CI] (+/=/−) |
|---|---|---|
| spray_wait | +0.34 [+0.32, +0.37] (20/0/0) | +0.11 [+0.09, +0.14] (18/0/2) |
| prophet | +0.39 [+0.36, +0.41] (20/0/0) | +0.26 [+0.24, +0.28] (20/0/0) |
| priority_spray_wait | -0.04 [-0.07, -0.02] (5/0/15) | +0.16 [+0.13, +0.19] (20/0/0) |
| utility_drop | +0.24 [+0.22, +0.27] (20/0/0) | +0.45 [+0.42, +0.48] (20/0/0) |
| direct | +0.59 [+0.57, +0.62] (20/0/0) | +0.61 [+0.59, +0.63] (20/0/0) |
| epidemic | +0.51 [+0.47, +0.54] (20/0/0) | +0.36 [+0.33, +0.38] (20/0/0) |
| priority_epidemic | +0.05 [+0.01, +0.09] (12/2/6) | +0.51 [+0.48, +0.54] (20/0/0) |
<!-- END GENERATED: paired-hub_bottleneck -->

#### relay_corridor
<!-- BEGIN GENERATED: paired-relay_corridor -->
| phoenix minus | Urgent on-time, mean [95% CI] (+/=/−) | Normal on-time, mean [95% CI] (+/=/−) |
|---|---|---|
| spray_wait | +0.36 [+0.32, +0.39] (20/0/0) | +0.06 [+0.04, +0.07] (19/1/0) |
| prophet | +0.01 [-0.05, +0.07] (10/1/9) | -0.38 [-0.41, -0.34] (0/0/20) |
| priority_spray_wait | +0.16 [+0.13, +0.20] (19/0/1) | +0.06 [+0.05, +0.08] (19/0/1) |
| utility_drop | -0.24 [-0.27, -0.21] (0/0/20) | -0.24 [-0.28, -0.20] (0/0/20) |
| direct | +0.34 [+0.32, +0.37] (20/0/0) | +0.07 [+0.05, +0.09] (18/2/0) |
| epidemic | +0.08 [+0.03, +0.13] (14/2/4) | -0.26 [-0.31, -0.22] (0/0/20) |
| priority_epidemic | -0.26 [-0.29, -0.23] (0/0/20) | -0.21 [-0.24, -0.17] (0/0/20) |
<!-- END GENERATED: paired-relay_corridor -->

#### changing_contacts
<!-- BEGIN GENERATED: paired-changing_contacts -->
| phoenix minus | Urgent on-time, mean [95% CI] (+/=/−) | Normal on-time, mean [95% CI] (+/=/−) |
|---|---|---|
| spray_wait | +0.21 [+0.18, +0.23] (20/0/0) | -0.01 [-0.04, +0.02] (10/1/9) |
| prophet | -0.03 [-0.06, +0.01] (5/4/11) | -0.24 [-0.27, -0.21] (0/0/20) |
| priority_spray_wait | +0.15 [+0.13, +0.18] (20/0/0) | -0.02 [-0.04, +0.01] (8/1/11) |
| utility_drop | +0.05 [+0.01, +0.09] (12/5/3) | -0.11 [-0.14, -0.08] (1/1/18) |
| direct | +0.85 [+0.83, +0.88] (20/0/0) | +0.66 [+0.63, +0.68] (20/0/0) |
| epidemic | +0.08 [+0.05, +0.12] (15/2/3) | -0.10 [-0.14, -0.07] (0/0/20) |
| priority_epidemic | -0.07 [-0.10, -0.04] (2/4/14) | -0.11 [-0.14, -0.08] (0/1/19) |
<!-- END GENERATED: paired-changing_contacts -->

#### random_communities
<!-- BEGIN GENERATED: paired-random_communities -->
| phoenix minus | Urgent on-time, mean [95% CI] (+/=/−) | Normal on-time, mean [95% CI] (+/=/−) |
|---|---|---|
| spray_wait | +0.03 [-0.01, +0.06] (11/2/7) | -0.07 [-0.09, -0.04] (2/1/17) |
| prophet | -0.02 [-0.06, +0.01] (9/1/10) | -0.11 [-0.14, -0.09] (0/1/19) |
| priority_spray_wait | -0.09 [-0.12, -0.07] (1/1/18) | -0.02 [-0.04, +0.01] (5/1/14) |
| utility_drop | -0.25 [-0.28, -0.22] (0/0/20) | -0.17 [-0.20, -0.14] (0/0/20) |
| direct | +0.32 [+0.29, +0.35] (20/0/0) | +0.18 [+0.16, +0.21] (20/0/0) |
| epidemic | +0.04 [+0.01, +0.07] (11/4/5) | -0.00 [-0.04, +0.03] (7/2/11) |
| priority_epidemic | -0.22 [-0.26, -0.19] (0/0/20) | +0.05 [+0.03, +0.08] (16/1/3) |
<!-- END GENERATED: paired-random_communities -->

#### hs2013_block1 (measured trace)
<!-- BEGIN GENERATED: paired-hs2013_block1 -->
| phoenix minus | Urgent on-time, mean [95% CI] (+/=/−) | Normal on-time, mean [95% CI] (+/=/−) |
|---|---|---|
| spray_wait | -0.01 [-0.02, -0.00] (1/12/7) | -0.02 [-0.04, -0.01] (1/4/15) |
| prophet | -0.01 [-0.03, -0.00] (0/14/6) | -0.06 [-0.08, -0.05] (0/0/20) |
| priority_spray_wait | -0.02 [-0.02, -0.01] (0/10/10) | -0.02 [-0.02, -0.01] (1/6/13) |
| utility_drop | -0.05 [-0.06, -0.03] (0/3/17) | -0.11 [-0.13, -0.10] (0/0/20) |
| direct | +0.00 [+0.00, +0.01] (2/18/0) | +0.00 [+0.00, +0.01] (6/14/0) |
| epidemic | -0.04 [-0.05, -0.02] (1/6/13) | -0.10 [-0.12, -0.08] (0/0/20) |
| priority_epidemic | -0.05 [-0.07, -0.04] (0/2/18) | -0.11 [-0.13, -0.09] (0/0/20) |
<!-- END GENERATED: paired-hs2013_block1 -->

### 5.3 Ablations (Phoenix minus Phoenix-without-one-component)

A positive difference means the removed component helped that class.

#### community_ferry
<!-- BEGIN GENERATED: ablations-community_ferry -->
| phoenix minus | Urgent on-time, mean [95% CI] (+/=/−) | Normal on-time, mean [95% CI] (+/=/−) |
|---|---|---|
| phoenix_no_relay_estimates | +0.56 [+0.53, +0.60] (20/0/0) | +0.49 [+0.46, +0.52] (20/0/0) |
| phoenix_fixed_copies | +0.02 [+0.00, +0.04] (10/7/3) | +0.00 [-0.01, +0.02] (9/4/7) |
| phoenix_no_fairness_credit | +0.00 [+0.00, +0.00] (0/20/0) | +0.00 [+0.00, +0.00] (0/20/0) |
| phoenix_shared_eviction | -0.01 [-0.02, -0.00] (0/14/6) | -0.02 [-0.03, -0.01] (3/5/12) |
<!-- END GENERATED: ablations-community_ferry -->

#### hub_bottleneck
<!-- BEGIN GENERATED: ablations-hub_bottleneck -->
| phoenix minus | Urgent on-time, mean [95% CI] (+/=/−) | Normal on-time, mean [95% CI] (+/=/−) |
|---|---|---|
| phoenix_no_relay_estimates | +0.59 [+0.57, +0.62] (20/0/0) | +0.61 [+0.59, +0.63] (20/0/0) |
| phoenix_fixed_copies | +0.00 [+0.00, +0.00] (0/20/0) | +0.00 [+0.00, +0.00] (3/17/0) |
| phoenix_no_fairness_credit | -0.03 [-0.04, -0.02] (1/3/16) | +0.02 [+0.01, +0.03] (13/4/3) |
| phoenix_shared_eviction | +0.00 [+0.00, +0.00] (0/20/0) | -0.00 [-0.00, +0.00] (1/18/1) |
<!-- END GENERATED: ablations-hub_bottleneck -->

#### relay_corridor
<!-- BEGIN GENERATED: ablations-relay_corridor -->
| phoenix minus | Urgent on-time, mean [95% CI] (+/=/−) | Normal on-time, mean [95% CI] (+/=/−) |
|---|---|---|
| phoenix_no_relay_estimates | +0.32 [+0.29, +0.34] (20/0/0) | +0.06 [+0.05, +0.08] (18/2/0) |
| phoenix_fixed_copies | +0.21 [+0.19, +0.23] (20/0/0) | -0.00 [-0.01, +0.01] (7/5/8) |
| phoenix_no_fairness_credit | +0.00 [+0.00, +0.00] (0/20/0) | -0.00 [-0.00, +0.00] (0/19/1) |
| phoenix_shared_eviction | -0.00 [-0.01, +0.00] (1/16/3) | -0.02 [-0.02, -0.01] (1/4/15) |
<!-- END GENERATED: ablations-relay_corridor -->

#### changing_contacts
<!-- BEGIN GENERATED: ablations-changing_contacts -->
| phoenix minus | Urgent on-time, mean [95% CI] (+/=/−) | Normal on-time, mean [95% CI] (+/=/−) |
|---|---|---|
| phoenix_no_relay_estimates | +0.85 [+0.83, +0.88] (20/0/0) | +0.66 [+0.63, +0.68] (20/0/0) |
| phoenix_fixed_copies | +0.14 [+0.12, +0.17] (20/0/0) | +0.03 [+0.02, +0.04] (13/6/1) |
| phoenix_no_fairness_credit | +0.00 [+0.00, +0.00] (0/20/0) | -0.00 [-0.00, +0.00] (0/19/1) |
| phoenix_shared_eviction | -0.01 [-0.04, +0.01] (4/11/5) | -0.04 [-0.06, -0.02] (3/2/15) |
<!-- END GENERATED: ablations-changing_contacts -->

#### random_communities
<!-- BEGIN GENERATED: ablations-random_communities -->
| phoenix minus | Urgent on-time, mean [95% CI] (+/=/−) | Normal on-time, mean [95% CI] (+/=/−) |
|---|---|---|
| phoenix_no_relay_estimates | +0.30 [+0.27, +0.33] (20/0/0) | +0.19 [+0.17, +0.21] (20/0/0) |
| phoenix_fixed_copies | +0.12 [+0.10, +0.14] (19/1/0) | +0.02 [+0.01, +0.04] (12/5/3) |
| phoenix_no_fairness_credit | +0.00 [+0.00, +0.00] (0/20/0) | -0.00 [-0.00, +0.00] (0/19/1) |
| phoenix_shared_eviction | -0.00 [-0.01, +0.00] (1/17/2) | -0.02 [-0.04, -0.01] (2/2/16) |
<!-- END GENERATED: ablations-random_communities -->

#### hs2013_block1 (measured trace)
<!-- BEGIN GENERATED: ablations-hs2013_block1 -->
| phoenix minus | Urgent on-time, mean [95% CI] (+/=/−) | Normal on-time, mean [95% CI] (+/=/−) |
|---|---|---|
| phoenix_no_relay_estimates | +0.00 [+0.00, +0.01] (2/18/0) | +0.00 [+0.00, +0.01] (6/14/0) |
| phoenix_fixed_copies | +0.00 [+0.00, +0.00] (0/20/0) | +0.00 [+0.00, +0.00] (1/19/0) |
| phoenix_no_fairness_credit | +0.00 [+0.00, +0.00] (0/20/0) | +0.00 [+0.00, +0.00] (0/20/0) |
| phoenix_shared_eviction | +0.00 [+0.00, +0.00] (0/20/0) | +0.00 [+0.00, +0.00] (0/20/0) |
<!-- END GENERATED: ablations-hs2013_block1 -->

### 5.4 Sensitivity to buffer size

Urgent / normal on-time ratio (mean over evaluation seeds) as the per-node buffer changes, all
else at the reference setting.

#### hub_bottleneck
<!-- BEGIN GENERATED: sweep-buffer_bytes-hub_bottleneck -->
| Policy (urgent / normal on-time) | buffer_bytes=unlimited | buffer_bytes=16000 | buffer_bytes=8000 | buffer_bytes=4000 | buffer_bytes=2000 |
|---|---|---|---|---|---|
| phoenix | 0.59 / 0.61 | 0.59 / 0.61 | 0.59 / 0.61 | 0.61 / 0.57 | 0.65 / 0.34 |
| phoenix_no_relay_estimates | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 |
| phoenix_fixed_copies | 0.59 / 0.61 | 0.59 / 0.61 | 0.59 / 0.61 | 0.61 / 0.56 | 0.63 / 0.31 |
| phoenix_no_fairness_credit | 0.62 / 0.59 | 0.62 / 0.59 | 0.62 / 0.59 | 0.63 / 0.55 | 0.65 / 0.36 |
| phoenix_shared_eviction | 0.59 / 0.61 | 0.59 / 0.61 | 0.59 / 0.61 | 0.61 / 0.59 | 0.64 / 0.42 |
| spray_wait | 0.25 / 0.49 | 0.25 / 0.49 | 0.25 / 0.50 | 0.25 / 0.55 | 0.39 / 0.47 |
| prophet | 0.21 / 0.35 | 0.21 / 0.35 | 0.21 / 0.35 | 0.23 / 0.39 | 0.34 / 0.46 |
| priority_spray_wait | 0.63 / 0.41 | 0.63 / 0.41 | 0.63 / 0.45 | 0.55 / 0.54 | 0.39 / 0.45 |
| utility_drop | 0.33 / 0.15 | 0.34 / 0.15 | 0.35 / 0.16 | 0.40 / 0.24 | 0.32 / 0.30 |
| direct | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 |
| epidemic | 0.08 / 0.24 | 0.08 / 0.24 | 0.09 / 0.26 | 0.19 / 0.41 | 0.29 / 0.38 |
| priority_epidemic | 0.49 / 0.09 | 0.49 / 0.09 | 0.54 / 0.10 | 0.60 / 0.21 | 0.61 / 0.23 |
<!-- END GENERATED: sweep-buffer_bytes-hub_bottleneck -->

#### random_communities
<!-- BEGIN GENERATED: sweep-buffer_bytes-random_communities -->
| Policy (urgent / normal on-time) | buffer_bytes=unlimited | buffer_bytes=16000 | buffer_bytes=8000 | buffer_bytes=4000 | buffer_bytes=2000 |
|---|---|---|---|---|---|
| phoenix | 0.65 / 0.69 | 0.66 / 0.68 | 0.63 / 0.62 | 0.54 / 0.56 | 0.47 / 0.34 |
| phoenix_no_relay_estimates | 0.33 / 0.47 | 0.33 / 0.47 | 0.32 / 0.44 | 0.26 / 0.36 | 0.25 / 0.28 |
| phoenix_fixed_copies | 0.54 / 0.69 | 0.54 / 0.68 | 0.51 / 0.60 | 0.41 / 0.52 | 0.38 / 0.34 |
| phoenix_no_fairness_credit | 0.65 / 0.69 | 0.66 / 0.68 | 0.63 / 0.62 | 0.54 / 0.56 | 0.47 / 0.34 |
| phoenix_shared_eviction | 0.65 / 0.69 | 0.66 / 0.69 | 0.63 / 0.65 | 0.54 / 0.57 | 0.48 / 0.37 |
| spray_wait | 0.88 / 0.98 | 0.76 / 0.86 | 0.60 / 0.69 | 0.46 / 0.56 | 0.30 / 0.36 |
| prophet | 0.91 / 1.00 | 0.78 / 0.89 | 0.65 / 0.73 | 0.50 / 0.60 | 0.30 / 0.40 |
| priority_spray_wait | 0.98 / 0.85 | 0.89 / 0.78 | 0.72 / 0.64 | 0.56 / 0.52 | 0.37 / 0.35 |
| utility_drop | 0.98 / 1.00 | 0.96 / 0.97 | 0.88 / 0.79 | 0.71 / 0.72 | 0.54 / 0.47 |
| direct | 0.33 / 0.47 | 0.33 / 0.47 | 0.31 / 0.44 | 0.26 / 0.36 | 0.20 / 0.29 |
| epidemic | 0.98 / 1.00 | 0.77 / 0.80 | 0.59 / 0.63 | 0.42 / 0.47 | 0.26 / 0.30 |
| priority_epidemic | 0.98 / 1.00 | 0.97 / 0.80 | 0.85 / 0.57 | 0.70 / 0.45 | 0.52 / 0.23 |
<!-- END GENERATED: sweep-buffer_bytes-random_communities -->

### 5.5 Sensitivity to urgent traffic share

#### hub_bottleneck
<!-- BEGIN GENERATED: sweep-urgent_share-hub_bottleneck -->
| Policy (urgent / normal on-time) | urgent_share=0.1 | urgent_share=0.3 | urgent_share=0.5 |
|---|---|---|---|
| phoenix | 0.62 / 0.63 | 0.59 / 0.61 | 0.56 / 0.61 |
| phoenix_no_relay_estimates | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 |
| phoenix_fixed_copies | 0.62 / 0.63 | 0.59 / 0.61 | 0.56 / 0.61 |
| phoenix_no_fairness_credit | 0.63 / 0.62 | 0.62 / 0.59 | 0.59 / 0.57 |
| phoenix_shared_eviction | 0.62 / 0.63 | 0.59 / 0.61 | 0.56 / 0.61 |
| spray_wait | 0.23 / 0.43 | 0.25 / 0.50 | 0.28 / 0.58 |
| prophet | 0.18 / 0.31 | 0.21 / 0.35 | 0.23 / 0.43 |
| priority_spray_wait | 0.73 / 0.56 | 0.63 / 0.45 | 0.54 / 0.33 |
| utility_drop | 0.47 / 0.20 | 0.35 / 0.16 | 0.24 / 0.13 |
| direct | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 |
| epidemic | 0.08 / 0.23 | 0.09 / 0.26 | 0.09 / 0.34 |
| priority_epidemic | 0.68 / 0.25 | 0.54 / 0.10 | 0.35 / 0.08 |
<!-- END GENERATED: sweep-urgent_share-hub_bottleneck -->

### 5.6 Negative control and sanity checks

`partitioned` must show zero cross-partition deliveries; every policy's on-time ratio must stay at
or below the relaxed-reachable bound (an optimistic oracle that ignores queues and buffers and is
never a policy input). Deliveries with no temporal path at all, over every run:
<!-- BEGIN GENERATED: impossible-deliveries -->
0
<!-- END GENERATED: impossible-deliveries -->

<!-- BEGIN GENERATED: negative-control -->
| Scenario | Policy | On-time (all) | Relaxed-reachable upper bound | Deliveries without any path |
|---|---|---|---|---|
| partitioned | phoenix | 0.47 [0.46, 0.48] | 0.50 [0.50, 0.50] | 0 |
| partitioned | phoenix_no_relay_estimates | 0.47 [0.46, 0.48] | 0.50 [0.50, 0.50] | 0 |
| partitioned | phoenix_fixed_copies | 0.47 [0.46, 0.48] | 0.50 [0.50, 0.50] | 0 |
| partitioned | phoenix_no_fairness_credit | 0.47 [0.46, 0.48] | 0.50 [0.50, 0.50] | 0 |
| partitioned | phoenix_shared_eviction | 0.47 [0.47, 0.48] | 0.50 [0.50, 0.50] | 0 |
| partitioned | spray_wait | 0.33 [0.30, 0.35] | 0.50 [0.50, 0.50] | 0 |
| partitioned | prophet | 0.46 [0.44, 0.47] | 0.50 [0.50, 0.50] | 0 |
| partitioned | priority_spray_wait | 0.39 [0.37, 0.40] | 0.50 [0.50, 0.50] | 0 |
| partitioned | utility_drop | 0.48 [0.48, 0.49] | 0.50 [0.50, 0.50] | 0 |
| partitioned | direct | 0.46 [0.44, 0.47] | 0.50 [0.50, 0.50] | 0 |
| partitioned | epidemic | 0.33 [0.30, 0.35] | 0.50 [0.50, 0.50] | 0 |
| partitioned | priority_epidemic | 0.40 [0.38, 0.41] | 0.50 [0.50, 0.50] | 0 |
<!-- END GENERATED: negative-control -->

## 6. Discussion

Written after reading the generated tables above. "Better" means the paired 95% interval excludes
zero; seed counts are Phoenix better / tied / worse out of 20.

### 6.1 Where the hypothesis is supported

- **Contact-capacity bottleneck (`hub_bottleneck`).** This is Phoenix's strongest setting. Normal
  on-time is the best of all policies (0.61), and urgent on-time (0.59) is second only to
  Priority-Spray-and-Wait (−0.04, 15/20 seeds worse). Phoenix is slightly ahead of
  Priority-Epidemic on urgent traffic (+0.05, interval [+0.01, +0.09], 12/2/6), while
  Priority-Epidemic starves normal traffic: normal 0.10 versus 0.61, normal-starved 0.79 versus 0.31. Comparator B (utility drop) is worse on both classes and
  costs 3× the bytes per delivery.
- **Urgent share sensitivity (§5.5).** As urgent traffic rises from 10% to 50% in the hub, Phoenix
  stays almost flat: urgent 0.62→0.56, normal 0.63→0.61. Both priority-first comparators trade
  normal traffic away: Priority-Spray normal 0.56→0.33, Priority-Epidemic 0.25→0.08. Of everything
  measured, this result most directly supports "improve urgent delivery while limiting harm to
  normal traffic".
- **`community_ferry`.** Phoenix ties the best urgent result (0.97; utility drop +0.01, interval
  crosses zero) and ties on normal traffic, at about half of utility drop's bytes per delivery
  (6.6 kB vs 13.8 kB).

### 6.2 Where it is not supported

- **`relay_corridor` (multi-hop).** Utility drop beats Phoenix on both classes in all 20 seeds
  (−0.24 / −0.24). Priority-Epidemic beats it on urgent traffic (−0.26), and PRoPHET beats it on
  normal traffic (−0.38). Phoenix's two-token source budget is too small for four-community
  paths. Its only advantage is cost: about half of utility drop's bytes per delivery.
- **`changing_contacts`.** The candidate emphasis was robustness when contacts change, and it is
  **not supported** here. PRoPHET matches Phoenix on urgent traffic (−0.03, interval crosses
  zero) and is clearly better on normal traffic (−0.24, 20/20). Priority-Epidemic is better on
  urgent traffic (−0.07).
- **`random_communities` (stochastic contacts).** Utility drop dominates Phoenix (−0.25 urgent,
  −0.17 normal, 20/20). Priority-Epidemic (−0.22) and Priority-Spray (−0.09) deliver more urgent
  traffic. The buffer sweep (§5.4) shows why: with storage to spare, every replicating policy
  reaches 0.88–0.98 urgent delivery, but Phoenix stays near 0.65 because its copy budget is
  conservative. Phoenix only approaches the best comparators at 2,000 B, and even there utility
  drop is ahead.
- **Measured trace (`hs2013_block1`).** Every policy performs poorly; the optimistic
  relaxed-reachable bound is only 0.16. Phoenix behaves like Direct (difference 0.00) and is
  worse than every forwarding comparator. For example, it trails PRoPHET by −0.06 on normal
  traffic (20/20) and utility drop by −0.11. It made about 5 transfers per run (Spray-and-Wait
  made about 500). Its byte cost is almost entirely control: 48.7 MB of control against 5.8 kB of
  payload per run. Instrumenting one seed showed that nearly all relay offers fail on the peer's
  advertised estimate for the destination. Three post-hoc diagnostics, each on seeds 101–105 and
  none part of the frozen evaluation, ruled out three single causes:
  - time constants scaled ×10
  - the peer-score floor removed
  - the floor and the relay margin both removed

  None changed Phoenix's delivery. The root cause is **not yet identified**. Phoenix should be
  considered unvalidated on large, sparse human-contact traces, and its control cost there is a
  real defect.

### 6.3 What the ablations say

- **Relay estimates** are the component that matters. Removing them costs +0.30 to +0.85 urgent
  on-time on every synthetic family. Without them Phoenix delivers nothing in `hub_bottleneck` and
  `changing_contacts`, matching Direct.
- **Adaptive source copies** help urgent traffic by +0.12 to +0.21 in three synthetic families
  (relay_corridor, changing_contacts, random_communities). In community_ferry the gain is only
  +0.02 (interval [+0.00, +0.04]), and in the hub there is no effect.
- **The fairness credit has almost no effect at the tuned weight (0.05).** Phoenix and
  Phoenix-without-credit are identical on at least 19 of 20 seeds everywhere except the hub (no
  difference of 0.01 or more). In the hub the credit trades −0.03 urgent for +0.02 normal and lowers
  normal starvation from 0.34 to 0.31.
  Phoenix's protection of normal traffic therefore comes mostly from its scoring and copy limits,
  not from the anti-starvation credit. The credit is not shown to be necessary.
- **Phoenix's own eviction rule does not help.** The shared baseline rule (reject when full)
  delivers slightly *more* normal traffic in four families (+0.02 to +0.04 for the ablation) with
  no urgent loss. Phoenix's joint eviction should be simplified or dropped.

### 6.4 Sanity checks

There are zero deliveries without a temporal path over every run. In the `partitioned` negative
control, every policy stays at or below the 0.50 relaxed-reachable bound, so no cross-partition
delivery occurred.

### 6.5 Revised claim

The evidence supports a narrow claim. **Under contact-capacity pressure, Phoenix keeps normal
traffic served as the urgent share grows, at urgent delivery close to the best priority-first
comparator and at lower byte cost.**

The evidence does not support:
- a general urgent-delivery improvement
- robustness to changed contacts
- benefit on a measured human-contact trace
- a useful contribution from the fairness credit or the joint eviction rule

Comparator B, a simplified utility-based scheduler, is the strongest method in three of six
families, but it starves normal traffic heavily in the hub (0.75). The obvious next steps are:
1. Investigate the relay-estimate failure on the measured trace.
2. Bound Phoenix's control advertisements.
3. Re-test larger, condition-dependent copy budgets on new tuning seeds before any new
   evaluation.

### 6.6 Provenance note

Every run in this report used revision `b8c315d`: the code after PR #23 (the Phoenix relay
comparison and self-estimate fix) and the peer-snapshot aging fix (`docs/phoenix-method.md`,
second revision note), with the re-run tuning in `configs/frozen-policies.json`. Every run is
recorded dirty (`True`) only because an untracked slide-notes file was in the checkout; no source
or configuration file differed from `b8c315d`. Earlier results are superseded: `3cb7d87` (before
PR #23) and `f199a0b` (before the aging fix). PR #23 changed Phoenix's per-class on-time ratios by
at most 0.04 (community_ferry low priority, 0.67 → 0.71); the aging fix by at most 0.02
(community_ferry low priority, 0.71 → 0.73), and not at all in the hub.

## 7. Limitations

- One measured trace only (SocioPatterns High School 2013, first 5-hour school block): a
  single school, human face-to-face proximity, 20 s sampling. Its link rate (250 kbit/s) and its
  workload (random student pairs, TTLs ×10) are assumptions, not measurements.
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
# Measured trace: download and convert first (docs/real-trace.md), then:
uv run python -m phoenix.experiments.evaluate --trace results/data/sociopatterns-hs2013/hs2013_block1.csv --trace-ttl-scale 10 --workload-count 120 --seeds 101-120 --buffer-bytes 8000 --policies @configs/frozen-policies.json --output-dir results/eval/main
uv run python -m phoenix.experiments.evaluate --scenario hub_bottleneck random_communities --seeds 101-120 --sweep buffer_bytes=unlimited,16000,8000,4000,2000 --policies @configs/frozen-policies.json --output-dir results/eval/main-buffers
uv run python -m phoenix.experiments.evaluate --scenario hub_bottleneck --seeds 101-120 --buffer-bytes 8000 --sweep urgent_share=0.1,0.3,0.5 --policies @configs/frozen-policies.json --output-dir results/eval/main-urgent-share
# Post-hoc trace diagnostics (§6.2; not part of the frozen evaluation):
uv run python -m phoenix.experiments.evaluate --trace results/data/sociopatterns-hs2013/hs2013_block1.csv --trace-ttl-scale 10 --workload-count 120 --seeds 101-105 --buffer-bytes 8000 --policies "phoenix=phoenix:normal_credit_weight=0.05,phoenix_no_thresholds=phoenix:normal_credit_weight=0.05:minimum_peer_score=0.0:relay_margin=0.0,prophet=prophet:p_init=0.65" --output-dir results/eval/diagnostic-hs2013-thresholds
uv run python -m phoenix.experiments.report results/eval/main --sweep-dir results/eval/main-buffers --sweep-dir results/eval/main-urgent-share --doc docs/results-report.md
uv run python -m phoenix.experiments.figures results/eval/main --output-dir results/figures/main
```

Every manifest records the git revision, dirty flag, input hashes, the exact policy parameters
and per-seed replay commands.
