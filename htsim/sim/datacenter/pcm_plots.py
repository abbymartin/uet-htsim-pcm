#!/usr/bin/env python3
"""Draw the case-study figures of docs/pcm-results.md.

Reads the outputs of the case studies (see docs/pcm-eval.md) and writes PNGs:
  caseA.png  rank of each PCM algorithm on each workload (pcm_eval.py output)
  caseB.png  default vs. best overall vs. best for the workload (pcm_sweep.py outputs)
  caseC.png  each job's JCT on mixed for each assignment of algorithms to jobs

Needs matplotlib. Usage (from htsim/sim/datacenter):
  ./pcm_plots.py --a DIR --b NAME=DIR [--b NAME=DIR ...] --c DIR --out ../../../docs/figures
"""

import argparse
import collections
import csv
import os
import re
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True
import pcm_sweep  # noqa: E402

# The project's palette: plum, mauve and grey for series, in that order; a
# light-pink-to-plum ramp for magnitude.
SERIES = ["#6b2d5c", "#b07b9e", "#c8c8c8"]
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
RAMP = ["#fbf0f3", "#f3dfe5", "#d5bfcd", "#b07b9e", "#6b2d5c"]

# The workloads' tuning metrics (docs/pcm-results.md).
# Incasts: retransmitted packets (each trimmed packet is resent, plus the few
# resent after a timeout); case B's settings were chosen on trims, within 1.5%.
METRIC = {"incast_8": "rtx_pkts", "incast_32": "rtx_pkts", "incast_127": "rtx_pkts"}
JOB = {"mixed": "ai"}
metric_of = lambda s: METRIC.get(s, "jct_us")
job_of = lambda s: JOB.get(s, "all")


# Document figures by default; --slides draws larger text on a canvas that
# fills about 60%% of a 16:9 slide, leaving room for a caption and bullets.
# Neither has titles: captions go in the document or on the slide.
MODE = {"scale": 1.0, "suffix": "", "slides": False}
SLIDE_SIZE = (8.0, 5.6)


def F(size):
    return size * MODE["scale"]


def FIG(size, slide=None):
    return (slide or SLIDE_SIZE) if MODE["slides"] else size


# Incasts are measured by retransmitted packets, the rest by JCT; figures keep
# the two apart.
INCASTS = ["incast_8", "incast_32", "incast_127"]
is_incast = lambda s: s in INCASTS


def SAVE(fig, out, name):
    fig.savefig(os.path.join(out, name + MODE["suffix"] + ".png"), dpi=160)


def style(ax):
    ax.tick_params(colors=INK2, labelsize=F(8), length=0)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(AXIS)


# Display names: workloads (one line, and broken in two for narrow tiles),
# algorithms and jobs.
WORKLOAD = {
    "incast_8": ("Incast 8", "Incast 8"),
    "incast_32": ("Incast 32", "Incast 32"),
    "incast_127": ("Incast 127", "Incast 127"),
    "permutation": ("Permutation", "Permutation"),
    "alltoall_p1": ("All-to-all (1 flow)", "All-to-all\n(1 flow)"),
    "alltoall_p2": ("All-to-all (2 flows)", "All-to-all\n(2 flows)"),
    "allreduce_ring": ("Ring allreduce", "Ring\nallreduce"),
    "allreduce_ring_c4": ("Ring allreduce (4 rings)", "Ring\nallreduce\n(4 rings)"),
    "allreduce_butterfly": ("Butterfly allreduce", "Butterfly\nallreduce"),
    "mixed": ("Mixed (AI job)", "Mixed\n(AI job)"),
}
ALGO = {"dctcp": "DCTCP", "nscc": "NSCC", "swift": "Swift", "timely": "TIMELY",
        "dcqcn": "DCQCN", "bbr": "BBR"}
