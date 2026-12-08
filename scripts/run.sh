#!/usr/bin/env bash
# Run one gem5 SE simulation and print the ROI metrics as JSON.
# usage: scripts/run.sh OUTDIR WORKLOAD "WORKLOAD ARGS" [config options...]
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
GEM5=${GEM5:-$root/gem5/build/RISCV/gem5.opt}
outdir=$1 wl=$2 wlargs=$3; shift 3
mkdir -p "$outdir"
"$GEM5" -q --outdir="$outdir" "$root/configs/jouppi_se.py" "$@" \
    "$root/workloads/bin/$wl.riscv" --args "$wlargs" > "$outdir/run.log" 2>&1
python3 -I "$root/scripts/roi_stats.py" "$outdir/stats.txt"
