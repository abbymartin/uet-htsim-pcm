#!/usr/bin/env python3
"""Measure what PCM costs relative to congestion control built into the transport.

The same algorithm runs as htsim's built-in code and as a PCM handler that is an
exact port of it (nscc_legacy, dctcp_legacy). Then one PCM limit at a time is
added to the NSCC port, and each result is compared with the built-in NSCC:
  exact        the port in native units: must send exactly like the built-in code
  spec_only    the spec's units and signals only: no native units and no
               vendor signal
  delay_*      each handler call takes this long (-pcm_handler_time_ns)
  spec_delay   spec_only and a delay of 1.1 us together
The PCM NSCC and DCTCP that the evaluation uses are not exact ports. They
are compared with the built-in algorithms too:
  eval_nscc    the evaluation's PCM NSCC (nscc.yaml)
  fixed_maxwnd the exact port with one of nscc.yaml's differences: the largest
               window does not follow the base RTT
  eval_dctcp   the evaluation's PCM DCTCP (dctcp.yaml), which is Linux's DCTCP;
               htsim's built-in DCTCP is a simpler algorithm
Two checks follow:
  traces       for one seed of each scenario, the built-in code and its exact
               port run again with a packet trace (-log traffic: each packet
               event with its time), and the traces are compared
  more         the two scenarios with the widest intervals, on 100 new seeds
Results and method: docs/pcm-results.md, "PCM against built-in code".

Runs pcm_eval.py (about 10 minutes on 128 cores; 7 GB of output) and writes to OUT:
  nscc/, dctcp/, more/   the pcm_eval.py outputs
  traces.csv             the comparison of the packet traces
  report.md              the tables, which it also prints

Examples (from htsim/sim/datacenter):
  ./pcm_vs_builtin.py
  ./pcm_vs_builtin.py --set dctcp           # run only the DCTCP set again
  ./pcm_vs_builtin.py --analyze-only        # the tables again, from saved runs
"""

import argparse
import csv
import functools
import hashlib
import math
import os
import re
import shlex
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True
import pcm_eval  # noqa: E402

A = "../pcm/algorithms"
LEGACY = f"-pcm {A}/nscc_legacy.yaml"
SPEC = "-pcm_units spec -pcm_param P_SPEC_ONLY=1"

# name: (htsim_uec options, column heading). The first is the reference.
NSCC = {
    "builtin": ("-sender_cc_algo nscc", "built-in"),
    "exact": (f"{LEGACY} -pcm_units native", "exact port"),
    "spec_only": (f"{LEGACY} {SPEC}", "spec units and signals"),
    "delay_1.1us": (f"{LEGACY} -pcm_units native -pcm_handler_time_ns 1100", "delay 1.1 µs"),
    "delay_11us": (f"{LEGACY} -pcm_units native -pcm_handler_time_ns 11000", "delay 11 µs"),
    "delay_110us": (f"{LEGACY} -pcm_units native -pcm_handler_time_ns 110000", "delay 110 µs"),
    "spec_delay": (f"{LEGACY} {SPEC} -pcm_handler_time_ns 1100", "spec units and signals + 1.1 µs"),
    "eval_nscc": (f"-pcm {A}/nscc.yaml", "evaluation's PCM NSCC"),
    "fixed_maxwnd": (f"{LEGACY} -pcm_units native -pcm_param P_FIXED_MAX_CWND=1",
                     "exact port, fixed max. window"),
}
LIMITS = ["spec_only", "delay_1.1us", "delay_11us", "delay_110us", "spec_delay"]
EVALUATION = ["eval_nscc", "fixed_maxwnd"]
DCTCP = {
    "builtin": ("-sender_cc_algo dctcp", "built-in"),
    "exact": (f"-pcm {A}/dctcp_legacy.yaml -pcm_units native", "exact port"),
    "eval_dctcp": (f"-pcm {A}/dctcp.yaml", "evaluation's PCM DCTCP"),
}

# The check on new seeds: the two scenarios whose intervals are the widest in
# the NSCC set, with the two limits of the main conclusions.
MORE = {k: NSCC[k] for k in ("builtin", "spec_only", "delay_1.1us")}
MORE_SCENARIOS = ["alltoall_p1", "mixed"]
MORE_SEEDS = 100
TRACE_SEED = 1


