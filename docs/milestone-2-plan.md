# Phoenix Milestone 2 implementation plan

Prepared: 13 November 2026. Updated: 23 November 2026. Status: Stage 1 timing implemented;
Stage 2 buffers, local receipts and charged control exchange implemented (`resource-model.md`,
interface pending Person 2/3 review); later stages remain planned.

This is the execution plan for the research direction in `AGENTS.md`. It describes what to add,
why it matters, the dependencies, and the evidence required to finish. The first implementation
package is specified in `transfer-timing.md`; the adaptive Phoenix policy remains future work.

## 1. What we are building

Build and evaluate a practical DTN policy that decides how a node should spend limited copies,
buffer space, and contact bandwidth when some messages are urgent and others are normal.

At a contact, Phoenix must answer four separate questions:

1. Is this peer a useful carrier for this destination?
2. How much of this message's existing copy budget should the peer receive?
3. Which eligible message should use the contact first?
4. If storage is full, should the incoming copy be rejected or another copy evicted?

The research question is whether these decisions can improve urgent delivery before expiry,
while limiting harm to normal traffic and controlling overhead, using locally available state.
An additional stress test asks what happens when old encounter history becomes misleading.

We will report the trade-off, including cases where Phoenix loses. Priority handling, PRoPHET,
adaptive copies, and anti-starvation are established ideas; their combination alone is not a
verified novelty claim. The algorithm's specific rule, assumptions, relevant comparisons,
ablations, and reproducible evidence must establish the contribution.

## 2. Starting point verified in this checkout

The inspected repository is on `feat/scenarios-results`, based on `925fb1b`. The scenario/report
work and `AGENTS.md` remain uncommitted. Preserve those changes; do not reset, switch away from,
commit, push, or merge them without the appropriate user instruction. Review/record the starting
diff before modifying overlapping files. Do not assume the remote main branch has these changes.

Available now:

- Four executable baselines: Direct, Epidemic, binary Spray-and-Wait and basic PRoPHET.
- A DTN core with framed TCP, SQLite message storage, TTL, deduplication and delivery receipts.
- A separate scripted loopback TCP demo; routing policies do not choose its forwarding path.
- Five larger synthetic scenarios, explicit workload replay, offline diagnostics, structured
  observations, and an offline HTML report with CSV/JSON artifacts.
- Accurate transfer starts, completions, aborts, reservations and wasted-bit accounting; schema-2
  artifacts and replay use actual receive completions. This is Stage 1, not all of Phase A.

Still missing for the research study:

- Finite simulator buffers and real admission/eviction decisions. SQLite's existing byte limit
  does not constrain the simulator's in-memory dictionaries.
- Receipt propagation through contacts; the simulator currently clears every node globally.
- Contact exchanges that charge for control information and expose only received peer state.
- The adaptive Phoenix policy and relevant priority-aware competitors.
- A repeated-run experiment driver, uncertainty estimates, fairness measurements and ablations.

The timing package has serialization, interruption, expiry, concurrency, token and replay
regressions. Run the documented gate for current verification; code-derived performance results
are valid only under the exported model assumptions.

## 3. Work order and deliverables

| Stage | What changes | Main deliverable | Dependency |
| --- | --- | --- | --- |
| 0. Freeze the method and starting point | Explicit assumptions, interfaces, baseline treatment and experiment questions | Short method/assumptions specification and reviewed starting diff | First |
| 1. Correct simulation time | Transfers start, consume time, complete or abort; no use of past capacity | Tested transfer execution model | Stage 0 |
| 2. Model scarce resources and local knowledge | Byte buffers, admission, local receipts and paid peer exchanges | Common resource/control model for every policy | Stage 1 |
| 3. Implement Phoenix | Relay selection, bounded copy allocation, scheduling, fairness and eviction | Executable `PhoenixPolicy` with configuration and decision reasons | Stages 0-2 |
| 4. Add meaningful competitors and experiments | Priority-aware comparators, repeated seeds, stress workloads and a real trace | Reproducible comparison suite | Engine ready; literature/config work can start earlier |
| 5. Measure and explain results | Class metrics, buffer/service plots, paired intervals and ablations | Auditable report bundle and paper-style methods/results draft | Stages 3-4 |

