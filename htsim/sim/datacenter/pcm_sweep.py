#!/usr/bin/env python3
"""Tune a PCM algorithm's parameters for each evaluation scenario.

Runs pcm_eval.py on a grid of -pcm_param values (plus the algorithm's
defaults) with the tuning seeds, picks the best setting for each scenario and
one setting best over all scenarios, then runs the defaults and the chosen
settings again with held-out test seeds. It writes:
  OUT/sweep.md     default vs. best overall vs. best for the scenario, on the
                   test seeds, with the parameter values chosen
  OUT/sweep.csv    the mean metric of every setting on every scenario (tuning)
  OUT/tune/, OUT/test/   the pcm_eval.py outputs
See docs/pcm-eval.md.

Examples (from htsim/sim/datacenter):
  ./pcm_sweep.py --pcm ../pcm/algorithms/timely.yaml \\
                 --param P_T_HIGH=150,170,200 --param P_DELTA=5,10
  ./pcm_sweep.py --pcm ../pcm/algorithms/dctcp.yaml --param P_ALPHA_INIT=0,0.5,1 \\
                 --scenarios incast_32,permutation,mixed --metric incast_32=trims --job mixed=ai
"""

import argparse
import csv
import itertools
import math
import random
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True
import pcm_eval  # noqa: E402

# Metrics that can be tuned for, and whether smaller or larger is better.
DIRECTION = {field: best for _, field, _, best in pcm_eval.TABLE_ROWS if best}


def grid(params):
    """[(name, {param: value})]: the defaults first, then every combination."""
    names = list(params)
    configs = [("default", {})]
    for i, values in enumerate(itertools.product(*params.values()), 1):
        configs.append((f"c{i:03d}", dict(zip(names, values))))
    return configs


def one_at_a_time(params):
    """The defaults, then each value of each parameter with the others at their
    defaults."""
    configs = [("default", {})]
    for name, values in params.items():
        for v in values:
            configs.append((f"c{len(configs):03d}", {name: v}))
    return configs


def draw(ranges, n, seed):
    """The defaults, then `n` settings drawn at random from `ranges`:
    {param: (low, high, log, integer)}."""
    rng = random.Random(seed)
    configs = [("default", {})]
    for i in range(1, n + 1):
        values = {}
        for name, (lo, hi, log, integer) in ranges.items():
            v = math.exp(rng.uniform(math.log(lo), math.log(hi))) if log else rng.uniform(lo, hi)
            values[name] = str(round(v)) if integer else f"{v:.6g}"
        configs.append((f"c{i:03d}", values))
    return configs


def shortlist(score, scenarios, configs, metric_of, k):
    """The defaults, plus the best `k` settings for each scenario and the best `k`
    overall, by `score` (used to screen settings on one seed)."""
    keep = {"default"}
    for s in scenarios:
        d = DIRECTION[metric_of(s)]
        ok = [n for n, _ in configs if score.get((s, n)) is not None]
        ok.sort(key=lambda n: score[(s, n)], reverse=(d == "max"))
        keep.update(ok[:k])
    geo = {}
    for name, _ in configs:
        logs = []
        for s in scenarios:
            v, base = score.get((s, name)), score.get((s, "default"))
            if v is None or not base or v <= 0:
                break
            logs.append(math.log(v / base if DIRECTION[metric_of(s)] == "min" else base / v))
        else:
            geo[name] = sum(logs) / len(logs)
    keep.update(sorted(geo, key=geo.get)[:k])
    return [(n, v) for n, v in configs if n in keep]


def scores(rows, metric_of, job_of):
    """{(scenario, config): mean metric over the seeds}, None if a seed has no
    value or a flow did not finish (such a setting can't be chosen)."""
    acc = {}
    for r in rows:
        s = r["scenario"]
        if r["job"] != job_of(s):
            continue
        all_row = r["job"] == "all"
        v = r[metric_of(s)]
        bad = v in ("", None) or (all_row and r["status"] != "ok") or int(r["unfinished"] or 0)
        acc.setdefault((s, r["algorithm"]), []).append(None if bad else float(v))
    return {k: (None if any(v is None for v in vals) else sum(vals) / len(vals))
            for k, vals in acc.items()}


def better(a, b, direction):
    """a is better than b (None is worse than anything)."""
    if a is None:
        return False
    if b is None:
        return True
    return a < b if direction == "min" else a > b