JOBNAME = {"ai": "AI", "storage": "Storage", "bg": "Background"}
CONFIG = {"all_bbr": "All BBR", "ai_bbr": "AI on BBR", "ai_dctcp_a0": "AI on DCTCP (α=0)",
          "ai_swift": "AI on Swift", "ai_timely": "AI on TIMELY", "best_per_job": "Best per job"}


def label(s):
    return WORKLOAD.get(s, (s, s))[0]


def read(path):
    with open(path) as f:
        return list(csv.DictReader(f))


def case_a(rows, out, incast):
    # PCM algorithms with their shipped parameters; tuned variants are case B.
    rows = [r for r in rows if r["algorithm"].startswith("pcm_") and r["algorithm"] != "pcm_dctcp_a0"]
    score = pcm_sweep.scores(rows, metric_of, job_of)
    scen = [s for s in dict.fromkeys(r["scenario"] for r in rows) if is_incast(s) == incast]
    algs = list(dict.fromkeys(r["algorithm"] for r in rows))
    rel = [[score[(s, a)] / min(score[(s, b)] for b in algs) for a in algs] for s in scen]
    cap = 2.0
    cmap = LinearSegmentedColormap.from_list("ramp", RAMP)
    fig, ax = plt.subplots(figsize=FIG((7.2, 0.5 + 0.42 * len(scen)), (8.0, 1.2 + 0.62 * len(scen))))
    im = ax.imshow([[min(v, cap) for v in row] for row in rel], cmap=cmap, vmin=1.0, vmax=cap,
                   aspect="auto")
    for i, row in enumerate(rel):
        best = row.index(min(row))
        for j, v in enumerate(row):
            dark = min(v, cap) > 1.75
            ax.text(j, i, f"{v:.2f}", ha="center", va="center", fontsize=F(7.5),
                    color="#ffffff" if dark else INK, fontweight="bold" if j == best else "normal")
        ax.add_patch(plt.Rectangle((best - 0.5, i - 0.5), 1, 1, fill=False, ec=INK, lw=1.4))
    ax.set_xticks(range(len(algs)), [ALGO[a[4:]] for a in algs])
    ax.set_yticks(range(len(scen)), [label(s) for s in scen])
    ax.tick_params(colors=INK2, labelsize=F(8), length=0)
    for sp in ax.spines.values():
        sp.set_visible(False)
    cb = fig.colorbar(im, ax=ax, fraction=0.035, pad=0.02)
    what = "Retransmitted packets,\nrelative to the fewest" if incast else "JCT, relative to the shortest"
    cb.set_label(f"{what} (capped at {cap:g})", color=INK2, fontsize=F(8))
    cb.ax.tick_params(colors=INK2, labelsize=F(7), length=0)
    cb.outline.set_visible(False)
    fig.tight_layout()
    SAVE(fig, out, "caseA_incast" if incast else "caseA")


def sweep_choices(md):
    """(best overall config, {scenario: best config}) from a sweep.md."""
    text = open(md).read()
    overall = re.search(r"Best overall: \*\*(\w+)\*\*", text).group(1)
    per = {}
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) == 6 and cells[0] not in ("scenario", "---"):
            per[cells[0]] = cells[5].split(":")[0]
    return overall, per


