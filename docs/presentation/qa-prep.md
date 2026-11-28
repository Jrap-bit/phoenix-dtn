# Phoenix: likely questions and answers

Short answers to give out loud, with the numbers behind them. All results are from the final run at
revision `b8c315d`: 20 paired seeds (101–120), 95% bootstrap intervals, 8,000-byte buffers.

## 1. The infrastructure we built

**Q: What exactly did you build?**
A discrete-event DTN simulator in Python, a set of eight routing policies plus four Phoenix
ablations that all run on it, an experiment pipeline that runs paired multi-seed comparisons with
bootstrap confidence intervals, and an offline HTML report. Separately there is a small live node
(TCP framing and SQLite storage) from Milestone 1.

**Q: Why build your own simulator instead of using the ONE or ns-3?**
We needed three things built in and checkable: exact transfer timing, finite buffers with explicit
admission and eviction, and strictly local knowledge where even delivery receipts must travel
through contacts and cost bytes. Owning the engine let us test those rules directly (304 automated
tests) and run every policy under exactly the same assumptions.

**Q: How is a transfer timed?**
Duration = 8 × size / link rate. A transfer starts, completes or aborts as real events. It must
finish inside the contact and before the message expires. Finishing exactly when the contact
closes counts; finishing exactly at expiry does not. A node can forward a message only after
receiving all of it, so no message “teleports” across several hops at one instant.

**Q: What happens if a contact ends mid-transfer?**
The transfer aborts. Transfers are whole-message and not resumable, so the partial data is
discarded and the bits already sent are counted as wasted.

**Q: Can a node send and receive at the same time?**
Each pair of nodes shares one half-duplex link: one transfer at a time, alternating direction.
Different pairs run independently even if they share a node. This is not a radio-interference
model, and we list that as a limitation.

**Q: How do buffers work?**
Each node holds at most 8,000 bytes of payload in the main runs. The receiver decides whether to
accept an offer from its own state. Baselines reject when full and never evict. Phoenix,
Priority-Epidemic and Utility-Drop may evict, but only strictly lower-value copies. Every reject and eviction is
logged with a reason.

**Q: How does a node know what its peer has, or that a message was already delivered?**
At the start of every contact, the two nodes exchange an advertisement: inventory, delivery
receipts, delivery estimates and free buffer space. It is sent over the same link and its bytes are
charged (by default only the changes since their last meeting). Receipts spread only this way, so a
node can waste a transmission before it hears a message was delivered, and we count that.

**Q: Isn’t the control traffic size made up?**
The sizes are declared per field (for example 16 bytes per message ID, 24 per receipt), not
measured on a real wire. They are the same for every policy, so the comparison is fair, but
absolute byte numbers are model numbers. That is in our limitations.

**Q: Do policies see anything they shouldn’t?**
No. A policy sees only its own node’s state and the peer’s last advertisement. It cannot see the
future contact schedule, other nodes’ buffers or the global delivery list. The simulator keeps a
global view only for measurement.

**Q: How do you know the simulator is correct?**
Unit tests for serialization time, contact and expiry boundaries, concurrent transfers, token
conservation, buffers and delayed receipts. In every run there were zero deliveries without a real
path in time. In the partitioned negative control nothing crossed the partition, and every policy
stayed under the optimistic reachability bound of 0.50.

**Q: Is it reproducible?**
Yes. Seeds are deterministic and every run bundle records the configuration, policy parameters,
git revision and dirty flag, input file hashes, and a replay command.

**Q: Does Phoenix run on real devices?**
Not yet. The live TCP and SQLite node exists from Milestone 1, but its forwarding is scripted; the
routing policies run only in the simulator.

## 2. How we ran the simulations

**Q: What does one experiment look like?**
One scenario, one seed, one policy, 900 simulated seconds. Messages are created between 120 s and
650 s, which leaves a warm-up period before and a drain period after. We repeat that for 20 seeds
and every policy.

**Q: What does “paired” mean, and why does it matter?**
For each seed, every policy gets exactly the same contacts and messages. We compare Phoenix and a
rival seed by seed and average the difference. That removes workload luck, which would otherwise
swamp small differences.

**Q: How do you decide that one method is better?**
We bootstrap the 20 per-seed differences 10,000 times for a 95% interval. A method counts as
better only if the interval excludes zero; otherwise it is a tie. We also report how many of the 20
seeds were better, tied or worse.

