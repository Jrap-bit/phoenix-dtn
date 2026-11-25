# Phoenix: instructions for coding agents

## 1. Purpose and scope

Phoenix is an Advanced Computer Networks research project about disruption-tolerant messaging.
Nodes store a message while disconnected and forward it during later contacts. A continuous
source-to-destination path is not required. The team wants a defensible Milestone 2 research
prototype, repeatable experiments, understandable diagnostics, and a useful browser report.

Read this file and `docs/interfaces.md`, then inspect the actual checkout before changing code.
This file describes both implemented foundations and a prioritized research backlog. Implement
the phase requested by the user; reading this file alone is not permission to execute every phase,
replace the simulator, publish a paper, or push changes. If asked to implement Milestone 2, work
through the phases in order and report which acceptance gates actually pass.

Do not modify unrelated user edits. Do not commit to main, push, merge, publish, or deploy unless
the user has requested that action. Prefer a feature branch and reviewable changes. Keep synced
reference material read-only if the surrounding workspace imposes that rule.

## 2. Research objective and honest claims

Research question:

> Under intermittent contacts, finite storage, finite bandwidth, and imperfect encounter
> information, can a policy using only locally observable information improve urgent on-time
> delivery while limiting harm to normal traffic and controlling replication overhead?

The proposed contribution is a precisely specified joint forwarding, replication, scheduling,
and buffer-admission policy, evaluated against close competitors under mixed traffic classes.
The individual ingredients are established ideas. Combining names or adding an arbitrary weighted
sum does not establish novelty. Candidate emphasis: robustness of the delivery/fairness trade-off
when encounter estimates are stale or contact patterns change. Treat this as a hypothesis until
the related-work review and experiments support it.

Important predecessors to read before writing novelty claims:

- Matzakos, Spyropoulos, Bonnet (2018), "Joint Scheduling and Buffer Management Policies for
  DTN Applications of Different Traffic Classes": https://www.eurecom.fr/en/publication/5505
- Krifa, Barakat, Spyropoulos (2012), "Message Drop and Scheduling in DTNs: Theory and Practice":
  https://doi.org/10.1109/TMC.2011.163
- Rosas, Andrade, Hidalgo, "Effective communication for message prioritization in DTN for
  disaster scenarios": https://doi.org/10.1007/s12083-022-01416-2
- Probability-based Spray-and-Wait, ORWAR, and priority-aware scheduling/drop schemes are
  close comparators; use original publications rather than an AI search summary as evidence.
- PRoPHET reference: https://www.rfc-editor.org/rfc/rfc6693

Do not claim "first priority-aware DTN", "first anti-starvation DTN", optimality, guaranteed
delivery, RFC compliance, real BLE performance, energy savings, or improvement over all workloads
without corresponding evidence. A measured local forwarding opportunity share is not a guarantee
of end-to-end delivery. A permanently disconnected destination cannot be rescued by scheduling.

## 3. What exists at the start of this work

Revalidate this list against code; do not treat it as a permanent implementation-status assertion.

- Python 3.14, managed with uv, src layout, pytest, Ruff, pandas, and matplotlib.
- `core/message.py`: immutable messages/receipts, UUIDs, priority, TTL, payload size and hop count.
- `core/framing.py`: validated JSON frames behind a four-byte network-order length prefix.
- `core/storage.py`: SQLite messages, seen-message IDs and receipts; payload-byte buffer cap.
  It rejects an item that does not fit. It does not persist encounter history.
- `core/transport.py`, `core/node.py`: asyncio TCP transfer, validation, storage and receipts.
- `routing/`: Direct, Epidemic, binary Spray-and-Wait (default four tokens), basic PRoPHET.
- `simulator/runner.py`: CLI and compatibility re-exports; `engine.py` executes policies in memory
  and `transfers.py` owns timed attempts/reservations. No SQLite or live TCP in this path.
- `simulator/tcp_demo.py`: real loopback TCP and separate SQLite stores in one Python process,
  with scripted A-to-B-to-C choices; policies are not automatically selecting live transfers.
- The scenario/report starter adds five 10-20-node experiments, explicit workload CSV replay,
  structured observations, offline diagnostics, CSV/JSON artifacts and a standalone HTML report.
