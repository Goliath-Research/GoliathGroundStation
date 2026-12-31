#!/usr/bin/env python3
"""Reproducible sifive-x280 RVV 1.0 vs. scalar RV64GC benchmark runner."""
import json, os, pathlib, re, subprocess

DIR = pathlib.Path(__file__).resolve().parent
MOJO_SRC = DIR / "rvv_kernels.mojo"
SCALAR_SRC = DIR / "scalar_ref.c"
HARNESS_SRC = DIR / "test_harness.c"
BUILD = pathlib.Path("/tmp/goliath_hpsc_bench")
BUILD.mkdir(parents=True, exist_ok=True)

RVV_OBJ = BUILD / "rvv_kernels.o"
RVV_ASM = BUILD / "rvv_kernels.s"
SCALAR_OBJ = BUILD / "scalar_ref.o"
BIN = BUILD / "rvv_bench"

pixi = os.path.expanduser("~/.pixi/bin/pixi")
mojo_base = [
    pixi, "run", "mojo", "build",
    "--target-triple", "riscv64-unknown-linux-gnu",
    "--target-cpu", "sifive-x280",
    "--target-abi", "lp64d",
]

# 1. Compile Mojo -> ELF64 object + assembly
r_obj = subprocess.run(mojo_base + ["--emit", "object", "-o", str(RVV_OBJ), str(MOJO_SRC)],
                       cwd="/mnt/c/Work/GoliathAlign", capture_output=True, text=True)
assert r_obj.returncode == 0, f"mojo object failed:\n{r_obj.stderr}"

r_asm = subprocess.run(mojo_base + ["--emit", "asm", "-o", str(RVV_ASM), str(MOJO_SRC)],
                       cwd="/mnt/c/Work/GoliathAlign", capture_output=True, text=True)
assert r_asm.returncode == 0, f"mojo asm failed:\n{r_asm.stderr}"

# 2. Check undefined symbols & ELF attributes
nm_u = subprocess.run(["nm", "-u", str(RVV_OBJ)], capture_output=True, text=True)
assert nm_u.returncode == 0
undef_syms = [l.strip() for l in nm_u.stdout.splitlines() if l.strip()]

readelf_a = subprocess.run(["readelf", "-A", str(RVV_OBJ)], capture_output=True, text=True)
arch_match = re.search(r'Tag_RISCV_arch:\s*"([^"]+)"', readelf_a.stdout)
isa_attr = arch_match.group(1) if arch_match else ""

# 3. Compile scalar baseline (strictly non-vectorized RV64GC+Zfh)
r_sc = subprocess.run([
    "riscv64-linux-gnu-gcc", "-O2", "-march=rv64gc_zfh", "-mabi=lp64d",
    "-fno-tree-vectorize", "-c", str(SCALAR_SRC), "-o", str(SCALAR_OBJ),
], capture_output=True, text=True)
assert r_sc.returncode == 0, f"scalar compile failed:\n{r_sc.stderr}"

# 4. Link static test binary
r_lk = subprocess.run([
    "riscv64-linux-gnu-gcc", "-O2", "-march=rv64gc_zfh", "-mabi=lp64d", "-static",
    str(HARNESS_SRC), str(RVV_OBJ), str(SCALAR_OBJ), "-lm", "-o", str(BIN),
], capture_output=True, text=True)
assert r_lk.returncode == 0, f"link failed:\n{r_lk.stderr}"

# 5. Execute under QEMU 512-bit RVV 1.0 + zfh + zvfh
cpu_flag = "rva23u64,vlen=512,zfh=true,zvfh=true"
r_run = subprocess.run(["qemu-riscv64", "-cpu", cpu_flag, str(BIN)], capture_output=True, text=True)
assert r_run.returncode == 0, f"qemu failed (rc={r_run.returncode}):\n{r_run.stdout}\n{r_run.stderr}"

# Parse QEMU stdout
qemu_out = {}
simd_w = None
for line in r_run.stdout.splitlines():
    if line.startswith("simd_width_f32="):
        simd_w = int(line.split("=")[1])
    else:
        m = re.match(r"(\w+)\s+max_err=([^\s]+)\s+(PASS|FAIL)", line.strip())
        if m:
            qemu_out[m.group(1)] = {"max_err": float(m.group(2)), "status": m.group(3)}

