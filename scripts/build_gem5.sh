#!/usr/bin/env bash
# Build gem5 (RISCV, gem5.opt) against the conda Python in $ENV_PREFIX.
# Only libpython is exposed on LD_LIBRARY_PATH / RPATH: exposing the whole
# conda lib/ breaks host tools run during the build (readelf -> libelf header).
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
ENV_PREFIX=${ENV_PREFIX:-/mnt/ssd/toolchain/gem5-env}
mkdir -p "$ENV_PREFIX/libpy"
ln -sf "$ENV_PREFIX"/lib/libpython3*.so* "$ENV_PREFIX/libpy/"
export PATH="$ENV_PREFIX/bin:$PATH"
export LD_LIBRARY_PATH="$ENV_PREFIX/libpy"
export LINKFLAGS_EXTRA="-Wl,-rpath,$ENV_PREFIX/libpy"
cd "$root/gem5"
scons build/RISCV/gem5.opt -j"${JOBS:-$(nproc)}" --ignore-style "$@"