- Implemented since: finite buffers with eviction, node-local receipts and a charged control
  exchange (`docs/resource-model.md`); Phoenix and its four ablations (`routing/phoenix.py`,
  `docs/phoenix-method.md`); priority-aware comparators (`docs/comparators.md`); the paired
  multi-seed evaluation, tuning, figures and report tools (`experiments/`); a measured trace
  (`docs/real-trace.md`). Live TCP policy integration remains future work.

Current simulator limitations must stay visible in every report until actually fixed:

1. Transfer timing is corrected (model `milestone_2_resource_model_v1`); see
   `docs/transfer-timing.md`. Each pair shares one half-duplex rate; different pairs are independent,
   including at a shared node. This does not model radio interference.
2. Buffers are finite only when `--buffer-bytes` is set (default unlimited); baselines reject
   incoming when full and never evict. See `docs/resource-model.md` (stage 2, 23 Nov 2026).
3. Receipts are node-local and travel only in contact-start control exchanges and the delivering
   hop's acknowledgement; they are not pushed to already-connected peers mid-contact.
4. Serialization charges payload plus an optional fixed synthetic overhead, and a contact-start
   control exchange with declared synthetic sizes (default compact: delta per peer). Offer refusals, real framing and shared-radio
   contention remain unmodeled.
5. PRoPHET history is per-node memory for one run; no history survives a fresh experiment.
6. Current PRoPHET is a basic configured variant, not a claim of full RFC 6693 compliance.

## 4. Engineering rules and invariants

- Use uv and the project's pinned interpreter. Do not change Python version or introduce a large
  framework just to format output. Update the lockfile intentionally if dependencies change.
- Routing policies receive immutable/read-only views and return decisions. They must not inspect
  the future event queue, full trace, all nodes' buffers, oracle paths, sockets, or another policy.
- The runner/transport executes decisions and is authoritative for time, bytes and storage.
- Preserve IDs and priorities; increment hop count on completed forwarding. Deduplicate deliveries
  by logical message ID. Node-owned knowledge, monitoring knowledge and oracle knowledge differ.
- Selection is side-effect free. Commit tokens, storage and successful-transfer counters only
  after an execution succeeds. Reserve in-flight state to prevent concurrent double spending.
- Distinguish planned, attempted, completed, aborted, redundant and rejected transfers.
- Use seconds, bytes and bits/second explicitly. A message is expired at `now >= expires_at`.
- Use deterministic tie-breaking and independent random streams for contacts, traffic and faults.
  Hashes and final artifact ordering must not depend on wall-clock time, sets, or global RNG state.
- Keep default baseline algorithms faithful. New priority/fairness enhancements get separate
  names/configurations; do not quietly improve the baselines or handicap them.
- Preserve old CLI commands where practical. If an output schema changes, version it and document
  migration. Correct timing bugs even if a legacy test encoded the wrong behavior; replace such
  assertions with calculated transfer/causality checks rather than retaining the bug.

## 5. Phase A: trustworthy simulation before research comparisons

### A1. Contact execution and timing

Implemented 14 November 2026; preserve the contract and regressions in `docs/transfer-timing.md`.
A2/A3 were implemented 23 November 2026 (`docs/resource-model.md`). The requirements below
explain the invariants, not authorization to rebuild the engine.

Replace accumulated-past-capacity-at-an-event execution with transfer-start and transfer-complete
events. A newly created message cannot use link time that elapsed before it existed. With payload
size S and link rate R, serialization is `8 * S / R` seconds, plus documented overhead. Success
requires completion within the contact and before expiry. Define equality at contact closure and
at deadline/expiry; test these boundaries. Never record zero-time delivery of nonempty payloads.

When a node receives a message during another active contact, it may schedule onward transmission
only after receive completion. Simultaneous events must not teleport a message through many hops.
Choose and document link direction sharing (half/full duplex), one-radio/per-link concurrency,
abort/retry rules and whether partial data persists. Start with whole-message, non-resumable
transfers; account for wasted bytes on aborts. Do not imply radio realism without a radio model.

Validate matching contacts, finite times, unique IDs, positive rates/durations, self contacts,
same-pair overlaps, empty traces and observation horizon. Retain schema-friendly errors with row
or configuration locations. Empty or intentionally isolated topologies should be explicitly
supported diagnostic controls or rejected clearly, not crash during workload generation.