def choose(score, scenarios, configs, metric_of):
    """(best config per scenario, best config overall). Overall: the smallest
    geometric mean over scenarios of each scenario's metric relative to the
    defaults, inverted for metrics where larger is better."""
    per = {}
    for s in scenarios:
        d = DIRECTION[metric_of(s)]
        best = None
        for name, _ in configs:
            if better(score.get((s, name)), score.get((s, best)) if best else None, d):
                best = name
        per[s] = best
    overall, best_g = None, math.inf
    for name, _ in configs:
        logs = []
        for s in scenarios:
            v, base = score.get((s, name)), score.get((s, "default"))
            if v is None or not base or v <= 0:
                logs = None
                break
            ratio = v / base if DIRECTION[metric_of(s)] == "min" else base / v
            logs.append(math.log(ratio))
        if logs is not None:
            g = math.exp(sum(logs) / len(logs))
            if g < best_g:
                overall, best_g = name, g
    return per, overall


def eval_args(pcm, extra, configs):
    args = []
    for name, values in configs:
        opts = f"-pcm {pcm} {extra}".strip()
        opts += "".join(f" -pcm_param {p}={v}" for p, v in values.items())
        args += ["--algo", f"{name}={opts}"]
    return args


def run_eval(out, scenarios, seeds, algo_args, jobs, queues):
    cmd = [sys.executable, os.path.join(HERE, "pcm_eval.py"), "--out", out,
           "--scenarios", ",".join(scenarios), "--seeds", ",".join(map(str, seeds)),
           *algo_args]
    if jobs:
        cmd += ["--jobs", str(jobs)]
    if not queues:
        cmd.append("--no-queues")
    r = subprocess.run(cmd, stdout=subprocess.DEVNULL)
    with open(os.path.join(out, "summary.csv")) as f:
        rows = list(csv.DictReader(f))
    return rows, r.returncode


def fmt(v):
    return "-" if v is None else (f"{v:.3f}" if abs(v) < 10 else f"{v:.1f}")


def pct(v, base, direction):
    if v is None or not base:
        return ""
    d = (v - base) / base * 100
    return f" ({d:+.1f}%)"


def report(scenarios, configs, per, overall, test, metric_of, job_of, args):
    values = dict(configs)
    params = lambda name: ", ".join(f"{p}={v}" for p, v in values[name].items()) or "defaults"
    lines = [f"# Sweep of {args.pcm}", "",
             f"Tuned on seeds {args.tune_seeds}, reported on seeds {args.test_seeds} "
             f"(means). Best overall: **{overall}** ({params(overall) if overall else '-'}).", "",
             "| scenario | metric | default | best overall | best for scenario | its parameters |",
             "|---|---|--:|--:|--:|---|"]
    for s in scenarios:
        m, d = metric_of(s), DIRECTION[metric_of(s)]
        job = job_of(s)
        label = m + ("" if job == "all" else f" (job {job})")
        base = test.get((s, "default"))
        g = test.get((s, overall)) if overall else None
        b = test.get((s, per[s])) if per[s] else None
        lines.append(f"| {s} | {label} | {fmt(base)} | {fmt(g)}{pct(g, base, d)} | "
                     f"{fmt(b)}{pct(b, base, d)} | {per[s] or '-'}: {params(per[s]) if per[s] else '-'} |")
    lines += ["", "Settings:", ""]
    lines += [f"- {name}: {params(name)}" for name, _ in configs]
    return "\n".join(lines) + "\n"


def parse_params(p, raw):
    params = {}
    for a in raw or []:
        name, sep, vals = a.partition("=")
        if not sep or not re.fullmatch(r"P_[A-Z0-9_]+", name) or name in params or not vals:
            p.error(f"bad or repeated --param {a!r}: use P_NAME=v1,v2,...")
        params[name] = vals.split(",")
    return params


def parse_ranges(p, raw):
    """{param: (low, high, log, integer)} from P_NAME=LOW:HIGH[:log][:int]."""
    ranges = {}
    for a in raw or []:
        name, sep, spec = a.partition("=")
        parts = spec.split(":")
        flags = set(parts[2:])
        try:
            lo, hi = float(parts[0]), float(parts[1])
        except (ValueError, IndexError):
            lo = hi = None
        if (not sep or not re.fullmatch(r"P_[A-Z0-9_]+", name) or name in ranges
                or lo is None or not lo < hi or flags - {"log", "int"}
                or ("log" in flags and lo <= 0)):
            p.error(f"bad or repeated --range {a!r}: use P_NAME=LOW:HIGH[:log][:int]")
        ranges[name] = (lo, hi, "log" in flags, "int" in flags)
    return ranges


