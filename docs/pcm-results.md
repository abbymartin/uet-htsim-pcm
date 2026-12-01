# PCM evaluation results

The current results of the PCM evaluation. [pcm-eval.md](pcm-eval.md) tells
what each scenario and metric is.

- **Made on:** 2026-11-30, with `./pcm_eval.py` (all scenarios; the default
  set of algorithms: built-in `nscc` and `dctcp`, and PCM `pcm_dctcp`,
  `pcm_dctcp_a0`, `pcm_nscc`, `pcm_swift`, `pcm_timely`, `pcm_dcqcn` and
  `pcm_bbr`; seeds 1, 2 and 3).
- **Code:** the simulator and the algorithms of the commit that changed this
  file last (`git log -1 docs/pcm-results.md`).
- **To update:** run `./pcm_eval.py` in `htsim/sim/datacenter/`. Then copy
  `pcm_eval_out/summary.md` into §3, and change the date above.
  Do this after a change to the simulator, an algorithm or a scenario.

## 1. Observations

- All flows finish in all 162 runs. No CCC goes into the ERROR state.
- **`pcm_nscc`** is within 2% of built-in NSCC in JCT in every scenario, with
  about the same trims. It is a close but not exact port (see `nscc.cpp`).
- **`pcm_dctcp`** is DCTCP as in Linux: `alpha` starts at 1.0, so the first
  ECN mark halves the window. The 2 MB permutation flows (about 12 RTTs) never
  grow it back: JCT 449 µs, against 237 µs for built-in DCTCP and 212 µs for
  NSCC. Its mean queue there is only 8 KB, with no trims: it does not fill the
  links. On the incasts and `mixed`, its JCT is within 1% of NSCC.
- **`pcm_dctcp_a0`** is the same algorithm tuned: `alpha` starts at 0
  (`-pcm_param P_ALPHA_INIT=0`). The permutation JCT drops to 215 µs, and the
  `ai` job of `mixed` gets the best JCT of all algorithms (1067 µs, against
  1356 µs for NSCC). The cost is trims: 1.8× `pcm_dctcp`'s in `incast_8`, 1.1×
  in `incast_32`, 2.5× in `mixed`.
- **`pcm_swift`** uses delay thresholds for this network (`swift.yaml`),
  chosen by sweeping them with `pcm_eval.py` and `-pcm_param` on these
  scenarios (seeds 1-3). It asks for an ACK per packet, so each RTT sample is
  for the packet just received, and it paces when its window is below one
  packet. Its JCT is within 2% of NSCC in every scenario but `alltoall`, where
  it is 3% faster. It trims a lot: 5.3× NSCC in `incast_8`, 8.5× in
  `incast_32`, 1.6× in `incast_127`.
- **`pcm_timely`** sets a send rate, as in its paper, with thresholds and an
  increase step for this network (`timely.yaml`), chosen the same way. Its JCT
  is within 6% of NSCC on the incasts and `mixed`, 13% above on the
  permutation. It trims 3.8× NSCC in `incast_8` and 4.1× in `incast_32`, but
  fewer than NSCC in `incast_127` (36,148 against 41,393). In spec units its
  lowest rate is one unit (about 1.07 Gbit/s), so 127 flows at the lowest rate
  still send 136 Gbit/s into one link; NACKs cutting the rate are what keeps
  `incast_127` finishing.
- Both are **unfair in large incasts**: Jain's index is 0.41 (Swift) and 0.53
  (TIMELY) in `incast_127`, against 0.98 for the others; in `incast_32` it is
  0.89 and 0.73. The JCT is good because the receiver's link stays full, but some
  flows get much more than others.
- **`pcm_dcqcn`** sets a send rate, with the paper's parameters (faster
  recovery or a lower starting `alpha` trimmed far more). It is fair (Jain's
  index 0.98 or more everywhere), but the slowest: +35% JCT on the
  permutation, +4% to +9% on the incasts, +13% on `mixed`, with 2.2× to 4.4×
  NSCC's trims on the incasts.
- **`pcm_bbr`** uses only a window. It is close to NSCC on the permutation and
  `incast_127`, +8% on `incast_32` and `mixed`, and +33% on `alltoall`, where
  it has the fewest trims (23) and the smallest queue. Pacing at its bandwidth
  estimate (ACKed bytes per 20 µs) left flows stuck near one packet per RTT in
  the incasts; BBR's pacing needs a per-packet delivery-rate estimate.