Move to the next stage when its dependency gates pass. A prettier graph or a larger node count
does not replace a timing/resource correctness gate.

## 4. Stage 0: freeze decisions before dependent coding

Use these as recommended starting assumptions and record any change with its reason:

- Keep Python 3.14, uv, pytest, Ruff and the existing Python architecture.
- Keep priorities 0=low, 1=normal, 2=urgent. Report each separately; the primary trade-off is
  urgent versus normal traffic.
- Initially use TTL expiry as the delivery deadline. A separate application deadline is an
  extension requiring explicit semantics and schema changes.
- Use whole-message transfers without fragmentation/resume. Interrupted attempts consume
  measured simulated bytes/time but do not create a usable receiver replica.
- Model one shared bidirectional rate per contact. Different contact pairs may operate in
  parallel; this is an independent-link assumption, not a model of one physical shared radio.
- The runner knows future trace events to execute the simulation; policies do not. Contact
  closing times are unknown to an opportunistic policy unless an experiment explicitly declares
  scheduled-contact knowledge for all compared methods.
- Start all policies with identical cold-start conditions, then allow a contact warm-up before
  measured traffic. Evaluate a separate cold-start case as well.
- Keep routing state in per-node memory during experiments. Persisting encounter history in
  SQLite is useful for a future live deployment, but is not needed for learning within one run.

Freeze the new immutable policy views and success/failure hooks in `docs/interfaces.md` before
multiple people implement them. Distinguish a message-count selection limit from a byte/time
budget. Use typed data rather than adding loosely defined dictionaries throughout the runner.

Acceptance: the team can explain what the engine knows, what a node knows, what success means,
and which assumptions are common to every policy.

## 5. Stage 1: correct transfer timing

Change `simulator/runner.py` and extract a small transfer-execution component if needed. Keep
the runner as the event orchestrator rather than growing one large transfer function.

- Add transfer-start, transfer-complete and transfer-abort events.
- Compute serialization time from actual bytes and link rate, plus declared overhead.
- Schedule the next eligible send when a contact opens, a message appears, a send finishes, or
  a received message becomes available for onward forwarding.
- Never use bandwidth time from before a message was created or before the link became free.
- If a contact closes or TTL expires during a transfer, abort it and account for partial work.
- Only a completed, admitted transfer changes receiver inventory, hops and committed tokens.
- Reserve tokens/in-flight state so two simultaneous contacts cannot spend the same budget.
- Use a documented deterministic ordering for simultaneous completion, expiry and contact-down
  events. Completion at expiry is invalid under the existing `now >= expires_at` rule.
- Do not expose an exact future contact duration to the policy just to avoid a failed attempt.
- Replace old tests that assert delivery at contact closure with calculated timing assertions.

Example correctness test: a 1,024-byte payload on an otherwise idle 1,000,000 bit/s link needs
0.008192 s of payload serialization. It cannot be delivered at its creation instant. Adding
control/framing overhead increases the required time according to the chosen model.

Acceptance: no zero-time nonempty transfers, no instantaneous multi-hop traversal, no capacity
spent twice, no retroactive capacity, and predictable interrupted-transfer accounting.

## 6. Stage 2: finite storage and local control exchanges

Add a small simulator buffer component. Keep the existing live SQLite path functioning without
forcing every simulated node to use SQLite.

- Configure each node's byte capacity and record occupancy over simulated time.
- Use a common baseline admission rule, initially reject incoming when full. Implement named
  alternative eviction rules separately; do not silently upgrade one baseline's storage policy.
