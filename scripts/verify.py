#!/usr/bin/env python3
"""Functional verification of VictimTags (run from anywhere).

T1  directed read sweep: ROI L1D misses and VC hits match the analytical
    prediction exactly, with invariant checking on.
T2  timing: cycles(VC) - cycles(fully-assoc) == VC hits * swap latency.
T3  directed read-modify-write sweep (dirty lines through DM <-> VC <-> L2):
    final memory values correct, on TimingSimple and O3, invariants on.
T4  vc_entries = 0 is indistinguishable from the stock direct-mapped cache.
T5  every workload prints the same output as its native x86 build, with
    I- and D-side victim caches, on TimingSimple / Minor / O3.

usage: scripts/verify.py [-j JOBS]     (exit status 0 iff all checks pass)
"""
import argparse
import concurrent.futures as cf
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEM5 = os.environ.get("GEM5", f"{ROOT}/gem5/build/RISCV/gem5.opt")
CONFIG = f"{ROOT}/configs/jouppi_se.py"
OUT = f"{ROOT}/results/verify"


def sim(name, wl, wlargs, *opts):
    """Run one simulation; return (roi_stats_dict, workload_output_line)."""
    outdir = f"{OUT}/{name}"
    os.makedirs(outdir, exist_ok=True)
    cmd = [GEM5, "-q", f"--outdir={outdir}", CONFIG, *opts,
           f"{ROOT}/workloads/bin/{wl}.riscv", "--args", wlargs]
    r = subprocess.run(cmd, capture_output=True, text=True)
    with open(f"{outdir}/run.log", "w") as f:
        f.write(r.stdout + r.stderr)
    if r.returncode != 0:
        why = [ln for ln in (r.stdout + r.stderr).splitlines()
               if any(w in ln for w in ("panic:", "fatal:", "Assertion"))]
        return None, f"gem5 rc={r.returncode}: {(why or ['?'])[0][:200]}"
    line = next((ln for ln in r.stdout.splitlines() if ln.startswith(wl)), "")
    if "workload exit code" in r.stdout:
        line += " [nonzero exit]"
    st = json.loads(subprocess.run(
        [sys.executable, "-I", f"{ROOT}/scripts/roi_stats.py",
         f"{outdir}/stats.txt"], capture_output=True, text=True,
        check=True).stdout)
    return st, line