@functools.lru_cache(maxsize=None)
def t95(df):
    """The two-sided 95% point of Student's t distribution with df degrees of
    freedom: the x for which P(0 < T < x) = 0.475. The probability is
    calculated with Simpson's rule, and x is found by bisection."""
    scale = math.exp(math.lgamma((df + 1) / 2) - math.lgamma(df / 2)) / math.sqrt(df * math.pi)

    def density(x):
        return scale * (1 + x * x / df) ** (-(df + 1) / 2)

    def probability(x, steps=2000):
        h = x / steps
        inner = sum((4 if i % 2 else 2) * density(i * h) for i in range(1, steps))
        return h / 3 * (density(0) + inner + density(x))

    low, high = 1.0, 13.0
    for _ in range(50):
        mid = (low + high) / 2
        if probability(mid) < 0.475:
            low = mid
        else:
            high = mid
    return (low + high) / 2


def run_eval(out, algos, seeds, jobs, scenarios=None):
    cmd = [os.path.join(HERE, "pcm_eval.py"), "--no-queues", "--out", out,
           "--seeds", ",".join(map(str, seeds)), "--jobs", str(jobs)]
    if scenarios:
        cmd += ["--scenarios", ",".join(scenarios)]
    for name, (opts, _) in algos.items():
        cmd += ["--algo", f"{name}={opts}"]
    result = subprocess.run(cmd, stdout=subprocess.PIPE, text=True)
    if result.returncode != 0:
        failed = [line for line in result.stdout.splitlines() if line.startswith("FAILED")]
        sys.exit("\n".join(failed + [f"pcm_eval.py failed for {out}"]))


def load(out):
    """Return {(scenario, algorithm, seed, job): row} with numbers as floats
    (None if empty), and the scenarios and seeds in file order."""
    rows, scenarios, seeds = {}, [], []
    with open(os.path.join(out, "summary.csv"), newline="") as f:
        for r in csv.DictReader(f):
            if r["status"] != "ok":
                sys.exit(f"{out}: {r['scenario']} {r['algorithm']} seed {r['seed']}: {r['status']}")
            seed = int(r["seed"])
            if r["scenario"] not in scenarios:
                scenarios.append(r["scenario"])
            if seed not in seeds:
                seeds.append(seed)
            for k in ("jct_us", "rtx_pkts", "unfinished"):
                r[k] = float(r[k]) if r[k] != "" else None
            rows[(r["scenario"], r["algorithm"], seed, r["job"])] = r
    return rows, scenarios, seeds


def run_digest(out, scenario, algo, seed):
    """A digest of what a run printed, without what only the built-in or only
    the PCM run prints (as normalize() in pcm_exact_match.sh): the command, PCM
    lines and fields, the algorithm choice, the built-in DCTCP's line for each
    ACK, and the built-in NSCC's statistics on finish lines."""
    h = hashlib.sha256()
    path = os.path.join(out, "runs", scenario, algo, f"seed{seed}", "stdout.txt")
    with open(path, "rb") as f:
        for line in f:
            if line.startswith((b"#", b"PCM:", b"sender based algo")) or b" DCTCP start " in line:
                continue
            line = re.sub(rb" (pcm_events|fair_inc) .*$", b"", line.rstrip(b"\n"))
            h.update(line + b"\n")
    return h.hexdigest()


def identical_runs(out, scenarios, seeds):
    """Return (identical, total) for the exact port against the built-in code."""
    same = [run_digest(out, s, "builtin", seed) == run_digest(out, s, "exact", seed)
            for s in scenarios for seed in seeds]
    return sum(same), len(same)


