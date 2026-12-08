#!/usr/bin/env python3
"""Turn results/eval/raw.csv into plot data and summary tables.

Metric definitions (Jouppi 1990, Section 3):
  conflict misses        = misses(DM) - misses(fully-associative LRU, same size)
  % conflict removed (N) = (misses(DM) - misses(DM+VC(N))) / conflict misses
  % all misses removed   = (misses(DM) - misses(DM+VC(N))) / misses(DM)
  averages are averages of per-benchmark percentages (paper footnote 1).

A benchmark enters a per-side average only if that side has at least
MIN_MISS direct-mapped misses and MIN_CONFLICT conflict misses in the ROI;
below that the percentage is a ratio of near-zero counts.

Writes results/data/*.dat (whitespace tables, one per plot) and
results/data/summary.json; prints the tables.  usage: scripts/analyze.py
"""
import csv
import json
import math
import os
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = f"{ROOT}/results/eval/raw.csv"
DATA = f"{ROOT}/results/data"
MIN_MISS, MIN_CONFLICT = 1000, 100
VC = [1, 2, 4, 8, 15]
SIZE_VC = [1, 2, 4, 15]
SIZES = [1, 2, 4, 8, 16, 32, 64, 128]
SYNTH = {"conflict", "matmul", "stream"}      # our own kernels


def load():
    rows = defaultdict(dict)        # exp -> key -> row
    with open(RAW) as f:
        for r in csv.DictReader(f):
            for k in ("insts", "cycles", "l1d_acc", "l1d_miss", "l1i_acc",
                      "l1i_miss", "l1d_kib"):
                r[k] = int(r[k])
            r["ipc"] = float(r["ipc"])
            key = (r["workload"], r["cpu"], r["l1d_kib"], r["d_org"],
                   r["i_org"])
            rows[r["exp"]][key] = r
    return rows


def write_table(name, header, lines):
    os.makedirs(DATA, exist_ok=True)
    with open(f"{DATA}/{name}", "w") as f:
        f.write(" ".join(header) + "\n")
        for ln in lines:
            f.write(" ".join(str(x) for x in ln) + "\n")


def mean(xs):
    return sum(xs) / len(xs) if xs else float("nan")


def median(xs):
    xs = sorted(xs)
    n = len(xs)
    return float("nan") if not n else \
        xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


def geomean(xs):
    return math.exp(mean([math.log(x) for x in xs])) if xs else float("nan")


def short(wl):
    return wl[4:] if wl.startswith("emb-") else wl


def sweep(rows, exp, side):
    """Per-workload DM/FA/VC misses for the 4 KiB sweep of one side."""
    miss = f"l1{side}_miss"
    acc = f"l1{side}_acc"
    out = {}
    wls = sorted({k[0] for k in rows[exp]})
    for wl in wls:
        def get(org):
            key = (wl, "timing", 4, org, "dm") if side == "d" else \
                  (wl, "timing", 4, "dm", org)
            return rows[exp][key]
        dm, fa = get("dm"), get("fa")
        d = dict(acc=dm[acc], dm=dm[miss], fa=fa[miss],
                 conflict=dm[miss] - fa[miss],
                 vc={n: get(str(n))[miss] for n in VC})
        d["included"] = d["dm"] >= MIN_MISS and d["conflict"] >= MIN_CONFLICT
        out[wl] = d
    return out