**Q: Why 20 seeds? Is that enough?**
Twenty is our planned minimum, and the intervals are narrow (typically ±0.02 to ±0.04). In the
synthetic scenarios other than random communities, seeds change the messages but not the contact
pattern, so the intervals measure workload variation, not mobility generalization.

**Q: How were the parameters chosen? Did you tune Phoenix more than the others?**
Equal effort: each tunable method got one parameter with four or five values, tuned on separate
seeds 1–5 and then frozen before the evaluation seeds. The objective was the mean of urgent and
normal on-time ratio. Chosen values: Phoenix credit weight 0.05, Spray-and-Wait 8 tokens, PRoPHET
p_init 0.65, Priority Spray 32 urgent tokens, Utility-Drop urgent weight 2.

**Q: What is the traffic like?**
Three classes in a 2:5:3 mix (low, normal, urgent) with deadlines of 600, 360 and 180 seconds.
Payloads are 256 to 4,096 bytes (at most 1,024 in the hub, so every message can fit one contact).
Each scenario has 80 to 180 messages per seed.

**Q: How do you measure “on time”?**
Delivered before its deadline, divided by all messages offered in that class. Undelivered hard
messages stay in the denominator, so a policy cannot look good by dropping them.

**Q: Why not report delay?**
Average delay over delivered messages rewards a policy that delivers only easy messages. We report
on-time delivery instead.

## 3. The scenarios and what they represent

**Q: What are the scenarios?**
Five synthetic contact patterns, each built to stress one thing, plus a measured trace and a
negative control:

| Scenario | Setup | What it represents |
|---|---|---|
| Hub bottleneck | 16 nodes: 15 leaves visit one hub; 1.5 s contacts at 8 kbit/s (1,500 bytes each) | Contact time is the scarce resource, e.g. a base station or drop point many people pass briefly |
| Community ferry | 12 nodes: two groups of five, two travelling relays | Villages or camps linked by a bus, drone or courier |
| Relay corridor | 20 nodes: four groups of five, slow staggered gateway links | Long multi-hop paths that need contacts in the right time order |
| Changing contacts | 12 nodes: hub, ten leaves, a new relay; at 450 s five leaves switch to the new relay | Mobility that changes, so old encounter history becomes wrong |
| Random communities | 20 nodes in four communities; random meetings (mean 120 s inside, 900 s across), contacts change with the seed | Less structured, human-like movement |
| Real trace | SocioPatterns High School 2013: first 5-hour school block, 312 students, 10,539 contacts | Measured human proximity |
| Partitioned | Two groups of five that never meet | Negative control: nothing should cross |

**Q: Are these realistic?**
The synthetic ones are diagnostic, not measured mobility: each isolates one mechanism. That is why
we added a real contact trace. We don’t claim they represent a real disaster.

**Q: How did you turn the school dataset into a simulation?**
Each 20-second proximity sample becomes a contact, and consecutive samples are merged. Proximity
says nothing about bandwidth, so every contact is assigned 250 kbit/s, which is an assumption.
Because the day is long, message deadlines are scaled up ten times (urgent 30 min, normal 60 min).
The data is CC BY-NC-SA and its hash is recorded.

**Q: What is the partitioned scenario for?**
It is a sanity check. Half the messages must cross a gap no contact ever bridges, so the best any
policy can do is 0.50. All policies stayed at or below that with zero impossible deliveries, which
tells us the engine is not leaking messages.

## 4. Results and how Phoenix performs

**Q: What is the headline result?**
Under contact-capacity pressure, Phoenix keeps normal traffic served as the urgent share grows,
with urgent delivery close to the best priority-first method, at lower byte cost. Out of 42
match-ups (7 methods × 6 scenarios) it wins 23, ties 6 and loses 13 on urgent; on normal it wins
19, ties 6 and loses 17.

**Q: Where does Phoenix do best?**
The hub bottleneck. It has the best normal delivery of all methods (0.61) and urgent 0.59, second
only to Priority Spray (0.63), which drops normal to 0.45. It also has the lowest bytes per delivery
(3.75 kB against 11.5 kB for Utility-Drop). Against PRoPHET it is +0.39 urgent, better in all 20
seeds.

**Q: What happens as urgent traffic increases?**
In the hub, raising the urgent share from 10% to 50%: Phoenix’s normal on-time stays at
0.63 → 0.61 → 0.61. Priority Spray falls from 0.56 to 0.33 (−41%) and Priority-Epidemic from 0.25
to 0.08 (−68%).

**Q: Why not just send urgent first?**
That is what Priority-Epidemic does. In the hub it gets urgent 0.54 but normal only 0.10, with 79%
of normal messages starved, against Phoenix’s 31%.

