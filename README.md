# Victim caching on a gem5 RISC-V processor

Code, results and an interactive demonstration for an ECE 401 (Fall 2026, Lehigh
University) project that reproduces the victim cache of N. P. Jouppi, "Improving
Direct-Mapped Cache Performance by the Addition of a Small Fully-Associative Cache and
Prefetch Buffers", ISCA 1990 (DOI 10.1145/325164.325162), in gem5 v26 on an RV64GC system.

Group F: Weimin Fu, Yishan Wang, Yufei Zhang.

The mechanism is a new gem5 tags class, `VictimTags`: a direct-mapped array backed by an
N-entry fully-associative LRU victim cache. Behind a 4 KiB direct-mapped L1 data cache
with 16 B lines, four victim entries remove 73% of the conflict misses of the average
Embench-IoT program (13 programs, median 64%). IPC rises by 2% to 4% in geometric mean.

## Layout

| Path | Contents |
|---|---|
| `gem5-patch/` | our gem5 change as a patch against v26.0.0.0, and a readable copy of `victim_tags.{hh,cc}` |
| `configs/jouppi_se.py` | the simulated system: CPU model, cache geometry, victim-cache options |
| `workloads/src/` | our kernels `conflict`, `matmul`, `stream`, `hello`, and the region-of-interest markers |
| `workloads/embench/` | our gem5 harness for the Embench-IoT programs |
| `scripts/` | setup, build, single runs, verification, evaluation and analysis |
| `results/eval/raw.csv` | one row per evaluation simulation (1430 rows) |
| `results/data/` | the tables derived from `raw.csv`, one file per plot, and `summary.json` |
| `results/baseline/`, `results/sweep/`, `results/sweep-big/` | earlier baseline runs and the 32- to 128-entry runs on `matmul` |
| `demo/live/` | Victim Cache Live, a desktop program that animates the mechanism (see its README) |

## Installation

Tested on RHEL 9 with gcc 11.5 on x86-64.

```sh
# Python with headers and SCons, from conda-forge
conda create -y --override-channels -c conda-forge \
      -p /mnt/ssd/toolchain/gem5-env python=3.12 scons=4.8
# RISC-V cross compiler: zig 0.14.1 from https://ziglang.org/download/0.14.1/
#   sha256 24aeeec8af16c381934a6cd7d95c807a8cb2cf7df9fa40d359aa884195c4716c
#   unpack it and export ZIG=/path/to/zig
scripts/setup.sh         # clones gem5 v26.0.0.0 and Embench-IoT at pinned commits, applies the patch
ENV_PREFIX=/mnt/ssd/toolchain/gem5-env scripts/build_gem5.sh   # about 17 minutes with 18 jobs
workloads/build.sh       # RISC-V binaries and native reference binaries
```

`ENV_PREFIX` and `ZIG` default to the paths on our machine.

## Regenerating the results

```sh
scripts/verify.py        # 112 functional tests, prints ALL PASS       (about 15 s)
scripts/evaluate.py      # 1430 simulations -> results/eval/raw.csv    (about 12 min with 18 jobs)
scripts/analyze.py       # results/data/*.dat and the summary tables
scripts/demo.sh          # a one-minute command-line demonstration
```

`evaluate.py` keeps finished runs under `results/eval/runs/` and resumes after an
interruption. `analyze.py` reproduces the committed tables in `results/data/` byte for
byte; `summary.json` can differ in the last digit of a floating-point value.

## Single simulations

`scripts/run.sh OUTDIR WORKLOAD "ARGS" [options]` expands to

```sh
gem5/build/RISCV/gem5.opt -q --outdir=OUTDIR configs/jouppi_se.py [options] \
    workloads/bin/WORKLOAD.riscv --args "ARGS"
```

```sh
scripts/run.sh results/a emb-ud ""  --cpu minor                        # baseline
scripts/run.sh results/b emb-ud ""  --cpu minor --l1d-vc 4 --l1i-vc 4  # victim caches
scripts/run.sh results/c emb-ud ""  --cpu minor --l1d-assoc 0          # fully-associative reference
scripts/run.sh results/d conflict "4 10000" --l1d-vc 4 --vc-check      # with invariant checks
```

| Option | Default | Meaning |
|---|---|---|
| `--cpu {timing,minor,o3}` | timing | gem5 CPU model |
| `--line N` | 16 | cache line size in bytes, for the whole system |
| `--l1d-size`, `--l1i-size` | 4KiB | L1 sizes |
| `--l1d-assoc`, `--l1i-assoc` | 1 | L1 associativity; 0 selects fully associative with LRU |
| `--l2-size`, `--l2-assoc`, `--l2-lat` | 1MiB, 1, 10 | L2 geometry and latency in cycles |
| `--l1d-vc N`, `--l1i-vc N` | -1 | victim-cache entries; -1 selects the stock gem5 tags |
| `--vc-swap-lat C` | 1 | extra cycles for a victim-cache hit |
| `--vc-check` | off | check the `VictimTags` invariants after every update |

Statistics come from the first dump in `stats.txt`, which covers the region of interest
of the workload. The victim-cache counters are
`system.cpu.{d,i}cache.tags.victim.{hits,insertions}`.

## Demonstration

```sh
cd demo/live
cargo test --release     # the model against the directed test that gem5 passes
cargo run --release      # opens the window
```

macOS builds for Apple Silicon and Intel are on the Releases page.

## Third-party code

gem5 (BSD-3-Clause) and Embench-IoT (GPL-3.0) are fetched by `scripts/setup.sh` and are
kept out of this repository. The demonstration uses the CPUI library (Apache-2.0).