def case_b(sweeps, out, incast):
    _, per0 = sweep_choices(os.path.join(sweeps[0][1], "sweep.md"))
    n = sum(1 for s in per0 if is_incast(s) == incast)
    fig, axes = plt.subplots(1, len(sweeps), figsize=FIG((3.4 * len(sweeps), 1.4 + 0.42 * n),
                                                         (8.0, 2.0 + 0.5 * n)), sharey=True)
    for ax, (name, d) in zip(axes, sweeps):
        overall, per = sweep_choices(os.path.join(d, "sweep.md"))
        score = pcm_sweep.scores(read(os.path.join(d, "test", "summary.csv")), metric_of, job_of)
        scen = [s for s in per if is_incast(s) == incast]
        y = range(len(scen))
        for k, (lbl, pick) in enumerate([("Best overall", lambda s: overall),
                                         ("Best for the workload", lambda s: per[s])]):
            vals = [(score[(s, pick(s))] / score[(s, "default")] - 1) * 100 for s in scen]
            ax.barh([i + (k - 0.5) * 0.38 for i in y], vals, height=0.34, color=SERIES[k],
                    label=lbl, edgecolor="#ffffff", linewidth=0.8)
        ax.axvline(0, color=AXIS, lw=1)
        ax.set_yticks(list(y), [label(s) for s in scen])
        ax.invert_yaxis()
        ax.grid(axis="x", color=GRID, lw=0.6)
        ax.set_axisbelow(True)
        style(ax)
        ax.set_title(name, color=INK, fontsize=F(10), loc="left")
    axes[0].legend(frameon=False, fontsize=F(8), loc="lower left", bbox_to_anchor=(0, 1.06),
                   ncol=2, labelcolor=INK2)
    what = "Retransmitted packets" if incast else "JCT"
    fig.supxlabel(f"{what}: change from defaults (%); lower is better", color=INK2, fontsize=F(8))
    fig.tight_layout()
    fig.subplots_adjust(wspace=0.14)  # shared y labels: only the first panel needs room
    SAVE(fig, out, "caseB_incast" if incast else "caseB")


def case_c(rows, out):
    acc = collections.defaultdict(list)
    for r in rows:
        acc[(r["algorithm"], r["job"])].append(float(r["jct_us"]))
    mean = {k: sum(v) / len(v) for k, v in acc.items()}
    configs = [a for a in dict.fromkeys(r["algorithm"] for r in rows) if a != "all_nscc"]
    jobs = ["ai", "storage", "bg"]
    fig, ax = plt.subplots(figsize=FIG((6.4, 3.8)))
    h = 0.21  # bar pitch: each group of three is 0.63 tall, with clear space between groups
    for k, job in enumerate(jobs):
        vals = [(mean[(c, job)] / mean[("all_nscc", job)] - 1) * 100 for c in configs]
        ax.barh([i + (k - 1) * h for i in range(len(configs))], vals, height=h - 0.02,
                color=SERIES[k], label=JOBNAME[job], edgecolor="#ffffff", linewidth=0.8)
    ax.axvline(0, color=AXIS, lw=1)
    shade_better_worse(ax)
    ax.set_yticks(range(len(configs)), [CONFIG.get(c, c) for c in configs])
    for i in range(1, len(configs)):  # a line between configurations
        ax.axhline(i - 0.5, color=AXIS, lw=0.8)
    ax.invert_yaxis()
    ax.grid(axis="x", color=GRID, lw=0.6)
    ax.set_axisbelow(True)
    style(ax)
    ax.set_xlabel("JCT change from every job on NSCC (%); lower is better",
                  color=INK2, fontsize=F(8))
    ax.legend(frameon=False, fontsize=F(8), labelcolor=INK2, ncol=3, loc="lower left",
              bbox_to_anchor=(0, 1.0))
    fig.tight_layout()
    SAVE(fig, out, "caseC")


def shade_better_worse(ax):
    """Shade the negative (better) side of a change-from-baseline axis and label
    both sides."""
    lo, hi = ax.get_xlim()
    ax.axvspan(lo, 0, color=RAMP[0], zorder=0)
    ax.set_xlim(lo, hi)
    pad = (hi - lo) * 0.01
    for x, text, ha in ((lo + pad, "Better", "left"), (hi - pad, "Worse", "right")):
        ax.text(x, 0.01, text, transform=ax.get_xaxis_transform(), ha=ha, va="bottom",
                fontsize=F(8), color=INK2)


# Workload groups for the winner strip, in order.
GROUPS = [("Incasts", ["incast_8", "incast_32", "incast_127"]),
          ("Bulk", ["permutation"]),
          ("Collectives", ["alltoall_p1", "alltoall_p2", "allreduce_ring", "allreduce_ring_c4",
                           "allreduce_butterfly"]),
          ("Shared", ["mixed"])]