- **`alltoall`** separates the algorithms poorly: each sender's own link is the
  bottleneck, and built-in DCTCP, `pcm_dctcp_a0` and a fixed window send
  exactly the same packets ([pcm-eval.md](pcm-eval.md) §3).
- **Mixed:** NSCC and `pcm_nscc` give more to the large `bg` flows (JCT about
  1090 µs); the DCTCPs give more to the `ai` job (`pcm_dctcp_a0` most).
  `pcm_swift`, `pcm_timely`, `pcm_dcqcn` and `pcm_bbr` all leave the `ai` job
  slow (1685 to 2180 µs).
- **Handler load:** the PCM algorithms make 70 to 1195 handler calls for each
  MB. The most is in `incast_127` (up to 4.7 calls for each data packet, for
  DCQCN), because each NACK also causes a call. `pcm_swift` makes about one
  call per data packet even without trims, as it asks for an ACK per packet.

## 2. How to read the tables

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
| JCT | Job completion time in µs: from the first start to the last finish. All flows start at 0, so it is also the FCT of the slowest flow. | Smaller | At least the best possible job time (below). |
| goodput | Goodput in Gbit/s: data of the job divided by JCT. This is the total of all flows of the job, not the rate of one flow. | Larger | One receiver (incast, `storage`): at most about 98. `permutation`, `alltoall`: at most about 12,600 (128 links × 98). |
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
| `permutation` | 2 MB on each host link | about 180 |
| `alltoall` | 7.5 MB into each receiver | about 640 |
| `mixed` (all, `storage`) | 23.5 MB into the `storage` receiver | about 2,000 |
| `mixed` (`ai`, `bg`) | up to 11.5 MB into an `ai` host that also gets a `bg` flow | about 980 |

## 3. Tables

One table for each scenario, and for each job of `mixed`. Each column is an
algorithm.

Mean over seeds 1,2,3. KB = 1024 bytes. Bold: the best value. (+N%): the difference from the best value. '-': no value for at least one seed.

### incast_8

| metric | better | nscc | dctcp | pcm_dctcp | pcm_dctcp_a0 | pcm_nscc | pcm_swift | pcm_timely | pcm_dcqcn | pcm_bbr |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| unfinished flows | 0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| FCT p50 (us) | smaller | 664.9 (+12%) | 665.4 (+12%) | 673.8 (+13%) | 661.9 (+11%) | 647.1 (+8.6%) | 679.9 (+14%) | 631.7 (+6.0%) | 732.9 (+23%) | **596.0** |
| FCT p99 (us) | smaller | 723.2 (+2.2%) | 726.5 (+2.7%) | 723.1 (+2.2%) | 734.4 (+3.8%) | **707.6** | 714.7 (+1.0%) | 757.5 (+7.0%) | 788.1 (+11%) | 730.9 (+3.3%) |
| JCT (us) | smaller | 723.2 (+2.2%) | 726.5 (+2.7%) | 723.1 (+2.2%) | 734.4 (+3.8%) | **707.6** | 714.7 (+1.0%) | 757.5 (+7.0%) | 788.1 (+11%) | 730.9 (+3.3%) |
| goodput (Gbit/s) | larger | 92.8 (-2.2%) | 92.4 (-2.6%) | 92.8 (-2.1%) | 91.4 (-3.6%) | **94.8** | 93.9 (-1.0%) | 88.7 (-6.5%) | 85.3 (-10%) | 91.9 (-3.1%) |
| Jain fairness | larger | **0.997** | 0.995 (-0.2%) | 0.996 (-0.1%) | 0.985 (-1.2%) | 0.988 (-0.8%) | **0.997** | 0.925 (-7.2%) | 0.994 (-0.3%) | 0.977 (-2.0%) |
| retransmitted (%) | smaller | 20.61 (+6.2%) | **19.41** | 28.13 (+45%) | 49.87 (+157%) | 20.41 (+5.2%) | 109.81 (+466%) | 77.68 (+300%) | 69.26 (+257%) | 27.46 (+42%) |
| trims | smaller | 424 (+6.2%) | **399** | 578 (+45%) | 1025 (+157%) | 420 (+5.2%) | 2258 (+466%) | 1597 (+300%) | 1424 (+257%) | 565 (+42%) |
| peak queue (KB) | smaller | 174.9 (+0.1%) | 174.9 (+0.1%) | **174.8** | 174.9 (+0.1%) | 174.9 (+0.1%) | 174.9 (+0.1%) | 174.9 (+0.1%) | **174.8** | 174.9 (+0.0%) |
| mean queue (KB) | smaller | 127.0 (+123%) | 63.0 (+11%) | **57.0** | 73.2 (+28%) | 128.7 (+126%) | 136.4 (+139%) | 111.0 (+95%) | 71.3 (+25%) | 123.6 (+117%) |
| handler calls / MB |  | - | - | 242.3 | 323.1 | 302.9 | 539.2 | 412.4 | 340.3 | 296.1 |

