# Phoenix: presentation content (Milestone 2)

Target: 13 slides, about 13 minutes of speaking (roughly 1 minute per slide, more for results).
Every number comes from `docs/results-report.md` (frozen evaluation, seeds 101–120, 8,000 B
buffers). "On-time" = delivered before TTL, divided by **all** offered messages of that class.

---

## Slide 1 — Title (0:20)

**Phoenix: Priority-aware, fairness-aware routing for disruption-tolerant networks**

- Advanced Computer Networks, Milestone 2
- Team names / roles (Person 1: simulator and resource model; Person 2: Phoenix policy;
  Person 3: evaluation and comparators)

> Speaker: One line. "We built a DTN simulator, a new routing policy, and a fair evaluation
> against seven other methods. We'll show where it wins and where it doesn't."

---

## Slide 2 — The problem: no end-to-end path (1:00)

- Disaster zones, rural areas, field teams: devices only meet occasionally.
- No continuous source → destination path, so normal routing (TCP/IP) fails.
- **Delay/Disruption-Tolerant Networking (DTN):** store a message, carry it, forward it at
  the next contact ("store-carry-forward").
- Three scarce resources: **contact time** (bandwidth × duration), **buffer space**, and
  **knowledge** (a node only knows what it has observed).

Visual: three phones A → B → C on a timeline; A meets B at t=10, B meets C at t=50; message
rides with B in between.

> Speaker: The key idea is that time replaces the path. The message waits in a buffer until a
> useful contact arrives.

---

## Slide 3 — Research question (0:50)

> Under intermittent contacts, finite storage, finite bandwidth and imperfect encounter
> information, can a policy using **only locally observable information** improve **urgent**
> on-time delivery while **limiting harm to normal traffic** and controlling replication
> overhead?

- Mixed traffic: urgent (TTL 180 s), normal (360 s), low (600 s).
- Naive answer: "send urgent first". Cost: normal traffic starves.
- Our goal is the trade-off, not just the urgent number.

---

## Slide 4 — Baselines: what already exists (1:20)

| Method | Idea | Weakness |
|---|---|---|
| **Direct** | Hold until you meet the destination | Very slow; lower bound |
| **Epidemic** | Copy to everyone you meet | Floods buffers and links |
| **Spray-and-Wait** | Fixed copy budget (tokens), split in half per hop | Blind to priority and to who is a good relay |
| **PRoPHET** | Forward to nodes that meet the destination more often | Unlimited copies, no priority |

Priority-aware comparators we also implemented (simplified, literature-inspired):

| Method | Idea |
|---|---|
| **Priority-Epidemic** | Epidemic + strict priority order + evict lower priority |
| **Comparator A: Priority Spray-and-Wait** | More tokens for urgent (2/4/8, tuned to 32), priority order |
| **Comparator B: Utility-Drop** | Krifa 2012 / Matzakos 2018 style: send and drop by class-weighted marginal utility |

> Speaker: The baselines are kept textbook-faithful. Priority versions get separate names so
> we never quietly improve or handicap a baseline.

---

## Slide 5 — What we built: a trustworthy simulator first (1:10)

Before comparing policies, we fixed the simulator so results mean something:

- **Exact transfer timing:** serialization = 8 × size / rate. A transfer must finish inside
  the contact and before expiry. No zero-time or "teleport" multi-hop delivery.
- **Half-duplex links**, whole-message, non-resumable transfers; aborted bytes counted as waste.
- **Finite buffers** (8,000 B per node), explicit reject / evict reasons.
- **Local knowledge only:** delivery receipts and encounter estimates travel only through
  contacts; the control exchange is **charged** against the same contact time.
- Deterministic seeds, every run records config, git revision and input hashes; replayable.

> Speaker: Many DTN comparisons quietly give policies global knowledge for free. Ours doesn't:
> a node can waste a transmission before it learns the message was delivered, and we count it.

---

## Slide 6 — Our contribution: the Phoenix policy (1:30)

Phoenix combines four parts in one policy, each switchable for ablation:

1. **Relay estimates** (PRoPHET-style encounter predictability, aged over time).
   Peer estimates are discounted by staleness: `F = exp(−age / 120 s)`.
   Forward only if the peer is better than me by a margin; direct delivery always allowed.
