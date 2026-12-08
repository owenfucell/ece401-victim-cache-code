/* Region-of-interest markers. On gem5 (RISC-V) these are m5ops
 * (custom-0 opcode 0x7b, func<<25; see gem5 util/m5/src/abi/riscv/m5op.S).
 * Build with -DNATIVE to run the same source on the host as a reference. */
#ifndef M5ROI_H
#define M5ROI_H
#ifdef NATIVE
static inline void roi_begin(void) {}
static inline void roi_end(void) {}
#else
static inline void roi_begin(void) { /* m5_reset_stats(0,0) */
    register long a0 __asm__("a0") = 0, a1 __asm__("a1") = 0;
    __asm__ volatile(".long 0x8000007b" : : "r"(a0), "r"(a1) : "memory");
}
static inline void roi_end(void) { /* m5_dump_stats(0,0) */
    register long a0 __asm__("a0") = 0, a1 __asm__("a1") = 0;
    __asm__ volatile(".long 0x8200007b" : : "r"(a0), "r"(a1) : "memory");
}
#endif
#endif
