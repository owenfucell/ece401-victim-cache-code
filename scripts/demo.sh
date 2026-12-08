#!/usr/bin/env bash
# Live demo for the presentation (about 1 minute of wall time).
set -euo pipefail
cd "$(dirname "$0")/.."
show() { python3 -I -c "
import json,sys; d=json.loads(sys.argv[2])
print(f'  {sys.argv[1]:26s} L1D misses={d[\"l1d_miss\"]:7d}  VC hits={d.get(\"l1d_vc_hits\",\"-\"):>7}  IPC={d[\"ipc\"]:.3f}')" "$1" "$2"; }
run() { show "$1" "$(scripts/run.sh results/demo/$2 "${@:3}")"; }

echo "1) Directed test: 4 lines that map to the same set, read round-robin"
run "direct-mapped"            c-dm  conflict "4 10000"
run "DM + 2-entry victim cache" c-vc2 conflict "4 10000" --l1d-vc 2
run "DM + 4-entry victim cache" c-vc4 conflict "4 10000" --l1d-vc 4 --vc-check
echo
echo "2) Embench 'ud' on the in-order MinorCPU"
run "direct-mapped"            u-dm  emb-ud "" --cpu minor
run "DM + 4-entry victim cache" u-vc4 emb-ud "" --cpu minor --l1d-vc 4 --l1i-vc 4
echo
echo "3) Swap trace (VictimTags debug flag), first 5 events in the ROI"
gem5/build/RISCV/gem5.opt -q --outdir=results/demo/trace --debug-flags=VictimTags \
    configs/jouppi_se.py --l1d-vc 4 workloads/bin/conflict.riscv --args "4 3" 2>/dev/null |
    grep "VC hit" | tail -8 | head -5
echo
echo "4) Functional verification suite"
python3 -I scripts/verify.py
