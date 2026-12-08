/* Our replacement for Embench's support/main.c: same call sequence, but the
 * timed region is the gem5 ROI (m5 reset/dump stats) and the self-check result
 * is printed so runs can be compared against the native build. */
#include <stdio.h>
#include "support.h"
#include "../src/m5roi.h"

void initialise_board(void) {}
void start_trigger(void) { roi_begin(); }
void stop_trigger(void) { roi_end(); }

int main(void) {
    volatile int result;
    initialise_board();
    initialise_benchmark();
    warm_caches(WARMUP_HEAT);
    start_trigger();
    result = benchmark();
    stop_trigger();
    int correct = verify_benchmark(result);
    printf(BENCH_NAME " correct=%d\n", correct);
    return !correct;
}