### incast_32

| metric | better | nscc | dctcp | pcm_dctcp | pcm_dctcp_a0 | pcm_nscc | pcm_swift | pcm_timely | pcm_dcqcn | pcm_bbr |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| unfinished flows | 0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| FCT p50 (us) | smaller | 2515.0 (+30%) | 2604.9 (+35%) | 2634.5 (+36%) | 2649.0 (+37%) | 2561.2 (+33%) | 2750.5 (+42%) | **1931.6** | 2676.6 (+39%) | 2043.2 (+5.8%) |
| FCT p99 (us) | smaller | 2769.7 (+0.2%) | 2771.9 (+0.3%) | 2788.0 (+0.9%) | 2786.7 (+0.9%) | **2762.9** | 2835.2 (+2.6%) | 2926.4 (+5.9%) | 2997.9 (+8.5%) | 2995.6 (+8.4%) |
| JCT (us) | smaller | 2769.7 (+0.2%) | 2771.9 (+0.3%) | 2788.0 (+0.9%) | 2786.7 (+0.9%) | **2762.9** | 2835.2 (+2.6%) | 2926.4 (+5.9%) | 2997.9 (+8.5%) | 2995.6 (+8.4%) |
| goodput (Gbit/s) | larger | 96.9 (-0.2%) | 96.8 (-0.3%) | 96.3 (-0.9%) | 96.3 (-0.9%) | **97.2** | 94.7 (-2.5%) | 91.8 (-5.6%) | 89.5 (-7.8%) | 89.7 (-7.7%) |
| Jain fairness | larger | 0.992 (-0.2%) | **0.995** | 0.990 (-0.5%) | 0.991 (-0.3%) | 0.985 (-1.0%) | 0.894 (-10%) | 0.732 (-26%) | 0.980 (-1.4%) | 0.853 (-14%) |
| retransmitted (%) | smaller | 25.13 (+8.4%) | **23.19** | 40.82 (+76%) | 46.27 (+100%) | 25.90 (+12%) | 213.21 (+819%) | 103.62 (+347%) | 110.99 (+379%) | 68.96 (+197%) |
| trims | smaller | 2066 (+8.4%) | **1907** | 3357 (+76%) | 3805 (+100%) | 2130 (+12%) | 17535 (+819%) | 8519 (+347%) | 9128 (+379%) | 5672 (+197%) |
| peak queue (KB) | smaller | 176.2 (+0.1%) | 176.6 (+0.3%) | 176.2 (+0.1%) | 176.2 (+0.1%) | 176.6 (+0.3%) | 176.7 (+0.4%) | 176.9 (+0.5%) | **176.1** | **176.1** |
| mean queue (KB) | smaller | 143.3 (+138%) | 91.4 (+52%) | 89.3 (+49%) | 93.5 (+55%) | 147.0 (+145%) | 150.0 (+149%) | 124.7 (+107%) | **60.1** | 135.1 (+125%) |
| handler calls / MB |  | - | - | 326.6 | 341.8 | 318.8 | 805.0 | 483.8 | 457.6 | 413.7 |

### incast_127