def main():
    rows = load()
    summary = {}

    for side, exp, label in (("d", "dsweep", "L1D"), ("i", "isweep", "L1I")):
        sw = sweep(rows, exp, side)
        inc = [w for w in sw if sw[w]["included"]]
        emb = [w for w in inc if w not in SYNTH]

        # Baseline table (paper Table 2-2 / Fig. 3-1).
        print(f"\n== {label} baseline, 4 KiB direct-mapped, 16 B lines ==")
        print(f"{'workload':16s} {'accesses':>9s} {'DM miss':>8s} {'rate%':>6s}"
              f" {'FA miss':>8s} {'conflict%':>9s} {'in avg':>6s}")
        lines = []
        for w, d in sw.items():
            rate = 100 * d["dm"] / d["acc"] if d["acc"] else 0
            cf = 100 * d["conflict"] / d["dm"] if d["dm"] else 0
            print(f"{short(w):16s} {d['acc']:9d} {d['dm']:8d} {rate:6.2f} "
                  f"{d['fa']:8d} {cf:9.1f} {'yes' if d['included'] else '-':>6s}")
            lines.append([short(w), d["acc"], d["dm"], f"{rate:.3f}", d["fa"],
                          f"{cf:.2f}", int(d["included"])])
        write_table(f"baseline_{side}.dat",
                    ["workload", "acc", "dm", "rate", "fa", "conflictpct",
                     "included"], lines)

        # Fig. 3-5: % conflict misses removed vs VC entries.
        def pct_conf(w, n):
            return 100 * (sw[w]["dm"] - sw[w]["vc"][n]) / sw[w]["conflict"]

        def pct_all(w, n):
            return 100 * (sw[w]["dm"] - sw[w]["vc"][n]) / sw[w]["dm"]

        print(f"\n== {label}: % conflict misses removed by an N-entry VC ==")
        print(f"{'workload':16s} " + " ".join(f"{'VC'+str(n):>7s}" for n in VC))
        for w in inc:
            print(f"{short(w):16s} " +
                  " ".join(f"{pct_conf(w, n):7.1f}" for n in VC))
        avg_c = {n: mean([pct_conf(w, n) for w in emb]) for n in VC}
        avg_a = {n: mean([pct_all(w, n) for w in emb]) for n in VC}
        print(f"{'AVG (Embench)':16s} " +
              " ".join(f"{avg_c[n]:7.1f}" for n in VC))
        med_c = {n: median([pct_conf(w, n) for w in emb]) for n in VC}
        print(f"{'MEDIAN (Embench)':16s} " +
              " ".join(f"{med_c[n]:7.1f}" for n in VC))
        print(f"{'AVG % of all':16s} " +
              " ".join(f"{avg_a[n]:7.1f}" for n in VC))
        cols = [short(w).replace("-", "") for w in inc]
        write_table(f"fig35_{side}.dat",
                    ["n"] + cols + ["avg", "median", "avgall"],
                    [[0] + [0] * len(inc) + [0, 0, 0]] +
                    [[n] + [f"{pct_conf(w, n):.2f}" for w in inc] +
                     [f"{avg_c[n]:.2f}", f"{med_c[n]:.2f}",
                      f"{avg_a[n]:.2f}"] for n in VC])
        summary[label] = dict(
            included=[short(w) for w in inc],
            embench_in_avg=[short(w) for w in emb],
            avg_conflict_share=mean([100 * sw[w]["conflict"] / sw[w]["dm"]
                                     for w in emb]),
            avg_conflict_removed=avg_c, median_conflict_removed=med_c,
            avg_all_removed=avg_a,
            per_workload={short(w): {n: round(pct_conf(w, n), 2) for n in VC}
                          for w in inc})

    # Fig. 3-6: L1D size sweep.
    print("\n== L1D size sweep: avg % conflict removed (Embench) ==")
    size_rows = rows["size"]
    wls = sorted({k[0] for k in size_rows} - SYNTH)
    lines = []
    summary["size"] = {}
    for kib in SIZES:
        per = {n: [] for n in SIZE_VC}
        share = []
        for w in wls:
            dm = size_rows[(w, "timing", kib, "dm", "dm")]["l1d_miss"]
            fa = size_rows[(w, "timing", kib, "fa", "dm")]["l1d_miss"]
            if dm < MIN_MISS or dm - fa < MIN_CONFLICT:
                continue
            share.append(100 * (dm - fa) / dm)
            for n in SIZE_VC:
                vc = size_rows[(w, "timing", kib, str(n), "dm")]["l1d_miss"]
                per[n].append(100 * (dm - vc) / (dm - fa))
        line = [kib] + [f"{mean(per[n]):.2f}" for n in SIZE_VC] + \
               [f"{mean(share):.2f}", len(share)]
        lines.append(line)
        summary["size"][kib] = dict(
            removed={n: mean(per[n]) for n in SIZE_VC},
            conflict_share=mean(share), benchmarks=len(share))
        print(f"{kib:4d} KiB  " +
              " ".join(f"VC{n}={mean(per[n]):6.1f}" for n in SIZE_VC) +
              f"  conflict share={mean(share):5.1f}%  (n={len(share)})")
    write_table("fig36.dat", ["kib"] + [f"vc{n}" for n in SIZE_VC] +
                ["share", "nbench"], lines)

    # IPC: VC4 on both L1s and FA on both L1s, relative to DM.
    print("\n== IPC relative to DM (VC4 on L1I+L1D | FA-LRU on both) ==")
    ipc = rows["ipc"]
    wls = sorted({k[0] for k in ipc})
    cpus = ["timing", "minor", "o3"]
    lines, summary["ipc"] = [], {}
    sp = {c: {"vc": {}, "fa": {}} for c in cpus}
    for w in wls:
        line = [short(w)]
        for c in cpus:
            dm = ipc[(w, c, 4, "dm", "dm")]["ipc"]
            v = ipc[(w, c, 4, "4", "4")]["ipc"] / dm
            f = ipc[(w, c, 4, "fa", "fa")]["ipc"] / dm
            sp[c]["vc"][w], sp[c]["fa"][w] = v, f
            line += [f"{dm:.4f}", f"{v:.4f}", f"{f:.4f}"]
        lines.append(line)
        print(f"{short(w):16s} " + "  ".join(
            f"{c}: {sp[c]['vc'][w]:.3f}|{sp[c]['fa'][w]:.3f}" for c in cpus))
    emb = [w for w in wls if w not in SYNTH]
    for c in cpus:
        g_v = geomean([sp[c]["vc"][w] for w in emb])
        g_f = geomean([sp[c]["fa"][w] for w in emb])
        summary["ipc"][c] = dict(
            geomean_vc4=g_v, geomean_fa=g_f,
            max_vc4=max((sp[c]["vc"][w], short(w)) for w in emb),
            min_vc4=min((sp[c]["vc"][w], short(w)) for w in emb))
        print(f"geomean Embench {c}: VC4 {g_v:.4f}  FA {g_f:.4f}")
    hdr = ["workload"] + [f"{c}_{x}" for c in cpus for x in ("dm", "vc", "fa")]
    write_table("ipc.dat", hdr, lines)
    # Same table without the directed kernel (off the plot's scale).
    write_table("ipc_plot.dat", hdr, [l for l in lines if l[0] != "conflict"])

    # Miss-penalty sensitivity: MinorCPU, L2 latency 10 vs 24 cycles.
    print("\n== MinorCPU IPC gain of VC4 (both L1s): L2 latency 10 vs 24 ==")
    pen = rows["penalty"]
    lines, g10, g24 = [], [], []
    for w in wls:
        a = sp["minor"]["vc"][w]
        b = pen[(w, "minor", 4, "4", "4")]["ipc"] / \
            pen[(w, "minor", 4, "dm", "dm")]["ipc"]
        lines.append([short(w), f"{a:.4f}", f"{b:.4f}"])
        if w not in SYNTH:
            g10.append(a)
            g24.append(b)
        print(f"{short(w):16s} {a:.3f}  {b:.3f}")
    print(f"geomean Embench  {geomean(g10):.4f}  {geomean(g24):.4f}")
    summary["penalty"] = dict(geomean_lat10=geomean(g10),
                              geomean_lat24=geomean(g24))
    write_table("penalty.dat", ["workload", "lat10", "lat24"], lines)

    with open(f"{DATA}/summary.json", "w") as f:
        json.dump(summary, f, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
