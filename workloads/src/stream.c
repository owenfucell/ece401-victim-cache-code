/* Sequential read of an int array (default 64 KB), REPS times. */
#include <stdio.h>
#include <stdlib.h>
#include "m5roi.h"

int main(int argc, char **argv) {
    long n = argc > 1 ? atol(argv[1]) : 16384;
    int reps = argc > 2 ? atoi(argv[2]) : 4;
    int *a = malloc(sizeof(int) * n);
    if (!a) return 2;
    for (long i = 0; i < n; i++) a[i] = (int)(i * 2654435761u >> 7);
    long long sum = 0;
    roi_begin();
    for (int r = 0; r < reps; r++)
        for (long i = 0; i < n; i++) sum += a[i];
    roi_end();
    printf("stream n=%ld reps=%d sum=%lld\n", n, reps, sum);
    return 0;
}
