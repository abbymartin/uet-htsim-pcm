# PCM evaluation results

What we found with PCM in htsim: that the implementation behaves correctly
(§1), three case studies of what programmable congestion control makes
possible (§2-§4), and what an algorithm loses when it is a PCM handler and
not built-in code (§5). [pcm-eval.md](pcm-eval.md) describes the scenarios,
metrics and tools.

- **Made on:** 2026-12-02, with `htsim/sim/datacenter/pcm_case_studies.sh`.
  Results are in `pcm_sweep_out/case_studies/` (not in the repository).
- **Code:** the simulator and algorithms of the commit that changed this file
  last (`git log -1 docs/pcm-results.md`).
- **To update:** rerun `./pcm_case_studies.sh` (about 3 hours), then update
  the numbers here. `./pcm_case_studies.sh plots` redraws `docs/figures/`.
- **§5** was made on 2026-12-08 with `./pcm_vs_builtin.py` (about 10 minutes).

Comparisons use PCM algorithms only, with the parameters they ship with
(their defaults), unless a case study tunes them. Defaults: NSCC's are UET's
NSCC values for this network; DCTCP's are Linux's; DCQCN's are the paper's;
Swift's and TIMELY's were set once for this network (their papers' delay
thresholds are above any RTT here). Built-in htsim algorithms appear only in
§1 and §5.

Workloads are measured by job completion time (JCT), except the incasts. In
an incast every algorithm keeps the receiver's link busy, so JCTs differ by
1-2%; what differs is how many packets are retransmitted because a full
switch queue trimmed them. Figures keep incasts and the other workloads apart.

## 1. Verification

- **Exact ports.** PCM `constant`, `dctcp_legacy` and `nscc_legacy` give
  exactly the same output as htsim's built-in `constant`, DCTCP and NSCC with
  their default options (`pcm_exact_match.sh`, part of `ctest`). On the
  evaluation scenarios, the DCTCP and NSCC ports also send exactly the same
  packets (§5.1). Running an algorithm through PCM changes nothing by itself.