### A2. Finite buffers, admission and history

Give every simulated node a configurable byte capacity. Track occupancy over time. When a
completed item arrives, apply the selected admission/eviction rule and record an explicit reason.
Keep default baseline buffer treatment identical and declared, e.g. drop incoming when full;
Phoenix's joint eviction is a named treatment. Add a strong baseline using the same buffer policy
when isolating the benefit of relay/copy decisions.

Separate active payload inventory, seen history, delivery receipts and eviction history. A
previously dropped replica must not necessarily be refused forever merely because it was once
seen; specify reacquisition rules. Bound metadata where appropriate. A single evicted replica is
not an end-to-end message drop if another replica survives.

### A3. Local control information and receipts

Peers exchange inventories, encounter estimates with timestamps, receipts and optionally free
buffer bytes only during contacts. Charge deterministic serialized control bytes/time to the
same contact budget. Policies get only information the local node has received. Monitoring may
know global truth for measurement but must not alter node decisions or globally erase replicas.

Persist/propagate delivery receipts locally with deduplication and bounded retention. A remote
node may waste a transmission before it learns of delivery; count that honestly. Expire payloads
when their TTL actually ends. Treat unknown/stale peer information explicitly and test cold start.
Do not force stale estimates to become fresh from monitoring's view of the peer.

Phase A exit: calculated serialization, contact-boundary, expiry, concurrent-transfer, buffer,
token and delayed-receipt tests pass; all baselines use the same engine assumptions. Update
`docs/interfaces.md` before dependent policy/report work uses new state fields.

## 6. Phase B: define and implement Phoenix

Add `routing/phoenix.py` with a validated configuration and readable decision reasons. Separate
encounter estimation, candidate scoring, scheduling, token accounting and eviction enough to test
them independently. Reuse estimation code where appropriate without coupling policy instances.

Required observable inputs:

- Local pending message metadata, size, priority, creation/expiry and remaining copy budget.
- Local encounter estimates, observation counts and last-update timestamps.
- Peer-advertised inventory, delivery estimates and free buffer bytes, with freshness information.
- Current link rate and an estimated useful contact duration derived only from past observations.
- Local class-service debt and message deferral history.

If adding a separate application deadline, require creation <= deadline <= expiry, persist/export
it, and distinguish valid-but-late delivery from expiry. Otherwise declare TTL as the deadline.
Do not quietly change the core wire format to support an experiment-only field; version/migrate
the core model and SQLite schema if the live path is brought into scope.

Define a small, normalized benefit-per-byte calculation using estimated relay gain, urgency and
resource cost. Delivery predictability is a heuristic score unless separately calibrated, not a
proven probability of delivery before a particular deadline. Avoid unexplained weights mixing
bytes, seconds and probabilities. Publish the rule, defaults, tie breaks and unknown-history case.

Use a bounded initial copy budget chosen at the source from locally known conditions. Relays
divide/transfer existing tokens without creating new ones. Give favorable relays a justified
share instead of binary splitting if tested. Any dynamic token increase after creation requires
a separately specified distributed minting/accounting protocol; do not create free tokens when
traffic becomes urgent. Direct destination delivery remains feasible even with one token.

Maintain a class-service debt in bytes or service opportunities. Eligible deferred normal traffic
accumulates credit; serving it reduces credit. Define the target share, debt cap/reset rule and
what counts as eligible. A message with no usable relay, no time to finish, or impossible storage
admission is not a scheduling opportunity. Keep the mechanism work-conserving when a class is
empty. Enforce within-class fairness too; class-level service alone does not protect every flow.

Use related utility/debt information for eviction, and document trade-offs: rescuing one urgent
message may evict a normal replica. Prevent an unbounded aging bonus from making expired,
unforwardable or invalid traffic win. Record score components and reasons in sampled decision logs.

Phase B exit: `--policy phoenix` executes real decisions in the common simulator. Tests prove
token conservation (including failures/odd budgets), stale/cold-history behavior, resource checks,
service-debt updates and eviction. A short method document contains executable pseudocode and
the exact equations/configuration implemented. No test requires Phoenix to beat every baseline.