**Q: Where does Phoenix lose, and why?**
- Relay corridor: Utility-Drop is ahead on both classes (urgent 0.77 vs 0.53). Phoenix’s copy budget
  is too small for paths across four communities.
- Changing contacts: PRoPHET ties on urgent and is much better on normal (0.90 vs 0.66), so we
  dropped the claim that Phoenix is robust to change.
- Random communities: with spare storage, replicating policies reach 0.88 or more urgent, while
  Phoenix stays near 0.65 because it copies conservatively.
- Real trace: every method is poor (see below).

**Q: What went wrong on the real trace?**
Every policy is poor there; even an optimistic upper bound is only 0.16. Phoenix behaves almost
exactly like Direct: about 5 transfers per run, against about 500 for Spray-and-Wait. Nearly all
its relay offers fail on the peer’s advertised estimate for the destination, and its bytes are
almost all control traffic. We ruled out three single causes (time constants, the score floor, the
relay margin); the root cause is still open.

**Q: Which method is best overall, then?**
It depends on what is scarce. When contact time is the bottleneck (hub, ferry), Phoenix is first
or second of eight on both classes. When storage and copies are cheap, Utility-Drop is at or near
the top but costs 2–3× the bytes. When contacts keep changing, PRoPHET is better for normal traffic.

**Q: Why is Utility-Drop so strong?**
It replicates without a copy budget and schedules by utility. It beats Phoenix in 7 of the 12
scenario-class cells, as does Priority-Epidemic, but in the synthetic scenarios it uses 1.8–3.1×
Phoenix’s bytes per delivery.

**Q: Is Phoenix cheaper everywhere?**
No. PRoPHET uses fewer bytes in the relay corridor and changing contacts, and on the real trace
Phoenix costs about 46× more per delivery than Utility-Drop because it delivers so little while
still paying for control traffic.

**Q: Which parts of Phoenix matter?**
From the ablations: relay estimates matter most (switching them off loses 0.30–0.85 urgent on-time
in every synthetic scenario). Adaptive copies help in three of five scenarios (0.12–0.21). The
fairness credit and the joint eviction make almost no difference, so they need redesigning or
removing.

**Q: If the fairness credit doesn’t help, what protects normal traffic?**
Mainly the per-byte scheduling score and the copy limit: Phoenix doesn’t flood urgent copies, so
urgent traffic doesn’t crowd out normal traffic on short contacts.

## 5. The Phoenix design

**Q: What is new about Phoenix?**
Not the individual ingredients. The contribution is deciding forwarding, copies, scheduling and
eviction jointly, from local information only, and evaluating that fairly against close
competitors. We do not claim to be the first priority-aware DTN router.

**Q: How does the relay estimate work?**
Like PRoPHET, each node keeps a delivery estimate per destination, aged by 0.98 per second. A peer’s
advertised estimate is aged the same way and discounted again by exp(−age / 120 s) for staleness.
Phoenix forwards only to a peer that is clearly better than itself. Direct delivery is always
allowed.

**Q: How is the copy budget set?**
At the source: 2 tokens, plus a bonus for priority and a tight deadline, minus a penalty for
congestion, capped at 8. Relays only split existing tokens, so copies are conserved.

**Q: How are messages scheduled at a contact?**
Each message gets a score: urgency × (0.5 + 0.5 × relay benefit), plus a credit for normal messages
that keep getting deferred, divided by the square root of the size in kilobytes. Higher score goes
first.

**Q: What is the difference from PRoPHET or Spray-and-Wait?**
PRoPHET has unlimited copies and no priorities; Phoenix caps copies and ages a peer’s estimate before
trusting it. Spray-and-Wait uses a fixed budget; Phoenix sets it per message from priority, deadline
and congestion.

**Q: How are Comparators A and B different from the papers?**
Both are simplified. A (Priority Spray) uses a fixed per-class token budget. B (Utility-Drop) uses
Krifa et al.’s utility idea, but estimates copy counts only from what the node has seen, and uses
fixed class weights that we added.

## 6. Limitations to state if asked

- No radio interference or energy model; different pairs at one node transmit independently.
- Control-message sizes are declared, not measured.
- Encounter history resets every run; our PRoPHET is a basic variant, not full RFC 6693.
- Comparators A and B are simplified, literature-inspired versions.
- One real trace, with an assumed link rate.
- Policies run in the simulator only, not on the live TCP nodes.
