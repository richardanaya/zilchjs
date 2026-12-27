from .wasm_emit import WasmFunc, I32, F64
from .layout import STR_OFF_BASE, STR_LEN_BASE, STR_DATA_BASE

PRNG_STATE_ADDR = 0x05F0
PRNG_DEFAULT_SEED = 0x92D68CA2 - (1 << 32)  # 2463534242 as signed i32


def build_stdlib_math_random() -> WasmFunc:
    """stdlib_math_random() -> f64: xorshift32 PRNG returning a float in [0.0, 1.0)."""
    # locals: 0=s
    f = WasmFunc([], [F64], [(1, I32)])
    S = 0

    f.i32_const(PRNG_STATE_ADDR).i32_load().local_tee(S)
    f.i32_eqz().if_()
    f.i32_const(PRNG_DEFAULT_SEED).local_set(S)
    f.end()

    # s ^= s << 13
    f.local_get(S).local_get(S).i32_const(13).i32_shl().i32_xor().local_set(S)
    # s ^= s >>> 17
    f.local_get(S).local_get(S).i32_const(17).i32_shr_u().i32_xor().local_set(S)
    # s ^= s << 5
    f.local_get(S).local_get(S).i32_const(5).i32_shl().i32_xor().local_set(S)

    f.i32_const(PRNG_STATE_ADDR).local_get(S).i32_store()

    # f64.convert_i32_u(s) / 4294967296.0
    f.local_get(S).op(0xB8).f64_const(4294967296.0).f64_div()
    return f


def build_stdlib_str_locale_cmp() -> WasmFunc:
    """stdlib_str_locale_cmp(a_id: i32, b_id: i32) -> i32: lexicographical byte comparison."""
    # params: 0=a_id, 1=b_id
    # locals: 2=off_a, 3=len_a, 4=off_b, 5=len_b, 6=min_len, 7=i, 8=ba, 9=bb
    f = WasmFunc([I32, I32], [I32], [(8, I32)])
    A_ID, B_ID = 0, 1
    OFF_A, LEN_A, OFF_B, LEN_B, MIN_LEN, I, BA, BB = 2, 3, 4, 5, 6, 7, 8, 9

    f.i32_const(STR_OFF_BASE).local_get(A_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(OFF_A)
    f.i32_const(STR_LEN_BASE).local_get(A_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN_A)
    f.i32_const(STR_OFF_BASE).local_get(B_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(OFF_B)
    f.i32_const(STR_LEN_BASE).local_get(B_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN_B)

    f.local_get(LEN_A).local_get(LEN_B).i32_lt_s().if_()
    f.local_get(LEN_A).local_set(MIN_LEN)
    f.else_()
    f.local_get(LEN_B).local_set(MIN_LEN)
    f.end()

    f.i32_const(0).local_set(I)
    f.block()
    f.loop()
    f.local_get(I).local_get(MIN_LEN).i32_ge_s().br_if(1)

    f.i32_const(STR_DATA_BASE).local_get(OFF_A).i32_add().local_get(I).i32_add().i32_load8_u().local_set(BA)
    f.i32_const(STR_DATA_BASE).local_get(OFF_B).i32_add().local_get(I).i32_add().i32_load8_u().local_set(BB)

    f.local_get(BA).local_get(BB).i32_lt_s().if_()
    f.i32_const(-1).ret()
    f.end()

    f.local_get(BA).local_get(BB).i32_gt_s().if_()
    f.i32_const(1).ret()
    f.end()

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end()
    f.end()

    f.local_get(LEN_A).local_get(LEN_B).i32_lt_s().if_()
    f.i32_const(-1).ret()
    f.end()

    f.local_get(LEN_A).local_get(LEN_B).i32_gt_s().if_()
    f.i32_const(1).ret()
    f.end()

    f.i32_const(0)
    return f
