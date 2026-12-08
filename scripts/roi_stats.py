#!/usr/bin/env python3
"""Print key metrics from the FIRST stats dump (the workload ROI) of a gem5
stats.txt as one JSON object. usage: roi_stats.py m5out/stats.txt"""
import json
import re
import sys

KEYS = {
    "insts": r"simInsts",
    "ticks": r"simTicks",
    "cycles": r"system\.cpu\.numCycles",
    "ipc": r"system\.cpu\.ipc",
    "l1d_acc": r"system\.cpu\.dcache\.demandAccesses::total",
    "l1d_miss": r"system\.cpu\.dcache\.demandMisses::total",
    "l1i_acc": r"system\.cpu\.icache\.demandAccesses::total",
    "l1i_miss": r"system\.cpu\.icache\.demandMisses::total",
    "l2_miss": r"system\.l2cache\.demandMisses::total",
    "l1d_vc_hits": r"system\.cpu\.dcache\.tags\.victim\.hits",
    "l1i_vc_hits": r"system\.cpu\.icache\.tags\.victim\.hits",
}

def first_dump(path):
    lines, inside = [], False
    for ln in open(path):
        if ln.startswith("---------- Begin Simulation Statistics"):
            inside = True
            continue
        if ln.startswith("---------- End Simulation Statistics"):
            break
        if inside:
            lines.append(ln)
    return lines

out = {}
for ln in first_dump(sys.argv[1]):
    parts = ln.split()
    if len(parts) < 2:
        continue
    for k, pat in KEYS.items():
        if re.fullmatch(pat, parts[0]):
            v = float(parts[1])
            out[k] = int(v) if v.is_integer() else v
# gem5 omits zero-valued stats from stats.txt; a missing miss counter is 0.
for k in ("l1d_miss", "l1i_miss", "l2_miss"):
    out.setdefault(k, 0)
# VC hit counters exist only when VictimTags is used (then 0 if absent).
with open(sys.argv[1]) as f:
    text = f.read()
for side, cache in (("l1d", "dcache"), ("l1i", "icache")):
    if f"system.cpu.{cache}.tags.victim.insertions" in text or \
            f"system.cpu.{cache}.tags.victim.hits" in text:
        out.setdefault(f"{side}_vc_hits", 0)
for side in ("l1d", "l1i"):
    if out.get(f"{side}_acc"):
        out[f"{side}_mr"] = out.get(f"{side}_miss", 0) / out[f"{side}_acc"]
print(json.dumps(out))
