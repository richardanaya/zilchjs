from .wasm_emit import WasmFunc, I32, F64
from .layout import *

# ============================================================
# DOD Number Formatting Stdlib Helpers (toString(radix), toFixed)
# ============================================================

SCRATCH_BUF = 0x0500
SCRATCH_REV = 0x0580


def build_stdlib_num_to_radix() -> WasmFunc:
    """stdlib_num_to_radix(val: f64, radix: i32) -> i32 (str_id)"""
    # params: 0=val(f64), 1=radix(i32)
    # locals: 2=n, 3=neg, 4=pos, 5=dig, 6=len, 7=i
    f = WasmFunc([F64, I32], [I32], [(6, I32)])
    VAL, RADIX, N, NEG, POS, DIG, LEN, I = range(8)

    # Clamp/default radix to 10 if outside 2..36
    f.local_get(RADIX).i32_const(2).i32_lt_s()
    f.local_get(RADIX).i32_const(36).i32_gt_s().i32_or().if_()
    f.i32_const(10).local_set(RADIX)
    f.end()

    # Convert val to i32 and handle sign
    f.i32_const(0).local_set(NEG)
    f.local_get(VAL).i32_trunc_f64_s().local_tee(N).i32_const(0).i32_lt_s().if_()
    f.i32_const(1).local_set(NEG)
    f.i32_const(0).local_get(N).i32_sub().local_set(N)
    f.end()

    # Format digits backwards from SCRATCH_REV
    f.i32_const(SCRATCH_REV).local_set(POS)
    f.local_get(N).i32_eqz().if_()
    f.local_get(POS).i32_const(1).i32_sub().local_tee(POS).i32_const(48).i32_store8()
    f.else_()
    f.block().loop()
    f.local_get(N).i32_eqz().br_if(1)
    f.local_get(N).local_get(RADIX).i32_rem_s().local_set(DIG)
    f.local_get(N).local_get(RADIX).op(0x6D).local_set(N)
    f.local_get(POS).i32_const(1).i32_sub().local_tee(POS)
    f.local_get(DIG).i32_const(10).i32_lt_s().if_(I32)
    f.local_get(DIG).i32_const(48).i32_add()
    f.else_()
    f.local_get(DIG).i32_const(87).i32_add()
    f.end()
    f.i32_store8()
    f.br(0)
    f.end().end()
    f.end()

    # Prepend '-' if negative
    f.local_get(NEG).if_()
    f.local_get(POS).i32_const(1).i32_sub().local_tee(POS).i32_const(45).i32_store8()
    f.end()

    # Copy to SCRATCH_BUF (0x0500)
    f.i32_const(SCRATCH_REV).local_get(POS).i32_sub().local_set(LEN)
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)
    f.i32_const(SCRATCH_BUF).local_get(I).i32_add()
    f.local_get(POS).local_get(I).i32_add().i32_load8_u().i32_store8()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.i32_const(SCRATCH_BUF).local_get(LEN).call(FN_STR_ALLOC)
    return f


def build_stdlib_num_to_fixed() -> WasmFunc:
    """stdlib_num_to_fixed(val: f64, digits: i32) -> i32 (str_id)"""
    # params: 0=val(f64), 1=digits(i32)
    # locals: 2=neg, 3=len, 4=ipart, 5=pos, 6=i, 7=d (i32); 8=scale, 9=frac (f64)
    f = WasmFunc([F64, I32], [I32], [(6, I32), (2, F64)])
    VAL, DIGITS, NEG, LEN, IPART, POS, I, D, SCALE, FRAC = range(10)

    # Clamp digits to 0..10
    f.local_get(DIGITS).i32_const(0).i32_lt_s().if_()
    f.i32_const(0).local_set(DIGITS)
    f.end()
    f.local_get(DIGITS).i32_const(10).i32_gt_s().if_()
    f.i32_const(10).local_set(DIGITS)
    f.end()

    # Handle negative val
    f.i32_const(0).local_set(NEG)
    f.local_get(VAL).f64_const(0.0).f64_lt().if_()
    f.i32_const(1).local_set(NEG)
    f.local_get(VAL).f64_abs().local_set(VAL)
    f.end()

    # Compute scale = 10^digits
    f.f64_const(1.0).local_set(SCALE)
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(DIGITS).i32_ge_s().br_if(1)
    f.local_get(SCALE).f64_const(10.0).f64_mul().local_set(SCALE)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # Round val at digits decimal places: val = val + 0.5 / scale
    f.local_get(VAL).f64_const(0.5).local_get(SCALE).f64_div().f64_add().local_set(VAL)

    # Extract integer part and fractional part
    f.local_get(VAL).f64_floor().i32_trunc_f64_s().local_set(IPART)
    f.local_get(VAL).local_get(VAL).f64_floor().f64_sub().local_set(FRAC)

    # Write into SCRATCH_BUF (0x0500)
    f.i32_const(0).local_set(LEN)
    f.local_get(NEG).if_()
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add().i32_const(45).i32_store8()
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)
    f.end()

    # Format integer part backwards into SCRATCH_REV
    f.i32_const(SCRATCH_REV).local_set(POS)
    f.local_get(IPART).i32_eqz().if_()
    f.local_get(POS).i32_const(1).i32_sub().local_tee(POS).i32_const(48).i32_store8()
    f.else_()
    f.block().loop()
    f.local_get(IPART).i32_eqz().br_if(1)
    f.local_get(POS).i32_const(1).i32_sub().local_tee(POS)
    f.local_get(IPART).i32_const(10).i32_rem_s().i32_const(48).i32_add().i32_store8()
    f.local_get(IPART).i32_const(10).op(0x6D).local_set(IPART)
    f.br(0)
    f.end().end()
    f.end()

    # Copy integer digits to SCRATCH_BUF + LEN
    f.local_get(POS).local_set(I)
    f.block().loop()
    f.local_get(I).i32_const(SCRATCH_REV).i32_ge_s().br_if(1)
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add()
    f.local_get(I).i32_load8_u().i32_store8()
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # Fractional part if digits > 0
    f.local_get(DIGITS).i32_const(0).i32_gt_s().if_()
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add().i32_const(46).i32_store8()
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(DIGITS).i32_ge_s().br_if(1)
    f.local_get(FRAC).f64_const(10.0).f64_mul().local_set(FRAC)
    f.local_get(FRAC).f64_floor().i32_trunc_f64_s().local_set(D)
    f.local_get(D).i32_const(9).i32_gt_s().if_()
    f.i32_const(9).local_set(D)
    f.end()
    f.local_get(D).i32_const(0).i32_lt_s().if_()
    f.i32_const(0).local_set(D)
    f.end()
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add()
    f.local_get(D).i32_const(48).i32_add().i32_store8()
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)
    f.local_get(FRAC).local_get(D).f64_convert_i32_s().f64_sub().local_set(FRAC)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.end()

    f.i32_const(SCRATCH_BUF).local_get(LEN).call(FN_STR_ALLOC)
    return f