# One fill per algorithm (the palette, darkest first), with the text color on it.
ALGO_FILL = {"nscc": ("#6b2d5c", "#ffffff"), "bbr": ("#b07b9e", "#ffffff"),
             "swift": ("#d5bfcd", INK), "timely": ("#f6c3d9", INK),
             "dctcp": ("#c8c8c8", INK), "dcqcn": ("#f3dfe5", INK)}


def pcm_scores(rows):
    rows = [r for r in rows if r["algorithm"].startswith("pcm_") and r["algorithm"] != "pcm_dctcp_a0"]
    algs = [a[4:] for a in dict.fromkeys(r["algorithm"] for r in rows)]
    score = {(s, a[4:]): v for (s, a), v in pcm_sweep.scores(rows, metric_of, job_of).items()}
    return score, algs


def case_a_winners(rows, out, incast):
    """One tile per workload, grouped by type, naming the best PCM algorithm."""
    score, algs = pcm_scores(rows)
    groups = [g for g in GROUPS if (g[0] == "Incasts") == incast]
    tiles = sum(len(sc) for _, sc in groups)
    fig, ax = plt.subplots(figsize=(0.75 * tiles + 0.5, 2.0) if not MODE["slides"]
                           else (0.9 * tiles + 0.6, 2.6))
    x = 0
    for name, scen in groups:
        start = x
        for s in scen:
            best = min(algs, key=lambda a: score[(s, a)])
            fill, ink = ALGO_FILL[best]
            ax.add_patch(plt.Rectangle((x + 0.04, 0), 0.92, 1, color=fill))
            ax.text(x + 0.5, 0.5, ALGO[best], ha="center", va="center", fontsize=F(9), color=ink,
                    fontweight="bold")
            name_lines = WORKLOAD[s][1]
            ax.text(x + 0.5, -0.1, name_lines, ha="center", va="top", fontsize=F(7), color=INK2)
            x += 1
        ax.text((start + x) / 2, 1.12, name, ha="center", va="bottom", fontsize=F(8.5),
                color=INK)
        ax.plot([start + 0.1, x - 0.1], [1.06, 1.06], color=AXIS, lw=1)
        x += 0.35
    ax.set_xlim(-0.1, x - 0.25)
    ax.set_ylim(-0.55, 1.3)
    ax.axis("off")
    fig.tight_layout()
    SAVE(fig, out, "caseA_winners_incast" if incast else "caseA_winners")


A_THREE = ["permutation", "alltoall_p1", "allreduce_ring_c4"]


def case_a_three(rows, out):
    """Three workloads; each algorithm's metric relative to the best, same order."""
    score, algs = pcm_scores(rows)
    fig, axes = plt.subplots(1, len(A_THREE), figsize=FIG((7.2, 3.0)), sharey=False)
    for ax, s in zip(axes, A_THREE):
        best = min(score[(s, a)] for a in algs)
        vals = [score[(s, a)] / best for a in algs]
        colors = [SERIES[0] if v == 1.0 else RAMP[2] for v in vals]
        ax.bar(range(len(algs)), vals, color=colors, width=0.7, edgecolor="#ffffff")
        ax.axhline(1, color=AXIS, lw=1)
        ax.set_xticks(range(len(algs)), [ALGO[a] for a in algs], rotation=45, ha="right")
        ax.set_ylim(0, max(vals) * 1.08)
        ax.grid(axis="y", color=GRID, lw=0.6)
        ax.set_axisbelow(True)
        style(ax)
        ax.spines["left"].set_visible(False)
        ax.set_title(label(s), color=INK, fontsize=F(9), loc="left")
        ax.set_ylabel("Retransmitted packets, relative to the fewest" if metric_of(s) == "rtx_pkts"
                      else "JCT, relative to the shortest", color=INK2, fontsize=F(8))
    fig.tight_layout()
    SAVE(fig, out, "caseA_three")


