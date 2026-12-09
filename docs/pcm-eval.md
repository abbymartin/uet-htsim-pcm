# PCM evaluation

This page tells you how to compare congestion-control algorithms on fixed
workloads. Use it for PCM algorithms and for htsim's built-in algorithms.
It covers phase 3 (scenarios) and the first part of phase 4 (metrics) of
[roadmap.md](roadmap.md). The current results are in
[pcm-results.md](pcm-results.md).

## 1. Run it

Build first (see [AGENTS.md](../AGENTS.md)). Then, from `htsim/sim/datacenter/`:

```bash
./pcm_eval.py                                   # all scenarios, 8 algorithms, seeds 1,2,3
./pcm_eval.py --scenarios incast_8,mixed --seeds 1
./pcm_eval.py --algo dctcp='-sender_cc_algo dctcp' \
              --algo pcm_dctcp='-pcm ../pcm/algorithms/dctcp.yaml'
./pcm_eval.py --algo sync='-pcm ../pcm/algorithms/dctcp.yaml' \
              --algo async='-pcm ../pcm/algorithms/dctcp.yaml -pcm_handler_time_ns 1100'
./pcm_eval.py --scenarios mixed --algo \
    split='-pcm ../pcm/algorithms/dctcp.yaml -pcm_ccc bg=../pcm/algorithms/constant.yaml'
```

- Each `--algo NAME=OPTIONS` gives `htsim_uec` options. The first `--algo`
  replaces the default set: `nscc` and `dctcp` (built-in, for comparing the
  PCM ports with them), and the PCM algorithms with their shipped parameters:
  `pcm_dctcp`, `pcm_nscc`, `pcm_swift`, `pcm_timely`, `pcm_dcqcn` and `pcm_bbr`.
- To try other parameter values, add `-pcm_param NAME=VALUE` to an algorithm's
  options, e.g. `--algo t250='-pcm ../pcm/algorithms/timely.yaml -pcm_param P_T_HIGH=250'`.
- Paths in the options are relative to `datacenter/`.
- The script adds `-sender_cc_only`, `-tm`, `-end`, `-seed`, `-o` and the
  queue-logging options. Do not give them in `--algo`.
- The full default set (240 runs) takes about 6 minutes on many cores.
  `--jobs N` sets the number of parallel runs.
- `--no-queues` skips queue logging. Then the `q_*` metrics are empty.

The script writes to `pcm_eval_out/` (or `--out DIR`). It replaces a previous
output there, but it does not delete a directory that it did not make.

| File | Content |
|---|---|
| `summary.csv` | One row for each job of each run: the metrics in §2. |
| `summary.md` | The mean over the seeds: one Markdown table for each scenario and job, with one column for each algorithm. The best value is in bold. Copy it into [pcm-results.md](pcm-results.md). |
| `flows.csv` | One row for each flow of each run: hosts, size, start, finish, FCT. |
| `runs/<scenario>/<algorithm>/seed<N>/stdout.txt` | The `htsim_uec` output. Line 1 is the command. |

The script also prints `summary.md`. A `-` in a table means that at least one
seed has no value. A run fails if `htsim_uec`
fails, or if a CCC goes into the ERROR state. The script prints a line for each
failed run, and then exits with 1.

## 2. Metrics

KB = 1024 bytes and MB = 1024 KB. Times are in µs.

For each row of the results tables, [pcm-results.md](pcm-results.md) §7
tells if larger or smaller is better, and which values to expect.

Each run has a row with job `all`. When the matrix puts flows in PCM flow groups
(`ccc GROUP`), each group is a job and has its own row too. Run totals
(retransmissions to PCM errors in the table) are only on the `all` row.

