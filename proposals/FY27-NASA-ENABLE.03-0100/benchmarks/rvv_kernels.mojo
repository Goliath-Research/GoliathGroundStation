from std.sys.info import simd_width_of

@export("rvv_saxpy")
def rvv_saxpy(
    n: Int,
    a: Float32,
    x: ImmPointer[Float32, ImmUnsafeUntrackedOrigin],
    y: MutPointer[Float32, MutUnsafeUntrackedOrigin],
) abi("C"):
    comptime W = 16  # 16 x f32 = 512 bits (SiFive X280 VLEN)
    var i = 0
    var va = SIMD[.float32, W](a)
    while i + W <= n:
        var vx = x.unsafe_offset(i).unsafe_load[width=W]()
        var vy = y.unsafe_offset(i).unsafe_load[width=W]()
        y.unsafe_offset(i).unsafe_store(va * vx + vy)
        i += W
    while i < n:
        y[unsafe_offset=i] = a * x[unsafe_offset=i] + y[unsafe_offset=i]
        i += 1

@export("rvv_fir16")
def rvv_fir16(
    n_out: Int,
    x: ImmPointer[Float32, ImmUnsafeUntrackedOrigin],
    h: ImmPointer[Float32, ImmUnsafeUntrackedOrigin],
    y: MutPointer[Float32, MutUnsafeUntrackedOrigin],
) abi("C"):
    comptime W = 16
    comptime TAPS = 16
    var i = 0
    while i + W <= n_out:
        var acc = SIMD[.float32, W](0.0)
        for k in range(TAPS):
            var hk = SIMD[.float32, W](h[unsafe_offset=k])
            var xv = x.unsafe_offset(i + k).unsafe_load[width=W]()
            acc = hk * xv + acc
        y.unsafe_offset(i).unsafe_store(acc)
        i += W
    while i < n_out:
        var acc: Float32 = 0.0
        for k in range(TAPS):
            acc = h[unsafe_offset=k] * x[unsafe_offset=i + k] + acc
        y[unsafe_offset=i] = acc
        i += 1

@export("rvv_fp16_fma")
def rvv_fp16_fma(
    n: Int,
    x: ImmPointer[Float16, ImmUnsafeUntrackedOrigin],
    y: ImmPointer[Float16, ImmUnsafeUntrackedOrigin],
    z: MutPointer[Float16, MutUnsafeUntrackedOrigin],
) abi("C"):
    comptime W = 32  # 32 x f16 = 512 bits (X280 VLEN with zvfh)
    var i = 0
    while i + W <= n:
        var vx = x.unsafe_offset(i).unsafe_load[width=W]()
        var vy = y.unsafe_offset(i).unsafe_load[width=W]()
        var vz = z.unsafe_offset(i).unsafe_load[width=W]()
        z.unsafe_offset(i).unsafe_store(vx * vy + vz)
        i += W
    while i < n:
        z[unsafe_offset=i] = x[unsafe_offset=i] * y[unsafe_offset=i] + z[unsafe_offset=i]
        i += 1

@export("rvv_gemm_f32")
def rvv_gemm_f32(
    M: Int,
    N: Int,
    K: Int,
    a: ImmPointer[Float32, ImmUnsafeUntrackedOrigin],
    b: ImmPointer[Float32, ImmUnsafeUntrackedOrigin],
    c: MutPointer[Float32, MutUnsafeUntrackedOrigin],
) abi("C"):
    if M <= 0 or N <= 0 or K <= 0:
        return
    comptime W = 16
    for i in range(M):
        var j = 0
        while j + W <= N:
            var acc = SIMD[.float32, W](0.0)
            for k in range(K):
                var av = SIMD[.float32, W](a[unsafe_offset=i * K + k])
                var bv = b.unsafe_offset(k * N + j).unsafe_load[width=W]()
                acc = av * bv + acc
            c.unsafe_offset(i * N + j).unsafe_store(acc)
            j += W
        while j < N:
            var acc: Float32 = 0.0
            for k in range(K):
                acc = a[unsafe_offset=i * K + k] * b[unsafe_offset=k * N + j] + acc
            c[unsafe_offset=i * N + j] = acc
            j += 1

@export("rvv_simd_width_f32")
def rvv_simd_width_f32() abi("C") -> Int:
    return simd_width_of[DType.float32]()