def parse_per_scenario(p, raw, scenarios, what, check):
    out = {}
    for a in raw or []:
        s, sep, v = a.rpartition("=")
        if sep and s not in scenarios:
            p.error(f"--{what} {a!r}: unknown scenario {s}")
        if not check(v):
            p.error(f"--{what} {a!r}: bad value {v!r}")
        out[s if sep else None] = v
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--pcm", required=True, help="the algorithm's YAML file")
    p.add_argument("--param", action="append", metavar="P_NAME=v1,v2,...",
                   help="values to try for a parameter; repeatable (all combinations, "
                        "or each alone with --one-at-a-time)")
    p.add_argument("--one-at-a-time", action="store_true",
                   help="vary one --param at a time, the others at their defaults")
    p.add_argument("--range", action="append", metavar="P_NAME=LOW:HIGH[:log][:int]",
                   help="a range to draw from with --random; repeatable")
    p.add_argument("--random", type=int, metavar="N", help="draw N settings from the --range values")
    p.add_argument("--search-seed", type=int, default=1, help="seed for --random (default 1)")
    p.add_argument("--screen", type=int, metavar="K",
                   help="run every setting on the first tuning seed, then only the best K "
                        "per scenario and overall on the other tuning seeds")
    p.add_argument("--extra", default="", help="more htsim_uec options for every run")
    p.add_argument("--scenarios", default=",".join(pcm_eval.SCENARIOS),
                   help="comma-separated (default: all)")
    p.add_argument("--metric", action="append", metavar="[SCENARIO=]METRIC",
                   help="metric to tune for (default jct_us); repeatable. Known: " +
                        ", ".join(DIRECTION))
    p.add_argument("--job", action="append", metavar="SCENARIO=JOB",
                   help="tune a scenario for one job, e.g. mixed=ai (default: all flows)")
    p.add_argument("--tune-seeds", default="1,2,3")
    p.add_argument("--test-seeds", default="4,5,6")
    p.add_argument("--jobs", type=int, default=None, help="parallel runs (pcm_eval's --jobs)")
    p.add_argument("--queues", action="store_true",
                   help="log queues (needed to tune for q_* metrics; slower)")
    p.add_argument("--out", default=os.path.join(HERE, "pcm_sweep_out"))
    args = p.parse_args()

    scenarios = args.scenarios.split(",")
    for s in scenarios:
        if s not in pcm_eval.SCENARIOS:
            p.error(f"unknown scenario {s}")
    params = parse_params(p, args.param)
    ranges = parse_ranges(p, args.range)
    if args.random:
        if params or not ranges:
            p.error("--random takes --range, not --param")
    elif ranges or not params:
        p.error("give --param values (or --range with --random)")
    metrics = parse_per_scenario(p, args.metric, scenarios, "metric", lambda v: v in DIRECTION)
    jobs = parse_per_scenario(p, args.job, scenarios, "job", lambda v: bool(v))
    if None in jobs:
        p.error("--job needs SCENARIO=JOB")
    metric_of = lambda s: metrics.get(s, metrics.get(None, "jct_us"))
    job_of = lambda s: jobs.get(s, "all")
    if any(metric_of(s).startswith("q_") for s in scenarios) and not args.queues:
        p.error("q_* metrics need --queues")
    tune_seeds = [int(x) for x in args.tune_seeds.split(",")]
    test_seeds = [int(x) for x in args.test_seeds.split(",")]
    if set(tune_seeds) & set(test_seeds):
        p.error("tuning and test seeds must differ")

    os.makedirs(args.out, exist_ok=True)
    if args.random:
        configs = draw(ranges, args.random, args.search_seed)
    elif args.one_at_a_time:
        configs = one_at_a_time(params)
    else:
        configs = grid(params)
    names = list(ranges or params)
    tuned = configs
    if args.screen and len(tune_seeds) > 1:
        rows, _ = run_eval(os.path.join(args.out, "screen"), scenarios, tune_seeds[:1],
                           eval_args(args.pcm, args.extra, configs), args.jobs, args.queues)
        tuned = shortlist(scores(rows, metric_of, job_of), scenarios, configs, metric_of,
                          args.screen)
    rows, _ = run_eval(os.path.join(args.out, "tune"), scenarios, tune_seeds,
                       eval_args(args.pcm, args.extra, tuned), args.jobs, args.queues)
    tune = scores(rows, metric_of, job_of)
    with open(os.path.join(args.out, "sweep.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["config", *names, *scenarios])
        for name, values in tuned:
            w.writerow([name, *(values.get(k, "default") for k in names),
                        *(tune.get((s, name)) for s in scenarios)])
    per, overall = choose(tune, scenarios, tuned, metric_of)

    chosen = ["default"] + sorted({c for c in [overall, *per.values()] if c and c != "default"})
    test_configs = [(n, v) for n, v in configs if n in chosen]
    rows, _ = run_eval(os.path.join(args.out, "test"), scenarios, test_seeds,
                       eval_args(args.pcm, args.extra, test_configs), args.jobs, args.queues)
    test = scores(rows, metric_of, job_of)

    text = report(scenarios, configs, per, overall, test, metric_of, job_of, args)
    with open(os.path.join(args.out, "sweep.md"), "w") as f:
        f.write(text)
    print(text)
    print(f"Results in {args.out}")


if __name__ == "__main__":
    main()