## 7. Phase C: meaningful scenarios and fair comparisons

Keep the 2-4-node fixtures as unit and causality tests. Bigger node counts alone do not establish
realism. Each benchmark needs an explicit mechanism, bottleneck, workload, expected invariants,
and a stated distinction between synthetic contact assumptions and real mobility measurements.

Starter scenarios available via `--list-scenarios`:

| Name | Nodes | Purpose | Important interpretation |
| --- | --- | --- | --- |
| community_ferry | 12 | Repeated local meetings, two travelling relays, cross-community delivery | Tests history and store-carry-forward; no claim of measured human movement |
| hub_bottleneck | 16 | Many leaves share short, low-rate hub contacts | Contact capacity pressure; cannot test buffer congestion until Phase A2 |
| relay_corridor | 20 | Four communities connected by staggered gateways | Several hops and time ordering; verify no instant forwarding artifacts |
| changing_contacts | 12 | A previously useful contact pattern changes halfway through | Tests stale estimates and recovery; current adaptation claims are exploratory |
| partitioned | 10 | Two communities never meet; half traffic crosses the partition | Negative control; no policy should deliver across the permanent partition |

Current starter horizons are 900 s; messages appear during 120-650 s with mixed priorities,
payload sizes and TTLs. Contact topology is fixed per scenario and seeds vary the workload.
They are diagnostic examples, not a benchmark suite proven representative of disasters.

Extend the suite with low/medium/high load, byte-buffer sweeps, priority-mix sweeps, short/long
contacts, repeated opportunities, correlated failures and long-lived normal traffic under urgent
bursts. Include a high-priority flood case so normal-service protection is genuinely exercised.
Vary topology/contact randomness independently of traffic randomness. Include at least one
public real contact dataset with provenance/license, conversion rules and units documented.
Bluetooth sightings are contact evidence, not measured transfer bandwidth; declare any assigned
rate and contact sampling uncertainty. Record data hashes and preprocessing, not just filenames.

Infer node sets from declared scenario metadata and trace endpoints; allow explicit isolated
nodes for negative controls. Do not hardcode A/B/C. Contact trace and workload are separate inputs.
Generation windows must fit the intended observation horizon and leave a drain period. Preserve
deliberately late/impossible messages as labeled diagnostic controls, not unnoticed data errors.

Compare four classic baselines plus at least one documented priority-aware controlled-copy
method and one scheduling/drop comparator close to the literature. Read a closest published
method before calling a new implementation a reproduction. A simplified method must be labeled
as such. Use the same data, engine resources, accounting and tuning budget across policies.

Paired experimental protocol:

1. Freeze a method/configuration and designate tuning scenarios/seeds separately from evaluation.
2. Materialize identical contacts/workloads/fault schedules for each policy in a paired run.
3. Run at least 20 workload seeds per main setting, increasing repetitions if estimates are noisy.
   Varying seeds on one fixed trace measures workload variation, not mobility generalization.
4. Evaluate at least two different synthetic contact families and one real contact trace.
5. Bootstrap paired per-seed differences (or another justified interval) and show sample counts.
   Do not treat individual correlated messages or all settings pooled together as independent runs.
6. Run ablations: no relay estimate, fixed copies, no service debt, and shared baseline eviction.
7. Include sensitivity to stale estimates, changed mobility, buffer limits and urgent traffic share.
8. Report trade-offs and failures even when they contradict the proposed hypothesis.

Temporal reachability is an offline diagnostic oracle. It may use future trace data to estimate
an optimistic upper bound, but its values must never enter policy inputs or remove hard messages
from the main delivery denominator. Ignoring queue contention/buffers/control overhead makes a
path only potentially feasible. Do not label every non-delivery a routing bug or every oracle-
reachable non-delivery as a proven policy failure.

## 8. Phase D: outcome model, metrics and reproducibility

Use structured events and per-message records as the shared source for report/CSV/plots. Never
parse human log strings to recover events or calculate a separate UI-only version of the metrics.
Version the schemas. Preserve full precision in JSON; round only for display.

Required measurements once the relevant engine features exist:

