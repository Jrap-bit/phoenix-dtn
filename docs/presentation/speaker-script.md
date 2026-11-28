# Phoenix: speaker script

Total speaking time about 13:05. Each speaker’s section ends with a handover line.

| Speaker | Slides | Time |
|---|---|---|
| Speaker 1 | 1–5 | 2:45 |
| Speaker 2 | 6–10 | 3:25 |
| Speaker 3 | 11–14 | 3:05 |
| Speaker 4 | 15–23 | 3:50 |

## 1. Phoenix (cover)

**Speaker 1 · 0:20**

Good afternoon. We are presenting Phoenix, a routing policy for disruption-tolerant networks. Its goal is to deliver urgent messages on time without starving normal traffic. We will cover the problem, what we built, how we compared it against seven other methods, and, honestly, where it wins and where it does not.

Notes:

- Introduce all four presenters by name in one breath; don't read the IDs.

## 2. Problem Statement

**Speaker 1 · 0:45**

Think of a disaster zone, a rural area or a field team. Devices only meet now and then, so there is almost never a continuous path from sender to receiver, and normal routing simply fails. Delay-tolerant networking works differently: store, carry, forward. Follow the strip in the middle. At ten seconds, A meets B and hands it the message. From ten to fifty seconds, no path exists, so B just carries it in its buffer. At fifty seconds, B meets C and the message is delivered. Time replaces the path. That makes three things scarce: contact time, because each meeting is short; buffer space, because every node has finite bytes; and knowledge, because a node only knows what it has seen itself.

Notes:

- Point along the A → B → C strip left to right.
- Key phrase to land: “time replaces the path”.

## 3. Research Question

**Speaker 1 · 0:25**

So our question: with intermittent contacts, finite storage and bandwidth, and only local information, can a policy improve urgent on-time delivery while limiting harm to normal traffic and keeping copies under control? Our traffic has three classes with different deadlines. The naive answer is “send urgent first”, but that starves normal traffic. So what we care about is the trade-off between the two classes, not just the urgent number.

Notes:

- Don't read the whole boxed question word for word; paraphrase it.
- TTLs: urgent 180 s, normal 360 s, low 600 s.

## 4. Progress Since Milestone 1

**Speaker 1 · 0:35**

Here is where we started and what changed. At Milestone 1 we had the four classic baselines and a simple simulator: capacity counted per event, unlimited buffers, and a delivery that magically erased every copy everywhere. For Milestone 2 we fixed that first: exact transfer timing, finite buffers, and knowledge that only travels during contacts, with its bytes charged. On top of that we built Phoenix, three priority-aware comparators, six evaluation scenarios including a real trace, and a paired, multi-seed evaluation.

Notes:

- The right column is the point; don't read every row.
- If asked: 304 automated tests today.

## 5. Seven Baselines We Compare Against

**Speaker 1 · 0:40**

We compare against seven methods. Four are the classics: Direct, which waits to meet the destination and is our lower bound; Epidemic, which floods copies to everyone; Spray-and-Wait, which limits copies with tokens; and PRoPHET, which forwards to nodes that meet the destination more often. None of them knows about priority, so we added three that do. Priority-Epidemic floods in priority order: does Phoenix beat simply sorting by priority? Comparator A gives urgent messages more Spray tokens. Comparator B, Utility-Drop, follows Krifa et al.: it decides what to send and what to drop by utility, with class weights we added. A and B are simplified, not reproductions. Now [Speaker 2] will explain what we built.

Notes:

- Handover to Speaker 2 at the end.

## 6. Related Work

**Speaker 2 · 0:40**

Priority-aware DTN routing is not new, so here is the closest work and what Phoenix changes. Krifa et al. decide what to send and drop from a model of delivery utility, using network-wide statistics, and treat all messages the same; Phoenix adds traffic classes, caps copies, and uses only what a node has seen itself. Unlike Epidemic, Phoenix doesn’t copy to everyone. From Spray-and-Wait we keep tokens, but the source chooses the budget. From PRoPHET we keep encounter history, but age a peer’s estimate before trusting it. Our novelty is the combination: all four decisions made jointly, from local information only.

