#!/usr/bin/env python3
"""Full evaluation: runs every simulation of the evaluation and
writes results/eval/raw.csv (one row per simulation, ROI statistics).

Experiments (L1 line size 16 B, direct-mapped L1s unless stated):
  dsweep  L1D organization in {DM, FA-LRU, DM+VC(1,2,4,8,15)}, 4 KiB,
          TimingSimpleCPU                               (paper Fig. 3-5, data)
  isweep  same for the L1I                              (paper Fig. 3-5, instr)
  size    L1D size 1..128 KiB x {DM, FA, VC(1,2,4,15)}  (paper Fig. 3-6)
  ipc     {DM, VC4 on both L1s, FA on both L1s} x {timing, minor, o3}
  penalty {DM, VC4 on both L1s} on MinorCPU with L2 latency 24 cycles
          (the paper's 24-instruction L1 miss penalty; default here is 10)

Finished simulations are cached in results/eval/runs/<name>/roi.json, so the
script can be interrupted and resumed.  usage: scripts/evaluate.py [-j JOBS]
"""
import argparse
import concurrent.futures as cf
import csv
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = f"{ROOT}/results/eval"
GEM5 = os.environ.get("GEM5", f"{ROOT}/gem5/build/RISCV/gem5.opt")

EMBENCH = ["aha-mont64", "crc32", "depthconv", "edn", "huffbench",
           "matmult-int", "md5sum", "nettle-aes", "nettle-sha256", "nsichneu",
           "picojpeg", "qrduino", "sglib-combined", "slre", "statemate",
           "tarfind", "ud", "wikisort", "xgboost"]
WORKLOADS = [("conflict", "4 10000"), ("matmul", "64"), ("stream", "16384 4")]
WORKLOADS += [(f"emb-{b}", "") for b in EMBENCH]
VC = [1, 2, 4, 8, 15]
SIZES_KIB = [1, 2, 4, 8, 16, 32, 64, 128]
SIZE_VC = [1, 2, 4, 15]


def org_opts(side, org):
    """org: 'dm', 'fa' or an int (victim-cache entries)."""
    if org == "dm":
        return []
    if org == "fa":
        return [f"--l1{side}-assoc", "0"]
    return [f"--l1{side}-vc", str(org)]


def specs():
    s = []      # (exp, workload, args, cpu, l1d_kib, d_org, i_org[, l2_lat])
    for wl, args in WORKLOADS:
        for org in ["dm", "fa"] + VC:
            s.append(("dsweep", wl, args, "timing", 4, org, "dm"))
            s.append(("isweep", wl, args, "timing", 4, "dm", org))
        for kib in SIZES_KIB:
            for org in ["dm", "fa"] + SIZE_VC:
                s.append(("size", wl, args, "timing", kib, org, "dm"))
        for cpu in ["timing", "minor", "o3"]:
            for org in ["dm", 4, "fa"]:
                s.append(("ipc", wl, args, cpu, 4, org, org))
        for org in ["dm", 4]:
            s.append(("penalty", wl, args, "minor", 4, org, org, 24))
    return s


def run_name(wl, cpu, kib, d_org, i_org, l2_lat=10):
    name = f"{wl}__{cpu}__d{kib}k-{d_org}__i-{i_org}"
    return name if l2_lat == 10 else f"{name}__l2-{l2_lat}"


def simulate(spec):
    exp, wl, args, cpu, kib, d_org, i_org = spec[:7]
    l2_lat = spec[7] if len(spec) > 7 else 10
    name = run_name(wl, cpu, kib, d_org, i_org, l2_lat)
    outdir = f"{OUT}/runs/{name}"
    cache = f"{outdir}/roi.json"
    if not os.path.exists(cache):
        os.makedirs(outdir, exist_ok=True)
        cmd = [GEM5, "-q", f"--outdir={outdir}", f"{ROOT}/configs/jouppi_se.py",
               "--cpu", cpu, "--l1d-size", f"{kib}KiB",
               "--l2-lat", str(l2_lat),
               *org_opts("d", d_org), *org_opts("i", i_org),
               f"{ROOT}/workloads/bin/{wl}.riscv", "--args", args]
        r = subprocess.run(cmd, capture_output=True, text=True)
        with open(f"{outdir}/run.log", "w") as f:
            f.write(r.stdout + r.stderr)
        bad = (r.returncode != 0 or "workload exit code" in r.stdout
               or (wl.startswith("emb-") and "correct=1" not in r.stdout))
        if bad:
            raise RuntimeError(f"{name}: simulation or self-check failed")
        st = subprocess.run(
            [sys.executable, "-I", f"{ROOT}/scripts/roi_stats.py",
             f"{outdir}/stats.txt"], capture_output=True, text=True,
            check=True).stdout
        with open(cache, "w") as f:
            f.write(st)
    with open(cache) as f:
        st = json.load(f)
    return name, st


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-j", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    a = ap.parse_args()

    all_specs = specs()
    unique = {run_name(*s[1:2], *s[3:]): s for s in all_specs}
    print(f"{len(all_specs)} data points, {len(unique)} distinct simulations",
          flush=True)
    stats, errors, done = {}, [], 0
    with cf.ThreadPoolExecutor(a.j) as ex:
        futs = [ex.submit(simulate, s) for s in unique.values()]
        for f in cf.as_completed(futs):
            done += 1
            try:
                name, st = f.result()
                stats[name] = st
            except Exception as e:      # keep going, report at the end
                errors.append(str(e))
            if done % 100 == 0:
                print(f"  {done}/{len(unique)}", flush=True)

    cols = ["exp", "workload", "cpu", "l1d_kib", "d_org", "i_org", "l2_lat",
            "insts",
            "cycles", "ipc", "l1d_acc", "l1d_miss", "l1i_acc", "l1i_miss",
            "l2_miss", "l1d_vc_hits", "l1i_vc_hits"]
    with open(f"{OUT}/raw.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for spec in all_specs:
            exp, wl, args, cpu, kib, d_org, i_org = spec[:7]
            l2_lat = spec[7] if len(spec) > 7 else 10
            st = stats.get(run_name(wl, cpu, kib, d_org, i_org, l2_lat))
            if st is None:
                continue
            w.writerow([exp, wl, cpu, kib, d_org, i_org, l2_lat] +
                       [st.get(c, "") for c in cols[7:]])
    for e in errors:
        print("ERROR", e)
    print(f"wrote {OUT}/raw.csv; {len(errors)} failed simulations")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
