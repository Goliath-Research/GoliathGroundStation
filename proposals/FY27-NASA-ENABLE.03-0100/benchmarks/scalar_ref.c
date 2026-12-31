#include <stddef.h>

void scalar_saxpy(long n, float a, const float *x, float *y) {
    for (long i = 0; i < n; ++i) {
        y[i] = a * x[i] + y[i];
    }
}

void scalar_fir16(long n_out, const float *x, const float *h, float *y) {
    for (long i = 0; i < n_out; ++i) {
        float acc = 0.0f;
        for (int k = 0; k < 16; ++k) {
            acc = h[k] * x[i + k] + acc;
        }
        y[i] = acc;
    }
}

void scalar_fp16_fma(long n, const _Float16 *x, const _Float16 *y, _Float16 *z) {
    for (long i = 0; i < n; ++i) {
        z[i] = x[i] * y[i] + z[i];
    }
}

void scalar_gemm_f32(long M, long N, long K, const float *a, const float *b, float *c) {
    for (long i = 0; i < M; ++i) {
        for (long j = 0; j < N; ++j) {
            float acc = 0.0f;
            for (long k = 0; k < K; ++k) {
                acc = a[i * K + k] * b[k * N + j] + acc;
            }
            c[i * N + j] = acc;
        }
    }
}