| metric | better | nscc | dctcp | pcm_dctcp | pcm_dctcp_a0 | pcm_nscc | pcm_swift | pcm_timely | pcm_dcqcn | pcm_bbr |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| unfinished flows | 0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| FCT p50 (us) | smaller | 10893.4 (+17%) | 10873.6 (+16%) | 10910.6 (+17%) | 10903.0 (+17%) | 10884.3 (+16%) | 10075.2 (+7.8%) | **9343.2** | 10759.3 (+15%) | 10822.7 (+16%) |
| FCT p99 (us) | smaller | **11051.3** | 11057.2 (+0.1%) | 11097.1 (+0.4%) | 11116.4 (+0.6%) | 11051.7 (+0.0%) | 11177.0 (+1.1%) | 11086.9 (+0.3%) | 11485.9 (+3.9%) | 11153.9 (+0.9%) |
| JCT (us) | smaller | 11068.9 (+0.1%) | 11065.0 (+0.1%) | 11109.8 (+0.5%) | 11136.3 (+0.7%) | **11057.1** | 11186.1 (+1.2%) | 11124.1 (+0.6%) | 11530.3 (+4.3%) | 11192.1 (+1.2%) |
| goodput (Gbit/s) | larger | 96.2 (-0.1%) | 96.3 (-0.1%) | 95.9 (-0.5%) | 95.7 (-0.7%) | **96.4** | 95.2 (-1.2%) | 95.8 (-0.6%) | 92.4 (-4.1%) | 95.2 (-1.2%) |
| Jain fairness | larger | 0.979 (-0.7%) | 0.979 (-0.7%) | 0.981 (-0.5%) | 0.980 (-0.6%) | 0.978 (-0.8%) | 0.409 (-59%) | 0.532 (-46%) | **0.986** | 0.980 (-0.6%) |
| retransmitted (%) | smaller | 126.82 (+14%) | 127.37 (+15%) | 148.35 (+34%) | 149.08 (+34%) | 127.78 (+15%) | 206.96 (+86%) | **110.98** | 285.42 (+157%) | 157.04 (+42%) |
| trims | smaller | 41393 (+15%) | 41572 (+15%) | 48420 (+34%) | 48656 (+35%) | 41707 (+15%) | 67507 (+87%) | **36148** | 93118 (+158%) | 51255 (+42%) |
| peak queue (KB) | smaller | 325.7 (+6.4%) | 346.5 (+13%) | **306.0** | 306.5 (+0.1%) | 345.6 (+13%) | 417.5 (+36%) | 448.2 (+46%) | 353.0 (+15%) | 306.4 (+0.1%) |
| mean queue (KB) | smaller | 169.9 (+8.0%) | 169.6 (+7.8%) | 169.6 (+7.8%) | 169.3 (+7.7%) | 170.2 (+8.2%) | 167.7 (+6.6%) | **157.3** | 166.1 (+5.6%) | 169.2 (+7.6%) |
| handler calls / MB |  | - | - | 637.7 | 639.5 | 584.9 | 788.9 | 533.6 | 1195.1 | 659.8 |

### permutation

| metric | better | nscc | dctcp | pcm_dctcp | pcm_dctcp_a0 | pcm_nscc | pcm_swift | pcm_timely | pcm_dcqcn | pcm_bbr |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| unfinished flows | 0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| FCT p50 (us) | smaller | 201.3 (+2.8%) | 205.6 (+5.0%) | 296.9 (+52%) | 201.3 (+2.8%) | 201.3 (+2.9%) | **195.7** | 203.8 (+4.1%) | 229.8 (+17%) | 204.2 (+4.3%) |
| FCT p99 (us) | smaller | 211.3 (+0.9%) | 233.3 (+11%) | 441.8 (+111%) | 212.3 (+1.4%) | **209.4** | 211.4 (+1.0%) | 237.4 (+13%) | 277.5 (+33%) | 213.4 (+1.9%) |
| JCT (us) | smaller | 211.9 (+0.7%) | 236.8 (+13%) | 448.7 (+113%) | 214.9 (+2.1%) | **210.4** | 212.9 (+1.2%) | 240.5 (+14%) | 285.7 (+36%) | 214.5 (+1.9%) |
| goodput (Gbit/s) | larger | 10136.0 (-0.7%) | 9069.7 (-11%) | 4786.8 (-53%) | 9996.6 (-2.1%) | **10206.4** | 10086.3 (-1.2%) | 8936.6 (-12%) | 7603.8 (-25%) | 10012.4 (-1.9%) |
| Jain fairness | larger | **0.999** | 0.997 (-0.2%) | 0.948 (-5.2%) | **0.999** | **0.999** | **0.999** | 0.997 (-0.2%) | 0.995 (-0.5%) | **0.999** |
| retransmitted (%) | smaller | **0.00** | **0.00** | **0.00** | **0.00** | **0.00** | **0.00** | **0.00** | **0.00** | **0.00** |
| trims | smaller | **0** | **0** | **0** | **0** | **0** | **0** | 1 | **0** | **0** |
| peak queue (KB) | smaller | 145.9 (+44%) | 140.6 (+39%) | 120.3 (+19%) | 147.3 (+45%) | 156.7 (+55%) | **101.4** | 159.5 (+57%) | 127.0 (+25%) | 147.3 (+45%) |
| mean queue (KB) | smaller | 43.6 (+441%) | 29.9 (+271%) | **8.1** | 44.2 (+448%) | 51.2 (+536%) | 22.1 (+174%) | 47.2 (+485%) | 23.1 (+187%) | 42.3 (+424%) |
| handler calls / MB |  | - | - | 87.6 | 87.2 | 87.5 | 257.0 | 74.2 | 69.8 | 83.0 |