- Created/admitted messages and unique delivered messages, split by priority.
- On-time delivery ratio per class, defined over all offered messages of that class.
- Deadline misses, valid-but-late delivery (if separate deadlines), expired undelivered and pending
  at the observation horizon. Keep source rejection and replica eviction counts distinct.
- Conditional delivered delay mean/median/p95 with sample count; label survivorship bias.
- Contact opportunities skipped for eligible normal traffic, deferral distributions, class service
  bytes/shares and the declared starvation-threshold fraction. Do not present these as delivery guarantees.
- Completed/attempted/aborted/redundant transfers; payload/control/wasted bytes separately.
- Byte buffer occupancy over time, incoming rejects, evictions and reason codes.
- Optional decision runtime and state size; do not label bytes as measured joules or energy.

Zero-delivery mean delay, mean hops and overhead-per-delivery are undefined: export JSON null and
show N/A, not 0 ms or zero overhead. Distinguish an unavailable metric from a measured zero.
Do not equate expired replica count with expired logical message count. A message observed to
deliver once must never be counted twice. Ratios with an empty class denominator are undefined.

Every run bundle must retain configuration, policy parameters, schema version, seed streams,
revision/dirty status, input hashes, contact/workload snapshots, observation horizon, limitations,
summary metrics, per-message outcomes and structured events. Record dirty status honestly;
an old HEAD hash alone does not identify uncommitted code. Preserve executable replay commands.
Generated artifacts belong under ignored `results/`; commit generators, fixtures and configuration.

## 9. Browser report requirements

Keep a usable terminal summary for scripts. The primary human-facing output is a standalone
`report.html` generated after simulation, opening locally without accounts, servers or internet.
Use packaged HTML/CSS/JavaScript assets, no CDN requests and no compulsory web framework.
The report displays actual observed data and model limitations, never hardcoded winner stories.

Required views:

- Scenario description, node/message counts, seeds, duration, parameters and provenance.
- Policy comparison: delivery, conditional delay, overhead and class-specific delivery.
- Cumulative unique deliveries over time and a readable exact-value table.
- Policy selector, contact replay slider and message selector. A schematic contact graph must
  say that positions are not physical movement and that this is a recorded simulation replay.
- Message search and priority/status filters; observed delivery path and outcome per message.
- Paginated searchable events with times/nodes/message IDs/reasons and raw-data downloads.
- Offline diagnostics explaining unsupported endpoint/time/capacity settings and relaxed paths.
- When Phase A is complete, buffer/eviction and class-debt/service plots backed by real events.

Show future Phoenix/fairness/buffer panels only when their underlying implementation exists.
Keep identical policy outcomes when they occur and help inspect why. Do not add random delays
or cosmetic score differences. Explain that lower delivered-only average delay can simply mean
fewer difficult messages delivered. Do not rank policies from one favorable seed.

Escape arbitrary node/message/scenario text and embedded JSON safely. Prefer `textContent` to
inserting untrusted HTML. Avoid script-terminator injection and external-resource dependencies.
Use accessible native controls, keyboard focus, readable contrast, units, explicit N/A states,
and layouts that work around 375 px and on a laptop. Tables may scroll horizontally. Verify
actual browser interactions and empty/zero-delivery cases; a Python string assertion is not
visual QA. Test installed-package template loading, not only the checkout path.

Current implemented entry points (verify `--help` before documenting additions):

```bash
uv run python -m phoenix.simulator.runner --list-scenarios
uv run python -m phoenix.simulator.runner --scenario community_ferry --policy all --seed 42 --output-dir results/community_ferry
uv run python -m phoenix.simulator.runner --scenario hub_bottleneck --policy all --seed 42 --output-dir results/hub_bottleneck
uv run python -m phoenix.simulator.runner --scenario changing_contacts --policy all --seed 42 --output-dir results/changing_contacts
uv run python -m phoenix.simulator.runner --scenario partitioned --policy all --seed 42 --output-dir results/partitioned
```

Replay exported inputs with `--trace results/<name>/contacts.csv --workload
results/<name>/workload.csv --end-time 900 --policy all --output-dir results/<name>-replay`.
Quotes/paths must be adjusted for spaces. An explicit workload controls its own seed values;
the CLI generation seed is not authoritative for imported workload rows.

