from .wasm_emit import WasmFunc, I32, F64


def build_stdlib_bigint_as_int_n() -> WasmFunc:
    """BigInt.asIntN(bits, val) / BigInt.asUintN(bits, val):
    (bits: i32, val: f64, is_unsigned: i32) -> f64.
    Wraps val to a signed (is_unsigned == 0) or unsigned (is_unsigned != 0)
    N-bit integer for 0 <= bits <= 53.
    """
    # params: 0=bits (i32), 1=val (f64), 2=is_unsigned (i32)
    # locals: 3=i (i32), 4=mod (f64), 5=r (f64), 6=half (f64)
    f = WasmFunc([I32, F64, I32], [F64], [(1, I32), (3, F64)])
    BITS, VAL, IS_UNSIGNED = 0, 1, 2
    I, MOD, R, HALF = 3, 4, 5, 6

    # If bits <= 0, result is always 0n
    f.local_get(BITS).i32_const(0).i32_le_s()
    f.if_()
    f.f64_const(0.0).ret()
    f.end()

    # Ensure val is an integer
    f.local_get(VAL).f64_trunc().local_set(VAL)

    # If bits > 53, return val as-is (normalized +0.0)
    f.local_get(BITS).i32_const(53).i32_gt_s()
    f.if_()
    f.local_get(VAL).f64_const(0.0).f64_add().ret()
    f.end()

    # Compute mod = 2^bits (exact in f64 for 1 <= bits <= 53)
    f.f64_const(1.0).local_set(MOD)
    f.i32_const(0).local_set(I)
    f.block()
    f.loop()
    f.local_get(I).local_get(BITS).i32_ge_s().br_if(1)
    f.local_get(MOD).f64_const(2.0).f64_mul().local_set(MOD)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end()
    f.end()

    # r = val - floor(val / mod) * mod, normalized to [0, mod)
    f.local_get(VAL)
    f.local_get(VAL).local_get(MOD).f64_div().f64_floor().local_get(MOD).f64_mul()
    f.f64_sub()
    f.f64_const(0.0).f64_add()
    f.local_set(R)

    f.local_get(R).local_get(MOD).f64_ge()
    f.if_()
    f.local_get(R).local_get(MOD).f64_sub().local_set(R)
    f.end()

    # Signed wrapping: if is_unsigned == 0 and r >= 2^(bits - 1), r -= 2^bits
    f.local_get(IS_UNSIGNED).i32_eqz()
    f.if_()
    f.local_get(MOD).f64_const(0.5).f64_mul().local_set(HALF)
    f.local_get(R).local_get(HALF).f64_ge()
    f.if_()
    f.local_get(R).local_get(MOD).f64_sub().local_set(R)
    f.end()
    f.end()

    f.local_get(R)
    return f
