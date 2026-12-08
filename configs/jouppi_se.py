"""Baseline system for reproducing Jouppi (ISCA 1990) on gem5 RISC-V, SE mode.

Defaults follow the paper's baseline (Section 2): split 4 KB direct-mapped
L1 I/D caches with 16 B lines in front of a 1 MB direct-mapped L2.

Known, documented departures from the paper (gem5 classic constraints):
  * gem5 uses ONE system-wide line size, so the L2 has 16 B lines too
    (the paper's L2 uses 128 B lines).
  * Miss penalties come from the simulated L2/DRAM timing, not from the
    paper's fixed 24 / 320 instruction-time penalties.

Region of interest: workloads call m5_reset_stats / m5_dump_stats around
their kernel, so the FIRST stats dump in m5out/stats.txt is the ROI.

usage:
  gem5.opt configs/jouppi_se.py [options] BINARY [--args "a b c"]
"""

import argparse

import m5
from m5.objects import *

p = argparse.ArgumentParser()
p.add_argument("binary")
p.add_argument("--args", default="", help="workload arguments (one string)")
p.add_argument("--cpu", choices=["timing", "minor", "o3"], default="timing")
p.add_argument("--clock", default="1GHz")
p.add_argument("--line", type=int, default=16, help="cache line size (B)")
p.add_argument("--l1i-size", default="4KiB")
p.add_argument("--l1i-assoc", type=int, default=1, help="0 = fully assoc")
p.add_argument("--l1d-size", default="4KiB")
p.add_argument("--l1d-assoc", type=int, default=1, help="0 = fully assoc")
p.add_argument("--l1-lat", type=int, default=1, help="L1 tag+data cycles")
p.add_argument("--l2-size", default="1MiB")
p.add_argument("--l2-assoc", type=int, default=1)
p.add_argument("--l2-lat", type=int, default=10, help="L2 tag+data cycles")
p.add_argument("--no-l2", action="store_true")
p.add_argument("--l1d-vc", type=int, default=-1,
               help="L1D victim-cache entries (VictimTags); -1 = stock tags")
p.add_argument("--l1i-vc", type=int, default=-1,
               help="L1I victim-cache entries (VictimTags); -1 = stock tags")
p.add_argument("--vc-swap-lat", type=int, default=1,
               help="extra cycles for a victim-cache hit (swap)")
p.add_argument("--vc-check", action="store_true",
               help="check VictimTags invariants after every update (slow)")
args = p.parse_args()


def size_bytes(s):
    return int(m5.util.convert.toMemorySize(s))


def assoc_of(size, assoc):
    """assoc 0 means fully associative (one set, LRU)."""
    return size_bytes(size) // args.line if assoc == 0 else assoc


def make_cache(size, assoc, lat, mshrs, is_l2=False, vc=-1):
    c = Cache(
        size=size,
        assoc=assoc_of(size, assoc),
        tag_latency=lat,
        data_latency=lat,
        response_latency=lat,
        mshrs=mshrs,
        tgts_per_mshr=20 if is_l2 else 8,
        replacement_policy=LRURP(),
    )
    if vc >= 0:
        if assoc != 1:
            raise SystemExit("a victim cache needs a direct-mapped L1")
        c.tags = VictimTags(
            vc_entries=vc,
            swap_latency=args.vc_swap_lat,
            check_invariants=args.vc_check,
        )
    return c


system = System()
system.clk_domain = SrcClockDomain(clock=args.clock, voltage_domain=VoltageDomain())
system.mem_mode = "timing"
system.mem_ranges = [AddrRange("512MiB")]
system.cache_line_size = args.line

cpu_cls = {
    "timing": RiscvTimingSimpleCPU,
    "minor": RiscvMinorCPU,
    "o3": RiscvO3CPU,
}[args.cpu]
system.cpu = cpu_cls()
if args.cpu == "o3":
    # O3 fetch buffer must not exceed the cache line size.
    system.cpu.fetchBufferSize = min(64, args.line)

system.cpu.icache = make_cache(
    args.l1i_size, args.l1i_assoc, args.l1_lat, 4, vc=args.l1i_vc
)
system.cpu.dcache = make_cache(
    args.l1d_size, args.l1d_assoc, args.l1_lat, 4, vc=args.l1d_vc
)
system.cpu.icache_port = system.cpu.icache.cpu_side
system.cpu.dcache_port = system.cpu.dcache.cpu_side

system.membus = SystemXBar()
if args.no_l2:
    system.cpu.icache.mem_side = system.membus.cpu_side_ports
    system.cpu.dcache.mem_side = system.membus.cpu_side_ports
else:
    system.l2bus = L2XBar()
    system.cpu.icache.mem_side = system.l2bus.cpu_side_ports
    system.cpu.dcache.mem_side = system.l2bus.cpu_side_ports
    system.l2cache = make_cache(
        args.l2_size, args.l2_assoc, args.l2_lat, 16, is_l2=True
    )
    system.l2cache.cpu_side = system.l2bus.mem_side_ports
    system.l2cache.mem_side = system.membus.cpu_side_ports

system.cpu.createInterruptController()
system.system_port = system.membus.cpu_side_ports

system.mem_ctrl = MemCtrl()
system.mem_ctrl.dram = DDR3_1600_8x8()
system.mem_ctrl.dram.range = system.mem_ranges[0]
system.mem_ctrl.port = system.membus.mem_side_ports

system.workload = SEWorkload.init_compatible(args.binary)
process = Process()
process.cmd = [args.binary] + args.args.split()
system.cpu.workload = process
system.cpu.createThreads()

root = Root(full_system=False, system=system)
m5.instantiate()
exit_event = m5.simulate()
print(f"Exiting @ tick {m5.curTick()} because {exit_event.getCause()}")
code = exit_event.getCode()
if code != 0:
    print(f"workload exit code {code}")