2. **Adaptive source copy budget** (tokens):
   `tokens = min(8, 2 + priority + deadline_bonus − congestion_penalty)`, at least 1.
   Relays only split existing tokens; no new copies are ever created (token conservation).
3. **Scheduling score** per contact (benefit per byte):
   `S = (U × (0.5 + 0.5·B) + w·Q) / sqrt(size / 1024)`
   - `U` urgency from priority and remaining TTL, `B` relay benefit, `Q` normal-service credit.
4. **Joint buffer eviction:** when full, evict only strictly lower-utility copies.

What is new: not the individual ideas (all exist), but the **joint** forwarding + copy budget +
scheduling + admission policy, evaluated against close competitors under mixed classes.

> Speaker: Be explicit: we do not claim the first priority DTN. The contribution is the combined
> local-only design and an honest evaluation of it.

---

## Slide 7 — How we evaluated (methodology) (1:10)

- **12 policies**: 4 classic, 3 priority-aware comparators, Phoenix + 4 ablations.
- **7 scenarios**: 5 synthetic families (community ferry, hub bottleneck, relay corridor,
  changing contacts, random communities), 1 negative control (partitioned),
  1 **real trace** (SocioPatterns High School 2013: 312 students, 10,539 contacts, 5 h).
- **Fair tuning:** every tunable policy gets one parameter, 4–5 values, tuned on seeds 1–5 only.
  Frozen before evaluation.
- **Paired evaluation:** 20 seeds (101–120). Every policy sees identical contacts and messages
  per seed.
- **Uncertainty:** 95% bootstrap CI (10,000 resamples) on per-seed paired differences, plus a
  count of seeds where Phoenix was better / tied / worse.

> Speaker: Paired means we compare Phoenix and a baseline on the same seed, then average the
> difference. That removes workload luck from the comparison.

---

## Slide 8 — How the metrics are calculated (0:50)

- **On-time ratio (per class)** = messages delivered before expiry / all offered messages of
  that class. Undelivered hard messages stay in the denominator.
- **Bytes per delivery** = all payload + control bytes sent / unique deliveries
  (N/A if zero deliveries, never 0).
- **Normal starved** = share of normal messages deferred ≥ 5 times and not delivered on time.
- **Paired difference** = mean over seeds of (Phoenix − comparator); "better" only if the 95%
  CI excludes zero.

> Speaker: We don't headline delivered-only delay, because a policy can look fast just by
> delivering only the easy messages.

---

## Slide 9 — Key result 1: contact bottleneck (hub_bottleneck) (1:30)

16 nodes, leaves share short, low-rate contacts with a hub. Mean on-time ratio over 20 seeds:

| Policy | Urgent | Normal | Normal starved | Bytes / delivery |
|---|---|---|---|---|
| **Phoenix** | **0.59** | **0.61 (best)** | 0.31 | **3,750** |
| Priority Spray (A) | 0.63 | 0.45 | 0.40 | 4,284 |
| Priority-Epidemic | 0.54 | 0.10 | 0.79 | 9,823 |
| Utility-Drop (B) | 0.35 | 0.16 | 0.75 | 11,540 |
| Spray-and-Wait | 0.25 | 0.50 | 0.42 | 4,464 |
| PRoPHET | 0.21 | 0.35 | 0.49 | 6,240 |
| Epidemic | 0.09 | 0.26 | 0.58 | 9,044 |

- Phoenix: best normal delivery, near-best urgent (A is +0.04 urgent, better on 15/20 seeds).
- Phoenix is also slightly ahead of Priority-Epidemic on urgent (+0.05, 95% CI +0.01 to +0.09),
  while Priority-Epidemic starves normal (0.10 vs 0.61).
- Lowest byte cost of all forwarding policies.

Visual: grouped bar chart, urgent vs normal per policy.

---

## Slide 10 — Key result 2: urgent load grows (1:10)

Hub bottleneck, urgent share of traffic 10% → 30% → 50% (urgent / normal on-time):

| Policy | 10% | 30% | 50% |
|---|---|---|---|
| **Phoenix** | 0.62 / 0.63 | 0.59 / 0.61 | **0.56 / 0.61** |
| Priority Spray (A) | 0.73 / 0.56 | 0.63 / 0.45 | 0.54 / **0.33** |
| Priority-Epidemic | 0.68 / 0.25 | 0.54 / 0.10 | 0.35 / **0.08** |

