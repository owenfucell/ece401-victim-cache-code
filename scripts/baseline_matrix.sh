#!/usr/bin/env bash
# Baseline check-in runs: DM vs fully-associative (FA, LRU) L1s of equal size,
# so conflict misses = misses(DM) - misses(FA)  [Jouppi's definition].
set -uo pipefail
root=$(cd "$(dirname "$0")/.." && pwd); cd "$root"
out=results/baseline; mkdir -p $out
run() { scripts/run.sh "$out/$1" "$2" "$3" "${@:4}" > "$out/$1.json" 2>&1 || echo "FAIL $1"; }
for org in dm fa; do
  a=1; [ $org = fa ] && a=0
  run conflict-k2-$org conflict "2 10000"  --l1d-assoc $a --l1i-assoc $a &
  run conflict-k4-$org conflict "4 10000"  --l1d-assoc $a --l1i-assoc $a &
  run matmul-$org      matmul   "64"       --l1d-assoc $a --l1i-assoc $a &
  run stream-$org      stream   "16384 4"  --l1d-assoc $a --l1i-assoc $a &
done
for cpu in minor o3; do run matmul-dm-$cpu matmul "64" --cpu $cpu & done
wait
for f in $out/*.json; do printf '%-20s %s\n' "$(basename $f .json)" "$(cat $f)"; done
