# Measured contact trace: SocioPatterns High School 2013

The third contact family is a measured human-proximity trace. The raw data is **not** committed
(licence below); these steps rebuild exactly the same input, verified by hash.

## Source and licence

- Dataset: SocioPatterns "High school contact and friendship networks", dynamical contact list
  (`HighSchool2013_proximity_net.csv.gz`, 653,252 bytes), downloaded 25 November 2026 from
  <https://sociopatterns.org/assets/data/HighSchool2013_proximity_net.csv.gz>.
- Content: face-to-face proximity of 327 students in nine classes of a high school in Marseille,
  five days in December 2013, one row per active contact per 20-second interval
  (`t i j Ci Cj`; contact active during `[t - 20 s, t]`).
- Licence: Creative Commons Attribution-NonCommercial-ShareAlike. Cite: R. Mastrandrea, J.
  Fournet, A. Barrat, "Contact patterns in a high school: a comparison between data collected
  using wearable sensors, contact diaries and friendship surveys", PLoS ONE 10(9), e0136497
  (2015).
- SHA-256 of the downloaded `.gz`: `ecf4a90312c8d72057f72e936c366b470e63876da7db846300044795f045e2ea`;
  of the decompressed CSV: `308989ec8db95ed01533e75de1bc11038d8519758b2002b9707fc6b70859b921`.

## Preprocessing

The trace has long night gaps, so the scenario uses the **first continuous school block**:
Unix time 1385982000–1386000000 (5 hours from the first recorded contact).

```bash
mkdir -p results/data/sociopatterns-hs2013
curl -L -o results/data/sociopatterns-hs2013/HighSchool2013_proximity_net.csv.gz \
  https://sociopatterns.org/assets/data/HighSchool2013_proximity_net.csv.gz
gunzip -k results/data/sociopatterns-hs2013/HighSchool2013_proximity_net.csv.gz
uv run python -m phoenix.simulator.trace_import \
  results/data/sociopatterns-hs2013/HighSchool2013_proximity_net.csv \
  --output results/data/sociopatterns-hs2013/hs2013_block1.csv \
  --bandwidth-bps 250000 --columns 1,2,0 --sample-duration 20 \
  --window-start 1385982000 --window-end 1386000000 \
  --source-name "SocioPatterns High school 2013 proximity network (first 5 h school block)" \
  --license "CC BY-NC-SA; cite Mastrandrea et al., PLoS ONE 10(9) e0136497, 2015" \
  --url "https://sociopatterns.org/assets/data/HighSchool2013_proximity_net.csv.gz"
```

Result: 188,508 rows read; 159,728 outside the window; 18,241 consecutive samples merged;
**10,539 contacts among 312 students**. The converter writes the full drop/merge accounting and
the output hash to `hs2013_block1.csv.provenance.json`.

Conversion assumptions:

- Each 20 s sample becomes a contact `[t, t + 20 s]` (the dataset's `[t - 20 s, t]` shifted by a
  constant 20 s, which rebasing removes); consecutive samples of a pair merge into one contact.
- Proximity is contact evidence, not bandwidth. Every contact is **assigned 250 kbit/s**, an
  assumption of a short-range radio, not a measurement.
- Contacts are independent half-duplex links in the simulator; no radio contention.

## Workload on the trace

`--trace ... --trace-ttl-scale 10 --workload-count 120`: 120 seeded mixed-class messages between
random students, created during 20–70% of the block, with TTLs scaled ×10 to fit a 5-hour day
(urgent 1,800 s, normal 3,600 s, low 6,000 s). Seeds vary the workload only; the contacts are
the measured ones.

```bash
uv run python -m phoenix.experiments.evaluate --trace results/data/sociopatterns-hs2013/hs2013_block1.csv \
  --trace-ttl-scale 10 --workload-count 120 --seeds 101-120 --buffer-bytes 8000 \
  --policies @configs/frozen-policies.json --output-dir results/eval/main
```
