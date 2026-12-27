from .wasm_emit import WasmFunc, I32, F64
from .layout import *


def _emit_const_str(f: WasmFunc, s: bytes, addr: int = 0x2F60) -> None:
    for idx, ch in enumerate(s):
        f.i32_const(addr + idx).i32_const(ch).i32_store8()
    f.i32_const(addr).i32_const(len(s)).call(FN_STR_ALLOC).ret()


def build_leaf_to_string_v2() -> WasmFunc:
    """leaf_to_string_v2(tag: i32, val: f64) -> i32
    Drop-in replacement for build_leaf_to_string() supporting integers,
    fractional floats (0.5 -> "0.5", -0.5 -> "-0.5", 1.25 -> "1.25"),
    NaN, Infinity, -Infinity, TAG_OBJ, TAG_FN, bool, null, undefined, and strings.
    """
    f = WasmFunc([I32, F64], [I32], [(6, I32), (2, F64)])
    TAG, VAL, N, NEG, POS, END, TMP, IDX, AVAL, FRAC = range(10)

    # TAG_BIGINT -> exact 128-bit decimal string via FN_BI_TO_STR
    f.local_get(TAG).i32_const(TAG_BIGINT).i32_eq().if_()
    f.local_get(VAL).i32_trunc_f64_s().call(FN_BI_TO_STR).ret()
    f.end()

    # TAG_STR -> return str_id directly
    f.local_get(TAG).i32_const(TAG_STR).i32_eq().if_()
    f.local_get(VAL).i32_trunc_f64_s().ret()
    f.end()

    # TAG_UNDEF -> "undefined" (interned id 0)
    f.local_get(TAG).i32_const(TAG_UNDEF).i32_eq().if_().i32_const(0).ret().end()

    # TAG_NULL -> "null" (interned id 5)
    f.local_get(TAG).i32_const(TAG_NULL).i32_eq().if_().i32_const(5).ret().end()

    # TAG_BOOL -> "true" (6) / "false" (7)
    f.local_get(TAG).i32_const(TAG_BOOL).i32_eq().if_()
    f.local_get(VAL).f64_const(0.0).f64_ne().if_(I32).i32_const(6).else_().i32_const(7).end().ret()
    f.end()

    # TAG_OBJ -> "[object Object]"
    f.local_get(TAG).i32_const(TAG_OBJ).i32_eq().if_()
    _emit_const_str(f, b"[object Object]")
    f.end()

    # TAG_FN -> "function() {}"
    f.local_get(TAG).i32_const(TAG_FN).i32_eq().if_()
    _emit_const_str(f, b"function() {}")
    f.end()

    # NaN -> "NaN"
    f.local_get(VAL).local_get(VAL).f64_ne().if_()
    _emit_const_str(f, b"NaN")
    f.end()

    # Infinity -> "Infinity"
    f.local_get(VAL).f64_const(float("inf")).f64_eq().if_()
    _emit_const_str(f, b"Infinity")
    f.end()

    # -Infinity -> "-Infinity"
    f.local_get(VAL).f64_const(float("-inf")).f64_eq().if_()
    _emit_const_str(f, b"-Infinity")
    f.end()

    # Out-of-i32-range finite fallback
    f.local_get(VAL).f64_const(2000000000.0).f64_ge()
    f.local_get(VAL).f64_const(-2000000000.0).f64_le().i32_or().if_()
    f.i32_const(8).ret()
    f.end()

    # Sign handling in f64 so -0.5 sets NEG=1 while -0.0 stays NEG=0
    f.local_get(VAL).f64_const(0.0).f64_lt().if_()
    f.i32_const(1).local_set(NEG)
    f.local_get(VAL).f64_neg().local_set(AVAL)
    f.else_()
    f.i32_const(0).local_set(NEG)
    f.local_get(VAL).local_set(AVAL)
    f.end()

    # Split into integer part N and fractional part FRAC
    f.local_get(AVAL).i32_trunc_f64_s().local_set(N)
    f.local_get(AVAL).local_get(N).f64_convert_i32_s().f64_sub().local_set(FRAC)

    # Emit integer digits backwards from 0x2F60
    f.i32_const(0x2F60).local_set(POS)
    f.local_get(N).i32_eqz().if_()
    f.local_get(POS).i32_const(1).i32_sub().local_tee(POS).i32_const(48).i32_store8()
    f.else_()
    f.block().loop()
    f.local_get(N).i32_eqz().br_if(1)
    f.local_get(POS).i32_const(1).i32_sub().local_tee(POS)
    f.local_get(N).i32_const(10).i32_rem_s().i32_const(48).i32_add().i32_store8()
    f.local_get(N).i32_const(10).op(0x6D).local_set(N)
    f.br(0)
    f.end().end()
    f.end()

    # Prepend '-' if negative
    f.local_get(NEG).if_()
    f.local_get(POS).i32_const(1).i32_sub().local_tee(POS).i32_const(45).i32_store8()
    f.end()

    # Emit fractional part forwards from 0x2F60 (up to 6 decimal digits, trailing zeros stripped)
    f.i32_const(0x2F60).local_set(END)
    f.local_get(FRAC).f64_const(1000000.0).f64_mul().f64_const(0.5).f64_add().i32_trunc_f64_s().local_set(TMP)
    f.local_get(TMP).i32_const(0).i32_gt_s().if_()
    f.local_get(TMP).i32_const(1000000).i32_ge_s().if_()
    f.i32_const(999999).local_set(TMP)
    f.end()
    # Store '.' at 0x2F60
    f.i32_const(0x2F60).i32_const(46).i32_store8()
    # Fill 6 digits backwards from 0x2F66 down to 0x2F61 (preserving leading zeros)
    f.i32_const(0x2F66).local_set(IDX)
    f.block().loop()
    f.local_get(IDX).i32_const(0x2F61).i32_lt_s().br_if(1)
    f.local_get(IDX)
    f.local_get(TMP).i32_const(10).i32_rem_s().i32_const(48).i32_add().i32_store8()
    f.local_get(TMP).i32_const(10).op(0x6D).local_set(TMP)
    f.local_get(IDX).i32_const(1).i32_sub().local_set(IDX)
    f.br(0)
    f.end().end()
    # Trim trailing '0' digits
    f.i32_const(0x2F67).local_set(END)
    f.block().loop()
    f.local_get(END).i32_const(0x2F61).i32_le_s().br_if(1)
    f.local_get(END).i32_const(1).i32_sub().i32_load8_u().i32_const(48).i32_ne().br_if(1)
    f.local_get(END).i32_const(1).i32_sub().local_set(END)
    f.br(0)
    f.end().end()
    f.end()

    # Allocate and return string
    f.local_get(POS).local_get(END).local_get(POS).i32_sub().call(FN_STR_ALLOC)
    return f
