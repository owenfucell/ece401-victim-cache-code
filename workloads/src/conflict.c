/* Directed conflict test: K addresses spaced exactly STRIDE bytes apart
 * (STRIDE = L1D size => all map to the same direct-mapped set) are read
 * round-robin ITERS times.
 * The K lines are written during setup, so compulsory misses fall before
 * the ROI. Expected L1D misses inside the ROI (one load per address/round):
 *   direct-mapped, K>=2           : K*ITERS           (every access misses)
 *   fully-associative LRU         : 0
 *   + E-entry LRU victim cache    : 0 if K <= E+1, else K*ITERS (LRU thrash)
 * MODE=1 turns every load into a read-modify-write (p[i] += 1); the final
 * values are checked, which exercises dirty lines moving DM <-> VC and being
 * written back / refetched when they leave the cache.
 * usage: conflict K ITERS [STRIDE] [MODE] */
#include <stdio.h>
#include <stdlib.h>
#include "m5roi.h"

#define MAXK 32
static char pool[(MAXK + 1) * 65536] __attribute__((aligned(65536)));

int main(int argc, char **argv) {
    int k = argc > 1 ? atoi(argv[1]) : 2;
    long iters = argc > 2 ? atol(argv[2]) : 10000;
    long stride = argc > 3 ? atol(argv[3]) : 4096;
    int mode = argc > 4 ? atoi(argv[4]) : 0;
    if (k < 1 || k > MAXK || stride < 64 || stride > 65536 || mode < 0 ||
        mode > 1) {
        fprintf(stderr, "bad args\n");
        return 2;
    }
    volatile long *p[MAXK];
    for (int i = 0; i < k; i++) {
        p[i] = (volatile long *)(pool + (long)i * stride);
        *p[i] = i + 1;
    }
    long sum = 0;
    roi_begin();
    if (mode == 0) {
        for (long it = 0; it < iters; it++)
            for (int i = 0; i < k; i++)
                sum += *p[i];
    } else {
        for (long it = 0; it < iters; it++)
            for (int i = 0; i < k; i++)
                *p[i] += 1;
    }
    roi_end();
    int ok = 1;
    if (mode == 0) {
        ok = sum == (long)k * (k + 1) / 2 * iters;
    } else {
        for (int i = 0; i < k; i++) {
            ok &= *p[i] == i + 1 + iters;
            sum += *p[i];
        }
    }
    printf("conflict k=%d iters=%ld stride=%ld mode=%d sum=%ld %s\n", k, iters,
           stride, mode, sum, ok ? "OK" : "WRONG");
    return ok ? 0 : 1;
}