Notes:

- Read the right-hand column; the left is context.
- If asked “are you the first?”: no, and we don’t claim to be.

## 7. Our Contribution — Phoenix

**Speaker 2 · 1:00**

Phoenix has four parts, and each can be switched off so we can test it. One, relay estimates: like PRoPHET, but a peer’s score is aged by 0.98 per second and discounted again by how stale its advertisement is, and we forward only to a clearly better peer. Direct delivery is always allowed. Two, the copy budget: the source starts at two tokens, adds a bonus for priority and a tight deadline, subtracts a penalty for congestion, and caps it at eight. Relays only split tokens, so no new copies appear. Three, scheduling: at each contact, messages are ranked by urgency times relay benefit, per byte, plus a small credit for normal messages that keep getting deferred. Four, eviction: when the buffer is full, only a strictly lower-value copy can be pushed out.

Notes:

- Point at each card as you go; don't read the formulas aloud.
- U = urgency, B = relay benefit, Q = credit for deferred normal traffic.
- Staleness time constant is 120 s; buffers are 8,000 B.

## 8. Past Comparisons, and What We Add

**Speaker 2 · 0:30**

Each of these protocols came with its own comparison: Spray-and-Wait and PRoPHET were each tested against Epidemic, with one message class. Krifa et al. compare drop and scheduling policies against other buffer schemes. Each uses its own simulator and load, so their numbers can’t be lined up. What we add: classic and priority-aware methods side by side on identical inputs, the harm to normal traffic measured directly, realistic timing and buffers, and paired confidence intervals.

Notes:

- Keep this one short; it sets up the method slides.

## 9. How We Evaluated

**Speaker 2 · 0:45**

Eight methods: Phoenix against the seven baselines. Six scenarios: five synthetic contact families and a real trace. Twenty paired seeds: for each seed every method sees exactly the same contacts and messages, and we compare the difference, which removes workload luck. Ninety-five percent bootstrap confidence intervals over those paired differences. Everything runs on one engine, and every tunable method got the same tuning effort on seeds one to five, then was frozen before evaluation. The real trace is a high-school contact dataset: the first five-hour school block, 312 students and about ten and a half thousand contacts, with an assumed link rate.

Notes:

- If asked about ablations or the partitioned control: run as checks, not part of the ranking.
- Seeds vary the workload, not the contact pattern.

## 10. Four Metrics We Calculate

**Speaker 2 · 0:30**

Four metrics. On-time ratio per class counts every offered message in the denominator, so dropping hard messages can’t make a policy look good. Bytes per delivery includes control traffic. Normal starved counts normal messages deferred at least five times that still missed their deadline. And a difference only counts as “better” when the paired 95% interval excludes zero. Now [Speaker 3] will show what we found.

Notes:

- Handover to Speaker 3 at the end.
- If asked about delay: delivered-only delay rewards delivering only easy messages.

## 11. Results at a Glance — Phoenix vs 7 Methods

**Speaker 3 · 0:50**

This is the whole result on one slide. Each bar is Phoenix against the seven other methods in one scenario: green means Phoenix is significantly better, grey a tie, red significantly worse. Phoenix is strongest when contact time is the bottleneck: in the hub it beats all seven on normal traffic and six of seven on urgent. Community ferry is also strong. In changing contacts it wins on urgent but loses on normal. Relay corridor is mixed, random communities is behind, and on the real trace it loses to six of seven. Overall, out of 42 match-ups: 23 wins on urgent and 19 on normal. The next slides show where these come from.

Notes:

- Read top to bottom: the green shrinks as contacts get less structured.
- Totals: urgent 23 / 6 / 13, normal 19 / 6 / 17.

## 12. Result 1 — Hub Bottleneck

**Speaker 3 · 0:50**

