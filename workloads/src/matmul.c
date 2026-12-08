/* Naive ijk double matrix multiply, N x N (default 64: 32 KB per matrix). */
#include <stdio.h>
#include <stdlib.h>
#include "m5roi.h"

int main(int argc, char **argv) {
    int n = argc > 1 ? atoi(argv[1]) : 64;
    double *a = malloc(sizeof(double) * n * n), *b = malloc(sizeof(double) * n * n),
           *c = malloc(sizeof(double) * n * n);
    if (!a || !b || !c) return 2;
    for (int i = 0; i < n * n; i++) {
        a[i] = (double)(i % 17) - 8.0;
        b[i] = (double)(i % 13) * 0.5;
        c[i] = 0.0;
    }
    roi_begin();
    for (int i = 0; i < n; i++)
        for (int j = 0; j < n; j++) {
            double s = 0.0;
            for (int k = 0; k < n; k++) s += a[i * n + k] * b[k * n + j];
            c[i * n + j] = s;
        }
    roi_end();
    double chk = 0.0;
    for (int i = 0; i < n * n; i++) chk += c[i] * (double)((i % 7) + 1);
    printf("matmul n=%d checksum=%.6f\n", n, chk);
    return 0;
}