`--policy phoenix`, the ablation and comparator policy names, `--buffer-bytes`,
`--buffer-policy`, sweeps and bootstrap-interval reports are implemented; see `--help` and
`docs/results-report.md` §8. Never paste nonexistent commands as working instructions.
`--policy all` in the single-run CLI means the four classic baselines; it also takes a
comma-separated `label=name:key=value` list or `@configs/frozen-policies.json`.

## 10. Module boundaries and likely changes

| Location | Responsibility and expected work |
| --- | --- |
| `simulator/scenarios.py` | Prepared experiments, deterministic generation, metadata and new topology families |
| `simulator/contacts.py`, `workload.py` | Validated independent replay inputs, unit conventions |
| `simulator/diagnostics.py` | Offline temporal oracle, warnings; never policy decision data |
| `simulator/runner.py` | CLI, comparisons and backwards-compatible execution class re-exports |
| `simulator/engine.py`, `transfers.py` | Event execution, exact timing, link reservations and transfer accounting |
| `routing/base.py` | Explicit immutable local/peer/contact views and committed-success hooks |
| `routing/phoenix.py` (new) | Proposed policy and its documented configuration/ablation switches |
| `routing/` comparators | Independently named faithful priority-aware methods |
| `experiments/metrics.py`, `results.py` | Shared measurements, outcome classification, reproducible artifacts |
| `experiments/templates/report.html` | Offline presentation of exported data; no alternate simulator |
| `experiments/plots.py` | Publication-oriented static plots with units/sample counts |
| `tests/` | Causality/resource invariants, targeted policy tests, scenario and artifact integration |
| `core/` and `tcp_demo.py` | Preserve live framing/storage behavior; integrate policies only as explicit live work |
| `docs/` | Method, assumptions, experiment matrix, related work and evidence ledger |

Avoid a giant new runner/report method or generic plugin architecture before it is needed. If
refactoring the runner into transfer/buffer/control components, keep execution semantics covered
by focused invariants. An instruction file or pretty report is not implementation of Phoenix.

## 11. Milestone 2 definition of done

- [ ] Phase A event-time, local-information, receipt and finite-buffer gates pass.
- [ ] Phoenix and at least two relevant priority-aware comparators run in the common engine.
- [ ] Token/fairness/admission rules and assumptions match the method document and tests.
- [ ] Main experiments use paired seeds, multiple contact families and a documented real trace.
- [ ] Per-class results, uncertainty, ablations, sensitivity and negative controls are available.
- [ ] All report values reconcile with downloadable raw records; no fabricated unsupported metric.
- [ ] Replay commands work and model limitations are visible in terminal/docs/browser.
- [ ] Literature comparison states the actual difference from the closest prior method.
- [ ] A paper-style draft includes method, results, limitations and reproducibility instructions.

Milestone completion means tested implementation and defensible evidence, not predetermined
positive results or guaranteed conference acceptance. Report negative findings and change the
claim if the experiment does not support it. Explain any incomplete gate explicitly.

## 12. Verification and handoff

Use the repository root and run proportionate targeted checks during implementation. Final gate:

```bash
uv sync --locked
uv run ruff check .
uv run ruff format --check .
uv run pytest -q
git diff --check
```

Also run and inspect at least community_ferry, hub_bottleneck and partitioned reports. Verify
policy selection, replay controls, message filters, pagination, downloads and a zero-delivery
case in a browser. Confirm templates are included in the built package. Keep the TCP demo as
a separate regression smoke test when core behavior changes. A blocked socket permission is
not a code failure; report the exact verification limit without claiming all tests passed.

Update README with exact usable commands and a short explanation of each scenario. Handoff
must state what changed, commands/results checked, remaining limitations, the next unfinished
phase, and the branch/diff location. Do not rewrite an audit's historical result to imply new
features were verified in the past.

## 13. Scope limits

Prioritize simulator fidelity, explicit Phoenix logic, relevant baselines, meaningful scenarios,
diagnostics and research artifacts. BLE/ESP32/Android, full BPv7, ML/RL, complex group messaging,
cloud dashboards, real energy claims and production deployment need a separate task. Automatic
TCP policy integration and durable encounter state can strengthen a later systems demonstration;
their absence must remain visible, and their implementation must not substitute for evaluation.
