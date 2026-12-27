"""Standalone pure Wasm32 leaf for ES2025 Math.f16round(x)."""

from .wasm_emit import WasmFunc, I32, I64, F64, VOID, sleb


def _i64_const(f: WasmFunc, v: int) -> WasmFunc:
    # Wasm i64.const takes a signed 64-bit LEB128 immediate.
    if v >= (1 << 63):
        v -= (1 << 64)
    return f.op(0x42).op(*sleb(v))


def build_leaf_math_f16round() -> WasmFunc:
    """Math.f16round(x: f64) -> f64: IEEE 754 binary16 round-to-nearest-even.

    Pure leaf (zero memory accesses, zero calls, MVP Wasm opcodes only).
    """
    # Params:
    #   local 0: x (F64)
    # Locals:
    #   local 1: bits (I64)
    #   local 2: sign (I64)
    #   local 3: abs_bits (I64)
    #   local 4: tmp (I64)
    #   local 5: exp (I32)
    #   local 6: shift (I64)
    f = WasmFunc([F64], [F64], [(4, I64), (1, I32), (1, I64)])

    # bits = i64.reinterpret_f64(x)
    f.local_get(0).op(0xBD).local_tee(1)

    # sign = bits & 0x8000_0000_0000_0000
    _i64_const(f, 0x8000000000000000).op(0x83).local_set(2)

    # abs_bits = bits & 0x7FFF_FFFF_FFFF_FFFF
    f.local_get(1)
    _i64_const(f, 0x7FFFFFFFFFFFFFFF).op(0x83).local_tee(3)

    # exp = i32.wrap_i64(abs_bits >> 52)
    _i64_const(f, 52).op(0x88).op(0xA7).local_tee(5)

    # Case 1: NaN or Infinity (exp == 2047) -> return x unchanged
    f.i32_const(2047).i32_eq().if_(VOID)
    f.local_get(0).ret()
    f.end()

    # Case 2: Overflow (exp >= 1039, i.e. |x| >= 2^16) -> return ±Infinity
    f.local_get(5).i32_const(1039).i32_ge_s().if_(VOID)
    f.local_get(2)
    _i64_const(f, 0x7FF0000000000000).op(0x84).op(0xBF).ret()
    f.end()

    # Case 3: Normal f16 range (1009 <= exp <= 1038, i.e. 2^-14 <= |x| < 2^16)
    # Drop lower 42 bits of mantissa with round-to-nearest, ties-to-even.
    f.local_get(5).i32_const(1009).i32_ge_s().if_(VOID)
    # tmp = (abs_bits + 0x0000_01FF_FFFF_FFFF + ((abs_bits >> 42) & 1)) & ~0x0000_03FF_FFFF_FFFF
    f.local_get(3)
    _i64_const(f, 0x000001FFFFFFFFFF).op(0x7C)
    f.local_get(3)
    _i64_const(f, 42).op(0x88)
    _i64_const(f, 1).op(0x83)
    f.op(0x7C)
    _i64_const(f, 0xFFFFFC0000000000).op(0x83)
    f.local_tee(4)

    # If rounding carried into exp == 1039 (|x| >= 65520.0), return ±Infinity
    _i64_const(f, 0x40F0000000000000).op(0x5A).if_(VOID)  # i64.ge_u
    f.local_get(2)
    _i64_const(f, 0x7FF0000000000000).op(0x84).op(0xBF).ret()
    f.end()

    # Return f64.reinterpret_i64(sign | tmp)
    f.local_get(2).local_get(4).op(0x84).op(0xBF).ret()
    f.end()

    # Case 4: Underflow to ±0.0 (exp < 998, i.e. |x| < 2^-25, including ±0.0)
    f.local_get(5).i32_const(998).i32_lt_s().if_(VOID)
    f.local_get(2).op(0xBF).ret()
    f.end()

    # Case 5: Subnormal f16 range (998 <= exp <= 1008, i.e. 2^-25 <= |x| < 2^-14)
    # mant = (1 << 52) | (abs_bits & 0x000F_FFFF_FFFF_FFFF)
    f.local_get(3)
    _i64_const(f, 0x000FFFFFFFFFFFFF).op(0x83)
    _i64_const(f, 0x0010000000000000).op(0x84)
    f.local_set(4)

    # shift = i64.extend_i32_u(1051 - exp)  (in 43..53)
    f.i32_const(1051).local_get(5).i32_sub().op(0xAD).local_set(6)

    # q = (mant + ((1 << (shift - 1)) - 1) + ((mant >> shift) & 1)) >> shift
    f.local_get(4)
    _i64_const(f, 1)
    f.local_get(6)
    _i64_const(f, 1).op(0x7D)  # i64.sub
    f.op(0x86)  # i64.shl
    _i64_const(f, 1).op(0x7D)  # i64.sub
    f.op(0x7C)  # i64.add
    f.local_get(4).local_get(6).op(0x88)  # i64.shr_u
    _i64_const(f, 1).op(0x83)  # i64.and
    f.op(0x7C)  # i64.add
    f.local_get(6).op(0x88)  # i64.shr_u

    # Result magnitude is f64(i32(q)) * 2^-24 (exact for q in 0..1024), then restore sign bit.
    f.op(0xA7)  # i32.wrap_i64
    f.f64_convert_i32_s()
    f.f64_const(2.0 ** -24).f64_mul()
    f.op(0xBD)  # i64.reinterpret_f64
    f.local_get(2).op(0x84)  # i64.or
    f.op(0xBF)  # f64.reinterpret_i64
    return f