def native(wl, wlargs):
    r = subprocess.run([f"{ROOT}/workloads/bin-native/{wl}", *wlargs.split()],
                       capture_output=True, text=True)
    return r.stdout.strip() + ("" if r.returncode == 0 else " [nonzero exit]")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-j", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    a = ap.parse_args()

    jobs = {}           # name -> (wl, wlargs, opts)
    def add(name, wl, wlargs, *opts):
        jobs[name] = (wl, wlargs, opts)

    ITERS = 2000
    for k in range(1, 7):
        add(f"t1-fa-k{k}", "conflict", f"{k} {ITERS}", "--l1d-assoc", "0")
        for n in range(0, 5):
            add(f"t1-k{k}-n{n}", "conflict", f"{k} {ITERS}",
                "--l1d-vc", str(n), "--vc-check")
    for k in (2, 3, 4):
        add(f"t2-k{k}-n4-lat3", "conflict", f"{k} {ITERS}",
            "--l1d-vc", "4", "--vc-swap-lat", "3", "--vc-check")
    for cpu in ("timing", "o3"):
        for k in range(2, 7):
            for n in range(0, 5):
                add(f"t3-{cpu}-k{k}-n{n}", "conflict", f"{k} {ITERS} 4096 1",
                    "--cpu", cpu, "--l1d-vc", str(n), "--vc-check")
    t4 = [("conflict", "2 10000"), ("conflict", "3 3000 4096 1"),
          ("matmul", "64"), ("stream", "16384 4")]
    for wl, args in t4:
        tag = wl + "-" + args.replace(" ", "_")
        add(f"t4-dm-{tag}", wl, args)
        add(f"t4-vc0-{tag}", wl, args, "--l1d-vc", "0", "--l1i-vc", "0")
    t5 = [("hello", ""), ("conflict", "5 3000"), ("conflict", "5 3000 4096 1"),
          ("matmul", "48"), ("stream", "8192 2")]
    for cpu in ("timing", "minor", "o3"):
        for wl, args in t5:
            tag = wl + "-" + args.replace(" ", "_")
            add(f"t5-{cpu}-{tag}", wl, args, "--cpu", cpu,
                "--l1d-vc", "4", "--l1i-vc", "4", "--vc-check")

    print(f"running {len(jobs)} simulations with {a.j} workers ...",
          flush=True)
    res = {}
    with cf.ThreadPoolExecutor(a.j) as ex:
        futs = {ex.submit(sim, n, *spec[:2], *spec[2]): n
                for n, spec in jobs.items()}
        for f in cf.as_completed(futs):
            res[futs[f]] = f.result()

    failures = []
    def check(cond, msg):
        if not cond:
            failures.append(msg)
        return cond

    def ok_run(name):
        st, line = res[name]
        return check(st is not None and "OK" in line and
                     "nonzero" not in line, f"{name}: run failed: {line}")

    # T1
    t1 = 0
    for k in range(1, 7):
        for n in range(0, 5):
            name = f"t1-k{k}-n{n}"
            if not ok_run(name):
                continue
            st = res[name][0]
            fits = k == 1 or k <= n + 1
            exp_miss = 0 if fits else k * ITERS
            exp_hits = k * ITERS if (k >= 2 and k <= n + 1) else 0
            t1 += check(st["l1d_miss"] == exp_miss and
                        st.get("l1d_vc_hits") == exp_hits,
                        f"{name}: misses {st['l1d_miss']} (exp {exp_miss}), "
                        f"vc hits {st.get('l1d_vc_hits')} (exp {exp_hits})")
    print(f"T1 directed read sweep      : {t1}/30 exact")

    # T2
    t2, t2n = 0, 0
    for k in range(2, 7):
        for n in range(k - 1, 5):           # cases where all conflicts fit
            name, fa = f"t1-k{k}-n{n}", f"t1-fa-k{k}"
            if res[name][0] is None or res[fa][0] is None:
                continue
            t2n += 1
            d = res[name][0]["cycles"] - res[fa][0]["cycles"]
            t2 += check(d == res[name][0]["l1d_vc_hits"] * 1,
                        f"{name}: cycles-FA={d}, vc hits*1="
                        f"{res[name][0]['l1d_vc_hits']}")
    for k in (2, 3, 4):
        name, fa = f"t2-k{k}-n4-lat3", f"t1-fa-k{k}"
        if not ok_run(name) or res[fa][0] is None:
            continue
        t2n += 1
        d = res[name][0]["cycles"] - res[fa][0]["cycles"]
        t2 += check(d == res[name][0]["l1d_vc_hits"] * 3,
                    f"{name}: cycles-FA={d}, vc hits*3="
                    f"{res[name][0]['l1d_vc_hits']}")
    print(f"T2 swap latency accounting  : {t2}/{t2n} exact")

    # T3
    t3 = sum(ok_run(n) for n in jobs if n.startswith("t3-"))
    print(f"T3 read-modify-write sweep  : {t3}/50 correct final values")

    # T4
    t4ok = 0
    for wl, args in t4:
        tag = wl + "-" + args.replace(" ", "_")
        dm, v0 = res[f"t4-dm-{tag}"], res[f"t4-vc0-{tag}"]
        if dm[0] is None or v0[0] is None:
            check(False, f"t4 {tag}: run failed")
            continue
        strip = lambda d: {k: v for k, v in d.items()
                           if not k.endswith("vc_hits")}
        t4ok += check(strip(dm[0]) == strip(v0[0]) and dm[1] == v0[1],
                      f"t4 {tag}: stock DM {dm[0]} != VC(0) {v0[0]}")
    print(f"T4 VC(0) == stock DM        : {t4ok}/{len(t4)} identical")

    # T5
    t5ok, t5n = 0, 0
    for cpu in ("timing", "minor", "o3"):
        for wl, args in t5:
            tag = wl + "-" + args.replace(" ", "_")
            st, line = res[f"t5-{cpu}-{tag}"]
            t5n += 1
            ref = native(wl, args)
            t5ok += check(st is not None and line == ref,
                          f"t5-{cpu}-{tag}: '{line}' != native '{ref}'")
    print(f"T5 output == native         : {t5ok}/{t5n} identical")

    for f in failures:
        print("FAIL", f)
    print("ALL PASS" if not failures else f"{len(failures)} FAILURES")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