Our strongest setting: many leaves share short, slow contacts with one hub, so contact time is the bottleneck. Look for the method where both bars are long. It’s Phoenix: the best normal delivery of every policy, 0.61, and urgent 0.59, just 0.04 behind Priority Spray, which drops normal to 0.45. Priority-Epidemic is behind us on urgent and starves normal traffic: 0.10 against our 0.61, with 79% of normal messages starved against our 31%. And Phoenix does it with the fewest bytes per delivery: 3.75 kilobytes, against 11.5 for Utility-Drop.

Notes:

- Orange = urgent, blue = normal.
- If asked: Phoenix beats PRoPHET by +0.39 urgent here, in all 20 seeds.

## 13. Result 2 — More Urgent Traffic

**Speaker 3 · 0:50**

This result answers our research question most directly. We raised the urgent share from 10 to 30 to 50 percent. Phoenix’s normal bars stay level: 0.63, 0.61, 0.61. The priority-first methods give normal traffic away: Priority Spray loses 41 percent of its normal delivery, Priority-Epidemic 68 percent. And their urgent delivery falls too, because the extra urgent messages compete with each other. Phoenix’s urgent delivery only eases from 0.62 to 0.56.

Notes:

- Point at the dark bars staying flat, then at the grey bars falling.

## 14. Result 3 — Community Ferry

**Speaker 3 · 0:35**

Local communities connected by two travelling relays. On the left, Phoenix has the top urgent delivery, 0.97, level with Utility-Drop’s 0.96; the interval crosses zero, so we call that a tie, not a win. On the right is the cost: Phoenix has the shortest bar, 6.6 kilobytes per delivery, less than half of Utility-Drop’s 13.8. Now [Speaker 4] will cover where Phoenix does not win.

Notes:

- Handover to Speaker 4 at the end.
- Normal on-time is a three-way tie at the top: 0.91 / 0.90 / 0.90.

## 15. Where Phoenix Does Not Win

**Speaker 4 · 0:45**

We show these on purpose. Dark is Phoenix, grey is the rival that beats it. Relay corridor: Utility-Drop wins on both classes; Phoenix’s copy budget is too small for paths across four communities. Changing contacts: PRoPHET ties on urgent and is much better on normal, so we dropped our claim of robustness to change. Random communities: Phoenix is too careful with copies when storage is plentiful. The real trace: every method does poorly, Phoenix behaves like Direct, and we haven’t found the root cause yet.

Notes:

- Real trace: even an optimistic upper bound is only 0.16.
- Don’t apologise; state it plainly.

## 16. What the Results Tell Us

**Speaker 4 · 0:35**

Four lessons. One: more copies buy delivery, at a cost. Utility-Drop and Priority-Epidemic beat Phoenix most often, but Utility-Drop pays two to three times the bytes. Two: relay estimates are what make Phoenix work; switch them off and urgent delivery drops by 0.30 to 0.85. Three: capping copies usually saves bytes, though not in the relay corridor. Four: two of our parts, the fairness credit and the joint eviction, made almost no difference, so they need redesigning or removing.

Notes:

- Lesson 4 is an honest negative; say it clearly.

## 17. So Which Is Better?

**Speaker 4 · 0:35**

So which is better? It depends on what is scarce. When contact time is the bottleneck, as in the hub and the ferry, Phoenix is first or second of eight on both classes: use Phoenix. When storage and copies are cheap, Utility-Drop is at or near the top, but at two to three times the bytes. When contacts keep changing, PRoPHET is much better for normal traffic. And on the real school trace, nothing works well.

Notes:

- This is the answer to “which is better”; pause after “it depends on what is scarce”.

## 18. Scoreboard — Who Phoenix Beats

**Speaker 4 · 0:25**

For anyone who wants the detail behind the wins and losses: each cell is Phoenix minus that method, green only when the interval is above zero, red only when it is below. The hub columns are almost all green; reading right, the red grows. Utility-Drop and Priority-Epidemic beat us most often, in seven of twelve cells each.

Notes:

- Don’t read cells; point at the hub column, then sweep right.
- Can be skipped if short on time.

## 19. Limitations and Future Work

**Speaker 4 · 0:35**

