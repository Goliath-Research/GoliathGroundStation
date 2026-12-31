#include <math.h>
#include <stdio.h>

extern void rvv_saxpy(long n, float a, const float *x, float *y);
extern void rvv_fir16(long n_out, const float *x, const float *h, float *y);
extern void rvv_fp16_fma(long n, const _Float16 *x, const _Float16 *y, _Float16 *z);
extern void rvv_gemm_f32(long M, long N, long K, const float *a, const float *b, float *c);
extern long rvv_simd_width_f32(void);

extern void scalar_saxpy(long n, float a, const float *x, float *y);
extern void scalar_fir16(long n_out, const float *x, const float *h, float *y);
extern void scalar_fp16_fma(long n, const _Float16 *x, const _Float16 *y, _Float16 *z);
extern void scalar_gemm_f32(long M, long N, long K, const float *a, const float *b, float *c);

int main(void) {
    int fails = 0;

    printf("simd_width_f32=%ld\n", rvv_simd_width_f32());

    /* 1. SAXPY (n=1024) */
    {
        enum { N = 1024 };
        float a = 2.5f, x[N], y_rvv[N], y_ref[N];
        for (int i = 0; i < N; ++i) {
            x[i] = 0.0625f * (float)(i % 64) - 2.0f;
            y_rvv[i] = y_ref[i] = -1.25f + 0.03125f * (float)(i % 32);
        }
        rvv_saxpy(N, a, x, y_rvv);
        scalar_saxpy(N, a, x, y_ref);
        float max_err = 0.0f;
        for (int i = 0; i < N; ++i) {
            float e = fabsf(y_rvv[i] - y_ref[i]);
            if (e > max_err) max_err = e;
        }
        int ok = (max_err <= 1e-6f);
        printf("saxpy max_err=%g %s\n", max_err, ok ? "PASS" : "FAIL");
        if (!ok) fails++;
    }

    /* 2. FIR16 (n_out=1024, input=1039) */
    {
        enum { NOUT = 1024, TAPS = 16 };
        float x[NOUT + TAPS - 1], h[TAPS], y_rvv[NOUT], y_ref[NOUT];
        for (int i = 0; i < NOUT + TAPS - 1; ++i) {
            x[i] = sinf(0.05f * (float)i) + 0.25f * cosf(0.13f * (float)i);
        }
        for (int k = 0; k < TAPS; ++k) {
            h[k] = 0.0625f * (float)((k < 8) ? (k + 1) : (16 - k));
        }
        rvv_fir16(NOUT, x, h, y_rvv);
        scalar_fir16(NOUT, x, h, y_ref);
        float max_err = 0.0f;
        for (int i = 0; i < NOUT; ++i) {
            float e = fabsf(y_rvv[i] - y_ref[i]);
            if (e > max_err) max_err = e;
        }
        int ok = (max_err <= 1e-5f);
        printf("fir16 max_err=%g %s\n", max_err, ok ? "PASS" : "FAIL");
        if (!ok) fails++;
    }

    /* 3. FP16 FMA (n=1024, zvfh) */
    {
        enum { N = 1024 };
        _Float16 x[N], y[N], z_rvv[N], z_ref[N];
        for (int i = 0; i < N; ++i) {
            x[i] = (_Float16)(0.125f * (float)((i % 32) + 1));
            y[i] = (_Float16)(0.75f + 0.0625f * (float)(i % 8));
            z_rvv[i] = z_ref[i] = (_Float16)(0.25f * (float)(i % 16));
        }
        rvv_fp16_fma(N, x, y, z_rvv);
        scalar_fp16_fma(N, x, y, z_ref);
        float max_err = 0.0f;
        for (int i = 0; i < N; ++i) {
            float e = fabsf((float)z_rvv[i] - (float)z_ref[i]);
            if (e > max_err) max_err = e;
        }
        int ok = (max_err <= 1e-2f);
        printf("fp16_fma max_err=%g %s\n", max_err, ok ? "PASS" : "FAIL");
        if (!ok) fails++;
    }

    /* 4. GEMM FP32 (32x32x32) */
    {
        enum { M = 32, N = 32, K = 32 };
        float a[M * K], b[K * N], c_rvv[M * N], c_ref[M * N];
        for (int i = 0; i < M * K; ++i) a[i] = 0.03125f * (float)((i % 17) - 8);
        for (int i = 0; i < K * N; ++i) b[i] = 0.03125f * (float)((i % 13) - 6);
        rvv_gemm_f32(M, N, K, a, b, c_rvv);
        scalar_gemm_f32(M, N, K, a, b, c_ref);
        float max_err = 0.0f;
        for (int i = 0; i < M * N; ++i) {
            float e = fabsf(c_rvv[i] - c_ref[i]);
            if (e > max_err) max_err = e;
        }
        int ok = (max_err <= 1e-5f);
        printf("gemm_f32 max_err=%g %s\n", max_err, ok ? "PASS" : "FAIL");
        if (!ok) fails++;
    }

    return fails ? 1 : 0;
}