- Reserve/validate admission consistently with concurrent receives. Rejected transfers consume
  the bytes actually sent but do not count as successful copies.
- Keep payload inventory, seen history, receipt knowledge and eviction history distinct. Define
  when an evicted message may be accepted again; a permanent seen-set must not accidentally
  prevent recovery after eviction.
- Expire payloads at the correct simulated time and retain bounded metadata as specified.
- Replace global receipt cleanup with receipts stored by nodes and forwarded during contacts.
  The observer may know that delivery occurred; other nodes learn it only when informed.
- Exchange inventories, encounter summaries/timestamps, receipts and advertised buffer space
  through modeled contact traffic. Charge declared serialized bytes and time.
- Replace the runner's PRoPHET-specific inspection of peer internals with a generic advertisement
  interface. Policies consume the locally received snapshot, not a fresh read of remote state.
- Record control, payload, redundant and interrupted-transfer bytes separately.

Acceptance: a full buffer changes outcomes; uncontacted nodes retain stale delivery knowledge;
receipt exchange consumes resources; buffer/token invariants hold under concurrency; all
baselines execute under identical engine assumptions.

## 7. Stage 3: implement Phoenix in understandable parts

Add `routing/phoenix.py` and small helpers only where they make the design easier to test.
Write exact equations, defaults, tie breaks and input units in a method document alongside code.

### Relay selection

Estimate whether a peer is a more useful carrier using encounter history and advertised state.
Include freshness/confidence explicitly, and define a conservative cold-start fallback. Keep
the estimate local; neither offline reachability nor future mobility is an input. A PRoPHET
score is a routing heuristic, not automatically a calibrated deadline-delivery probability.

### Copy allocation

Choose a bounded initial budget at the source from priority, deadline tightness, locally observed
opportunities and congestion. Transfers divide existing tokens; relays never mint extra copies.
If the peer is the final destination, a one-token message may still be delivered.

Do not use age-based urgency to differentiate source budgets at creation: message age is zero
then. Deadline tightness relative to observed contact times can affect the initial budget; age
and remaining TTL can affect later forwarding thresholds and queue order.

### Contact scheduling and fairness

Rank feasible transfers using normalized urgency, estimated relay benefit and byte/time cost.
Maintain a bounded service credit for eligible normal traffic repeatedly passed over. Use that
credit to give normal messages useful opportunities during urgent bursts. Define eligibility,
the credit update/reset/cap, within-class queue ordering and treatment of failed attempts.

A service share is conditional on useful contacts and admissible traffic. It does not guarantee
delivery of every message. A benefit-per-byte ranking can disadvantage large messages, so test
within-class fairness and size sensitivity rather than reporting class averages alone.

### Buffer admission and eviction

Use a specified utility/credit rule to compare an incoming replica with existing replicas.
Log the decision and its cost: improving urgent delivery may evict a normal replica. Use the
same eviction rule in a matched comparator to isolate the extra benefit of Phoenix routing.

Acceptance: `--policy phoenix` runs the actual policy in the common simulator; tests cover
tokens, admission, failed transfers, cold/stale history and fairness credits. Record decision
reasons without making debug logging the source of truth for metrics.

## 8. Stage 4: scenarios, competitors and experiment protocol

Keep small fixtures for exact correctness. Reuse the existing larger cases as different tests:

| Case | What the upgraded experiment should reveal |
| --- | --- |
| `community_ferry` | Value and replication cost of crossing communities through carriers |
| `hub_bottleneck` | Contact capacity and, with finite buffers, admission/eviction pressure |
| `relay_corridor` | Multi-hop timing, copy exhaustion and long carrying intervals |
| `changing_contacts` | Recovery when old encounter information becomes less useful |
| `partitioned` | Correct zero cross-partition delivery; expected impossibility must remain visible |

Add urgent-burst/background-normal workloads, buffer and offered-byte-load settings, traffic
mixes and controlled contact loss. Then import at least one public measured contact trace with
documented preprocessing, license, time units and assigned bandwidth assumptions. Larger
synthetic node counts alone do not make a scenario representative of disasters.