def packet_trace(task):
    """Run one simulation with a packet trace and return the number of trace
    records and a digest of them. The trace (-log traffic) has a record for
    each event of each packet at each queue and link, with its time."""
    scenario, opts = task
    end_us, _ = pcm_eval.SCENARIOS[scenario]
    cmd = ([os.path.join(HERE, "htsim_uec")] + pcm_eval.COMMON
           + pcm_eval.absolute_paths(shlex.split(opts))
           + ["-tm", os.path.join(pcm_eval.MATRICES, scenario + ".cm"), "-end", str(end_us),
              "-seed", str(TRACE_SEED), "-log", "traffic", "-o", "trace.dat"])
    with tempfile.TemporaryDirectory() as run_dir:
        subprocess.run(cmd, cwd=run_dir, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        h, records = hashlib.sha256(), None
        with open(os.path.join(run_dir, "trace.dat"), "rb") as f:
            for line in f:  # the text before the records, which holds the command
                m = re.match(rb"# numrecords=(\d+)", line)
                if m:
                    records = int(m.group(1))
                if line == b"# TRACE\n":
                    break
            else:
                sys.exit(f"no packet trace for {scenario} {opts}")
            for block in iter(lambda: f.read(1 << 20), b""):
                h.update(block)
    return records, h.hexdigest()


def run_traces(out, jobs):
    """Compare the packet traces of the built-in code and of its exact port,
    for one seed of each scenario, and write traces.csv."""
    tasks = [(name, scenario, algos[a][0]) for name, algos in (("nscc", NSCC), ("dctcp", DCTCP))
             for scenario in pcm_eval.SCENARIOS for a in ("builtin", "exact")]
    with ThreadPoolExecutor(jobs) as pool:
        traces = list(pool.map(packet_trace, [task[1:] for task in tasks]))
    with open(os.path.join(out, "traces.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["set", "scenario", "seed", "records", "identical"])
        for i in range(0, len(tasks), 2):
            (name, scenario, _), builtin, exact = tasks[i], traces[i], traces[i + 1]
            w.writerow([name, scenario, TRACE_SEED, builtin[0], int(builtin == exact)])


def mean(values):
    return sum(values) / len(values)


def sd(values):
    m = mean(values)
    return math.sqrt(sum((v - m) ** 2 for v in values) / (len(values) - 1))


def difference(ref, var):
    """ref, var: values for the same seeds, in the same order. Return the mean
    difference var - ref and the half-width of its 95% confidence interval,
    both in percent of the mean of ref. The interval is from the differences
    of each seed's pair of runs (a paired t interval)."""
    d = [v - r for r, v in zip(ref, var)]
    half = t95(len(d) - 1) * sd(d) / math.sqrt(len(d))
    return 100 * mean(d) / mean(ref), 100 * half / mean(ref)


def values(rows, scenario, algo, seeds, field, job):
    out = [rows[(scenario, algo, seed, job)][field] for seed in seeds]
    return None if any(v is None for v in out) else out


def metric_table(rows, scenarios, seeds, algos, names, pick, title):
    """One Markdown table: a row for each scenario, with the built-in mean and
    the difference of each variant in `names` (keys of `algos`) from it.
    pick(scenario) gives (field, job, name of the metric). Where the built-in
    runs retransmit fewer than 100 packets, a percentage means little: those
    rows give each variant's mean instead."""
    out = [title, "",
           "| Scenario | Metric | Built-in | " + " | ".join(algos[a][1] for a in names) + " |",
           "|---|---|--:|" + "--:|" * len(names)]
    for s in scenarios:
        field, job, label = pick(s)
        ref = values(rows, s, "builtin", seeds, field, job)
        few = field == "rtx_pkts" and mean(ref) < 100
        cells = []
        for a in names:
            var = values(rows, s, a, seeds, field, job)
            if var is None:
                cells.append("not finished")
            elif few:
                cells.append(f"{mean(var):.1f}")
            else:
                d, half = difference(ref, var)
                cell = f"{d:+.1f}% ± {half:.1f}"
                cells.append(f"**{cell}**" if abs(d) > half else cell)
        ref_cell = (f"{mean(ref):.1f}" if few else
                    f"{mean(ref):.0f} (±{100 * sd(ref) / mean(ref):.1f}%)")
        out.append(f"| `{s}` | {label}{', mean' if few else ''} | {ref_cell} | "
                   + " | ".join(cells) + " |")
    return out


def primary(scenario):
    if scenario.startswith("incast"):
        return "rtx_pkts", "all", "retransmitted packets"
    return "jct_us", "ai" if scenario == "mixed" else "all", "JCT (µs)"


def secondary(scenario):
    if scenario.startswith("incast"):
        return "jct_us", "all", "JCT (µs)"
    return "rtx_pkts", "all", "retransmitted packets"


def report(out):
    sets = {name: load(os.path.join(out, name)) for name in ("nscc", "dctcp", "more")
            if os.path.exists(os.path.join(out, name, "summary.csv"))}
    traces = {}
    if os.path.exists(os.path.join(out, "traces.csv")):
        with open(os.path.join(out, "traces.csv"), newline="") as f:
            for r in csv.DictReader(f):
                traces.setdefault(r["set"], []).append(r)
    lines = ["## Exact ports", "",
             "| Built-in algorithm | PCM port | Runs | Identical output "
             "| Packet traces compared | Identical traces | Trace records |",
             "|---|---|--:|--:|--:|--:|--:|"]
    for label, port, name in (("NSCC", "`nscc_legacy`", "nscc"), ("DCTCP", "`dctcp_legacy`", "dctcp")):
        _, scenarios, seeds = sets[name]
        same, total = identical_runs(os.path.join(out, name), scenarios, seeds)
        t = traces.get(name, [])
        lines.append(f"| {label} | {port}, native units | {total} | {same} | {len(t)} "
                     f"| {sum(int(r['identical']) for r in t)} "
                     f"| {sum(int(r['records']) for r in t)} |")
    lines += ["", f"Packet traces: seed {TRACE_SEED} of each scenario; the records are those of "
              "one of the two runs."]

    def tables(name, algos, names, what):
        rows, scenarios, seeds = sets[name]
        result = []
        for pick, which in ((primary, "main metric of each scenario"), (secondary, "the other metric")):
            title = f"{what}, {which} (seeds {seeds[0]}-{seeds[-1]}):"
            result += [""] + metric_table(rows, scenarios, seeds, algos, names, pick, title)
        return result

    lines += ["", "## Differences from the built-in algorithm", "",
              "Built-in: the mean over the seeds and, in parentheses, the standard "
              "deviation between seeds. Other columns: the difference from the built-in "
              "algorithm ± the half-width of its 95% confidence interval (paired by "
              "seed). Bold: the interval does not include 0. Rows marked 'mean' give "
              "the mean number of packets, not a difference."]
    lines += tables("nscc", NSCC, LIMITS, "PCM limits against the built-in NSCC")
    lines += tables("nscc", NSCC, EVALUATION, "The evaluation's PCM NSCC against the built-in NSCC")
    lines += tables("dctcp", DCTCP, ["eval_dctcp"], "The evaluation's PCM DCTCP against the built-in DCTCP")
    if "more" in sets:
        lines += tables("more", MORE, ["spec_only", "delay_1.1us"],
                        "Check on new seeds, against the built-in NSCC")
    unfinished = sorted({f"{name} {k[0]} {k[1]}" for name, (rows, _, _) in sets.items()
                         for k, r in rows.items() if r["unfinished"]})
    lines += ["", "Runs with unfinished flows: " + (", ".join(unfinished) if unfinished else "none") + "."]
    text = "\n".join(lines) + "\n"
    with open(os.path.join(out, "report.md"), "w") as f:
        f.write(text)
    print(text)


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--out", default=os.path.join(HERE, "pcm_sweep_out", "pcm_vs_builtin"),
                   help="output directory (default: pcm_sweep_out/pcm_vs_builtin)")
    p.add_argument("--seeds", type=int, default=30,
                   help="seeds 1 to this number for NSCC (default 30); the check on "
                        f"new seeds uses the {MORE_SEEDS} seeds after it")
    p.add_argument("--set", choices=("nscc", "dctcp", "traces", "more"),
                   help="run only this part again (default: all)")
    p.add_argument("--jobs", type=int, default=os.cpu_count(), help="parallel runs")
    p.add_argument("--analyze-only", action="store_true",
                   help="make the tables from the runs already in OUT")
    args = p.parse_args()
    if args.seeds < 2:
        p.error("--seeds must be 2 or more")
    if not args.analyze_only:
        os.makedirs(args.out, exist_ok=True)
        if args.set in (None, "nscc"):
            run_eval(os.path.join(args.out, "nscc"), NSCC, range(1, args.seeds + 1), args.jobs)
        if args.set in (None, "dctcp"):
            # The DCTCP differences are large: ten seeds are enough.
            run_eval(os.path.join(args.out, "dctcp"), DCTCP,
                     range(1, min(args.seeds, 10) + 1), args.jobs)
        if args.set in (None, "traces"):
            run_traces(args.out, args.jobs)
        if args.set in (None, "more"):
            run_eval(os.path.join(args.out, "more"), MORE,
                     range(args.seeds + 1, args.seeds + 1 + MORE_SEEDS), args.jobs,
                     MORE_SCENARIOS)
    report(args.out)


if __name__ == "__main__":
    main()