# Short display names for parameters; times in 128-ns ticks shown in us.
TICK_US = 0.128
PARAM_NAME = {
    "TARGET_QDELAY": ("Target", lambda v: f"{v * TICK_US:.1f} µs"),
    "BASE_DELAY": ("Target", lambda v: f"{v * TICK_US:.1f} µs"),
    "T_HIGH": ("T_high", lambda v: f"{v * TICK_US:.1f} µs"),
    "T_LOW": ("T_low", lambda v: f"{v * TICK_US:.1f} µs"),
    "UPDATE_INTERVAL": ("Interval", lambda v: f"{v * TICK_US:.1f} µs"),
    "MAX_CWND": ("Window", lambda v: f"{v / 175284:.1f} BDP"),  # 175,284 bytes = 1 BDP
    "BETA": ("β", lambda v: f"{v:.2f}"),
    "DELTA": ("δ", lambda v: f"{v:g}"),
    "AI": ("AI", lambda v: f"{v:g}"),
    "ALPHA_INIT": ("α start", lambda v: f"{v:g}"),
    "G": ("g", lambda v: f"{v:g}"),
}


def short_setting(text):
    """'P_T_HIGH=230, P_BETA=0.513643' -> 'T_high 29.4 µs\nβ 0.51'."""
    if text == "defaults":
        return "defaults"
    out = []
    for part in text.split(", "):
        name, _, v = part.partition("=")
        name = name.replace("P_", "")
        label, fmt = PARAM_NAME.get(name, (name, lambda x: f"{x:g}"))
        out.append(f"{label} {fmt(float(v))}")
    return "\n".join(out)


def case_b_focus(name, d, out, incast):
    """One algorithm on a few workloads: default vs. the setting tuned for each."""
    _, per = sweep_choices(os.path.join(d, "sweep.md"))
    settings = {}
    for line in open(os.path.join(d, "sweep.md")):
        m = re.match(r"- (\w+): (.*)$", line.strip())
        if m:
            settings[m.group(1)] = short_setting(m.group(2))
    score = pcm_sweep.scores(read(os.path.join(d, "test", "summary.csv")), metric_of, job_of)
    focus = [s for s in per if is_incast(s) == incast]
    fig, ax = plt.subplots(figsize=FIG((7.2, 0.8 + 0.55 * len(focus)), (8.0, 1.4 + 0.62 * len(focus))))
    h = 0.36
    for k, (lbl, pick) in enumerate([("Default", lambda s: "default"),
                                     ("Tuned for the workload", lambda s: per[s])]):
        vals = [score[(s, pick(s))] / score[(s, "default")] for s in focus]
        ax.barh([i + (k - 0.5) * h for i in range(len(focus))], vals, height=h - 0.03,
                color=[SERIES[2], SERIES[0]][k], label=lbl, edgecolor="#ffffff")
    top = max(score[(s, per[s])] / score[(s, "default")] for s in focus)
    xmax = max(1.0, top)
    for i, s in enumerate(focus):  # the chosen setting, right of the bars
        ax.text(xmax * 1.03, i, settings[per[s]].replace("\n", ", "), va="center",
                fontsize=F(7.5), color=INK2)
    ax.set_yticks(range(len(focus)), [label(s) for s in focus])
    ax.invert_yaxis()
    ax.axvline(1, color=AXIS, lw=1)
    ax.set_xlim(0, xmax * 1.03)
    ax.grid(axis="x", color=GRID, lw=0.6)
    ax.set_axisbelow(True)
    style(ax)
    what = "Retransmitted packets" if incast else "JCT"
    ax.set_xlabel(f"{name}: {what} relative to defaults; lower is better", color=INK2, fontsize=F(8))
    ax.legend(frameon=False, fontsize=F(8), labelcolor=INK2, ncol=2, loc="lower left",
              bbox_to_anchor=(0, 1.0))
    fig.tight_layout()
    SAVE(fig, out, f"caseB_{name.lower()}" + ("_incast" if incast else ""))