### alltoall

| metric | better | nscc | dctcp | pcm_dctcp | pcm_dctcp_a0 | pcm_nscc | pcm_swift | pcm_timely | pcm_dcqcn | pcm_bbr |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| unfinished flows | 0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| FCT p50 (us) | smaller | 663.0 (+5.3%) | 673.3 (+6.9%) | 670.5 (+6.5%) | 673.3 (+6.9%) | 662.4 (+5.2%) | 667.0 (+5.9%) | 652.9 (+3.7%) | 661.5 (+5.1%) | **629.7** |
| FCT p99 (us) | smaller | 713.4 (+1.1%) | **705.6** | 731.5 (+3.7%) | **705.6** | 716.6 (+1.5%) | 711.3 (+0.8%) | 829.9 (+18%) | 887.9 (+26%) | 912.1 (+29%) |
| JCT (us) | smaller | 753.2 (+6.2%) | **709.0** | 814.4 (+15%) | **709.0** | 768.5 (+8.4%) | 730.8 (+3.1%) | 868.3 (+22%) | 1004.1 (+42%) | 998.6 (+41%) |
| goodput (Gbit/s) | larger | 10693.7 (-5.9%) | **11358.3** | 9892.3 (-13%) | **11358.3** | 10489.1 (-7.7%) | 11020.2 (-3.0%) | 9277.7 (-18%) | 8023.5 (-29%) | 8067.8 (-29%) |
| Jain fairness | larger | 0.999 (-0.1%) | **1.000** | 0.999 (-0.1%) | **1.000** | 0.999 (-0.1%) | 0.998 (-0.2%) | 0.989 (-1.1%) | 0.993 (-0.6%) | 0.986 (-1.3%) |
| retransmitted (%) | smaller | 0.65 (+5307%) | 1.63 (+13327%) | 0.90 (+7311%) | 1.63 (+13327%) | 0.60 (+4880%) | 0.16 (+1232%) | 0.54 (+4371%) | 0.53 (+4294%) | **0.01** |
| trims | smaller | 1620 (+6945%) | 4028 (+17413%) | 2218 (+9542%) | 4028 (+17413%) | 1491 (+6384%) | 400 (+1638%) | 1163 (+4955%) | 1318 (+5632%) | **23** |
| peak queue (KB) | smaller | 176.3 (+1.1%) | 177.1 (+1.5%) | 174.7 (+0.1%) | 177.1 (+1.5%) | 176.0 (+0.9%) | 174.6 (+0.1%) | 176.2 (+1.0%) | 174.6 (+0.1%) | **174.5** |
| mean queue (KB) | smaller | 50.1 (+86%) | 59.4 (+121%) | 62.7 (+133%) | 59.4 (+121%) | 47.9 (+78%) | 48.2 (+80%) | 35.1 (+31%) | 38.6 (+43%) | **26.9** |
| handler calls / MB |  | - | - | 122.4 | 121.8 | 124.5 | 258.4 | 112.2 | 150.5 | 143.6 |

