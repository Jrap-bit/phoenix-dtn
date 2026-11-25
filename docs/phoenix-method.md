# Phoenix routing policy (Person 2)

## Scope and information boundary

Phoenix is implemented as a routing policy over the existing `LocalState`, `MessageView`, and
`PeerSummary` contract. It does not inspect the event queue, future contacts, global delivery
state, remote buffers, or simulator internals. The simulator remains responsible for executing
transfers, reserving resources, committing completed copies, and applying eviction plans.

All times are seconds, sizes are bytes, and copy budgets are integer tokens. A message is expired
when `now >= expires_at`. The four existing baselines remain unchanged.

## Encounter estimates and freshness

Phoenix maintains a PRoPHET-style local encounter estimate `P(a,b)`:

- On direct contact: `P(a,b) <- P(a,b) + (1 - P(a,b)) * p_init`.
- Between policy events, each elapsed aging interval multiplies estimates by `gamma`.
- On contact with `b`, transitive evidence for `c` is updated by
  `P(a,c) <- P(a,c) + (1 - P(a,c)) * P(a,b) * P(b,c) * beta * F`,
  where `F = exp(-advertisement_age / stale_advertisement_tau)`.

Evidence is accumulated separately. Local confidence is

`C(a,c) = (1 - exp(-evidence(a,c) / confidence_scale)) * exp(-evidence_age / freshness_tau)`.

The local route score is `P(a,c) * C(a,c)`. A peer's route score is its advertised
`P(b,c)` multiplied by the freshness factor `F`. A relay is eligible only when its score is above
the configured minimum and exceeds the local score by `relay_margin`. Direct destination delivery
is always eligible. At cold start, no unknown relay is trusted; a fresh positive advertisement is
required. Stale or absent timestamps receive no relay credit.

These scores are forwarding heuristics, not calibrated probabilities of delivery before a
message deadline.

## Initial copy budget and token conservation

At source creation, the initial budget is

`min(max_source_tokens, base_source_tokens + priority * priority_token_bonus + deadline_bonus)`.

The deadline bonus is based on the observed mean inter-contact interval: tightness rises linearly
when remaining TTL falls below twice that interval, up to `tight_deadline_token_bonus`. No age
term is used at creation. If no contact interval has been observed, the deadline bonus is zero. A
congestion penalty is estimated from the last locally observed pending-payload backlog (not remote
buffer state): one token is deducted per `backlog_bytes_per_token`, capped by
`max_congestion_token_penalty`. The resulting budget is clamped to at least one token and at most
`max_source_tokens`.

A non-destination relay transfer requires at least two tokens. It sends `floor(tokens / 2)` and
retains the rest. A one-token copy is not relayed, but it can be delivered to the destination;
destination delivery sends all remaining tokens. Thus `tokens_after + tokens_sent = tokens_before`
and no relay creates new copies. The policy's private token balance is updated only by the
successful-send hook; the simulator owns reservations and releases them on abort.

## Scheduling and normal service credit

For an eligible message, urgency is

`U = 0.10 + 0.45 * (priority / 2) + 0.45 * exp(-remaining_TTL / urgency_horizon)`.

Relay benefit `B` is the normalized positive difference between peer and local route scores;
direct delivery uses `B = 1`. For normal-priority messages, bounded service credit `Q` is earned
when an eligible high-priority message is present at a contact:

`Q <- min(normal_credit_cap, Q + normal_credit_step)`.

The scheduling score is

`S = (U * (0.5 + 0.5 * B) + normal_credit_weight * Q) / sqrt(payload_bytes / byte_cost_reference)`.

Candidates are sorted by descending score, then descending priority, earliest expiry, smaller
payload, and message ID. The policy returns at most `capacity` decisions. Selection does not
change tokens or credits. A successful send clears that message's credit; an aborted send does not.
Credit is bounded and provides local service opportunities, not an end-to-end delivery guarantee.

## Buffer admission and eviction

When the receiver cannot fit an incoming message, Phoenix compares a local urgency/priority
utility:

`V(m) = 0.65 * (priority / 2) + 0.35 * exp(-remaining_TTL / urgency_horizon)`.

Only strictly lower-utility local messages are eviction candidates. Candidates are considered in
ascending utility, priority, expiry, then message ID. The policy returns a victim list only if the
whole requested byte amount can be freed; otherwise it returns an empty tuple. The policy does not
modify storage. The simulator validates and applies the plan atomically and restores locked victims
if the transfer aborts.

This joint rule can evict a normal replica for an urgent incoming message. That trade-off must be
measured against matched buffer treatments; it is not assumed to improve every workload.

## Defaults and limitations

Defaults are declared in `PhoenixConfig` in `src/phoenix/routing/phoenix.py`. Four explicit
ablations are available: `use_relay_estimates=False` (direct delivery only),
`use_adaptive_source_copies=False` (fixed `base_source_tokens`),
`use_fairness_credit=False`, and `use_joint_eviction=False` (matched strictly-lower-priority
eviction). They are initial research settings, not empirically optimized values. The policy is a
local heuristic with confidence/freshness discounts; it is not an optimal policy, a calibrated
deadline predictor, or an RFC 6693 implementation. Performance claims require Person 3's paired
experiments, ablations, and uncertainty analysis. The current package deliberately does not modify
simulator integration, CLI options, or measurement/reporting code.
