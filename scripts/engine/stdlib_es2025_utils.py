"""ES2025 Stdlib Utilities: RegExp.escape(str) and Math.sumPrecise(arr).

Standalone Wasm32 builders matching the zerolang-js-wasm DOD linear memory ABI:
  1. build_stdlib_regex_escape() -> WasmFunc:  (str_id: i32) -> i32
  2. build_stdlib_math_sum_precise() -> WasmFunc: (arr_id: i32) -> f64
"""

from .wasm_emit import WasmFunc, I32, F64
from .layout import (
    STR_OFF_BASE,
    STR_LEN_BASE,
    STR_DATA_BASE,
    ARR_LEN_BASE,
    ARR_OFF_BASE,
    ARR_EVAL_BASE,
    FN_STR_ALLOC,
)

# Transient scratch buffer in low memory (same convention as stdlib_date*.py)
_ESC_BUF = 0x0500


def build_stdlib_regex_escape() -> WasmFunc:
    """stdlib_regex_escape(str_id: i32) -> i32 (new str_id)

    ES2025 RegExp.escape(str): escapes RegExp metacharacters
    (\\ ^ $ . * + ? ( ) [ ] { } | /) with a leading backslash '\\',
    writing into scratch buffer 0x0500 and allocating via FN_STR_ALLOC.
    """
    # params: 0=str_id
    # locals: 1=off, 2=slen, 3=i, 4=out, 5=ch
    f = WasmFunc([I32], [I32], [(5, I32)])
    STR_ID, OFF, SLEN, I, OUT, CH = 0, 1, 2, 3, 4, 5

    # off = STR_OFF_BASE[str_id], slen = STR_LEN_BASE[str_id]
    f.i32_const(STR_OFF_BASE).local_get(STR_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(OFF)
    f.i32_const(STR_LEN_BASE).local_get(STR_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(SLEN)

    f.i32_const(0).local_set(I)
    f.i32_const(0).local_set(OUT)

    f.block().loop()
    f.local_get(I).local_get(SLEN).i32_ge_s().br_if(1)

    # ch = STR_DATA_BASE[off + i]
    f.i32_const(STR_DATA_BASE).local_get(OFF).i32_add().local_get(I).i32_add().i32_load8_u().local_set(CH)

    # Check if ch is a RegExp metacharacter:
    #   '$' (36)
    #   '('.. '+' (40..43: ( ) * +)
    #   '.'.. '/' (46..47: . /)
    #   '?' (63)
    #   '['.. '^' (91..94: [ \ ] ^)
    #   '{'.. '}' (123..125: { | })
    f.local_get(CH).i32_const(36).i32_eq()
    f.local_get(CH).i32_const(40).i32_ge_s().local_get(CH).i32_const(43).i32_le_s().i32_and().i32_or()
    f.local_get(CH).i32_const(46).i32_ge_s().local_get(CH).i32_const(47).i32_le_s().i32_and().i32_or()
    f.local_get(CH).i32_const(63).i32_eq().i32_or()
    f.local_get(CH).i32_const(91).i32_ge_s().local_get(CH).i32_const(94).i32_le_s().i32_and().i32_or()
    f.local_get(CH).i32_const(123).i32_ge_s().local_get(CH).i32_const(125).i32_le_s().i32_and().i32_or()

    f.if_()
    # Emit leading '\' (92)
    f.i32_const(_ESC_BUF).local_get(OUT).i32_add().i32_const(92).i32_store8()
    f.local_get(OUT).i32_const(1).i32_add().local_set(OUT)
    f.end()

    # Emit ch
    f.i32_const(_ESC_BUF).local_get(OUT).i32_add().local_get(CH).i32_store8()
    f.local_get(OUT).i32_const(1).i32_add().local_set(OUT)

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # return FN_STR_ALLOC(_ESC_BUF, out)
    f.i32_const(_ESC_BUF).local_get(OUT).call(FN_STR_ALLOC)
    return f


def build_stdlib_math_sum_precise() -> WasmFunc:
    """stdlib_math_sum_precise(arr_id: i32) -> f64

    ES2025 Math.sumPrecise(arr): Neumaier compensated summation over a numeric
    TAG_ARR for accurate floating-point summation.
    """
    # params: 0=arr_id (i32)
    # locals: 1=alen (i32), 2=aoff (i32), 3=i (i32),
    #         4=sum (f64), 5=c (f64), 6=x (f64), 7=t (f64)
    f = WasmFunc([I32], [F64], [(3, I32), (4, F64)])
    ARR_ID, ALEN, AOFF, I, SUM, C, X, T = 0, 1, 2, 3, 4, 5, 6, 7

    # alen = ARR_LEN_BASE[arr_id], aoff = ARR_OFF_BASE[arr_id]
    f.i32_const(ARR_LEN_BASE).local_get(ARR_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(ALEN)
    f.i32_const(ARR_OFF_BASE).local_get(ARR_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(AOFF)

    f.i32_const(0).local_set(I)
    f.f64_const(0.0).local_set(SUM)
    f.f64_const(0.0).local_set(C)

    f.block().loop()
    f.local_get(I).local_get(ALEN).i32_ge_s().br_if(1)

    # x = ARR_EVAL_BASE[aoff + i]
    f.i32_const(ARR_EVAL_BASE)
    f.local_get(AOFF).local_get(I).i32_add().i32_const(3).i32_shl()
    f.i32_add().f64_load().local_set(X)

    # t = sum + x
    f.local_get(SUM).local_get(X).f64_add().local_set(T)

    # Only update compensation c when t is finite (t - t == 0.0) so +/-Inf doesn't yield NaN
    f.local_get(T).local_get(T).f64_sub().f64_const(0.0).f64_eq().if_()
    # if abs(sum) >= abs(x): c += (sum - t) + x
    # else:                  c += (x - t) + sum
    f.local_get(SUM).f64_abs().local_get(X).f64_abs().f64_ge().if_()
    f.local_get(C)
    f.local_get(SUM).local_get(T).f64_sub().local_get(X).f64_add()
    f.f64_add().local_set(C)
    f.else_()
    f.local_get(C)
    f.local_get(X).local_get(T).f64_sub().local_get(SUM).f64_add()
    f.f64_add().local_set(C)
    f.end()
    f.end()

    # sum = t
    f.local_get(T).local_set(SUM)

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # return sum + c
    f.local_get(SUM).local_get(C).f64_add()
    return f