### mixed

| metric | better | nscc | dctcp | pcm_dctcp | pcm_dctcp_a0 | pcm_nscc | pcm_swift | pcm_timely | pcm_dcqcn | pcm_bbr |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| unfinished flows | 0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| FCT p50 (us) | smaller | **672.1** | 700.9 (+4.3%) | 697.3 (+3.8%) | 725.2 (+7.9%) | 680.8 (+1.3%) | 752.3 (+12%) | 759.4 (+13%) | 780.7 (+16%) | 680.5 (+1.2%) |
| FCT p99 (us) | smaller | 1883.9 (+13%) | 1905.5 (+15%) | 1915.3 (+15%) | 1946.8 (+17%) | 1814.3 (+9.3%) | 1988.4 (+20%) | **1659.9** | 1968.9 (+19%) | 1832.3 (+10%) |
| JCT (us) | smaller | 2050.0 (+0.4%) | 2057.2 (+0.8%) | 2058.2 (+0.8%) | 2072.8 (+1.6%) | **2040.9** | 2065.6 (+1.2%) | 2134.8 (+4.6%) | 2311.0 (+13%) | 2210.5 (+8.3%) |
| goodput (Gbit/s) | larger | 2815.4 (-0.4%) | 2805.5 (-0.8%) | 2804.2 (-0.8%) | 2784.4 (-1.5%) | **2827.9** | 2794.1 (-1.2%) | 2703.6 (-4.4%) | 2500.9 (-12%) | 2612.9 (-7.6%) |
| Jain fairness | larger | 0.658 (-12%) | 0.742 (-0.5%) | 0.726 (-2.5%) | 0.727 (-2.5%) | 0.653 (-12%) | 0.579 (-22%) | 0.591 (-21%) | **0.745** | 0.586 (-21%) |
| retransmitted (%) | smaller | 5.08 (+9.5%) | 4.86 (+4.7%) | **4.64** | 11.42 (+146%) | 5.58 (+20%) | 15.18 (+227%) | 22.00 (+374%) | 11.87 (+156%) | 11.34 (+145%) |
| trims | smaller | 9002 (+10%) | 8607 (+5.5%) | **8161** | 20247 (+148%) | 9877 (+21%) | 26904 (+230%) | 38897 (+377%) | 21039 (+158%) | 20102 (+146%) |
| peak queue (KB) | smaller | **175.4** | 177.1 (+1.0%) | 177.1 (+1.0%) | 177.2 (+1.0%) | **175.4** | 176.1 (+0.4%) | 177.1 (+1.0%) | **175.4** | 176.5 (+0.6%) |
| mean queue (KB) | smaller | 140.2 (+978%) | 54.2 (+317%) | **13.0** | 72.9 (+461%) | 138.4 (+964%) | 75.3 (+479%) | 54.0 (+315%) | 63.8 (+391%) | 76.0 (+484%) |
| handler calls / MB |  | - | - | 188.7 | 218.6 | 217.3 | 296.7 | 240.5 | 244.6 | 247.1 |

### mixed, job ai

| metric | better | nscc | dctcp | pcm_dctcp | pcm_dctcp_a0 | pcm_nscc | pcm_swift | pcm_timely | pcm_dcqcn | pcm_bbr |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| unfinished flows | 0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| FCT p50 (us) | smaller | 666.6 (+0.3%) | 699.7 (+5.2%) | 695.1 (+4.6%) | 723.2 (+8.8%) | 671.9 (+1.1%) | 747.6 (+12%) | 751.3 (+13%) | 776.9 (+17%) | **664.9** |
| FCT p99 (us) | smaller | 1147.6 (+34%) | 857.4 (+0.5%) | 1089.7 (+28%) | **853.2** | 1088.2 (+28%) | 1646.4 (+93%) | 1101.4 (+29%) | 1379.9 (+62%) | 1729.4 (+103%) |
| JCT (us) | smaller | 1355.9 (+27%) | 1163.8 (+9.1%) | 1204.5 (+13%) | **1067.2** | 1410.5 (+32%) | 1802.2 (+69%) | 1684.8 (+58%) | 1914.2 (+79%) | 2179.8 (+104%) |
| goodput (Gbit/s) | larger | 2971.6 (-21%) | 3464.7 (-8.2%) | 3343.8 (-11%) | **3774.2** | 2859.9 (-24%) | 2234.2 (-41%) | 2499.2 (-34%) | 2108.4 (-44%) | 1847.5 (-51%) |
| Jain fairness | larger | 0.952 (-4.6%) | **0.998** | 0.996 (-0.2%) | 0.997 (-0.1%) | 0.953 (-4.5%) | 0.976 (-2.2%) | 0.978 (-2.0%) | 0.987 (-1.1%) | 0.941 (-5.7%) |