def case_b_summary(sweeps, out):
    """Algorithms x workloads: the held-out change from tuning for each workload."""
    rows, algos, scen = [], [], None
    for name, d in sweeps:
        _, per = sweep_choices(os.path.join(d, "sweep.md"))
        score = pcm_sweep.scores(read(os.path.join(d, "test", "summary.csv")), metric_of, job_of)
        scen = scen or [s for s in per if not is_incast(s)]
        rows.append([(score[(s, per[s])] / score[(s, "default")] - 1) * 100 for s in scen])
        algos.append(name)
    lim = 20
    cmap = LinearSegmentedColormap.from_list("gain", [RAMP[4], RAMP[3], "#ffffff", "#e0e0e0", "#9a9a9a"])
    fig, ax = plt.subplots(figsize=FIG((7.2, 0.9 + 0.5 * len(algos)), (8.0, 1.6 + 0.8 * len(algos))))
    im = ax.imshow(rows, cmap=cmap, vmin=-lim, vmax=lim, aspect="auto")
    for i, row in enumerate(rows):
        for j, v in enumerate(row):
            ax.text(j, i, f"{v:+.1f}%", ha="center", va="center", fontsize=F(7.5),
                    color="#ffffff" if v < -lim * 0.55 else INK)
    ax.set_xticks(range(len(scen)), [WORKLOAD[s][1] for s in scen], fontsize=F(7))
    ax.set_yticks(range(len(algos)), algos)
    ax.tick_params(colors=INK2, labelsize=F(8), length=0)
    for sp in ax.spines.values():
        sp.set_visible(False)
    cb = fig.colorbar(im, ax=ax, fraction=0.03, pad=0.02)
    cb.set_label("JCT change from defaults (%)", color=INK2, fontsize=F(8))
    cb.ax.tick_params(colors=INK2, labelsize=F(7), length=0)
    cb.outline.set_visible(False)
    fig.tight_layout()
    SAVE(fig, out, "caseB_summary")


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--a", help="pcm_eval.py output of case study A")
    p.add_argument("--b", action="append", metavar="NAME=DIR",
                   help="pcm_sweep.py output for the JCT workloads (caseB, caseB_summary)")
    p.add_argument("--b-incast", action="append", metavar="NAME=DIR",
                   help="pcm_sweep.py output for the incasts (caseB_incast)")
    p.add_argument("--b-focus", action="append", metavar="NAME=DIR",
                   help="one algorithm, default vs. tuned, JCT workloads (caseB_<name>)")
    p.add_argument("--b-focus-incast", action="append", metavar="NAME=DIR",
                   help="one algorithm, default vs. tuned, incasts (caseB_<name>_incast)")
    p.add_argument("--c", help="pcm_eval.py output of case study C")
    p.add_argument("--out", required=True)
    p.add_argument("--slides", action="store_true",
                   help="larger text on a canvas for about 60%% of a 16:9 slide (*_slide.png)")
    args = p.parse_args()
    if args.slides:
        MODE.update(scale=1.35, suffix="_slide", slides=True)
    os.makedirs(args.out, exist_ok=True)
    if args.a:
        rows = read(os.path.join(args.a, "summary.csv"))
        for incast in (True, False):
            case_a(rows, args.out, incast)
            case_a_winners(rows, args.out, incast)
        case_a_three(rows, args.out)
    pairs = lambda xs: [tuple(x.split("=", 1)) for x in xs or []]
    if args.b:
        case_b(pairs(args.b), args.out, False)
        case_b_summary(pairs(args.b), args.out)
    if args.b_incast:
        case_b(pairs(args.b_incast), args.out, True)
    for name, d in pairs(args.b_focus):
        case_b_focus(name, d, args.out, False)
    for name, d in pairs(args.b_focus_incast):
        case_b_focus(name, d, args.out, True)
    if args.c:
        case_c(read(os.path.join(args.c, "summary.csv")), args.out)


if __name__ == "__main__":
    main()