Keep the four existing algorithms and add:

1. A documented priority-aware controlled-copy comparator.
2. A scheduling/drop comparator close to the selected prior work.
3. Phoenix, plus its ablation configurations.

Read the full chosen comparator method before calling an implementation a reproduction. Label
simplifications. Match resource assumptions, tuning effort and offered traffic across methods.

Run a small pilot first to calibrate meaningful pressure levels and estimate runtime. Freeze
parameters using tuning seeds/scenarios before final evaluation. Main comparisons should use
at least 20 paired workload seeds per setting, two different synthetic contact families, and a
measured contact trace. Use a manageable reference matrix and one-factor sensitivity sweeps
rather than an enormous full Cartesian sweep. Vary topology/fault seeds independently when those
are stochastic; repeating traffic seeds on one trace does not demonstrate mobility generality.

Compute paired per-seed differences and uncertainty intervals. Report failed runs rather than
silently dropping them. Keep impossible messages in the primary offered-message denominator;
offline relaxed reachability is a separately labeled diagnostic, never policy knowledge.

## 9. Stage 5: metrics, reports and research deliverables

Extend the existing report and raw artifacts from a shared structured observation model:

- Per-class offered/admitted counts and unique delivery before expiry.
- Expired undelivered, source rejects, replica evictions and pending-at-horizon outcomes.
- Delivered-only mean/median/p95 delay with sample counts and its selection-bias explanation.
- Completed, aborted and redundant transfers; payload/control/wasted bytes and overhead.
- Buffer occupancy/eviction time series and explicit reason counts.
- Eligible opportunities skipped, normal-traffic service share and deferral distributions.
- A configurable, clearly defined starvation indicator; no claims of end-to-end guarantees.

Keep N/A for undefined ratios and unavailable measurements. Record a new engine/model version
when semantics change; old M1 reports must not look directly comparable to new M2 runs. Update
the model-limitations list only after a feature and its tests actually exist.

Add report views for buffer pressure, service/deferral, confidence intervals and ablations. Keep
contact/message replay but show starts, completions and aborts. Generate publication-ready
static figures from the same exported records. Validate browser interactions and reconcile every
displayed value with raw data. Do not rebuild the report with a large new frontend stack.

Run ablations removing relay estimates, adaptive copies, fairness credits and joint eviction
one at a time. Show the urgent-delivery/normal-delivery/overhead trade-off, including conditions
where each component hurts. A mean delay number alone is not the evaluation.

Final artifacts: versioned method/configuration, related-work comparison, exact replay inputs,
experiment driver, results with uncertainty, ablations, browser report, static figures and a
paper-style methods/results/limitations draft. Their existence does not guarantee acceptance
at a conference; the evidence determines the eventual claim.

## 10. Team ownership: three implementation roles and one supporting role

Revised: 16 November 2026. Plan the technical delivery around three primary contributors.
Person 4 has a smaller, bounded supporting assignment. No implementation, experiment, correctness
review or milestone acceptance gate depends on Person 4 completing that assignment.
Replace the person labels with names when agreed. These assignments do not imply equal workload
or replace the shared responsibility to understand and explain the project.

| Person | Primary ownership | Final deliverable |
| --- | --- | --- |
| 1 (you) | Simulator execution, finite buffers, local control exchanges and receipts | A tested common resource model used by every policy |
| 2 | Complete Phoenix policy, method specification and controlled-copy comparator | Executable Phoenix with relay selection, copy allocation, scheduling, fairness and eviction decisions |
| 3 | Scenarios, measured trace, evaluation driver, metrics, reports and scheduling/drop comparator | Reproducible comparisons, uncertainty estimates, ablations and verified result artifacts |
| 4 | Demo documentation and presentation preparation | A short demo guide, labeled screenshots and formatted slides based on verified results |