### mixed, job bg

| metric | better | nscc | dctcp | pcm_dctcp | pcm_dctcp_a0 | pcm_nscc | pcm_swift | pcm_timely | pcm_dcqcn | pcm_bbr |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| unfinished flows | 0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| FCT p50 (us) | smaller | 1061.1 (+9.4%) | 1370.6 (+41%) | 1327.2 (+37%) | 1366.3 (+41%) | 1055.0 (+8.7%) | 1060.9 (+9.3%) | 1074.8 (+11%) | 1490.4 (+54%) | **970.3** |
| FCT p99 (us) | smaller | **1097.3** | 1408.1 (+28%) | 1390.3 (+27%) | 1440.8 (+31%) | 1097.6 (+0.0%) | 1132.0 (+3.2%) | 1218.1 (+11%) | 1647.0 (+50%) | 1192.0 (+8.6%) |
| JCT (us) | smaller | **1097.3** | 1408.1 (+28%) | 1390.3 (+27%) | 1440.8 (+31%) | 1097.6 (+0.0%) | 1132.0 (+3.2%) | 1218.1 (+11%) | 1647.0 (+50%) | 1192.0 (+8.6%) |
| goodput (Gbit/s) | larger | **1467.8** | 1143.8 (-22%) | 1158.9 (-21%) | 1118.0 (-24%) | 1467.4 (-0.0%) | 1422.8 (-3.1%) | 1323.9 (-9.8%) | 978.0 (-33%) | 1352.0 (-7.9%) |
| Jain fairness | larger | **1.000** | 0.995 (-0.4%) | 0.995 (-0.4%) | 0.995 (-0.4%) | 0.999 (-0.0%) | 0.979 (-2.1%) | 0.986 (-1.4%) | 0.996 (-0.4%) | 0.994 (-0.5%) |

### mixed, job storage

| metric | better | nscc | dctcp | pcm_dctcp | pcm_dctcp_a0 | pcm_nscc | pcm_swift | pcm_timely | pcm_dcqcn | pcm_bbr |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| unfinished flows | 0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| FCT p50 (us) | smaller | 1908.9 (+32%) | 1936.9 (+34%) | 1954.5 (+35%) | 1959.7 (+35%) | 1904.0 (+31%) | 2009.1 (+38%) | 1718.7 (+18%) | 2026.1 (+40%) | **1450.9** |
| FCT p99 (us) | smaller | 2050.0 (+0.4%) | 2057.2 (+0.8%) | 2058.2 (+0.8%) | 2072.8 (+1.6%) | **2040.9** | 2065.6 (+1.2%) | 2114.3 (+3.6%) | 2311.0 (+13%) | 2193.4 (+7.5%) |
| JCT (us) | smaller | 2050.0 (+0.4%) | 2057.2 (+0.8%) | 2058.2 (+0.8%) | 2072.8 (+1.6%) | **2040.9** | 2065.6 (+1.2%) | 2114.3 (+3.6%) | 2311.0 (+13%) | 2193.4 (+7.5%) |
| goodput (Gbit/s) | larger | 65.5 (-0.4%) | 65.2 (-0.8%) | 65.2 (-0.8%) | 64.8 (-1.5%) | **65.8** | 65.0 (-1.2%) | 63.5 (-3.4%) | 58.2 (-12%) | 61.3 (-6.9%) |
| Jain fairness | larger | **0.996** | 0.995 (-0.1%) | **0.996** | 0.993 (-0.3%) | 0.992 (-0.4%) | 0.867 (-13%) | 0.832 (-16%) | 0.992 (-0.4%) | 0.937 (-5.9%) |