- **PCM NSCC** (`nscc.yaml`: a close, not exact, port of htsim's NSCC) is
  within 1.4% of the built-in NSCC's JCT on 8 of the 10 scenarios. It is
  slower on `alltoall_p1` (+5.5%) and `allreduce_butterfly` (+4.6%), with more
  retransmissions, because its largest window is a constant (seeds 1-30,
  §5.4).
- **Rate control.** A flow paced by `constant_rate.yaml` at 9.7 to 99.9 Gbit/s
  finishes within 0.5% of size / rate; spec and native units give the same
  run; flows of a group share one rate (`validate_pcm.txt`).
- **Flow groups** share one window (`pcm_groups_check.sh`), and give each job
  of `mixed` its own algorithm (§4).
- **Cost of an algorithm:** each is one YAML file and a 50-400 line handler;
  none needed a change to the transport.

## 2. Case study A: different workloads, different best algorithm

The six PCM algorithms with their defaults, on every scenario (seeds 1,2,3).

![Best algorithm for each workload](figures/caseA_winners.png)
![Best algorithm for each incast](figures/caseA_winners_incast.png)

- Five of the six algorithms are the best on at least one workload: NSCC on
  3, TIMELY on 2, Swift on 2, BBR on 2, DCTCP on 1. None is best on most.
- The order changes between workloads. DCTCP (Linux's cautious start) is the
  slowest on four JCT workloads, up to 2.25× the best, but the fastest on
  `allreduce_ring_c4`. Swift retransmits the most on every small incast (5.4×
  and 8.2× the fewest) but is the fastest on the ring and butterfly
  allreduces.

![JCT relative to the best algorithm](figures/caseA.png)
![Retransmitted packets relative to the fewest](figures/caseA_incast.png)

## 3. Case study B: one algorithm, tuned for each workload

`pcm_sweep.py` tuned NSCC, Swift and TIMELY for each workload: first one
parameter at a time to find the ones that matter, then 40 random settings of
those, chosen on seeds 1,2,3 and reported on held-out seeds 4-8. DCTCP, Swift
and TIMELY were tuned for the incasts with grid sweeps (reported on seeds
4,5,6).

![JCT change from tuning for each workload](figures/caseB_summary.png)

| Workload | NSCC | Swift | TIMELY |
|---|--:|--:|--:|
| `permutation` | 0% | -3.8% | -10.4% |
| `alltoall_p1` | -13.1% | -4.6% | -3.4% |
| `alltoall_p2` | -10.0% | -10.6% | +3.5% |
| `allreduce_ring` | +0.2% | -0.4% | -6.6% |
| `allreduce_ring_c4` | -5.3% | -6.6% | -5.0% |
| `allreduce_butterfly` | -7.4% | +0.2% | -11.2% |
| `mixed` (`ai` job) | -3.4% | -17.5% | +7.8% |

- Every algorithm gains 5-17% JCT on some workloads, including UET's own
  NSCC (-10% and -13% on the all-to-alls).
- **The best settings point in opposite directions.** Congested workloads
  (the all-to-alls, `allreduce_ring_c4`, `mixed`) want a smaller maximum
  window (0.8 BDP instead of 1.5) for NSCC and Swift; `permutation` and the
  butterfly want a higher delay target (Swift, NSCC) or a higher RTT threshold
  (TIMELY). The setting best over all workloads is worse than the defaults on
  some (NSCC +3-4% on three, TIMELY +26% on `alltoall_p1`).
- **Incasts:** tuning cuts retransmissions by 18-39% (Swift) and 22-35%
  (TIMELY). For DCTCP the defaults are best on the incasts; its setting best
  over all workloads retransmits 29% more on `incast_8`.
- **Noise:** gains below about 5% are within the variation between seeds.
  For TIMELY on `alltoall_p2` and `mixed`, the setting chosen on seeds 1,2,3
  was worse on seeds 4-8 (+3.5%, +7.8%); the table shows these as they are.

![NSCC: default vs. tuned for each workload](figures/caseB_nscc.png)

Per-algorithm figures: `caseB_swift.png`, `caseB_timely.png`, `caseB.png`
(best overall vs. best for the workload), and for the incasts
`caseB_incast.png`, `caseB_swift_incast.png`, `caseB_timely_incast.png`.

## 4. Case study C: an algorithm for each job

`mixed` with every job on PCM NSCC (UET's default), then with other algorithms
for some jobs (`-pcm_ccc`), on seeds 4,5,6. JCT change of each job:

| Configuration | `ai` | `storage` | `bg` |
|---|--:|--:|--:|
| everyone NSCC (baseline) | 1924 µs | 2051 µs | 1228 µs |
| everyone BBR | +4.5% | +6.2% | -12.7% |
| only `ai` on BBR | **-23.9%** | +0.4% | -1.3% |
| only `ai` on DCTCP (alpha starting at 0) | +8.5% | -0.2% | +0.9% |
| only `ai` on Swift | -8.5% | +0.5% | +7.7% |
| only `ai` on TIMELY | +6.6% | +1.0% | +9.5% |
| `ai` and `bg` on BBR | -16.4% | +0.2% | -12.4% |

![JCT change of each job](figures/caseC.png)

- **An algorithm for one job can help it without hurting the others:** BBR
  for `ai` alone makes it 24% faster with `storage` and `bg` unchanged. No
  single algorithm for everyone does that: everyone on BBR makes `ai` slower.
- **It can also move the cost to other jobs:** Swift for `ai` makes it 8.5%
  faster but `bg` 7.7% slower, with nearly twice the retransmissions.
- **The best choice depends on the other jobs:** BBR is best for `ai` when
  the others run NSCC, but `ai` gains less (-16%) when `bg` also runs BBR.
  Choices made one job at a time have to be checked together.

## 5. PCM against built-in code

What does an algorithm lose when it is a PCM handler and not code in the
transport? htsim has built-in versions of NSCC and DCTCP. `nscc_legacy` and
`dctcp_legacy` are PCM ports with the same arithmetic. We compare them with the
built-in versions, and then add one PCM limit at a time to the NSCC port.

- **Made on:** 2026-12-08, with `htsim/sim/datacenter/pcm_vs_builtin.py`
  (about 10 minutes on 128 cores). Results are in
  `pcm_sweep_out/pcm_vs_builtin/report.md` (not in the repository).
- **Runs:** the 10 scenarios, with seeds 1-30 for NSCC and 1-10 for DCTCP.
  Two checks follow: packet traces for seed 1 (§5.1), and 100 new seeds
  (31-130) for the two scenarios with the widest intervals (§5.3).
- **Each value** is the difference from the built-in algorithm in percent, ±
  the half-width of its 95% confidence interval. The interval is calculated
  from the differences between the two runs of each seed. **Bold** means that
  the interval does not include 0. When there is no real difference, about 1
  interval in 20 is bold by chance.
- **The "Built-in" column** is the mean over the seeds and, in parentheses,
  the standard deviation between seeds.
- **Metrics:** retransmitted packets for the incasts and JCT for the other
  scenarios (for `mixed`, the JCT of job `ai`), as in the case studies. A
  second table gives the other of the two metrics.

The results in short:

1. **The same algorithm gives the same result** as a PCM handler and as
   built-in code: the same output in all 400 pairs of runs, and the same
   packets in the 20 pairs for which we compared packet traces (§5.1).
2. **PCM is less expressive.** An exact NSCC port needs three things that the
   spec does not give: native units and two signals. Without them, we measure
   no difference in JCT or in incast retransmissions. For the seven workloads
   that are not incasts, the intervals exclude a slowdown of more than 1.5%
   on five and of more than 3.3% on the other two (§5.2).
3. **The time that a handler call takes has a cost.** It is the only limit in
   this comparison with a measured cost. With the 1.1 µs of the PCM paper,
   incasts retransmit 2% to 15% more packets and three other workloads 6% to
   14% more. JCT does not change: one increase on seeds 1-30 (`alltoall_p1`,
   +4.0% ± 2.9) does not repeat on 100 new seeds (+1.7% ± 1.9). With 11 µs
   and 110 µs, JCT becomes longer too (§5.3).
4. **The PCM NSCC and DCTCP of the evaluation differ from the built-in
   versions because they are different algorithms.** A PCM port with the same
   arithmetic as the built-in code does not have these differences (§5.4).
5. **Not compared:** the limits that NSCC and DCTCP do not reach, such as
   rate steps and state for each packet (§5.5).

### 5.1 The same algorithm gives the same result

| Built-in algorithm | PCM port | Runs | Identical output | Packet traces compared | Identical traces | Trace records |
|---|---|--:|--:|--:|--:|--:|
| NSCC | `nscc_legacy`, native units | 300 | 300 | 10 | 10 | 70795217 |
| DCTCP | `dctcp_legacy`, native units | 100 | 100 | 10 | 10 | 70650845 |

"Identical output" means that the two runs print the same text: each flow
finishes at the same time (htsim prints 6 digits) with the same number of
packets, and the run has the same totals of new packets, retransmitted
packets, ACKs and NACKs. (The comparison ignores the lines and fields that
only one of the two prints.)

A packet trace (`-log traffic`) has a record for each event of each packet at
each queue and link, with its time. For seed 1 of each scenario, we ran the
built-in algorithm and its port again with this trace. All 20 pairs of traces
are identical: about 71 million records for each algorithm.

PCM does not change what the sender does. In these runs a handler call takes
no time; §5.3 adds that time. `nscc_legacy` is the built-in NSCC with its
default options only: it does not follow, for example, `-target_q_delay` and
`-disable_base_rtt_update_on_nack`.

### 5.2 What the spec does not give

The exact NSCC port needs these things:

| The built-in NSCC uses | The spec gives | The exact port uses |
|---|---|---|
| time in picoseconds and sizes in bytes | time in 128 ns and ACK bytes in 256 B, truncated | `-pcm_units native` ([pcm-plan.md](pcm-plan.md) §7 item 13) |
| the size of each NACKed packet | no signal | our signal `uet_rx_nack_vend_htsim_bytes` (§7 item 12) |
| a flag that an ACK is for an RTS (request to send) packet; NSCC does not use the RTT of such an ACK for its base RTT | no signal | our signal `uet_rx_ack_vend_htsim_rts` (§7 item 12) |
| constants that it calculates from the link speed and the RTT of the network, and a starting window from the same values | parameters with fixed values in the YAML file | values for the evaluation network (`-pcm_param` for a different network), and the simulator's starting window (§7 item 19) |

The "spec units and signals" column of the tables in §5.3 is the port without
the first three: times in 128 ns and ACK bytes in 256 B, one full packet
(4150 B) for each NACK, and no special treatment of RTS packets. The three
changes are made together.

- **No difference in the main metric:** all 10 intervals include 0.
- For the incasts, the half-widths are below 1%. For JCT, the top of the
  interval is +1.5% or less on five workloads. `alltoall_p1` and `mixed`
  change more between seeds: their intervals go up to +6.0% and +5.2%.
- **On 100 new seeds** these two workloads give +1.1% ± 2.2 and -2.2% ± 2.2
  (last tables of §5.3): no slowdown, and the intervals go up to +3.3% and
  +0.0%.
- **Retransmissions on the other workloads:** `allreduce_ring_c4` retransmits
  3.5% ± 1.3 fewer packets (JCT: -0.5% ± 1.8), and `mixed` retransmits
  1.3% ± 0.6 fewer on the new seeds. No workload retransmits more.
- **What these runs test.** Each ACK uses the units. The two signals are
  used rarely: data packets are full packets except the last one of a
  message, and the built-in NSCC sends RTS packets in 26 of the 300 runs only
  (48 packets, 47 of them in `allreduce_ring_c4`).
- **What the simulator still gives.** The handler reads the current time at
  each call, and the window and the bytes in flight after each ACK. The spec
  updates the time on timer events only, and these two values when a packet
  is sent only ([pcm-plan.md](pcm-plan.md) §7 items 10 and 11). This is not
  measured.

### 5.3 The time that a handler call takes

Built-in code changes the window as soon as an ACK or a NACK arrives. A PCM
handler runs on a processor of the NIC and takes some time. With
`-pcm_handler_time_ns T`, each call reads the signals at its start, and its
window takes effect T later. One later call serves all ACKs and NACKs that
arrive during a call. T = 1.1 µs is the handler time of the PCM paper (§7.3);
11 µs and 110 µs are 10 and 100 times that. For comparison, the base RTT is
14 µs, and a 100 Gbit/s link sends one packet in 0.33 µs.

| Scenario | Metric | Built-in | spec units and signals | delay 1.1 µs | delay 11 µs | delay 110 µs | spec units and signals + 1.1 µs |
|---|---|--:|--:|--:|--:|--:|--:|
| `incast_8` | retransmitted packets | 422 (±0.6%) | +0.1% ± 0.1 | **+8.3% ± 0.3** | **+92.0% ± 3.7** | **+1412.9% ± 25.5** | **+8.2% ± 0.3** |
| `incast_32` | retransmitted packets | 2062 (±1.6%) | -0.3% ± 0.9 | **+15.3% ± 1.2** | **+92.5% ± 1.6** | **+3101.6% ± 84.9** | **+17.5% ± 1.8** |
| `incast_127` | retransmitted packets | 41392 (±0.3%) | +0.0% ± 0.1 | **+2.2% ± 0.2** | **+11.6% ± 0.2** | **+151.4% ± 0.5** | **+2.1% ± 0.2** |
| `permutation` | JCT (µs) | 212 (±1.3%) | +0.0% ± 0.4 | +0.1% ± 0.3 | -0.1% ± 0.4 | -0.3% ± 0.5 | -0.3% ± 0.4 |
| `alltoall_p1` | JCT (µs) | 1226 (±6.8%) | +1.8% ± 4.2 | **+4.0% ± 2.9** | **+19.0% ± 5.8** | **+46.7% ± 8.9** | **+4.1% ± 3.6** |
| `alltoall_p2` | JCT (µs) | 1007 (±6.2%) | -1.0% ± 2.3 | -1.8% ± 3.1 | **+8.9% ± 2.0** | **+17.7% ± 3.4** | -1.2% ± 2.4 |
| `allreduce_ring` | JCT (µs) | 3285 (±0.7%) | -0.1% ± 0.2 | -0.2% ± 0.3 | -0.2% ± 0.2 | -0.1% ± 0.4 | -0.2% ± 0.3 |
| `allreduce_ring_c4` | JCT (µs) | 3937 (±3.2%) | -0.5% ± 1.8 | +0.9% ± 1.8 | -0.1% ± 1.6 | **+3.4% ± 1.5** | +1.4% ± 2.1 |
| `allreduce_butterfly` | JCT (µs) | 4204 (±3.7%) | +0.1% ± 1.4 | +0.4% ± 1.6 | **-5.3% ± 2.0** | **+21.4% ± 2.4** | +0.1% ± 1.4 |
| `mixed` | JCT (µs) | 1882 (±8.8%) | +1.3% ± 3.9 | -0.3% ± 3.8 | **+11.9% ± 4.1** | **+25.8% ± 4.3** | +2.0% ± 5.0 |

The other metric:

| Scenario | Metric | Built-in | spec units and signals | delay 1.1 µs | delay 11 µs | delay 110 µs | spec units and signals + 1.1 µs |
|---|---|--:|--:|--:|--:|--:|--:|
| `incast_8` | JCT (µs) | 710 (±1.1%) | +0.4% ± 0.6 | +0.2% ± 0.6 | **+5.3% ± 0.9** | **+92.8% ± 4.1** | +0.0% ± 0.6 |
| `incast_32` | JCT (µs) | 2768 (±0.4%) | +0.1% ± 0.2 | +0.0% ± 0.2 | **+0.6% ± 0.2** | **+29.5% ± 0.8** | +0.1% ± 0.2 |
| `incast_127` | JCT (µs) | 11059 (±0.1%) | +0.0% ± 0.1 | +0.0% ± 0.0 | **+0.3% ± 0.0** | **+4.3% ± 0.3** | +0.0% ± 0.0 |
| `permutation` | retransmitted packets, mean | 0.5 | 0.5 | 0.4 | 0.5 | 0.2 | 0.2 |
| `alltoall_p1` | retransmitted packets | 1630 (±29.0%) | -3.5% ± 16.4 | **+13.7% ± 9.7** | **+88.3% ± 19.7** | **+673.8% ± 101.9** | **+18.8% ± 13.1** |
| `alltoall_p2` | retransmitted packets | 5934 (±11.9%) | -1.3% ± 3.3 | +1.7% ± 3.1 | **+27.9% ± 4.1** | **+171.2% ± 16.9** | +3.1% ± 3.3 |
| `allreduce_ring` | retransmitted packets, mean | 7.9 | 7.2 | 8.8 | 7.2 | 9.8 | 8.3 |
| `allreduce_ring_c4` | retransmitted packets | 64865 (±2.4%) | **-3.5% ± 1.3** | +1.1% ± 1.4 | **+15.9% ± 1.7** | **+35.5% ± 1.9** | **-1.8% ± 1.4** |
| `allreduce_butterfly` | retransmitted packets | 5487 (±8.5%) | -1.0% ± 3.0 | **+6.1% ± 3.3** | **+58.4% ± 5.4** | **+386.0% ± 15.7** | **+7.9% ± 3.0** |
| `mixed` | retransmitted packets | 26184 (±3.0%) | -1.0% ± 1.5 | **+6.5% ± 1.8** | **+34.7% ± 1.2** | **+248.1% ± 8.4** | **+5.4% ± 1.8** |

In rows marked "mean", the built-in runs retransmit a mean of fewer than 100
packets. A percentage means little there, so these rows give the mean number
of packets, not a difference.

The check on 100 new seeds (31-130), for the two scenarios with the widest
intervals:

| Scenario | Metric | Built-in | spec units and signals | delay 1.1 µs |
|---|---|--:|--:|--:|
| `alltoall_p1` | JCT (µs) | 1246 (±8.2%) | +1.1% ± 2.2 | +1.7% ± 1.9 |
| `mixed` | JCT (µs) | 1923 (±8.0%) | -2.2% ± 2.2 | -0.8% ± 2.1 |

| Scenario | Metric | Built-in | spec units and signals | delay 1.1 µs |
|---|---|--:|--:|--:|
| `alltoall_p1` | retransmitted packets | 1617 (±33.0%) | +2.9% ± 7.7 | **+13.1% ± 6.1** |
| `mixed` | retransmitted packets | 26054 (±2.7%) | **-1.3% ± 0.6** | **+6.9% ± 0.8** |

- **T = 1.1 µs, retransmissions:** the incasts retransmit 2.2% to 15.3% more
  packets. Three other workloads retransmit 6% to 14% more (`alltoall_p1`,
  `allreduce_butterfly`, `mixed`). The new seeds give the same result:
  +13.1% ± 6.1 for `alltoall_p1` and +6.9% ± 0.8 for `mixed`.
- **T = 1.1 µs, JCT: no change.** The JCT of the incasts does not change
  (half-widths below 0.7%). `alltoall_p1` is 4.0% slower on seeds 1-30
  (interval: +1.1% to +6.9%), but not on the 100 new seeds: +1.7% ± 1.9
  (interval: -0.2% to +3.6%). The intervals of the other six workloads
  include 0, with half-widths of 0.3% to 3.8% (`mixed` on the new seeds:
  -0.8% ± 2.1).
- **T = 11 µs:** `alltoall_p1`, `alltoall_p2` and `mixed` are 9% to 19% slower.
  `allreduce_butterfly` is 5.3% faster, but it retransmits 58% more packets.
  The incasts retransmit 12% to 92% more.
- **T = 110 µs:** four workloads are 18% to 47% slower, `allreduce_ring_c4` is
  3.4% slower, and `incast_8` takes nearly twice as long. On the incasts,
  retransmissions are 2.5 to 32 times those of the built-in NSCC.
- **Retransmissions increase with T** on each workload that has congestion.
  JCT does not always follow: for `allreduce_butterfly` it is +0.4%, -5.3%
  and +21.4% at the three values of T.
- **`permutation` and `allreduce_ring` do not change at any T.** They have
  a mean of fewer than 10 retransmitted packets in a run.
- **Spec units and signals together with 1.1 µs** are close to 1.1 µs alone.
  The two columns differ by 2.4 percentage points at most in the main metric
  (`mixed`) and by 5.2 points at most in the other metric (retransmissions of
  `alltoall_p1`). Compared directly, paired by seed, three differences have
  intervals that do not include 0: +1.9% retransmissions on `incast_32`,
  -0.4% JCT on `permutation` and -2.8% retransmissions on
  `allreduce_ring_c4`.
- **What the cost includes.** A handler time changes two things together.
  The window takes effect T later. And one call serves several ACKs and
  NACKs: at T = 1.1 µs, the handler runs 69% to 96% as many times as with
  T = 0 (`pcm_calls` in `summary.csv`). In such a call the port handles the
  ACKs as one ACK and the NACKs as one NACK: it adds their bytes, one ECN
  mark counts for all of them, and it uses the last RTT. These runs do not
  separate the two effects.
- **What the model does not include.** Each flow has its own handler, so
  the calls of different flows do not wait for each other. The built-in code
  takes no time.

### 5.4 The PCM NSCC and DCTCP of the evaluation

The evaluation uses `nscc.yaml` and `dctcp.yaml`, which are not exact ports.
Against the built-in algorithms:

| Scenario | Metric | Built-in | evaluation's PCM NSCC | exact port, fixed max. window |
|---|---|--:|--:|--:|
| `incast_8` | retransmitted packets | 422 (±0.6%) | **-0.3% ± 0.2** | +0.0% ± 0.0 |
| `incast_32` | retransmitted packets | 2062 (±1.6%) | **+3.7% ± 0.7** | **+4.5% ± 0.7** |
| `incast_127` | retransmitted packets | 41392 (±0.3%) | **+0.8% ± 0.1** | **+1.0% ± 0.2** |
| `permutation` | JCT (µs) | 212 (±1.3%) | -0.4% ± 0.5 | -0.4% ± 0.5 |
| `alltoall_p1` | JCT (µs) | 1226 (±6.8%) | **+5.5% ± 3.7** | **+5.8% ± 3.1** |
| `alltoall_p2` | JCT (µs) | 1007 (±6.2%) | -1.3% ± 2.4 | -0.9% ± 2.4 |
| `allreduce_ring` | JCT (µs) | 3285 (±0.7%) | -0.2% ± 0.3 | -0.2% ± 0.3 |
| `allreduce_ring_c4` | JCT (µs) | 3937 (±3.2%) | +0.9% ± 1.6 | +0.6% ± 1.7 |
| `allreduce_butterfly` | JCT (µs) | 4204 (±3.7%) | **+4.6% ± 1.9** | **+3.3% ± 2.0** |
| `mixed` | JCT (µs) | 1882 (±8.8%) | +0.7% ± 4.6 | +3.4% ± 5.4 |

The other metric:

| Scenario | Metric | Built-in | evaluation's PCM NSCC | exact port, fixed max. window |
|---|---|--:|--:|--:|
| `incast_8` | JCT (µs) | 710 (±1.1%) | +0.0% ± 0.6 | +0.0% ± 0.0 |
| `incast_32` | JCT (µs) | 2768 (±0.4%) | -0.0% ± 0.2 | -0.0% ± 0.2 |
| `incast_127` | JCT (µs) | 11059 (±0.1%) | +0.0% ± 0.0 | +0.1% ± 0.1 |
| `permutation` | retransmitted packets, mean | 0.5 | 0.1 | 0.1 |
| `alltoall_p1` | retransmitted packets | 1630 (±29.0%) | **+42.5% ± 13.1** | **+41.1% ± 13.5** |
| `alltoall_p2` | retransmitted packets | 5934 (±11.9%) | **+9.2% ± 4.1** | **+9.1% ± 3.0** |
| `allreduce_ring` | retransmitted packets, mean | 7.9 | 8.2 | 8.5 |
| `allreduce_ring_c4` | retransmitted packets | 64865 (±2.4%) | +0.4% ± 1.2 | +0.9% ± 1.0 |
| `allreduce_butterfly` | retransmitted packets | 5487 (±8.5%) | **+31.6% ± 3.6** | **+30.3% ± 3.5** |
| `mixed` | retransmitted packets | 26184 (±3.0%) | **+8.4% ± 1.5** | **+7.4% ± 1.2** |

- **PCM NSCC** is 5.5% slower on `alltoall_p1` and 4.6% slower on
  `allreduce_butterfly`, and retransmits 8% to 43% more packets on four
  workloads. On the incasts, the differences are below 4%. The cause is one
  decision of that port: its largest window is a constant. The built-in NSCC
  makes its largest window smaller when it measures a base RTT below the RTT
  of the network. The exact port with only this change (last column)
  reproduces them: compared directly, paired by seed, the two columns show
  no JCT difference on any scenario (all 10 intervals include 0; the widest
  is ±5.0%), and on the incasts PCM NSCC retransmits 0.2% to 0.8% fewer
  packets than that port. The opposite change (`nscc.yaml` with a
  largest window that follows the base RTT) is not tested. This is not a PCM
  limit: the exact port changes its largest window in the same way as the
  built-in NSCC.

| Scenario | Metric | Built-in | evaluation's PCM DCTCP |
|---|---|--:|--:|
| `incast_8` | retransmitted packets | 399 (±0.4%) | **+45.1% ± 0.7** |
| `incast_32` | retransmitted packets | 1906 (±0.1%) | **+76.1% ± 0.2** |
| `incast_127` | retransmitted packets | 41658 (±0.4%) | **+16.0% ± 0.5** |
| `permutation` | JCT (µs) | 237 (±2.9%) | **+84.7% ± 7.2** |
| `alltoall_p1` | JCT (µs) | 1205 (±10.0%) | **+95.1% ± 16.8** |
| `alltoall_p2` | JCT (µs) | 982 (±4.8%) | **+46.6% ± 6.4** |
| `allreduce_ring` | JCT (µs) | 3354 (±0.8%) | **+62.4% ± 6.7** |
| `allreduce_ring_c4` | JCT (µs) | 4076 (±4.2%) | **-6.0% ± 3.3** |
| `allreduce_butterfly` | JCT (µs) | 4559 (±2.7%) | **+12.7% ± 3.8** |
| `mixed` | JCT (µs) | 1825 (±6.1%) | **+8.6% ± 5.3** |

- **PCM DCTCP** is 9% to 95% slower on six workloads and 6% faster on one,
  and retransmits 16% to 76% more packets on the incasts. (On the other
  workloads with 100 or more retransmitted packets, its retransmissions go
  both ways, from 69% fewer to 11 times as many: see `report.md`.) It is a
  different algorithm: Linux's DCTCP. It keeps an estimate of the fraction of
  marked packets (alpha, which starts at 1). In each window of data it
  decreases the window one time at most: to 1 - alpha/2 of its value at the
  first ECN mark, or to half at a NACK. htsim's built-in DCTCP has no alpha:
  it decreases the window by a third of the ACKed bytes for each marked ACK.
  `dctcp_legacy` is the built-in algorithm as a PCM handler, and its output
  is identical (§5.1).

### 5.5 What this does not measure

- **Rate steps of 128 MiB/s** (§6): the built-in algorithms of this transport
  (NSCC, DCTCP and a constant window) all set a window, so there is no
  built-in rate-based algorithm to compare with. §6 gives the effect that the
  case studies show for TIMELY and DCQCN.
- **State for each packet**, which BBR needs (§6): htsim has no built-in BBR.
- **The spec's signal timing** (§5.2): the simulator gives a handler the
  current time, the window and the bytes in flight at each call.
- **The two parts of the handler-time cost** (§5.3): the later window and the
  merged ACKs and NACKs.
- **Handler calls of different flows that wait for the same processor**
  (§5.3).
- Other networks, algorithms other than NSCC and DCTCP, and NSCC options
  other than the defaults.
- A handler time that changes from call to call: T is the same for each call.

## 6. Limits

Of the PCM specification:
- **Coarse units:** time in 128 ns, bytes in 256 B, rates in steps of 128 MiB/s
  (about 1.07 Gbit/s). With many senders the fair rate can be below one step:
  TIMELY and DCQCN cannot rate-limit 127 senders below the receiver's link.
  For NSCC, which sets a window, the units of time and bytes and the two
  missing signals below together make no difference (§5.2).
- **State is per CCC (a flow or a flow group), not per packet:** BBR cannot
  measure its own delivery rate for each packet, so its pacing did not work;
  BBR here sets only a window. (The spec's per-packet cookie is for
  load-balancing algorithms only.)
- **No flag for a fresh RTT sample:** handlers detect new samples with a sum
  accumulator (AGENTS.md).
- **No signal for the size of a NACKed packet, or for the ACK of an RTS
  (request to send) packet:** the exact ports use our vendor signals. For
  NSCC, a handler without them and with spec units shows no difference on
  these workloads, where RTS packets are rare (§5.2).
- **Parameters are constants:** built-in code can calculate its constants
  from the network; a PCM file needs new parameter values for each network.

Of our implementation:
- **Sender-side PCM only:** no receiver-based (credit) algorithms, and UET's
  receiver credits (RCCC) are off in all runs. Receiver-driven algorithms
  would probably do best on incasts.
- **Handlers take no time:** a NIC would add delay to each call
  (`-pcm_handler_time_ns` models it). The case studies do not include it;
  §5.3 measures it for NSCC.
- Triggers cannot be changed at run time, and only one ACK-generation control
  (ACK every packet) is supported.

Of the evaluation: one network (128 hosts, 100 Gbit/s); few seeds in the
case studies, so gains below about 5% are uncertain (§5 uses 30 seeds for
NSCC and 10 for DCTCP, and gives confidence intervals); all jobs start at
time 0.

## 7. How to read the tables

Each value is the mean over the seeds. The table for a scenario is for all of
its flows. `mixed` also has a table for each job (`ai`, `storage`, `bg`). In
each row, the best value is in bold. Each other value has its difference from
the best in percent.
[pcm-eval.md](pcm-eval.md) §2 gives the exact definitions.

Scale: a 100 Gbit/s link sends 1 MB of data in about 85 µs (with headers),
and carries at most about 98 Gbit/s of data. A switch queue holds 174 KB of
data (43 packets of 4150 bytes). A full queue adds about 14 µs of delay, the
same as the base RTT (round-trip time).

| Row | What it means | Better | Scale |
|---|---|---|---|
| unfinished flows | Flows that did not finish before the end of the run. | 0 | Must be 0. Above 0, the other numbers are not complete. |
| FCT p50 | Flow completion time (FCT) in µs of the median flow: half of the flows finish faster. | Smaller | A flow alone sends 1 MB in about 90 µs. When flows share a link fairly, they all finish near the best JCT (below). |
| FCT p99 | FCT of the flow at 99%: only 1% of flows are slower. The "tail". | Smaller | Between FCT p50 and JCT. A large gap to FCT p50 means that some flows got less bandwidth. |
| JCT | Job completion time in µs: from the first start to the last finish. In the collectives, flows start one after another, so it includes every step. | Smaller | At least the best possible job time (below). |
| goodput | Goodput in Gbit/s: data of the job divided by JCT. This is the total of all flows of the job, not the rate of one flow. | Larger | One receiver (incast, `storage`): at most about 98. `permutation`: at most about 12,600 (128 links × 98). |
| Jain fairness | Jain's fairness index over the rate of each flow. | Larger | 1 = all flows get the same rate. 0.99 or more is fair. Compare it only within one table. In the `mixed` table for all flows, it is low because the flow sizes are different. |
| retransmitted | Packets sent again, as a percentage of new packets. | Smaller | 0 is best. 20% = 1 packet in 5 is sent again. Above 100%, there are more resent packets than new packets. |
| trims | Packets that a full switch queue cut to a header (each causes a NACK and a resend). | Smaller | 0 is best. A 1 MB flow has about 257 packets: an 8-to-1 incast of 1 MB has about 2,060 packets, so 400 trims is about 1 in 5. |
| peak queue | Highest occupancy of a switch queue, in KB. | Smaller | At most about 174 for data. 174 means that the queue was full and trimming started. More than 174 is possible: trimmed headers and control packets are in a separate queue that is counted too. |
| mean queue | Mean occupancy of the queue with the highest peak. | Smaller | 0 to about 174. Each 12.5 KB adds 1 µs of delay to each packet that goes through the queue. |
| handler calls / MB | PCM handler calls for each MB of data. Only for PCM algorithms. | Smaller, if the other results stay the same (not marked in bold) | Each call is work for the NIC (network interface card). About 257 means one call for each data packet. |

Best possible job time (JCT): the time to send all data over the busiest
link, at 100 Gbit/s, with no losses. Compare JCT with it: 10% more means 10%
slower than the best.

| Scenario | Busiest link | Best JCT (µs) |
|---|---|--:|
| `incast_8` | 8 MB into the receiver | about 680 |
| `incast_32` | 32 MB into the receiver | about 2,730 |
| `incast_127` | 127 MB into the receiver | about 10,830 |
| `permutation` | 2 MB on each host link | about 170 |
| `alltoall_p1`, `alltoall_p2` | 7.5 MB out of each host | about 640 |
| `allreduce_ring`, `allreduce_ring_c4` | 30 MB out of each host | about 2,560 |
| `allreduce_butterfly` | 30 MB out of each host | about 2,560 |
| `mixed` (all, `storage`) | 23.5 MB into the `storage` receiver | about 2,000 |
| `mixed` (`ai`, `bg`) | up to 11.5 MB into an `ai` host that also gets a `bg` flow | about 980 |

The collectives also wait about one RTT (14 µs) between dependent steps, which
these times leave out.

## 8. Tables (case study A)

Mean over seeds 1,2,3. KB = 1024 bytes. Bold: the best value. (+N%): the difference from the best value. '-': no value for at least one seed.

### incast_8

| metric | better | nscc | dctcp | pcm_dctcp | pcm_nscc | pcm_swift | pcm_timely | pcm_dcqcn | pcm_bbr |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|
| unfinished flows | 0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| FCT p50 (us) | smaller | 664.9 (+12%) | 665.4 (+12%) | 673.8 (+13%) | 647.1 (+8.6%) | 679.9 (+14%) | 631.7 (+6.0%) | 732.9 (+23%) | **596.0** |
| FCT p99 (us) | smaller | 723.2 (+2.2%) | 726.5 (+2.7%) | 723.1 (+2.2%) | **707.6** | 714.7 (+1.0%) | 757.5 (+7.0%) | 788.1 (+11%) | 730.9 (+3.3%) |
| JCT (us) | smaller | 723.2 (+2.2%) | 726.5 (+2.7%) | 723.1 (+2.2%) | **707.6** | 714.7 (+1.0%) | 757.5 (+7.0%) | 788.1 (+11%) | 730.9 (+3.3%) |
| goodput (Gbit/s) | larger | 92.8 (-2.2%) | 92.4 (-2.6%) | 92.8 (-2.1%) | **94.8** | 93.9 (-1.0%) | 88.7 (-6.5%) | 85.3 (-10%) | 91.9 (-3.1%) |
| Jain fairness | larger | **0.997** | 0.995 (-0.2%) | 0.996 (-0.1%) | 0.988 (-0.8%) | **0.997** | 0.925 (-7.2%) | 0.994 (-0.3%) | 0.977 (-2.0%) |
| retransmitted (%) | smaller | 20.61 (+6.2%) | **19.41** | 28.13 (+45%) | 20.41 (+5.2%) | 109.81 (+466%) | 77.68 (+300%) | 69.26 (+257%) | 27.46 (+42%) |
| trims | smaller | 424 (+6.2%) | **399** | 578 (+45%) | 420 (+5.2%) | 2258 (+466%) | 1597 (+300%) | 1424 (+257%) | 565 (+42%) |
| peak queue (KB) | smaller | 174.9 (+0.1%) | 174.9 (+0.1%) | **174.8** | 174.9 (+0.1%) | 174.9 (+0.1%) | 174.9 (+0.1%) | **174.8** | 174.9 (+0.0%) |
| mean queue (KB) | smaller | 127.0 (+123%) | 63.0 (+11%) | **57.0** | 128.7 (+126%) | 136.4 (+139%) | 111.0 (+95%) | 71.3 (+25%) | 123.6 (+117%) |
| handler calls / MB |  | - | - | 242.3 | 302.9 | 539.2 | 412.4 | 340.3 | 296.1 |

### incast_32

| metric | better | nscc | dctcp | pcm_dctcp | pcm_nscc | pcm_swift | pcm_timely | pcm_dcqcn | pcm_bbr |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|
| unfinished flows | 0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| FCT p50 (us) | smaller | 2515.0 (+30%) | 2604.9 (+35%) | 2634.5 (+36%) | 2561.2 (+33%) | 2750.5 (+42%) | **1931.6** | 2676.6 (+39%) | 2043.2 (+5.8%) |
| FCT p99 (us) | smaller | 2769.7 (+0.2%) | 2771.9 (+0.3%) | 2788.0 (+0.9%) | **2762.9** | 2835.2 (+2.6%) | 2926.4 (+5.9%) | 2997.9 (+8.5%) | 2995.6 (+8.4%) |
| JCT (us) | smaller | 2769.7 (+0.2%) | 2771.9 (+0.3%) | 2788.0 (+0.9%) | **2762.9** | 2835.2 (+2.6%) | 2926.4 (+5.9%) | 2997.9 (+8.5%) | 2995.6 (+8.4%) |
| goodput (Gbit/s) | larger | 96.9 (-0.2%) | 96.8 (-0.3%) | 96.3 (-0.9%) | **97.2** | 94.7 (-2.5%) | 91.8 (-5.6%) | 89.5 (-7.8%) | 89.7 (-7.7%) |
| Jain fairness | larger | 0.992 (-0.2%) | **0.995** | 0.990 (-0.5%) | 0.985 (-1.0%) | 0.894 (-10%) | 0.732 (-26%) | 0.980 (-1.4%) | 0.853 (-14%) |
| retransmitted (%) | smaller | 25.13 (+8.4%) | **23.19** | 40.82 (+76%) | 25.90 (+12%) | 213.21 (+819%) | 103.62 (+347%) | 110.99 (+379%) | 68.96 (+197%) |
| trims | smaller | 2066 (+8.4%) | **1907** | 3357 (+76%) | 2130 (+12%) | 17535 (+819%) | 8519 (+347%) | 9128 (+379%) | 5672 (+197%) |
| peak queue (KB) | smaller | 176.2 (+0.1%) | 176.6 (+0.3%) | 176.2 (+0.1%) | 176.6 (+0.3%) | 176.7 (+0.4%) | 176.9 (+0.5%) | **176.1** | **176.1** |
| mean queue (KB) | smaller | 143.3 (+138%) | 91.4 (+52%) | 89.3 (+49%) | 147.0 (+145%) | 150.0 (+149%) | 124.7 (+107%) | **60.1** | 135.1 (+125%) |
| handler calls / MB |  | - | - | 326.6 | 318.8 | 805.0 | 483.8 | 457.6 | 413.7 |

### incast_127

| metric | better | nscc | dctcp | pcm_dctcp | pcm_nscc | pcm_swift | pcm_timely | pcm_dcqcn | pcm_bbr |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|
| unfinished flows | 0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| FCT p50 (us) | smaller | 10893.4 (+17%) | 10873.6 (+16%) | 10910.6 (+17%) | 10884.3 (+16%) | 10075.2 (+7.8%) | **9343.2** | 10759.3 (+15%) | 10822.7 (+16%) |
| FCT p99 (us) | smaller | **11051.3** | 11057.2 (+0.1%) | 11097.1 (+0.4%) | 11051.7 (+0.0%) | 11177.0 (+1.1%) | 11086.9 (+0.3%) | 11485.9 (+3.9%) | 11153.9 (+0.9%) |
| JCT (us) | smaller | 11068.9 (+0.1%) | 11065.0 (+0.1%) | 11109.8 (+0.5%) | **11057.1** | 11186.1 (+1.2%) | 11124.1 (+0.6%) | 11530.3 (+4.3%) | 11192.1 (+1.2%) |
| goodput (Gbit/s) | larger | 96.2 (-0.1%) | 96.3 (-0.1%) | 95.9 (-0.5%) | **96.4** | 95.2 (-1.2%) | 95.8 (-0.6%) | 92.4 (-4.1%) | 95.2 (-1.2%) |
| Jain fairness | larger | 0.979 (-0.7%) | 0.979 (-0.7%) | 0.981 (-0.5%) | 0.978 (-0.8%) | 0.409 (-59%) | 0.532 (-46%) | **0.986** | 0.980 (-0.6%) |
| retransmitted (%) | smaller | 126.82 (+14%) | 127.37 (+15%) | 148.35 (+34%) | 127.78 (+15%) | 206.96 (+86%) | **110.98** | 285.42 (+157%) | 157.04 (+42%) |
| trims | smaller | 41393 (+15%) | 41572 (+15%) | 48420 (+34%) | 41707 (+15%) | 67507 (+87%) | **36148** | 93118 (+158%) | 51255 (+42%) |
| peak queue (KB) | smaller | 325.7 (+6.4%) | 346.5 (+13%) | **306.0** | 345.6 (+13%) | 417.5 (+36%) | 448.2 (+46%) | 353.0 (+15%) | 306.4 (+0.1%) |
| mean queue (KB) | smaller | 169.9 (+8.0%) | 169.6 (+7.8%) | 169.6 (+7.8%) | 170.2 (+8.2%) | 167.7 (+6.6%) | **157.3** | 166.1 (+5.6%) | 169.2 (+7.6%) |
| handler calls / MB |  | - | - | 637.7 | 584.9 | 788.9 | 533.6 | 1195.1 | 659.8 |

### permutation

| metric | better | nscc | dctcp | pcm_dctcp | pcm_nscc | pcm_swift | pcm_timely | pcm_dcqcn | pcm_bbr |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|
| unfinished flows | 0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| FCT p50 (us) | smaller | 201.3 (+2.8%) | 205.6 (+5.0%) | 296.9 (+52%) | 201.3 (+2.9%) | **195.7** | 203.8 (+4.1%) | 229.8 (+17%) | 204.2 (+4.3%) |
| FCT p99 (us) | smaller | 211.3 (+0.9%) | 233.3 (+11%) | 441.8 (+111%) | **209.4** | 211.4 (+1.0%) | 237.4 (+13%) | 277.5 (+33%) | 213.4 (+1.9%) |
| JCT (us) | smaller | 211.9 (+0.7%) | 236.8 (+13%) | 448.7 (+113%) | **210.4** | 212.9 (+1.2%) | 240.5 (+14%) | 285.7 (+36%) | 214.5 (+1.9%) |
| goodput (Gbit/s) | larger | 10136.0 (-0.7%) | 9069.7 (-11%) | 4786.8 (-53%) | **10206.4** | 10086.3 (-1.2%) | 8936.6 (-12%) | 7603.8 (-25%) | 10012.4 (-1.9%) |
| Jain fairness | larger | **0.999** | 0.997 (-0.2%) | 0.948 (-5.2%) | **0.999** | **0.999** | 0.997 (-0.2%) | 0.995 (-0.5%) | **0.999** |
| retransmitted (%) | smaller | **0.00** | **0.00** | **0.00** | **0.00** | **0.00** | **0.00** | **0.00** | **0.00** |
| trims | smaller | **0** | **0** | **0** | **0** | **0** | 1 | **0** | **0** |
| peak queue (KB) | smaller | 145.9 (+44%) | 140.6 (+39%) | 120.3 (+19%) | 156.7 (+55%) | **101.4** | 159.5 (+57%) | 127.0 (+25%) | 147.3 (+45%) |
| mean queue (KB) | smaller | 43.6 (+441%) | 29.9 (+271%) | **8.1** | 51.2 (+536%) | 22.1 (+174%) | 47.2 (+485%) | 23.1 (+187%) | 42.3 (+424%) |
| handler calls / MB |  | - | - | 87.6 | 87.5 | 257.0 | 74.2 | 69.8 | 83.0 |

### alltoall_p1

| metric | better | nscc | dctcp | pcm_dctcp | pcm_nscc | pcm_swift | pcm_timely | pcm_dcqcn | pcm_bbr |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|
| unfinished flows | 0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| FCT p50 (us) | smaller | 62.8 (+1.5%) | 62.6 (+1.2%) | **61.9** | 62.7 (+1.3%) | 62.2 (+0.5%) | 62.7 (+1.3%) | 62.2 (+0.4%) | 62.8 (+1.4%) |
| FCT p99 (us) | smaller | 107.0 (+14%) | **94.0** | 347.1 (+269%) | 115.3 (+23%) | 108.4 (+15%) | 153.5 (+63%) | 97.9 (+4.2%) | 95.5 (+1.6%) |
| JCT (us) | smaller | 1188.2 (+5.4%) | 1137.6 (+0.9%) | 2542.2 (+125%) | 1223.2 (+8.5%) | 1247.1 (+11%) | 1449.1 (+28%) | 1161.1 (+3.0%) | **1127.8** |
| goodput (Gbit/s) | larger | 6789.5 (-5.2%) | 7118.4 (-0.6%) | 3182.4 (-56%) | 6592.3 (-7.9%) | 6465.4 (-9.7%) | 5560.0 (-22%) | 6982.6 (-2.5%) | **7158.3** |
| Jain fairness | larger | 0.989 (-0.2%) | **0.992** | 0.919 (-7.3%) | 0.988 (-0.3%) | 0.991 (-0.0%) | 0.980 (-1.1%) | 0.987 (-0.5%) | 0.991 (-0.0%) |
| retransmitted (%) | smaller | 0.53 (+150%) | **0.21** | 2.87 (+1255%) | 0.69 (+226%) | 0.76 (+258%) | 2.68 (+1167%) | 0.25 (+20%) | 0.36 (+70%) |
| trims | smaller | 1312 (+150%) | **525** | 7111 (+1255%) | 1711 (+226%) | 1881 (+258%) | 6649 (+1167%) | 629 (+20%) | 893 (+70%) |
| peak queue (KB) | smaller | 174.6 (+0.0%) | **174.5** | 174.6 (+0.0%) | 174.6 (+0.0%) | 174.6 (+0.0%) | 175.3 (+0.5%) | **174.5** | 174.6 (+0.0%) |
| mean queue (KB) | smaller | 18.0 (+31%) | 14.6 (+6.6%) | **13.7** | 18.7 (+37%) | 18.7 (+36%) | 19.3 (+41%) | 15.8 (+16%) | 14.3 (+4.5%) |
| handler calls / MB |  | - | - | 103.5 | 83.5 | 260.0 | 91.8 | 102.5 | 80.1 |

### alltoall_p2

| metric | better | nscc | dctcp | pcm_dctcp | pcm_nscc | pcm_swift | pcm_timely | pcm_dcqcn | pcm_bbr |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|
| unfinished flows | 0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| FCT p50 (us) | smaller | 105.2 (+0.4%) | 105.1 (+0.3%) | 115.8 (+11%) | 105.2 (+0.4%) | 104.9 (+0.1%) | 105.1 (+0.3%) | **104.8** | **104.8** |
| FCT p99 (us) | smaller | 170.0 (+18%) | 162.8 (+13%) | 302.8 (+110%) | 171.9 (+19%) | 167.1 (+16%) | **144.2** | 149.7 (+3.8%) | 153.9 (+6.7%) |
| JCT (us) | smaller | 1017.1 (+8.4%) | 979.4 (+4.4%) | 1453.8 (+55%) | 995.2 (+6.0%) | 968.4 (+3.2%) | **938.4** | 1016.9 (+8.4%) | 972.2 (+3.6%) |
| goodput (Gbit/s) | larger | 7921.4 (-7.8%) | 8229.3 (-4.2%) | 5553.5 (-35%) | 8092.3 (-5.8%) | 8322.8 (-3.1%) | **8591.4** | 7921.7 (-7.8%) | 8340.2 (-2.9%) |
| Jain fairness | larger | 0.965 (-0.8%) | 0.964 (-0.8%) | 0.921 (-5.3%) | 0.964 (-0.9%) | 0.967 (-0.5%) | 0.968 (-0.4%) | **0.972** | 0.967 (-0.5%) |
| retransmitted (%) | smaller | 2.52 (+197%) | 1.45 (+71%) | 2.74 (+223%) | 2.69 (+216%) | 2.69 (+216%) | 0.91 (+6.6%) | **0.85** | 1.44 (+70%) |
| trims | smaller | 6247 (+197%) | 3593 (+71%) | 6790 (+223%) | 6658 (+216%) | 6660 (+216%) | 2243 (+6.6%) | **2104** | 3571 (+70%) |
| peak queue (KB) | smaller | 175.7 (+0.4%) | 175.4 (+0.2%) | **175.0** | 175.4 (+0.2%) | 175.8 (+0.4%) | **175.0** | 175.4 (+0.2%) | 175.7 (+0.4%) |
| mean queue (KB) | smaller | 32.1 (+48%) | 36.2 (+67%) | **21.7** | 27.8 (+29%) | 28.9 (+33%) | 29.2 (+35%) | 26.5 (+23%) | 29.8 (+37%) |
| handler calls / MB |  | - | - | 130.0 | 127.1 | 264.9 | 96.6 | 117.9 | 115.1 |

### allreduce_ring

| metric | better | nscc | dctcp | pcm_dctcp | pcm_nscc | pcm_swift | pcm_timely | pcm_dcqcn | pcm_bbr |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|
| unfinished flows | 0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| FCT p50 (us) | smaller | 108.5 (+1.7%) | 108.1 (+1.3%) | 140.0 (+31%) | 108.5 (+1.7%) | **106.7** | 108.5 (+1.7%) | 127.7 (+20%) | 108.5 (+1.7%) |
| FCT p99 (us) | smaller | 117.7 (+4.1%) | 126.2 (+12%) | 316.3 (+180%) | 117.6 (+4.0%) | **113.1** | 193.2 (+71%) | 249.8 (+121%) | 117.3 (+3.7%) |
| JCT (us) | smaller | 3278.5 (+1.2%) | 3349.1 (+3.3%) | 5259.3 (+62%) | 3276.2 (+1.1%) | **3241.0** | 3743.4 (+16%) | 4784.7 (+48%) | 3272.3 (+1.0%) |
| goodput (Gbit/s) | larger | 9825.4 (-1.1%) | 9618.9 (-3.2%) | 6126.8 (-38%) | 9832.3 (-1.1%) | **9939.2** | 8608.4 (-13%) | 6787.3 (-32%) | 9843.8 (-1.0%) |
| Jain fairness | larger | 0.998 (-0.1%) | 0.997 (-0.2%) | 0.926 (-7.3%) | 0.998 (-0.1%) | **0.999** | 0.988 (-1.1%) | 0.959 (-4.0%) | 0.998 (-0.1%) |
| retransmitted (%) | smaller | **0.00** | **0.00** | **0.00** | **0.00** | **0.00** | **0.00** | **0.00** | **0.00** |
| trims | smaller | 11 | 1 | **0** | 7 | **0** | 4 | **0** | 13 |
| peak queue (KB) | smaller | 174.4 (+39%) | 171.6 (+36%) | 135.1 (+7.4%) | 174.4 (+39%) | **125.8** | 174.4 (+39%) | 150.0 (+19%) | 174.4 (+39%) |
| mean queue (KB) | smaller | 16.4 (+229%) | 18.0 (+260%) | **5.0** | 19.2 (+284%) | 15.0 (+199%) | 10.5 (+110%) | 6.0 (+21%) | 17.1 (+241%) |
| handler calls / MB |  | - | - | 70.8 | 81.2 | 257.0 | 72.3 | 119.8 | 81.2 |

### allreduce_ring_c4

| metric | better | nscc | dctcp | pcm_dctcp | pcm_nscc | pcm_swift | pcm_timely | pcm_dcqcn | pcm_bbr |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|
| unfinished flows | 0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| FCT p50 (us) | smaller | 101.3 (+0.7%) | 104.0 (+3.4%) | 102.0 (+1.4%) | **100.6** | 103.9 (+3.3%) | 104.0 (+3.4%) | 104.6 (+4.0%) | 101.4 (+0.8%) |
| FCT p99 (us) | smaller | 348.7 (+26%) | 298.6 (+8.0%) | **276.6** | 341.4 (+23%) | 285.3 (+3.1%) | 339.4 (+23%) | 308.9 (+12%) | 314.1 (+14%) |
| JCT (us) | smaller | 3960.6 (+4.7%) | 3979.7 (+5.2%) | **3781.6** | 4016.3 (+6.2%) | 4193.8 (+11%) | 4301.5 (+14%) | 4052.4 (+7.2%) | 3916.3 (+3.6%) |
| goodput (Gbit/s) | larger | 8142.1 (-4.4%) | 8098.7 (-4.9%) | **8520.4** | 8026.0 (-5.8%) | 7690.2 (-9.7%) | 7494.9 (-12%) | 7958.2 (-6.6%) | 8228.0 (-3.4%) |
| Jain fairness | larger | 0.830 (-1.6%) | 0.817 (-3.1%) | **0.843** | 0.832 (-1.4%) | 0.826 (-2.1%) | 0.809 (-4.1%) | 0.818 (-3.0%) | 0.822 (-2.5%) |
| retransmitted (%) | smaller | 6.56 (+20%) | 7.55 (+39%) | 6.02 (+10%) | 6.58 (+21%) | 7.81 (+43%) | 8.04 (+47%) | 8.00 (+47%) | **5.45** |
| trims | smaller | 65493 (+20%) | 75429 (+39%) | 60074 (+10%) | 65655 (+21%) | 77944 (+43%) | 80225 (+47%) | 79823 (+47%) | **54454** |
| peak queue (KB) | smaller | 176.9 (+0.3%) | 176.5 (+0.0%) | **176.4** | 176.7 (+0.1%) | 176.7 (+0.2%) | 176.7 (+0.2%) | 176.6 (+0.1%) | 176.5 (+0.0%) |
| mean queue (KB) | smaller | 42.5 (+26%) | 35.7 (+5.8%) | 47.7 (+41%) | 36.9 (+9.3%) | 38.4 (+14%) | **33.7** | 45.6 (+35%) | 47.6 (+41%) |
| handler calls / MB |  | - | - | 155.7 | 157.1 | 280.3 | 158.7 | 338.6 | 153.7 |

### allreduce_butterfly

| metric | better | nscc | dctcp | pcm_dctcp | pcm_nscc | pcm_swift | pcm_timely | pcm_dcqcn | pcm_bbr |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|
| unfinished flows | 0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| FCT p50 (us) | smaller | 370.2 (+2.0%) | 383.7 (+5.7%) | 437.3 (+21%) | 372.9 (+2.8%) | **362.8** | 382.0 (+5.3%) | 425.1 (+17%) | 370.4 (+2.1%) |
| FCT p99 (us) | smaller | **967.3** | 1144.6 (+18%) | 1259.2 (+30%) | 1039.6 (+7.5%) | 1009.9 (+4.4%) | 1141.9 (+18%) | 1377.2 (+42%) | 1010.2 (+4.4%) |
| JCT (us) | smaller | **4133.2** | 4578.8 (+11%) | 5126.9 (+24%) | 4332.6 (+4.8%) | 4196.6 (+1.5%) | 4746.4 (+15%) | 5253.1 (+27%) | 4312.3 (+4.3%) |
| goodput (Gbit/s) | larger | **7813.7** | 7040.7 (-9.9%) | 6287.2 (-20%) | 7444.5 (-4.7%) | 7692.9 (-1.5%) | 6811.9 (-13%) | 6135.9 (-21%) | 7488.0 (-4.2%) |
| Jain fairness | larger | **0.957** | 0.931 (-2.7%) | 0.915 (-4.4%) | 0.947 (-1.0%) | 0.953 (-0.4%) | 0.930 (-2.7%) | 0.920 (-3.8%) | **0.957** |
| retransmitted (%) | smaller | 0.56 (+346%) | 0.37 (+190%) | **0.13** | 0.72 (+474%) | 0.78 (+516%) | 2.01 (+1496%) | 0.43 (+242%) | 0.64 (+409%) |
| trims | smaller | 5551 (+346%) | 3610 (+190%) | **1243** | 7134 (+474%) | 7657 (+516%) | 19847 (+1496%) | 4257 (+242%) | 6329 (+409%) |
| peak queue (KB) | smaller | **174.6** | 174.7 (+0.1%) | **174.6** | 174.7 (+0.1%) | 174.7 (+0.1%) | 174.7 (+0.1%) | **174.6** | 174.7 (+0.1%) |
| mean queue (KB) | smaller | 20.4 (+165%) | 14.6 (+89%) | **7.7** | 15.3 (+99%) | 18.1 (+136%) | 24.0 (+212%) | 9.8 (+27%) | 22.6 (+194%) |
| handler calls / MB |  | - | - | 90.5 | 103.6 | 258.8 | 96.8 | 93.2 | 99.1 |

### mixed

| metric | better | nscc | dctcp | pcm_dctcp | pcm_nscc | pcm_swift | pcm_timely | pcm_dcqcn | pcm_bbr |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|
| unfinished flows | 0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| FCT p50 (us) | smaller | 121.4 (+10%) | 113.1 (+2.5%) | 132.8 (+20%) | 119.5 (+8.3%) | 143.4 (+30%) | 145.9 (+32%) | **110.3** | 140.4 (+27%) |
| FCT p99 (us) | smaller | 1841.4 (+12%) | 1926.2 (+18%) | 1936.5 (+18%) | 1871.6 (+14%) | 1993.1 (+22%) | 1708.5 (+4.3%) | 2181.2 (+33%) | **1637.3** |
| JCT (us) | smaller | 2076.1 (+0.4%) | **2067.9** | 2128.1 (+2.9%) | 2068.0 (+0.0%) | 2210.1 (+6.9%) | 2179.7 (+5.4%) | 2453.0 (+19%) | 2293.4 (+11%) |
| goodput (Gbit/s) | larger | 2780.5 (-0.4%) | 2791.0 (-0.0%) | 2715.3 (-2.7%) | **2791.4** | 2626.4 (-5.9%) | 2648.3 (-5.1%) | 2353.8 (-16%) | 2519.1 (-9.8%) |
| Jain fairness | larger | 0.864 (-0.4%) | 0.860 (-1.0%) | 0.834 (-4.0%) | **0.868** | 0.826 (-4.9%) | 0.823 (-5.3%) | 0.862 (-0.8%) | 0.832 (-4.2%) |
| retransmitted (%) | smaller | 15.21 (+86%) | 9.44 (+15%) | **8.19** | 15.92 (+94%) | 42.99 (+425%) | 40.80 (+398%) | 19.86 (+142%) | 20.08 (+145%) |
| trims | smaller | 26955 (+86%) | 16730 (+15%) | **14520** | 28209 (+94%) | 76198 (+425%) | 72310 (+398%) | 35203 (+142%) | 35582 (+145%) |
| peak queue (KB) | smaller | **175.5** | 175.7 (+0.1%) | **175.5** | 175.7 (+0.1%) | 176.2 (+0.4%) | 176.4 (+0.5%) | 175.8 (+0.2%) | 175.7 (+0.1%) |
| mean queue (KB) | smaller | 104.6 (+171%) | 49.2 (+27%) | 64.7 (+68%) | 49.5 (+28%) | 65.7 (+70%) | 51.4 (+33%) | **38.6** | 52.1 (+35%) |
| handler calls / MB |  | - | - | 176.0 | 227.3 | 368.4 | 292.3 | 260.3 | 242.6 |

### mixed, job ai

| metric | better | nscc | dctcp | pcm_dctcp | pcm_nscc | pcm_swift | pcm_timely | pcm_dcqcn | pcm_bbr |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|
| unfinished flows | 0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| FCT p50 (us) | smaller | 117.9 (+8.8%) | 110.2 (+1.7%) | 127.2 (+17%) | 116.4 (+7.4%) | 137.2 (+27%) | 140.0 (+29%) | **108.4** | 133.2 (+23%) |
| FCT p99 (us) | smaller | 494.9 (+17%) | 503.8 (+19%) | 594.8 (+41%) | 483.9 (+15%) | 490.5 (+16%) | 480.8 (+14%) | 426.9 (+1.1%) | **422.0** |
| JCT (us) | smaller | 1934.8 (+8.2%) | **1787.7** | 2017.9 (+13%) | 1895.4 (+6.0%) | 2135.7 (+19%) | 2079.9 (+16%) | 2043.5 (+14%) | 1798.7 (+0.6%) |
| goodput (Gbit/s) | larger | 2105.4 (-8.3%) | 2254.9 (-1.8%) | 2006.7 (-13%) | 2139.8 (-6.8%) | 1904.9 (-17%) | 1941.9 (-15%) | 1971.2 (-14%) | **2295.7** |
| Jain fairness | larger | 0.871 (-1.1%) | 0.873 (-0.9%) | 0.840 (-4.6%) | 0.876 (-0.6%) | 0.830 (-5.8%) | 0.825 (-6.4%) | **0.881** | 0.836 (-5.1%) |

### mixed, job bg

| metric | better | nscc | dctcp | pcm_dctcp | pcm_nscc | pcm_swift | pcm_timely | pcm_dcqcn | pcm_bbr |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|
| unfinished flows | 0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| FCT p50 (us) | smaller | 1068.2 (+43%) | 1394.5 (+87%) | 1273.6 (+71%) | 1096.3 (+47%) | 931.0 (+25%) | 982.9 (+32%) | 1751.3 (+135%) | **745.2** |
| FCT p99 (us) | smaller | 1202.3 (+11%) | 1569.4 (+45%) | 1558.1 (+44%) | 1225.6 (+13%) | 1261.5 (+16%) | 1306.1 (+20%) | 2148.9 (+98%) | **1085.2** |
| JCT (us) | smaller | 1202.3 (+11%) | 1569.4 (+45%) | 1558.1 (+44%) | 1225.6 (+13%) | 1261.5 (+16%) | 1306.1 (+20%) | 2148.9 (+98%) | **1085.2** |
| goodput (Gbit/s) | larger | 1339.6 (-9.8%) | 1026.5 (-31%) | 1034.1 (-30%) | 1314.4 (-11%) | 1277.5 (-14%) | 1233.6 (-17%) | 749.6 (-50%) | **1484.7** |
| Jain fairness | larger | 0.972 (-1.3%) | **0.985** | 0.976 (-0.9%) | 0.975 (-1.0%) | 0.944 (-4.1%) | 0.968 (-1.7%) | 0.949 (-3.6%) | 0.966 (-1.9%) |

### mixed, job storage

| metric | better | nscc | dctcp | pcm_dctcp | pcm_nscc | pcm_swift | pcm_timely | pcm_dcqcn | pcm_bbr |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|
| unfinished flows | 0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| FCT p50 (us) | smaller | 1884.6 (+7.1%) | 1952.4 (+11%) | 1959.3 (+11%) | 1926.0 (+9.4%) | 2009.9 (+14%) | **1760.1** | 2206.9 (+25%) | 1765.6 (+0.3%) |
| FCT p99 (us) | smaller | 2053.2 (+0.2%) | 2067.9 (+0.9%) | 2074.4 (+1.2%) | **2048.8** | 2086.2 (+1.8%) | 2179.7 (+6.4%) | 2453.0 (+20%) | 2285.5 (+12%) |
| JCT (us) | smaller | 2053.2 (+0.2%) | 2067.9 (+0.9%) | 2074.4 (+1.2%) | **2048.8** | 2086.2 (+1.8%) | 2179.7 (+6.4%) | 2453.0 (+20%) | 2285.5 (+12%) |
| goodput (Gbit/s) | larger | 65.4 (-0.2%) | 64.9 (-0.9%) | 64.7 (-1.2%) | **65.5** | 64.3 (-1.8%) | 61.6 (-6.0%) | 54.7 (-16%) | 58.8 (-10%) |
| Jain fairness | larger | 0.993 (-0.4%) | 0.995 (-0.2%) | 0.994 (-0.3%) | 0.993 (-0.4%) | 0.970 (-2.7%) | 0.817 (-18%) | **0.997** | 0.928 (-6.9%) |