### 10.1 Person 1: simulator and resource model

Purpose: make the simulation enforce the same storage, bandwidth and information constraints
for every policy. Transfer timing is already implemented; preserve its tests and assumptions.

Tasks, in order:

1. Agree the next immutable policy views, peer-advertisement format, admission interface and
   completion/rejection callbacks with Person 2. Agree event names/units with Person 3 and update
   `docs/interfaces.md` before dependent implementation begins.
2. Add configurable finite byte buffers, occupancy tracking, admission and reservation checks
   for concurrent receives. Keep live SQLite behavior working; simulated buffers need not use it.
3. Implement common baseline admission, initially reject incoming when full. Separate payload,
   seen history, receipt knowledge and eviction history, including documented reacquisition rules.
4. Replace global receipt cleanup with node-local receipts transmitted during contacts. Keep
   global monitoring knowledge separate from information available to nodes.
5. Model peer inventories, encounter advertisements and receipts as control exchanges consuming
   declared bytes and time. Replace direct inspection of another policy's private state.
6. Execute policy admission/eviction decisions atomically. Commit tokens/copies only after the
   defined successful receive; account for rejected, interrupted and redundant work explicitly.
7. Emit occupancy, admission, eviction, control-byte and transfer events for Person 3. Own tests
   for resource accounting, causality, concurrency and delayed delivery knowledge.

Main files: `simulator/engine.py`, `transfers.py`, new small buffer/control components as needed,
`docs/interfaces.md`, and the corresponding simulator tests. Person 1 owns edits to the runner's
execution/CLI integration; Person 3 supplies experiment flags/configuration requirements.

Stack: existing Python 3.14, uv, dataclasses, pytest and Ruff. Resources: `docs/transfer-timing.md`,
`docs/interfaces.md`, current engine/tests, and the existing core storage/receipt code as a
reference. Do not copy a live-storage assumption into the simulator without specifying it.

Done when: full buffers alter outcomes, remote nodes do not learn delivery without exchange,
control traffic consumes link resources, and resource/token invariants pass for all baselines.
Person 2 reviews policy-facing semantics; Person 3 independently reconciles accounting events.

### 10.2 Person 2: Phoenix policy and method

Purpose: own the full proposed algorithm so relay, copy, scheduling and eviction choices follow
one specified method. Splitting these choices between two policy authors is no longer the plan.

Tasks, in order:

1. Read the closest prior methods and write the precise hypothesis, equations, units, defaults,
   tie breaks and cold-start behavior. Identify the actual difference to test; do not claim
   novelty merely from combining existing features.
2. Implement locally maintained encounter estimates with explicit confidence/freshness handling.
   Use only local state and peer advertisements received through Person 1's interface.
3. Implement relay selection and a bounded initial source copy budget. Relays partition existing
   tokens without minting new ones; one-token destination delivery remains allowed.
4. Implement message ordering using urgency, relay benefit and byte/time cost, with bounded
   service credit for eligible normal traffic and specified within-class ordering.
5. Implement the Phoenix admission/eviction decision rule. Person 2 chooses what to admit/evict;
   Person 1's buffer component performs the state change and enforces capacity atomically.
6. Add one documented priority-aware controlled-copy comparator as a separate policy. Preserve
   the four classic baseline definitions. Review Person 3's scheduling/drop comparator for
   fidelity to its chosen source method.
7. Expose ablation configurations for relay estimates, adaptive source copies, fairness credits
   and joint eviction. Log score components/reasons through structured observations.
8. Own policy tests for token conservation, failed sends, cold/stale history, eligible normal
   service and eviction decisions. Integrate `--policy phoenix` through Person 1's runner hook.

Main files: new `routing/phoenix.py`, small estimator/scoring helpers if justified, a separately
named controlled-copy comparator, `docs/phoenix-method.md`, and routing tests. Coordinate changes
to `routing/base.py` with Person 1; do not edit simulator execution to give Phoenix special access.

