# Reference copies of the evaluation scenarios

The six evaluation scenarios are generated in code by `build_scenario()` in
`src/phoenix/simulator/scenarios.py`. Their source of truth is that code, not these files. Each
folder here is a readable copy for **seed 101**, the first evaluation seed and the one the live
demo uses. A test (`tests/simulator/test_benchmark_scenarios.py`) fails if these copies stop
matching the generator.

Each folder has two files:

- `contacts.csv`: when two nodes can talk. Each contact is a `CONTACT_UP` row and a matching
  `CONTACT_DOWN` row, with the link rate in bits per second.
  `contact-00001-up,CONTACT_UP,0.0,leaf-01,hub,8000` means that leaf-01 and the hub can exchange
  data at 8 kbit/s from t = 0 s.
- `workload.csv`: the messages. Each row gives the sender, the destination, the creation time
  (s), the TTL (s), the payload size (bytes) and the priority (2 urgent, 1 normal, 0 low). TTLs
  are 180 s for urgent, 360 s for normal and 600 s for low.

All scenarios run for 900 s and create messages between 120 s and 650 s. The other seeds
(102–120) use the same contacts with different messages. The exception is
`random_communities`, whose contacts also change with the seed.

| Folder | Nodes | Contacts | Messages | What the contact pattern means |
| --- | --- | --- | --- | --- |
| `community_ferry` | 12 | 560 | 120 | Two villages of five people. Neighbours meet every minute. Two ferries visit both villages, and they are the only way across. |
| `hub_bottleneck` | 16 | 300 | 180 | Fifteen leaves each see one hub for 1.5 s at 8 kbit/s, every 45 s. Each contact fits about 1.5 KB, so messages compete for contact time. |
| `relay_corridor` | 20 | 602 | 160 | Four groups in a line. One gateway pair links neighbouring groups at 32 kbit/s, in time order, so cross-network traffic needs several hops. |
| `changing_contacts` | 12 | 210 | 120 | Ten leaves use a hub. At 450 s, five of them switch to a new relay, so contact history learned earlier becomes wrong. |
| `random_communities` | 20 | 416 | 140 | Four communities. Every pair meets at random times: often within a community (mean gap 120 s), rarely across (mean 900 s). |
| `partitioned` | 10 | 280 | 80 | Two groups that never meet. Half of the messages cross the partition, so no policy can deliver them (negative control). |

Run any copy directly from the files, with no generator involved:

```bash
uv run python -m phoenix.simulator.runner --trace scenarios/reference/hub_bottleneck/contacts.csv --workload scenarios/reference/hub_bottleneck/workload.csv --end-time 900 --policy phoenix --buffer-bytes 8000 --output-dir results/hub-from-files
```

To regenerate the copies after changing `scenarios.py`, run each scenario once with
`--seed 101 --output-dir <dir>` and copy that directory's `contacts.csv` and `workload.csv`
here.
