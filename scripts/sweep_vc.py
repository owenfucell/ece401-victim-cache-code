#!/usr/bin/env python3
"""Fig. 3-5-style sweep: % of L1D conflict misses removed by an N-entry
victim cache behind a 4 KiB direct-mapped L1D (16 B lines), plus IPC.

    conflict misses        = misses(DM) - misses(FA-LRU, same size)
    % conflict removed (N) = (misses(DM) - misses(DM+VC(N))) / conflict misses

Writes results/sweep/summary.csv and prints a table.
usage: scripts/sweep_vc.py [-j JOBS]
"""
import argparse
import concurrent.futures as cf
import csv
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = f"{ROOT}/results/sweep"
WORKLOADS = [("conflict", "4 10000"), ("matmul", "64"), ("stream", "16384 4")]
ENTRIES = [1, 2, 4, 8, 15]
CPUS = ["timing", "minor", "o3"]


def run(name, wl, args, *opts):
    out = subprocess.run(
        [f"{ROOT}/scripts/run.sh", f"{OUT}/{name}", wl, args, *opts],
        capture_output=True, text=True)
    if out.returncode != 0:
        raise RuntimeError(f"{name}: {out.stderr[-300:]}")
    return json.loads(out.stdout)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-j", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    a = ap.parse_args()

    specs = {}
    for wl, args in WORKLOADS:
        for cpu in CPUS:
            specs[(wl, cpu, "dm")] = (wl, args, "--cpu", cpu)
            specs[(wl, cpu, "fa")] = (wl, args, "--cpu", cpu,
                                      "--l1d-assoc", "0")
            for n in ENTRIES:
                specs[(wl, cpu, n)] = (wl, args, "--cpu", cpu,
                                       "--l1d-vc", str(n))
    res = {}
    with cf.ThreadPoolExecutor(a.j) as ex:
        futs = {ex.submit(run, "-".join(map(str, k)), *v): k
                for k, v in specs.items()}
        for f in cf.as_completed(futs):
            res[futs[f]] = f.result()

    rows = []
    for wl, _ in WORKLOADS:
        for cpu in CPUS:
            dm, fa = res[(wl, cpu, "dm")], res[(wl, cpu, "fa")]
            conflict = dm["l1d_miss"] - fa["l1d_miss"]
            for org in ["dm"] + ENTRIES + ["fa"]:
                r = res[(wl, cpu, org)]
                removed = (dm["l1d_miss"] - r["l1d_miss"]) / conflict \
                    if conflict > 0 else float("nan")
                rows.append(dict(
                    workload=wl, cpu=cpu,
                    l1d=("DM" if org == "dm" else "FA-LRU" if org == "fa"
                         else f"DM+VC{org}"),
                    l1d_miss=r["l1d_miss"], l1d_acc=r["l1d_acc"],
                    vc_hits=r.get("l1d_vc_hits", ""),
                    conflict_removed_pct=round(100 * removed, 2),
                    ipc=r["ipc"], ipc_vs_dm=round(r["ipc"] / dm["ipc"], 4)))

    os.makedirs(OUT, exist_ok=True)
    with open(f"{OUT}/summary.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    print(f"{'workload':9s} {'cpu':6s} {'L1D':9s} {'misses':>8s} "
          f"{'%confl.rem':>10s} {'IPC':>7s} {'xDM':>6s}")
    for r in rows:
        print(f"{r['workload']:9s} {r['cpu']:6s} {r['l1d']:9s} "
              f"{r['l1d_miss']:8d} {r['conflict_removed_pct']:10.1f} "
              f"{r['ipc']:7.3f} {r['ipc_vs_dm']:6.3f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
