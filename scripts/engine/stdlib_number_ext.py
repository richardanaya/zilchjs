"""Number.prototype.toPrecision(prec) stdlib function for zerolang-js-wasm."""

from .wasm_emit import WasmFunc, I32, F64
from .layout import FN_STR_ALLOC

SCRATCH_BUF = 0x0500
SCRATCH_DIGITS = 0x0540
SCRATCH_REV = 0x0580


def build_stdlib_num_to_precision() -> WasmFunc:
    """stdlib_num_to_precision(val: f64, prec: i32) -> i32 (str_id)

    ECMA-262 Number.prototype.toPrecision(precision):
    Formats an f64 to `prec` significant digits (clamped to 1..21) as a JS string.
    Handles NaN, Infinity, -Infinity, zero, negative numbers, fixed notation,
    and exponential notation (when exp < -6 or exp >= prec).
    """
    # params: 0=val(f64), 1=prec(i32)
    # locals: 2=neg, 3=len, 4=exp, 5=pos, 6=i, 7=d (i32); 8=mant, 9=scale (f64)
    f = WasmFunc([F64, I32], [I32], [(6, I32), (2, F64)])
    VAL, PREC, NEG, LEN, EXP, POS, I, D, MANT, SCALE = range(10)

    # NaN check: val != val -> "NaN"
    f.local_get(VAL).local_get(VAL).f64_ne().if_()
    f.i32_const(SCRATCH_BUF).i32_const(78).i32_store8()       # 'N'
    f.i32_const(SCRATCH_BUF + 1).i32_const(97).i32_store8()   # 'a'
    f.i32_const(SCRATCH_BUF + 2).i32_const(78).i32_store8()   # 'N'
    f.i32_const(SCRATCH_BUF).i32_const(3).call(FN_STR_ALLOC).ret()
    f.end()

    # Handle sign
    f.i32_const(0).local_set(NEG)
    f.local_get(VAL).f64_const(0.0).f64_lt().if_()
    f.i32_const(1).local_set(NEG)
    f.local_get(VAL).f64_abs().local_set(VAL)
    f.end()

    # Infinity check: val - val != 0.0 -> "Infinity" or "-Infinity"
    f.local_get(VAL).local_get(VAL).f64_sub().f64_const(0.0).f64_ne().if_()
    f.i32_const(0).local_set(LEN)
    f.local_get(NEG).if_()
    f.i32_const(SCRATCH_BUF).i32_const(45).i32_store8()       # '-'
    f.i32_const(1).local_set(LEN)
    f.end()
    for ch in b"Infinity":
        f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add().i32_const(ch).i32_store8()
        f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)
    f.i32_const(SCRATCH_BUF).local_get(LEN).call(FN_STR_ALLOC).ret()
    f.end()

    # Clamp prec to 1..21
    f.local_get(PREC).i32_const(1).i32_lt_s().if_()
    f.i32_const(1).local_set(PREC)
    f.end()
    f.local_get(PREC).i32_const(21).i32_gt_s().if_()
    f.i32_const(21).local_set(PREC)
    f.end()

    # Normalize mant into [1.0, 10.0) and track exp (val == 0.0 -> exp = 0, mant = 0.0)
    f.i32_const(0).local_set(EXP)
    f.local_get(VAL).local_set(MANT)
    f.f64_const(0.0).local_get(MANT).f64_lt().if_()
    # While mant >= 10.0: mant /= 10.0, exp += 1
    f.block().loop()
    f.local_get(MANT).f64_const(10.0).f64_lt().br_if(1)
    f.local_get(MANT).f64_const(10.0).f64_div().local_set(MANT)
    f.local_get(EXP).i32_const(1).i32_add().local_set(EXP)
    f.br(0)
    f.end().end()
    # While mant < 1.0: mant *= 10.0, exp -= 1
    f.block().loop()
    f.local_get(MANT).f64_const(1.0).f64_lt().i32_eqz().br_if(1)
    f.local_get(MANT).f64_const(10.0).f64_mul().local_set(MANT)
    f.local_get(EXP).i32_const(1).i32_sub().local_set(EXP)
    f.br(0)
    f.end().end()

    # Round mant to prec significant digits (prec - 1 fractional digits)
    f.f64_const(1.0).local_set(SCALE)
    f.i32_const(1).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(PREC).i32_ge_s().br_if(1)
    f.local_get(SCALE).f64_const(10.0).f64_mul().local_set(SCALE)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.local_get(MANT).f64_const(0.5).local_get(SCALE).f64_div().f64_add().local_set(MANT)
    f.local_get(MANT).f64_const(10.0).f64_lt().i32_eqz().if_()
    f.local_get(MANT).f64_const(10.0).f64_div().local_set(MANT)
    f.local_get(EXP).i32_const(1).i32_add().local_set(EXP)
    f.end()
    f.end()

    # Extract `prec` significant ASCII digits into SCRATCH_DIGITS
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(PREC).i32_ge_s().br_if(1)
    f.local_get(MANT).f64_floor().i32_trunc_f64_s().local_set(D)
    f.local_get(D).i32_const(9).i32_gt_s().if_()
    f.i32_const(9).local_set(D)
    f.end()
    f.local_get(D).i32_const(0).i32_lt_s().if_()
    f.i32_const(0).local_set(D)
    f.end()
    f.i32_const(SCRATCH_DIGITS).local_get(I).i32_add()
    f.local_get(D).i32_const(48).i32_add().i32_store8()
    f.local_get(MANT).local_get(D).f64_convert_i32_s().f64_sub().f64_const(10.0).f64_mul().local_set(MANT)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # Begin writing formatted output into SCRATCH_BUF
    f.i32_const(0).local_set(LEN)
    f.local_get(NEG).if_()
    f.i32_const(SCRATCH_BUF).i32_const(45).i32_store8()  # '-'
    f.i32_const(1).local_set(LEN)
    f.end()

    # Case A: Exponential notation when exp < -6 or exp >= prec
    f.local_get(EXP).i32_const(-6).i32_lt_s()
    f.local_get(EXP).local_get(PREC).i32_ge_s().i32_or().if_()

    # Write first digit
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add()
    f.i32_const(SCRATCH_DIGITS).i32_load8_u().i32_store8()
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)

    # If prec > 1: write '.' and remaining digits[1..prec-1]
    f.local_get(PREC).i32_const(1).i32_gt_s().if_()
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add().i32_const(46).i32_store8()  # '.'
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)
    f.i32_const(1).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(PREC).i32_ge_s().br_if(1)
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add()
    f.i32_const(SCRATCH_DIGITS).local_get(I).i32_add().i32_load8_u().i32_store8()
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.end()

    # Write 'e' and sign ('+' or '-')
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add().i32_const(101).i32_store8()  # 'e'
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)
    f.local_get(EXP).i32_const(0).i32_lt_s().if_()
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add().i32_const(45).i32_store8()   # '-'
    f.i32_const(0).local_get(EXP).i32_sub().local_set(EXP)
    f.else_()
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add().i32_const(43).i32_store8()   # '+'
    f.end()
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)

    # Format abs(exp) backwards into SCRATCH_REV
    f.i32_const(SCRATCH_REV).local_set(POS)
    f.local_get(EXP).i32_eqz().if_()
    f.local_get(POS).i32_const(1).i32_sub().local_tee(POS).i32_const(48).i32_store8()
    f.else_()
    f.block().loop()
    f.local_get(EXP).i32_eqz().br_if(1)
    f.local_get(POS).i32_const(1).i32_sub().local_tee(POS)
    f.local_get(EXP).i32_const(10).i32_rem_s().i32_const(48).i32_add().i32_store8()
    f.local_get(EXP).i32_const(10).op(0x6D).local_set(EXP)  # i32.div_s
    f.br(0)
    f.end().end()
    f.end()

    # Copy exponent digits to SCRATCH_BUF + LEN
    f.local_get(POS).local_set(I)
    f.block().loop()
    f.local_get(I).i32_const(SCRATCH_REV).i32_ge_s().br_if(1)
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add()
    f.local_get(I).i32_load8_u().i32_store8()
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.else_()
    # Fixed notation: -6 <= exp < prec
    f.local_get(EXP).i32_const(0).i32_ge_s().if_()
    # Case B: 0 <= exp < prec
    # Integer part: digits[0..exp]
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(EXP).i32_gt_s().br_if(1)
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add()
    f.i32_const(SCRATCH_DIGITS).local_get(I).i32_add().i32_load8_u().i32_store8()
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # Fractional part if exp + 1 < prec: '.' + digits[exp+1..prec-1]
    f.local_get(EXP).i32_const(1).i32_add().local_get(PREC).i32_lt_s().if_()
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add().i32_const(46).i32_store8()  # '.'
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)
    f.local_get(EXP).i32_const(1).i32_add().local_set(I)
    f.block().loop()
    f.local_get(I).local_get(PREC).i32_ge_s().br_if(1)
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add()
    f.i32_const(SCRATCH_DIGITS).local_get(I).i32_add().i32_load8_u().i32_store8()
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.end()

    f.else_()
    # Case C: -6 <= exp < 0 -> "0." + (-exp - 1) zeros + digits[0..prec-1]
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add().i32_const(48).i32_store8()  # '0'
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add().i32_const(46).i32_store8()  # '.'
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)

    # Leading zeros: count = -exp - 1
    f.i32_const(0).local_set(I)
    f.i32_const(-1).local_get(EXP).i32_sub().local_set(POS)
    f.block().loop()
    f.local_get(I).local_get(POS).i32_ge_s().br_if(1)
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add().i32_const(48).i32_store8()  # '0'
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # Significant digits[0..prec-1]
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(PREC).i32_ge_s().br_if(1)
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add()
    f.i32_const(SCRATCH_DIGITS).local_get(I).i32_add().i32_load8_u().i32_store8()
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.end()
    f.end()

    f.i32_const(SCRATCH_BUF).local_get(LEN).call(FN_STR_ALLOC)
    return f
