# Comparators

Every policy runs in the same engine with the same contacts, workload, buffers, control model
and accounting. Baselines keep their textbook behaviour; priority-aware methods are separately
named. Two comparators are **simplified, literature-inspired** implementations, not
reproductions; their differences from the published methods are listed below.

| `--policy` | Role | Copies | Send order | Full buffer |
| --- | --- | --- | --- | --- |
| `direct` | Lower bound | 1, destination only | buffer order | shared rule |
| `epidemic` | Flooding cost ceiling | unlimited | buffer order | shared rule |
| `spray_wait` | Classic controlled copy | fixed `initial_tokens` (4), binary split | buffer order | shared rule |
| `prophet` | Classic utility routing | unlimited to better relays | buffer order | shared rule |
| `priority_epidemic` | Naive priority baseline | unlimited | priority, expiry, ID | `evict_lower_priority` |
| `priority_spray_wait` | **Comparator A** (simplified) | per class 2 / 4 / 8, binary split | priority, expiry, ID | shared rule |
| `utility_drop` | **Comparator B** (simplified) | unlimited | class-weighted marginal utility | evict lower-utility copies |
| `phoenix` (+ 4 ablations) | Proposed method | adaptive source budget, bounded split | urgency x relay benefit / size + fairness credit | joint utility eviction |

"Shared rule" is the run's `--buffer-policy` (default `reject`). Parameters can be set per run
with `name:key=value` (e.g. `utility_drop:urgent_weight=8`); every bundle and manifest records
the full parameter set of each policy.

## Priority-Epidemic (`routing/priority_epidemic.py`)

Epidemic eligibility (every unexpired message the peer has not advertised) with two changes:
strict priority send order, and the shared `evict_lower_priority` rule regardless of
`--buffer-policy`. It answers whether Phoenix beats simply sorting by priority.

## Comparator A: priority-weighted Spray-and-Wait (`routing/priority_spray.py`)

Binary Spray-and-Wait with a class-dependent source budget (`low_tokens` 2, `normal_tokens` 4,
`urgent_tokens` 8; mean 4.8 at the default 2:5:3 class mix, close to plain Spray's 4) and strict
priority send order. It answers whether Phoenix's adaptive copy allocation beats a fixed
per-class budget.

Simplified relative to priority/utility-weighted Spray-and-Wait schemes in the literature: no
encounter-based (non-binary) split, no budget that adapts to observed conditions, no published
parameter set, and the run's shared buffer rule.

## Comparator B: class-weighted utility scheduling and drop (`routing/utility_drop.py`)

In the style of history-based scheduling and drop (Krifa, Barakat, Spyropoulos 2012) with class
weights as in joint class-aware scheduling and buffer management (Matzakos, Spyropoulos, Bonnet
2018). For each held message it computes the delivery-rate marginal utility of one more copy
under exponential inter-meeting times,

`U = w_class * (1 - min(n, N-1)/(N-1)) * lam * R * exp(-lam * n * R)`

with `R` remaining TTL, `n` known copies, `N` estimated population and `lam` the per-pair meeting
rate. Messages are sent in descending `U`; on a full buffer the lowest-utility copies below the
incoming copy's utility are evicted (all-or-nothing). Class weights default to 1 / 2 / 4.

Simplified relative to the published methods:

- `n` and `N` come only from this node's own observations (itself, the sender of each copy, and
  peers whose contact-start advertisement listed the message); the published methods use
  network-wide statistics disseminated between nodes.
- The "nodes that have seen the message" term `m` is approximated by `n`.
- `lam` is one aggregate local rate (contacts / (elapsed time x distinct peers)), with a small
  cold-start rate before the first contact.
- Class weights are fixed constants, not derived from a target service differentiation.
- Utility targets delivery rate, not delay.

## Tuning

All tunable policies, comparators included, receive the same tuning effort on the same tuning
seeds; see `docs/tuning.md`.