| Metric (column) | Definition | Why it is important |
|---|---|---|
| Unfinished flows (`unfinished`) | Flows without a finish line at `-end`. | An incorrect handler or the ERROR state can stop a flow. A value above 0 makes the other metrics incomplete. |
| Flow completion time (`fct_mean_us`, `fct_p50_us`, `fct_p99_us`, `fct_max_us`) | Finish time minus start time of each finished flow. Percentiles use the nearest rank. | This is the result that a user sees. The tail shows the worst flows. |
| Job completion time (`jct_us`) | Last finish minus first start in the job. Empty if a flow did not finish. | A collective operation ends only when its slowest flow ends. |
| Goodput (`goodput_gbps`) | Bytes of the job × 8 / JCT, in Gbit/s. This is the total for the job. | It shows how well the job uses the network. For an incast, 100 is the receiver's link rate. |
| Fairness (`jain`) | Jain's index over the throughput (size / FCT) of each finished flow. 1 is equal; 1/n is the worst. | It shows if some flows get less bandwidth. Compare it only within a job: different flow sizes make it lower. |
| Retransmissions (`rtx_pkts`, `rtx_pct`) | Packets sent again, and their percentage of new packets. | Each retransmission uses bandwidth again. |
| Trims (`trims`) | NACKs received. The sink sends a NACK only for a trimmed packet. | It shows how often queues were full. |
| Peak queue (`q_max_bytes`, `q_max_at`) | The highest occupancy of a switch queue, and the name of that queue. | Congestion control must keep queues short. |
| Mean queue (`q_mean_bytes`) | The mean of the samples of the queue with the highest peak, until the last flow finishes (until `-end` if a flow did not finish). | A standing queue adds delay to all flows that use it. |
| Handler calls (`pcm_calls`, `pcm_calls_per_mb`) | PCM handler calls in the run, and calls per MB of data in finished flows. Empty for built-in algorithms. | A NIC must run each call. The count shows the load, not the time for each call. |
| PCM errors (`pcm_errors`) | CCCs in the ERROR state. | An error stops the flows of that CCC. |

Notes:
- `htsim_uec` prints times with 6 significant digits. Above 1000 µs, the
  resolution is 0.1 µs.
- The queue metrics come from `-log tor_downqueue`. This option adds a sampling
  logger to every queue, not only to ToR downlinks. Host NIC queues (names
  starting with `SRC`) are not switch queues, and the script ignores them.
  Logging does not change the results of a run.
- Each sample keeps the highest occupancy since the previous sample. When all
  flows finish before `-end`, a sample comes after the last packet, so the peak
  is exact. The mean uses the occupancy at each sample time.
- The occupancy includes the priority queue (trimmed headers and control
  packets). Thus the peak can be more than the data buffer of the queue
  (178,450 bytes in these scenarios).

## 3. Scenarios

Each scenario models a workload. All use the default fat tree of `htsim_uec`
for 128 hosts: 3 tiers, 4 hosts for each ToR switch, 100 Gbit/s links, no
oversubscription. The base RTT is 14 µs. The starting window is 257 KB (1.5
times the bandwidth-delay product).

| Scenario | Flows | What it models |
|---|---|---|
| `incast_8` | 8 senders, 1 MB each, to one host | Small incast, as in the paper's reaction-delay test (paper §7.3). |
| `incast_32` | 32 senders, 1 MB each, to one host | Medium incast. |
| `incast_127` | All other 127 hosts, 1 MB each, to one host | Very large incast: heavy trimming shows handler errors that small runs do not show. |
| `permutation` | Each host sends 2 MB to one host and receives one flow | Bulk transfer with no shared receiver. The load is in the fabric. |
| `alltoall_p1` | 8 groups of 16 hosts. Each host sends 512 KB to each other host of its group, one flow at a time. | An all-to-all collective as a pairwise exchange. |
| `alltoall_p2` | As `alltoall_p1`, two flows at a time for each host | The same with more overlap between flows. |
| `allreduce_ring` | 8 rings of 16 hosts reduce 16 MB: 30 steps; in each, every host sends 1 MB to the next once it has the previous step's data | Ring allreduce, as in data-parallel training. Latency-bound: little congestion. |
| `allreduce_ring_c4` | As `allreduce_ring`, with the buffer split over 4 rings with different host orders, run at once | Ring allreduce with several channels, as collective libraries do. Congested. |
| `allreduce_butterfly` | 8 groups of 16 hosts; 8 steps exchanging 8, 4, 2, 1, 1, 2, 4, 8 MB with a partner at a growing distance | Recursive halving and doubling allreduce. |
| `mixed` | Job `ai`: as `alltoall_p2` on 64 hosts (4 groups of 16). Job `storage`: 16 hosts send 1 MB each to one `ai` host. Job `bg`: 48 hosts each send 4 MB to a different `ai` host. | An AI job that shares links with storage and background traffic. Each job is a PCM flow group, so each can have its own algorithm (`-pcm_ccc`). |

The collectives chain flows with `send_done_trigger`: a flow starts when the
flow before it has sent all its data and had it acknowledged. (`htsim_uec`'s
sink never fires `recv_done_trigger`.) A collective's JCT therefore includes
every step.

