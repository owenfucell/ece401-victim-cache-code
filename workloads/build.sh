#!/usr/bin/env bash
# Build RISC-V (rv64gc, static musl) workloads for gem5 SE mode, plus native
# host builds (-DNATIVE) used as reference outputs for functional checks.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
ZIG=${ZIG:-/mnt/ssd/toolchain/zig-x86_64-linux-0.14.1/zig}
CFLAGS=(-O2 -std=c11 -Wall -Wextra)
mkdir -p "$here/bin" "$here/bin-native"
for src in "$here"/src/*.c; do
  name=$(basename "$src" .c)
  "$ZIG" cc -target riscv64-linux-musl -mcpu=baseline_rv64 -static "${CFLAGS[@]}" \
      "$src" -o "$here/bin/$name.riscv"
  cc "${CFLAGS[@]}" -DNATIVE "$src" -o "$here/bin-native/$name"
done
# Embench-IoT (third_party/embench-iot, GPL-3.0) with our gem5 harness.
EMB=${EMB:-$here/../third_party/embench-iot}
if [ -d "$EMB/src" ]; then
  for dir in "$EMB"/src/*/; do
    name=$(basename "$dir")
    common=(-O2 -w -DHAVE_BOARDSUPPORT_H -DBENCH_NAME="\"emb-$name\"" \
            -DGLOBAL_SCALE_FACTOR=1 -I"$here/embench" -I"$EMB/support" -I"$dir" \
            "$here/embench/embench_main.c" "$EMB/support/beebsc.c" "$dir"/*.c -lm)
    "$ZIG" cc -target riscv64-linux-musl -mcpu=baseline_rv64 -static \
        "${common[@]}" -o "$here/bin/emb-$name.riscv"
    cc -DNATIVE "${common[@]}" -o "$here/bin-native/emb-$name"
  done
fi
file "$here"/bin/*.riscv | sed "s|$here/||"
