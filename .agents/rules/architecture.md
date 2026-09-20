# Repository Structure & Interface Rules

## Repository Layout
Always maintain the exact module hierarchy and file layout for Phoenix DTN:

```text
src/phoenix/
├── core/
│   ├── message.py      # Message and receipt schemas & models
│   ├── framing.py      # Wire framing (4-byte length prefix + JSON)
│   ├── storage.py      # Persistent SQLite store, TTL, deduplication
│   ├── node.py         # Node lifecycle and contact handling
│   └── transport.py    # Transport protocol and adapters
├── routing/
│   ├── base.py         # RoutingPolicy protocol
│   ├── direct.py       # Direct Delivery baseline
│   ├── epidemic.py     # Epidemic Routing baseline
│   ├── spray_wait.py   # Spray-and-Wait baseline
│   ├── prophet.py      # PRoPHET baseline
│   └── phoenix.py      # Phoenix priority & context-aware policy
├── simulator/
│   ├── contacts.py     # Contact event schema and CSV trace reader
│   ├── workload.py     # Deterministic messages and workloads
│   └── runner.py       # Trace replay and event loop
├── experiments/
│   ├── metrics.py      # Delivery and transmission metrics
│   └── plots.py        # Summary tables and comparison plots
scenarios/
└── three_node_chain.csv # Standard 3-node contact trace
tests/                  # Unit, integration, and correctness tests
```

## Mandatory Rule
On Day 1, all four team roles must strictly agree on and adhere to common frozen interfaces (`docs/interfaces.md`, schemas, signatures, and event contracts) before coding separately to prevent integration mismatches on Day 6.