Our limits. There is no radio or energy model; control sizes are declared, not measured; relay history starts fresh every run; two comparators are simplified; we have one real trace with an assumed link rate; and the policies run in the simulator, not yet on the live TCP nodes. Next steps follow from our failures: find why Phoenix fails on the real trace, cap the control traffic, try larger copy budgets tuned on fresh seeds, and fix or remove the two parts that didn’t help.

Notes:

- Read the left column quickly; spend the time on the right.

## 20. The Claim We Can Defend

**Speaker 4 · 0:25**

So this is the narrow claim our evidence supports: under contact-capacity pressure, Phoenix keeps normal traffic served as the urgent share grows, with urgent delivery close to the best priority-first method, at lower byte cost. And just as clearly, what we do not claim: a general urgent improvement, robustness to changing contacts, or a benefit on the real trace. We changed the claim to fit the data, not the other way round.

Notes:

- Read the boxed claim slowly, word for word.

## 21. Conclusion

**Speaker 4 · 0:20**

To conclude, three contributions: Phoenix itself, a fair comparison against seven methods on identical inputs, and an honest answer about when it helps and when it doesn’t.

Notes:

- Move straight to the Thank-you slide.

## 22. References

**Speaker 4**

(Not spoken. Skip, or leave on screen briefly.)

Notes:

- Leave up only if someone asks for sources.

## 23. Thank you

**Speaker 4 · 0:10**

Thank you. We’re happy to take questions.

Notes:

- Likely questions are listed at the end of the script.

## 24. Backup — Normal Starved

**Backup, if asked**

Show only if asked about starvation. Starvation is only a real problem in the hub. There Phoenix has the lowest share of any forwarding method, 0.31, against 0.79 for Priority-Epidemic and 0.75 for Utility-Drop. Elsewhere it is close to zero for everyone. Phoenix’s zero on the real trace isn’t a success: it forwards almost nothing.

Notes:

- Red cells: more than a quarter of normal messages starved.

## 25. Backup — Bytes per Delivery

**Backup, if asked**

Show only if asked about cost. Phoenix is the cheapest forwarding method in the hub, the ferry and random communities. PRoPHET is cheaper in changing contacts and the relay corridor. On the real trace Phoenix is by far the most expensive, 23.6 MB per delivery, because it pays for control traffic and delivers almost nothing.

Notes:

- Direct is a lower bound: it never relays, so its cost is not comparable.
- N/A: no deliveries, so the ratio is undefined.

## 26. Backup — Low-Priority On-Time

**Backup, if asked**

Show only if asked about the third class. Phoenix protects normal traffic partly at the expense of low-priority traffic. It trails PRoPHET in changing contacts and the relay corridor, and Spray-and-Wait in the hub. In the hub it still beats Priority-Epidemic and Utility-Drop, which deliver almost no low-priority messages.

Notes:

- Honest answer: low priority is where Phoenix gives ground.

## Likely questions

- **Why not just send urgent first?** That’s Priority-Epidemic: in the hub it gets urgent 0.54 but normal only 0.10, with 79% of normal messages starved.
- **Is the improvement significant?** Only where the paired 95% interval excludes zero; for example, hub vs PRoPHET is +0.39 urgent, better in all 20 seeds.
- **Why does Utility-Drop beat you sometimes?** It replicates without a budget; it wins in relay and random communities but uses 1.8–3.1× the bytes in synthetic scenarios.
- **Why only 20 seeds?** That is our required minimum; seeds vary the workload on a fixed contact pattern, so intervals show workload variation, not new mobility.
- **Is it full RFC 6693 PRoPHET?** No, a basic configured variant; that is listed in our limitations.
- **What went wrong on the real trace?** Every method is poor there (optimistic bound 0.16); Phoenix rarely uses relays, behaves like Direct, and spends a lot on control traffic. We ruled out several single causes; the root cause is still open.
- **Is Phoenix the first priority-aware DTN router?** No. Our claim is the joint, local-only design and a fair comparison, not novelty of the individual ideas.
- **Does it run on real devices?** Not yet: policies run in the simulator; the live TCP nodes still use scripted sends.