- Phoenix stays almost flat on both classes.
- Priority-first methods give normal traffic away as urgent load rises.
- This is the clearest support for our research question.

Visual: line chart, normal on-time vs urgent share, three lines.

---

## Slide 11 — Key result 3: community ferry and cost (0:50)

12 nodes, local communities linked by two travelling relays:

| Policy | Urgent | Normal | Bytes / delivery |
|---|---|---|---|
| **Phoenix** | **0.97** | 0.90 | **6,626** |
| Utility-Drop (B) | 0.96 | 0.91 | 13,768 |
| PRoPHET | 0.90 | 0.90 | 9,377 |
| Spray-and-Wait | 0.85 | 0.86 | 8,872 |
| Epidemic | 0.81 | 0.82 | 10,124 |

- Phoenix ties the best urgent result at about **half the bytes** of Utility-Drop.
- Paired vs Spray-and-Wait: urgent +0.12 (19/20 seeds better).

---

## Slide 12 — Where Phoenix does NOT win (honest results) (1:30)

| Scenario | What happened | Likely reason |
|---|---|---|
| relay_corridor (multi-hop, 20 nodes) | Utility-Drop better on both classes, 20/20 seeds (−0.24 / −0.24) | Copy budget of ~2 tokens too small for 4-community paths |
| changing_contacts | PRoPHET ties on urgent, better on normal (−0.24) | Our "robust to change" hypothesis is **not supported** |
| random_communities | Utility-Drop better (−0.25 urgent) | Conservative copies; others reach 0.88–0.98 with large buffers |
| Real trace (HS2013) | Everyone poor (upper bound 0.16); Phoenix ≈ Direct | Relay offers fail on peer estimates; high control cost; root cause open |

Ablations (remove one part, measure loss):

- **Relay estimates** matter most: removing them loses +0.30 to +0.85 urgent on-time.
- **Adaptive copies** help urgent by +0.12 to +0.21 in 3 families (marginal in community_ferry, none in the hub).
- **Fairness credit**: almost no effect at the tuned weight (0.05). Normal protection comes from
  scoring and copy limits, not the credit.
- **Joint eviction**: does not help; the simple shared rule is slightly better on normal.

Sanity checks: 0 deliveries without a real temporal path; partitioned negative control stays
under its 0.50 reachable bound for every policy.

> Speaker: We report these on purpose. A research prototype that only shows its wins isn't
> defensible.

---

## Slide 13 — Conclusion and next steps (1:00)

**Supported claim (narrow):** under contact-capacity pressure, Phoenix keeps normal traffic
served as the urgent share grows, with urgent delivery close to the best priority-first method
and lower byte cost.

**Not supported:** general urgent improvement, robustness to changed contacts, benefit on a
real human-contact trace, value of the fairness credit and joint eviction.

**Contributions:**
1. A trustworthy DTN simulator (exact timing, finite buffers, local-only knowledge, charged
   control).
2. Phoenix: a joint, local-only forwarding / copy / scheduling / eviction policy.
3. A fair, paired, reproducible evaluation against 7 methods with ablations and a real trace.

**Next:** debug the real-trace failure, bound control advertisements, test larger
condition-dependent copy budgets on fresh tuning seeds.

Limitations line (small text): no radio interference or energy model; control sizes declared,
not measured; comparators A and B are simplified, not reproductions; one real trace with an
assumed 250 kbit/s rate.

> Speaker: Close with "Thank you, questions?" Demo option: open `report.html` for hub_bottleneck
> and show the contact replay slider and a single message's path.

---

## Likely questions (backup)

- **Why not just prioritize urgent?** Priority-Epidemic does that: urgent 0.54 but normal 0.10
  in the hub.
- **Why is Utility-Drop strong?** It replicates without a budget; it pays with 2–3× bytes and
  heavy normal starvation in the hub (0.75).
- **Is the improvement significant?** We only call it better when the paired 95% CI excludes
  zero, and show seed counts (e.g. hub vs PRoPHET: urgent +0.39, 20/20 seeds).
- **Why 20 seeds?** Required minimum; seeds vary the workload, so intervals describe workload
  variation, not real-world generalization.
- **Is it RFC 6693 PRoPHET?** No, a basic configured variant.