Each scenario was checked to depend on the congestion control: a fixed window
(`constant.yaml`) gives clearly different results from the algorithms. An
earlier all-to-all, with all 15 flows of a host started at once, failed this
check (each host's own link limited it) and was removed.

In each PCM flow group, each pair of hosts has only one flow. Thus each flow
has its own CCC, and the built-in algorithms (which ignore `ccc`) see the same
flows. `pcm_eval_test.py` checks this.

`connection_matrices/pcm/gen_eval_scenarios.py` writes the matrices to
`connection_matrices/pcm/eval/`. Each scenario has a fixed random seed, so the
script always writes the same files. To add a scenario:

1. Add it to `SCENARIOS` in `gen_eval_scenarios.py`, and run the script.
2. Add it to `SCENARIOS` in `pcm_eval.py`, with an end time (about three times
   the slowest run) and a queue sampling period (100 or more samples).
3. Run `ctest`. `pcm_eval_check` makes sure that the matrices agree with the
   generator.

## 4. Tuning parameters (`pcm_sweep.py`)

`pcm_sweep.py` tunes one PCM algorithm's parameters for each scenario. It runs
`pcm_eval.py` with `-pcm_param` values on tuning seeds (1,2,3), picks the best
setting for each scenario and one setting best over all scenarios (the
geometric mean of each scenario's metric relative to the defaults), and then
runs the defaults and the chosen settings on held-out test seeds (4,5,6). The
settings come from one of:

| Option | Settings |
|---|---|
| `--param P=v1,v2,...` (repeatable) | Every combination (a grid). |
| `--param ...` with `--one-at-a-time` | Each value of each parameter, the others at their defaults: shows which parameters matter. |
| `--random N --range P=LOW:HIGH[:log][:int]` | N settings drawn at random (seed `--search-seed`). |

The defaults are always one of the settings. `--screen K` runs every setting on
the first tuning seed, then only the best K for each scenario (and overall) on
all tuning seeds. `--metric [SCENARIO=]METRIC` and `--job SCENARIO=JOB` choose
what to tune for (default: the JCT of all flows).

```bash
./pcm_sweep.py --pcm ../pcm/algorithms/nscc.yaml --random 40 --screen 4 \
    --range P_TARGET_QDELAY=30:250:log:int --range P_MAX_CWND=131463:350568:int \
    --scenarios permutation,alltoall_p2,mixed --job mixed=ai
```

It writes `sweep.md` (defaults vs. best overall vs. best for the scenario, on
the test seeds), `sweep.csv` (every setting's tuning result) and the
`pcm_eval.py` outputs, to `pcm_sweep_out/` (or `--out`).

## 5. Case studies and figures

`pcm_case_studies.sh` runs the case studies of [pcm-results.md](pcm-results.md)
(about 3 hours) into `pcm_sweep_out/case_studies/`, and `pcm_plots.py` draws
their figures into `docs/figures/` (`--slides` for slide versions). Drawing
needs matplotlib, e.g. in a virtual environment at the repository root:
`python3 -m venv .venv && .venv/bin/pip install matplotlib`.
`./pcm_case_studies.sh plots` redraws the figures from saved results.

`pcm_vs_builtin.py` compares PCM with htsim's built-in congestion control
([pcm-results.md](pcm-results.md) §5): exact PCM ports of the built-in NSCC and
DCTCP, then the NSCC port with one PCM limit at a time (spec units, handler
time), and the evaluation's PCM NSCC and DCTCP. It uses 30 seeds for NSCC and
10 for DCTCP. Then it makes two checks: it compares the packet traces of the
exact ports and the built-in code for seed 1, and it runs the two scenarios
with the widest intervals on 100 new seeds. It takes about 10 minutes on 128
cores and writes `report.md` and the `pcm_eval.py` outputs (about 7 GB) to
`pcm_sweep_out/pcm_vs_builtin/`. `--analyze-only` makes the tables again from
saved runs.

## 6. Tests

`pcm_eval_test.py` is part of `ctest` (`pcm_eval_check`, about 4 s). It tests
the metric functions, the scenario matrices, and two short runs: `incast_8`,
and `mixed` with one algorithm for each group. `pcm_sweep_test.py`
(`pcm_sweep_check`) tests how `pcm_sweep.py` makes and chooses settings.
