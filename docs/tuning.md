# Tuning protocol and frozen configuration

Written 25 November 2026, **before** the tuning run. Code: `src/phoenix/experiments/tune.py`.
The frozen result is committed as `configs/frozen-policies.json`; the evaluation uses only that
file (`--policies @configs/frozen-policies.json`).

## Rules

1. **Seeds:** tuning uses seeds 1–5 only. Evaluation seeds 101–120 are never used for tuning
   (the script refuses them).
2. **Scenarios:** community_ferry, hub_bottleneck, relay_corridor, changing_contacts and
   random_communities. The `partitioned` negative control is not used for tuning.
3. **Setting:** the reference setting, 8,000 B per-node buffers, shared rule `reject`, compact
   control exchange.
4. **Equal effort:** each tunable policy gets one parameter with a grid of four or five values
   that includes its default:

   | Policy | Parameter | Grid (default in bold) |
   | --- | --- | --- |
   | phoenix | `normal_credit_weight` | 0, 0.05, 0.1, 0.2, **0.35** |
   | spray_wait | `initial_tokens` | 2, **4**, 8, 16 |
   | prophet | `p_init` | 0.5, 0.65, **0.75**, 0.9 |
   | priority_spray_wait (comparator A) | `urgent_tokens` | 4, **8**, 16, 32 |
   | utility_drop (comparator B) | `urgent_weight` | 2, **4**, 8, 16 |

   Direct, Epidemic and Priority-Epidemic have no free parameter and are not tuned.
5. **Objective:** balanced on-time ratio = mean of the urgent and normal on-time ratios
   (over all offered messages of each class), averaged over seeds, then over scenarios with
   equal weight. Urgent-vs-normal is the project's primary trade-off; low priority is reported
   but not optimized.
6. **Tie-break:** values within 0.005 of the best objective are tied; prefer the lower mean
   normal starved ratio, then the default value, then grid order.
7. **Ablations** inherit the chosen Phoenix value, so each removes exactly one component.

A weight of 0 makes Phoenix's fairness credit inert (equivalent to the
`phoenix_no_fairness_credit` ablation). If the objective selects it, that is reported as a
finding about the credit, not hidden.

## Result (25 November 2026)

Re-run after PR #23 (Phoenix relay-comparison and self-estimate fix) and again after the
peer-snapshot aging fix (`docs/phoenix-method.md`, second revision note). Every policy chose the
same value each time; only Phoenix's objective values changed (shown below are the latest
numbers; the other policies' numbers are unchanged).

Seeds 1–5, five scenarios, 21 candidates, no failed runs. Objective = balanced on-time ratio;
"starved" = mean normal starved ratio. Chosen values are marked **bold**.

| Policy | Value: objective (starved) |
| --- | --- |
| phoenix `normal_credit_weight` | 0: 0.634 (0.074) · **0.05: 0.636 (0.064)** · 0.1: 0.628 (0.059) · 0.2: 0.618 (0.050) · 0.35: 0.613 (0.046) |
| spray_wait `initial_tokens` | 2: 0.456 (0.054) · 4: 0.487 (0.066) · **8: 0.530 (0.090)** · 16: 0.525 (0.103) |
| prophet `p_init` | 0.5: 0.643 (0.108) · **0.65: 0.642 (0.106)** · 0.75: 0.644 (0.106) · 0.9: 0.642 (0.108) |
| priority_spray_wait `urgent_tokens` | 4: 0.522 (0.078) · 8: 0.556 (0.092) · 16: 0.554 (0.097) · **32: 0.569 (0.100)** |
| utility_drop `urgent_weight` | **2: 0.685 (0.218)** · 4: 0.690 (0.222) · 8: 0.682 (0.224) · 16: 0.675 (0.230) |

Notes:

- PRoPHET's four values lie within 0.002 of each other, so the tie-break chose 0.65 for its lower
  starvation; `p_init` barely matters at this setting. Utility-drop's 2 and 4 are tied (0.005)
  and 2 starves less.
- **Phoenix's fairness credit**: the objective falls steadily as the weight rises (0.636 at 0.05,
  0.613 at the old default 0.35) while normal starvation falls (0.064 to 0.046). The chosen 0.05 is
  barely above 0 (0.634), so in balanced terms the credit is nearly neutral; it buys starvation
  protection at a small balanced-delivery cost. Default 0.35 is no longer used for evaluation.
- On the tuning seeds Comparator B (utility_drop) scores highest on the objective (0.69 vs
  Phoenix 0.63) but starves about three times as much normal traffic (0.22 vs 0.07). This is
  reported, not tuned away; the evaluation seeds decide.

The frozen list in `configs/frozen-policies.json` applies the chosen Phoenix value to all four
ablations. Untuned: direct, epidemic, priority_epidemic.