Stack: existing Python, dataclasses, pytest and Ruff; no ML framework. Resources: current routing
baselines and tests, sections 4/7 of this plan, and the original publications listed under Sources.
The method document must match implemented rules, including failures and negative trade-offs.

Done when: Phoenix and the comparator execute in the common engine, the method matches code,
policy tests pass and Person 3 can run every ablation from a documented configuration. Person 1
reviews execution/token integration; Person 3 checks that exported decisions support measurement.

### 10.3 Person 3: evaluation, measurements and results

Purpose: own the evidence needed to assess Phoenix, including cases where it loses. This is a
substantial implementation role, not just running commands after the algorithm is finished.

Tasks, in order:

1. Define the event/metric contract with Persons 1/2: offered/admitted traffic, source rejects,
   replica evictions, logical deliveries/expiry, service opportunities and payload/control/waste.
2. Extend the five existing scenarios with configurable offered-byte load, finite-buffer sweeps,
   urgent bursts, background normal traffic, stale-history changes and independent fault seeds.
3. Select and import a public measured contact trace. Record its source, license, conversion,
   units, hashes and assigned bandwidth assumptions. Persons 1/2 review those assumptions.
4. Implement the separate scheduling/drop comparator from the selected literature, using the
   same admission interface as Phoenix. Coordinate with Person 2 to cover both required close
   comparator roles and include a matched eviction treatment to isolate forwarding benefits.
5. Add a repeated-run driver with paired identical inputs across policies, tuning/evaluation
   separation, failure records and provenance. Run a pilot before freezing the main matrix.
6. Implement per-class on-time delivery, delay distributions/sample counts, occupancy/eviction,
   service/deferral and byte-cost measurements from actual events. Define denominators and N/A
   behavior explicitly; reconcile summaries with per-message and transfer records.
7. Run the main comparisons using the protocol in section 8, including at least 20 paired
   workload seeds per main setting, uncertainty intervals, ablations and sensitivity checks.
8. Extend the existing offline report and static figures. Own artifact/replay/browser checks,
   end-to-end scenario checks and the results/limitations draft with technical review by Persons
   1/2. Each code owner still writes their own unit and invariant tests.

Main files: `simulator/scenarios.py`, `workload.py`, measured-trace conversion utilities, a small
experiment driver, `experiments/metrics.py`, `results.py`, `plots.py`, the report template, a
separate scheduling/drop comparator and related tests. Preserve the offline diagnostic boundary.

Stack: Python, uv, pytest, pandas, matplotlib and the existing HTML/CSS/JavaScript report.
Resources: `scenarios/README.md`, existing exported bundles/tests, sections 8/9 of this plan,
the chosen dataset's documentation and the full comparator publication. Keep the existing stack.

Done when: a documented command/configuration reproduces paired experiments; all reported
values reconcile with raw records; uncertainty, ablations, impossible cases and limitations are
visible. Persons 1/2 review scientific interpretation; Person 4 is not responsible for validation.

### 10.4 Person 4: demo and presentation support

Give this person a small checklist with supplied inputs rather than an open-ended research task:

1. Follow already verified setup/demo commands and record any confusing instructions.
2. Capture labeled screenshots from reports supplied by Person 3. Include the scenario,
   policy, seed, model version and units in captions; do not invent or reinterpret results.
3. Prepare a short demo guide/glossary and format slides from technical content approved by
   Persons 1/2/3. Distinguish implemented behavior from future work.
4. Check slide labels, figure readability and terminology; rehearse the supplied demonstration.

Stack: a browser, Markdown and the team's presentation tool. Inputs: verified commands,
approved method summary and completed result artifacts. Deliverables: `docs/milestone-2-demo.md`
and a compact presentation package. These support presentation; they do not determine research
completion. If this work is unavailable, use existing report exports and a direct live walkthrough.

### 10.5 Handoffs and work order