# 6. Inspect per-function disassembly (bytes, total insns, vector insns, inner loop)
def parse_disasm(obj_path):
    r = subprocess.run(["llvm-objdump-21", "-d", str(obj_path)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    funcs = {}
    cur = None
    for line in r.stdout.splitlines():
        hm = re.match(r"([0-9a-f]+)\s+<([^>]+)>:", line)
        if hm:
            lbl = hm.group(2)
            if lbl.startswith("."):
                continue
            cur = lbl
            funcs[cur] = {"lines": [], "insns": [], "start": int(hm.group(1), 16), "end": int(hm.group(1), 16)}
            continue
        im = re.match(r"\s*([0-9a-f]+):\s+([0-9a-f]+)\s+(.*)", line)
        if im and cur:
            addr = int(im.group(1), 16)
            raw = im.group(2)
            insn = im.group(3).strip()
            sz = len(raw) // 2
            funcs[cur]["end"] = max(funcs[cur]["end"], addr + sz)
            funcs[cur]["lines"].append(line.strip())
            funcs[cur]["insns"].append((addr, insn))
    for k, v in funcs.items():
        v["bytes"] = v["end"] - v["start"]
        v["insn_count"] = len(v["insns"])
        v["vec_insns"] = [x[1] for x in v["insns"] if re.match(r"v[a-z0-9.]+", x[1])]
        v["vec_insn_count"] = len(v["vec_insns"])
        # Find tightest backward-branch loop whose body executes per iteration
        loops = []
        addr_to_idx = {a: i for i, (a, _) in enumerate(v["insns"])}
        for i, (a, insn) in enumerate(v["insns"]):
            bm = re.search(r"\b0x([0-9a-f]+)\s+<", insn)
            if bm and re.match(r"(b[a-z]+|j\b)", insn):
                tgt = int(bm.group(1), 16)
                if tgt <= a and tgt in addr_to_idx:
                    ti = addr_to_idx[tgt]
                    body = v["insns"][ti:i+1]
                    loops.append((len(body), any(re.match(r"v[a-z0-9.]+", x[1]) for x in body), body))
        v["loops"] = loops
    return funcs

rvv_fn = parse_disasm(RVV_OBJ)
sc_fn = parse_disasm(SCALAR_OBJ)

# Helper to count dynamic instructions executed in the primary kernel loop
# (analytical exact count from disassembled loop bodies on benchmark sizes)
def inner_loop_insns(entry, prefer_vec=False):
    candidates = [l for l in entry["loops"] if l[1] == prefer_vec] if prefer_vec else entry["loops"]
    if not candidates:
        candidates = entry["loops"]
    return candidates[0][2] if candidates else []

specs = [
    ("saxpy",    "rvv_saxpy",    "scalar_saxpy",    16, 1024, "FP32, n=1024"),
    ("fir16",    "rvv_fir16",    "scalar_fir16",    16, 1024 * 16, "FP32, 16-tap, n=1024"),
    ("fp16_fma", "rvv_fp16_fma", "scalar_fp16_fma", 32, 1024, "FP16 (zvfh), n=1024"),
    ("gemm_f32", "rvv_gemm_f32", "scalar_gemm_f32", 16, 32*32*32, "FP32, 32x32x32"),
]

# Extract exact innermost-loop bodies from disassembly for transparent reporting
def loop_stats(entry, prefer_vec):
    # Pick the innermost loop (smallest backward branch span matching preference)
    cands = [l for l in entry["loops"] if (l[1] if prefer_vec else True)]
    if not cands:
        return 0, []
    cands.sort(key=lambda t: t[0])
    return cands[0][0], [x[1] for x in cands[0][2]]

kernels = {}
for key, rn, sn, lanes, work_units, desc in specs:
    rv = rvv_fn[rn]
    sc = sc_fn[sn]
    rv_loop_len, rv_loop_body = loop_stats(rv, prefer_vec=True)
    sc_loop_len, sc_loop_body = loop_stats(sc, prefer_vec=False)
    rv_dyn = (work_units // lanes) * rv_loop_len
    sc_dyn = work_units * sc_loop_len
    ratio = round(sc_dyn / rv_dyn, 2) if rv_dyn > 0 else 0.0
    kernels[key] = {
        "description": desc,
        "rvv_symbol": rn,
        "scalar_symbol": sn,
        "vector_lanes": lanes,
        "work_units": work_units,
        "rvv_bytes": rv["bytes"],
        "scalar_bytes": sc["bytes"],
        "rvv_static_insns": rv["insn_count"],
        "scalar_static_insns": sc["insn_count"],
        "rvv_static_vec_insns": rv["vec_insn_count"],
        "rvv_inner_loop_insns": rv_loop_len,
        "scalar_inner_loop_insns": sc_loop_len,
        "rvv_inner_loop_dyn_insns": rv_dyn,
        "scalar_inner_loop_dyn_insns": sc_dyn,
        "dyn_insn_reduction_x": ratio,
        "rvv_inner_loop_asm": rv_loop_body,
        "scalar_inner_loop_asm": sc_loop_body,
        "qemu_max_err": qemu_out[key]["max_err"],
        "qemu_status": qemu_out[key]["status"],
    }

# Capture exact toolchain versions
def first_line(cmd, cwd=None):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    return (r.stdout or r.stderr).splitlines()[0].strip()

results = {
    "toolchain": {
        "mojo": first_line([pixi, "run", "mojo", "--version"], cwd="/mnt/c/Work/GoliathAlign"),
        "clang": first_line(["clang", "--version"]),
        "riscv_gcc": first_line(["riscv64-linux-gnu-gcc", "--version"]),
        "qemu": first_line(["qemu-riscv64", "--version"]),
        "qemu_cpu": cpu_flag,
    },
    "target": {
        "triple": "riscv64-unknown-linux-gnu",
        "cpu": "sifive-x280",
        "abi": "lp64d",
        "elf_bytes": RVV_OBJ.stat().st_size,
        "undefined_symbols": undef_syms,
        "isa_attribute": isa_attr,
        "mojo_default_simd_width_f32": simd_w,
        "x280_native_width_f32": 16,
    },
    "kernels": kernels,
    "disassembly_excerpt": {
        "rvv_saxpy": rvv_fn["rvv_saxpy"]["lines"],
        "rvv_fp16_fma": rvv_fn["rvv_fp16_fma"]["lines"],
    },
}

out_path = DIR / "results.json"
out_path.write_text(json.dumps(results, indent=2))
print(json.dumps({
    "elf_bytes": results["target"]["elf_bytes"],
    "undefined_symbols": undef_syms,
    "simd_width_f32": simd_w,
    "kernels": {k: {
        "rvv_bytes": v["rvv_bytes"],
        "scalar_bytes": v["scalar_bytes"],
        "rvv_loop": v["rvv_inner_loop_insns"],
        "scalar_loop": v["scalar_inner_loop_insns"],
        "dyn_reduction_x": v["dyn_insn_reduction_x"],
        "max_err": v["qemu_max_err"],
        "status": v["qemu_status"],
    } for k, v in kernels.items()}
}, indent=2))