| Period/gate | Person 1 | Person 2 | Person 3 | Person 4 |
| --- | --- | --- | --- | --- |
| Start together | Freeze resource/control interfaces and events | Specify Phoenix rules and required state | Specify metrics, select dataset/comparators and design pilot | Read setup/demo guide |
| Work in parallel | Build finite buffers, then local control/receipts | Build policy and tests against frozen views/fixtures | Build workload/trace tools, driver, metrics and comparator against the same contract | Prepare glossary and demo outline |
| Resource gate passes | Integrate execution and resolve invariant failures | Integrate Phoenix, controlled-copy comparator and ablations | Run small end-to-end accounting/pilot checks | Try verified commands |
| Method/configuration frozen | Review engine assumptions and failed runs | Review comparator fidelity and method behavior | Run paired evaluation, intervals, report and figures | Capture screenshots and format slides |
| Final review | Explain execution and limitations | Explain method, novelty hypothesis and trade-offs | Explain experiments, denominators and evidence | Rehearse supporting material |

Person 2 can begin policy unit tests and Person 3 can begin drivers/scenario tools before the
resource engine is finished, using agreed fixtures and explicitly labeled temporary results.
Final performance comparisons require Person 1's resource gates and integrated policy tests.
All three primary contributors review the final method/evaluation argument.

Avoid conflicting edits: Person 1 owns engine/transfer/buffer/control execution, Person 2 owns
Phoenix and its method, and Person 3 owns measurement/export/report code. Agree shared interface
and event changes first; request a small owner-reviewed integration change rather than having
everyone independently rewrite `engine.py`, `runner.py` or `routing/base.py`.

No new calendar deadline or time budget was supplied. Use these dependency gates to plan the
work; do not automatically reuse the old eight-day Milestone 1 sprint limit.

## 11. First implementation package

The first code package should be "correct transfer timing and causality" from Stage 1, after
recording Stage 0 decisions. It must not also introduce Phoenix, new fairness weights, or a new
dashboard, because changes to outcome attribution would be difficult to diagnose together.

Its review checklist:

- [x] Reproduce the legacy contact-end/retroactive-capacity behavior in a targeted regression.
- [x] Implement starts, completions and aborts with deterministic event ordering.
- [x] Prevent same-time multi-hop and concurrent token double spending.
- [x] Test known-size serialization, interruption, expiry and overlapping contact cases.
- [x] Update affected scenario assertions and document the new timing assumptions.
- [x] Version/label the engine in exported artifacts; preserve usable report/replay commands.
- [x] Run targeted tests, then the existing regression/lint/format gate.

## 12. Milestone completion and scope

Milestone 2 is complete when the corrected common engine, actual Phoenix policy, relevant
competitors, and repeatable evaluation all work together, and the team can defend the method,
assumptions, gains, costs and failures with the exported evidence.

Automatic routing over live TCP and durable encounter-state checkpoints are optional extensions
after the research path is working. BLE/ESP32/Android, full BPv7, ML/RL, cloud deployment and
complex group messaging require separate scope. Keep the live scripted demo labeled honestly.

## Sources and supporting project documents

- Current repository: `AGENTS.md`, `docs/interfaces.md`, `docs/milestone-1-audit.md` and
  `scenarios/README.md`; implementation status checked 13 November 2026.
- [Matzakos et al., joint scheduling/buffer management for traffic classes](https://www.eurecom.fr/en/publication/5505).
  Existing distributed class-level QoS/resource allocation is a close predecessor, not a gap
  Phoenix can claim by naming the same ingredients.
- [Rosas et al., disaster-message prioritization](https://link.springer.com/article/10.1007/s12083-022-01416-2).
  Its reported urgent-versus-low-priority trade-off motivates measuring both classes explicitly.
- The earlier Notion "Project Details" page uses the old RescueMesh name and is dated August
  2026. It provides background; the later Phoenix scope and current repository govern this plan.
