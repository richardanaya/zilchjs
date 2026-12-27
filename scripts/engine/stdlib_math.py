import math
from .wasm_emit import WasmFunc, I32, F64, VOID
from .layout import *

# --- from stdlib_math_extra.py ---
# ============================================================
# Pure Wasm32 Math Leaves (zero-store, standalone WasmFunc)
# ============================================================

_PI = 3.141592653589793
_TWO_PI = 6.283185307179586
_HALF_PI = 1.5707963267948966
_LN2 = 0.6931471805599453
_INV_LN2 = 1.4426950408889634
_SQRT2 = 1.4142135623730951
_SQRT1_2 = 0.7071067811865476


def build_leaf_math_clz32() -> WasmFunc:
    """Math.clz32(x: i32) -> i32 using Wasm i32.clz (0x67)."""
    f = WasmFunc([I32], [I32], [])
    f.local_get(0).op(0x67)  # i32.clz
    return f


def build_leaf_math_imul() -> WasmFunc:
    """Math.imul(a: i32, b: i32) -> i32 using Wasm i32.mul (0x6C)."""
    f = WasmFunc([I32, I32], [I32], [])
    f.local_get(0).local_get(1).op(0x6C)  # i32.mul
    return f


def build_leaf_math_fround() -> WasmFunc:
    """Math.fround(x: f64) -> f64 using f32.demote_f64 + f64.promote_f32."""
    f = WasmFunc([F64], [F64], [])
    f.local_get(0).f32_demote_f64().f64_promote_f32()
    return f


def _emit_sin_core(f: WasmFunc, x_idx: int, x2_idx: int) -> None:
    """Range-reduce local[x_idx] into [-pi/2, pi/2] and leave sin(x) on stack."""
    # x = x - 2*pi * floor((x + pi) / (2*pi))
    f.local_get(x_idx)
    f.local_get(x_idx).f64_const(_PI).f64_add()
    f.f64_const(_TWO_PI).f64_div().f64_floor()
    f.f64_const(_TWO_PI).f64_mul()
    f.f64_sub().local_set(x_idx)

    # Fold [-pi, pi] into [-pi/2, pi/2]
    f.local_get(x_idx).f64_const(_HALF_PI).f64_gt().if_(VOID)
    f.f64_const(_PI).local_get(x_idx).f64_sub().local_set(x_idx)
    f.else_()
    f.local_get(x_idx).f64_const(-_HALF_PI).f64_lt().if_(VOID)
    f.f64_const(-_PI).local_get(x_idx).f64_sub().local_set(x_idx)
    f.end()
    f.end()

    # x2 = x * x
    f.local_get(x_idx).local_get(x_idx).f64_mul().local_set(x2_idx)

    # Horner's method for:
    # x - x^3/6 + x^5/120 - x^7/5040 + x^9/362880 - x^11/39916800
    f.local_get(x_idx)
    f.f64_const(1.0)
    f.local_get(x2_idx)
    f.f64_const(-1.0 / 6.0)
    f.local_get(x2_idx)
    f.f64_const(1.0 / 120.0)
    f.local_get(x2_idx)
    f.f64_const(-1.0 / 5040.0)
    f.local_get(x2_idx)
    f.f64_const(1.0 / 362880.0)
    f.local_get(x2_idx)
    f.f64_const(-1.0 / 39916800.0)
    f.f64_mul().f64_add()
    f.f64_mul().f64_add()
    f.f64_mul().f64_add()
    f.f64_mul().f64_add()
    f.f64_mul().f64_add()
    f.f64_mul()


def build_leaf_math_sin() -> WasmFunc:
    """Math.sin(x: f64) -> f64 via range reduction + 11th-order Taylor."""
    # local 0: x (F64), local 1: x2 (F64)
    f = WasmFunc([F64], [F64], [(1, F64)])
    _emit_sin_core(f, 0, 1)
    return f


def build_leaf_math_cos() -> WasmFunc:
    """Math.cos(x: f64) -> f64 via sin(x + pi/2)."""
    # local 0: x (F64), local 1: x2 (F64)
    f = WasmFunc([F64], [F64], [(1, F64)])
    f.local_get(0).f64_const(_HALF_PI).f64_add().local_set(0)
    _emit_sin_core(f, 0, 1)
    return f


def build_leaf_math_exp() -> WasmFunc:
    """Math.exp(x: f64) -> f64 via range reduction + 9th-order Taylor + 2^k scaling."""
    # local 0: x (F64)
    # local 1: kf (F64)
    # local 2: r (F64)
    # local 3: res (F64)
    # local 4: base (F64)
    # local 5: k (I32)
    f = WasmFunc([F64], [F64], [(4, F64), (1, I32)])

    # NaN check: if x != x, return x
    f.local_get(0).local_get(0).f64_ne().if_(VOID)
    f.local_get(0).ret()
    f.end()

    # Overflow check: if x > 709.0, return +inf
    f.local_get(0).f64_const(709.0).f64_gt().if_(VOID)
    f.f64_const(math.inf).ret()
    f.end()

    # Underflow check: if x < -745.0, return 0.0
    f.local_get(0).f64_const(-745.0).f64_lt().if_(VOID)
    f.f64_const(0.0).ret()
    f.end()

    # kf = floor(x / ln2 + 0.5)
    f.local_get(0).f64_const(_INV_LN2).f64_mul().f64_const(0.5).f64_add().f64_floor().local_set(1)
    # r = x - kf * ln2
    f.local_get(0).local_get(1).f64_const(_LN2).f64_mul().f64_sub().local_set(2)
    # k = i32(kf)
    f.local_get(1).i32_trunc_f64_s().local_set(5)

    # res = 1 + r*(1 + r*(1/2 + r*(1/6 + r*(1/24 + r*(1/120 + r*(1/720 + r*(1/5040 + r*(1/40320 + r/362880))))))))
    f.f64_const(1.0)
    f.local_get(2)
    f.f64_const(1.0)
    f.local_get(2)
    f.f64_const(1.0 / 2.0)
    f.local_get(2)
    f.f64_const(1.0 / 6.0)
    f.local_get(2)
    f.f64_const(1.0 / 24.0)
    f.local_get(2)
    f.f64_const(1.0 / 120.0)
    f.local_get(2)
    f.f64_const(1.0 / 720.0)
    f.local_get(2)
    f.f64_const(1.0 / 5040.0)
    f.local_get(2)
    f.f64_const(1.0 / 40320.0)
    f.local_get(2)
    f.f64_const(1.0 / 362880.0)
    f.f64_mul().f64_add()
    f.f64_mul().f64_add()
    f.f64_mul().f64_add()
    f.f64_mul().f64_add()
    f.f64_mul().f64_add()
    f.f64_mul().f64_add()
    f.f64_mul().f64_add()
    f.f64_mul().f64_add()
    f.f64_mul().f64_add()
    f.local_set(3)

    # Scale res by 2^k using repeated squaring/halving
    f.local_get(5).i32_const(0).i32_ge_s().if_(VOID)
    f.f64_const(2.0).local_set(4)
    f.else_()
    f.f64_const(0.5).local_set(4)
    f.i32_const(0).local_get(5).i32_sub().local_set(5)
    f.end()

    f.block(VOID).loop(VOID)
    f.local_get(5).i32_eqz().br_if(1)
    f.local_get(5).i32_const(1).i32_and().if_(VOID)
    f.local_get(3).local_get(4).f64_mul().local_set(3)
    f.end()
    f.local_get(4).local_get(4).f64_mul().local_set(4)
    f.local_get(5).i32_const(1).i32_shr_u().local_set(5)
    f.br(0)
    f.end().end()

    f.local_get(3)
    return f


def build_leaf_math_log() -> WasmFunc:
    """Math.log(x: f64) -> f64 via range reduction into [sqrt(1/2), sqrt(2)] + atanh series."""
    # local 0: x (F64)
    # local 1: y (F64)
    # local 2: y2 (F64)
    # local 3: k (I32)
    f = WasmFunc([F64], [F64], [(2, F64), (1, I32)])

    # NaN or x < 0 -> NaN
    f.local_get(0).local_get(0).f64_ne().if_(VOID)
    f.f64_const(math.nan).ret()
    f.end()
    f.local_get(0).f64_const(0.0).f64_lt().if_(VOID)
    f.f64_const(math.nan).ret()
    f.end()

    # x == 0 -> -inf
    f.local_get(0).f64_const(0.0).f64_eq().if_(VOID)
    f.f64_const(-math.inf).ret()
    f.end()

    # x == 1 -> 0.0
    f.local_get(0).f64_const(1.0).f64_eq().if_(VOID)
    f.f64_const(0.0).ret()
    f.end()

    # x == +inf -> +inf
    f.local_get(0).f64_const(math.inf).f64_eq().if_(VOID)
    f.f64_const(math.inf).ret()
    f.end()

    # k = 0
    f.i32_const(0).local_set(3)

    # while x > sqrt(2): x *= 0.5; k += 1
    f.block(VOID).loop(VOID)
    f.local_get(0).f64_const(_SQRT2).f64_le().br_if(1)
    f.local_get(0).f64_const(0.5).f64_mul().local_set(0)
    f.local_get(3).i32_const(1).i32_add().local_set(3)
    f.br(0)
    f.end().end()

    # while x < sqrt(1/2): x *= 2.0; k -= 1
    f.block(VOID).loop(VOID)
    f.local_get(0).f64_const(_SQRT1_2).f64_ge().br_if(1)
    f.local_get(0).f64_const(2.0).f64_mul().local_set(0)
    f.local_get(3).i32_const(1).i32_sub().local_set(3)
    f.br(0)
    f.end().end()

    # y = (x - 1) / (x + 1)
    f.local_get(0).f64_const(1.0).f64_sub()
    f.local_get(0).f64_const(1.0).f64_add()
    f.f64_div().local_set(1)

    # y2 = y * y
    f.local_get(1).local_get(1).f64_mul().local_set(2)

    # ln(x) = k*ln2 + 2*y*(1 + y2*(1/3 + y2*(1/5 + y2*(1/7 + y2*(1/9 + y2/11)))))
    f.local_get(3).f64_convert_i32_s().f64_const(_LN2).f64_mul()
    f.f64_const(2.0).local_get(1).f64_mul()
    f.f64_const(1.0)
    f.local_get(2)
    f.f64_const(1.0 / 3.0)
    f.local_get(2)
    f.f64_const(1.0 / 5.0)
    f.local_get(2)
    f.f64_const(1.0 / 7.0)
    f.local_get(2)
    f.f64_const(1.0 / 9.0)
    f.local_get(2)
    f.f64_const(1.0 / 11.0)
    f.f64_mul().f64_add()
    f.f64_mul().f64_add()
    f.f64_mul().f64_add()
    f.f64_mul().f64_add()
    f.f64_mul().f64_add()
    f.f64_mul()
    f.f64_add()
    return f


# --- from stdlib_math_extra2.py ---
"""Pure Wasm32 Math helpers: log2, log10, cbrt, hypot, atan."""


LOG2E = 1.4426950408889634     # 1 / ln(2)
LOG10E = 0.4342944819032518    # 1 / ln(10)
PI_4 = 0.7853981633974483      # pi / 4
PI_2 = 1.5707963267948966      # pi / 2
TAN_PI_8 = 0.41421356237309503 # sqrt(2) - 1


def build_leaf_math_log2(fn_log: int = FN_LEAF_MATH_LOG) -> WasmFunc:
    """(x: f64) -> f64: Math.log2(x) = ln(x) * LOG2E."""
    f = WasmFunc([F64], [F64], [])
    f.local_get(0).call(fn_log).f64_const(LOG2E).f64_mul()
    return f


def build_leaf_math_log10(fn_log: int = FN_LEAF_MATH_LOG) -> WasmFunc:
    """(x: f64) -> f64: Math.log10(x) = ln(x) * LOG10E."""
    f = WasmFunc([F64], [F64], [])
    f.local_get(0).call(fn_log).f64_const(LOG10E).f64_mul()
    return f


def build_leaf_math_cbrt() -> WasmFunc:
    """(x: f64) -> f64: Math.cbrt(x) via 20 Newton-Raphson iterations."""
    # locals: 0=x(f64), 1=a(f64), 2=y(f64), 3=neg(i32), 4=i(i32)
    f = WasmFunc([F64], [F64], [(2, F64), (2, I32)])

    # if x == 0.0: return 0.0
    f.local_get(0).f64_const(0.0).f64_eq().if_()
    f.f64_const(0.0).ret()
    f.end()

    # neg = x < 0.0
    f.local_get(0).f64_const(0.0).f64_lt().local_set(3)
    # a = abs(x)
    f.local_get(0).f64_abs().local_tee(1)

    # y = a if a < 1.0 else 1.0
    f.f64_const(1.0).f64_lt().if_(F64)
    f.local_get(1)
    f.else_()
    f.f64_const(1.0)
    f.end().local_set(2)

    # i = 0; loop 20 times: y = (2.0 * y + a / (y * y)) / 3.0
    f.i32_const(0).local_set(4)
    f.block().loop()
    f.local_get(4).i32_const(20).i32_ge_s().br_if(1)
    f.f64_const(2.0).local_get(2).f64_mul()
    f.local_get(1).local_get(2).local_get(2).f64_mul().f64_div()
    f.f64_add().f64_const(3.0).f64_div().local_set(2)
    f.local_get(4).i32_const(1).i32_add().local_set(4)
    f.br(0)
    f.end().end()

    # return -y if neg else y
    f.local_get(3).if_(F64)
    f.local_get(2).f64_neg()
    f.else_()
    f.local_get(2)
    f.end()
    return f


def build_leaf_math_hypot() -> WasmFunc:
    """(a: f64, b: f64) -> f64: Math.hypot(a, b) = sqrt(a*a + b*b)."""
    f = WasmFunc([F64, F64], [F64], [])
    f.local_get(0).local_get(0).f64_mul()
    f.local_get(1).local_get(1).f64_mul()
    f.f64_add().f64_sqrt()
    return f


def build_leaf_math_atan() -> WasmFunc:
    """(x: f64) -> f64: Math.atan(x) via range reduction + odd Taylor series."""
    # locals: 0=x(f64), 1=a(f64), 2=t(f64), 3=t2(f64), 4=res(f64),
    #         5=neg(i32), 6=inv(i32), 7=shift(i32)
    f = WasmFunc([F64], [F64], [(4, F64), (3, I32)])

    # neg = x < 0.0; a = abs(x)
    f.local_get(0).f64_const(0.0).f64_lt().local_set(5)
    f.local_get(0).f64_abs().local_set(1)

    # if a > 1.0: a = 1.0 / a; inv = 1
    f.local_get(1).f64_const(1.0).f64_gt().if_()
    f.f64_const(1.0).local_get(1).f64_div().local_set(1)
    f.i32_const(1).local_set(6)
    f.end()

    # if a > tan(pi/8): t = (a - 1.0) / (a + 1.0); shift = 1 else t = a
    f.local_get(1).f64_const(TAN_PI_8).f64_gt().if_()
    f.local_get(1).f64_const(1.0).f64_sub()
    f.local_get(1).f64_const(1.0).f64_add().f64_div().local_set(2)
    f.i32_const(1).local_set(7)
    f.else_()
    f.local_get(1).local_set(2)
    f.end()

    # t2 = t * t
    f.local_get(2).local_get(2).f64_mul().local_set(3)

    # Horner form of t - t^3/3 + t^5/5 - t^7/7 + t^9/9 - t^11/11
    f.f64_const(-1.0 / 11.0)
    f.local_get(3).f64_mul().f64_const(1.0 / 9.0).f64_add()
    f.local_get(3).f64_mul().f64_const(-1.0 / 7.0).f64_add()
    f.local_get(3).f64_mul().f64_const(1.0 / 5.0).f64_add()
    f.local_get(3).f64_mul().f64_const(-1.0 / 3.0).f64_add()
    f.local_get(3).f64_mul().f64_const(1.0).f64_add()
    f.local_get(2).f64_mul().local_set(4)

    # if shift: res = pi/4 + res
    f.local_get(7).if_()
    f.f64_const(PI_4).local_get(4).f64_add().local_set(4)
    f.end()

    # if inv: res = pi/2 - res
    f.local_get(6).if_()
    f.f64_const(PI_2).local_get(4).f64_sub().local_set(4)
    f.end()

    # return -res if neg else res
    f.local_get(5).if_(F64)
    f.local_get(4).f64_neg()
    f.else_()
    f.local_get(4)
    f.end()
    return f


# --- from stdlib_math_extra3.py ---
"""Pure Wasm32 Math helpers: sinh, cosh, tanh, expm1, log1p."""



def build_leaf_math_sinh(fn_exp: int = FN_LEAF_MATH_EXP) -> WasmFunc:
    """(x: f64) -> f64: Math.sinh(x) = (exp(x) - exp(-x)) * 0.5."""
    f = WasmFunc([F64], [F64], [])
    f.local_get(0).call(fn_exp)
    f.local_get(0).f64_neg().call(fn_exp)
    f.f64_sub().f64_const(0.5).f64_mul()
    return f


def build_leaf_math_cosh(fn_exp: int = FN_LEAF_MATH_EXP) -> WasmFunc:
    """(x: f64) -> f64: Math.cosh(x) = (exp(x) + exp(-x)) * 0.5."""
    f = WasmFunc([F64], [F64], [])
    f.local_get(0).call(fn_exp)
    f.local_get(0).f64_neg().call(fn_exp)
    f.f64_add().f64_const(0.5).f64_mul()
    return f


def build_leaf_math_tanh(fn_exp: int = FN_LEAF_MATH_EXP) -> WasmFunc:
    """(x: f64) -> f64: Math.tanh(x) clamped for |x| > 20, else (exp(2x)-1)/(exp(2x)+1)."""
    # locals: 0=x(f64), 1=e2(f64)
    f = WasmFunc([F64], [F64], [(1, F64)])

    f.local_get(0).f64_const(20.0).f64_gt().if_()
    f.f64_const(1.0).ret()
    f.end()

    f.local_get(0).f64_const(-20.0).f64_lt().if_()
    f.f64_const(-1.0).ret()
    f.end()

    f.local_get(0).f64_const(2.0).f64_mul().call(fn_exp).local_tee(1)
    f.f64_const(1.0).f64_sub()
    f.local_get(1).f64_const(1.0).f64_add()
    f.f64_div()
    return f


def build_leaf_math_expm1(fn_exp: int = FN_LEAF_MATH_EXP) -> WasmFunc:
    """(x: f64) -> f64: Math.expm1(x) = exp(x) - 1.0, or x + 0.5*x*x for |x| < 1e-5."""
    f = WasmFunc([F64], [F64], [])
    f.local_get(0).f64_abs().f64_const(1e-5).f64_lt().if_(F64)
    f.local_get(0).f64_const(0.5).local_get(0).f64_mul().local_get(0).f64_mul().f64_add()
    f.else_()
    f.local_get(0).call(fn_exp).f64_const(1.0).f64_sub()
    f.end()
    return f


def build_leaf_math_log1p(fn_log: int = FN_LEAF_MATH_LOG) -> WasmFunc:
    """(x: f64) -> f64: Math.log1p(x) = log(1.0 + x), or x - 0.5*x*x for |x| < 1e-5."""
    f = WasmFunc([F64], [F64], [])
    f.local_get(0).f64_abs().f64_const(1e-5).f64_lt().if_(F64)
    f.local_get(0).f64_const(0.5).local_get(0).f64_mul().local_get(0).f64_mul().f64_sub()
    f.else_()
    f.f64_const(1.0).local_get(0).f64_add().call(fn_log)
    f.end()
    return f


# --- from stdlib_math_extra4.py ---
"""Pure Wasm32 Math helpers: atan2, asin, acos."""


PI = 3.141592653589793
PI_2 = 1.5707963267948966  # pi / 2


def build_leaf_math_atan2(fn_atan: int = FN_LEAF_MATH_ATAN) -> WasmFunc:
    """(y: f64, x: f64) -> f64: Math.atan2(y, x)."""
    # locals: 0=y(f64), 1=x(f64)
    f = WasmFunc([F64, F64], [F64], [])

    # if x > 0.0: return atan(y / x)
    f.local_get(1).f64_const(0.0).f64_gt().if_()
    f.local_get(0).local_get(1).f64_div().call(fn_atan).ret()
    f.end()

    # if x < 0.0: return atan(y / x) + pi if y >= 0.0 else atan(y / x) - pi
    f.local_get(1).f64_const(0.0).f64_lt().if_()
    f.local_get(0).local_get(1).f64_div().call(fn_atan)
    f.local_get(0).f64_const(0.0).f64_ge().if_(F64)
    f.f64_const(PI)
    f.else_()
    f.f64_const(-PI)
    f.end()
    f.f64_add().ret()
    f.end()

    # if x == 0.0: if y > 0.0 -> pi/2; if y < 0.0 -> -pi/2; else -> 0.0
    f.local_get(1).f64_const(0.0).f64_eq().if_()
    f.local_get(0).f64_const(0.0).f64_gt().if_()
    f.f64_const(PI_2).ret()
    f.end()
    f.local_get(0).f64_const(0.0).f64_lt().if_()
    f.f64_const(-PI_2).ret()
    f.end()
    f.f64_const(0.0).ret()
    f.end()

    # x is NaN -> return NaN
    f.f64_const(0.0).f64_const(0.0).f64_div()
    return f


def build_leaf_math_asin(fn_atan: int = FN_LEAF_MATH_ATAN) -> WasmFunc:
    """(x: f64) -> f64: Math.asin(x) = atan(x / sqrt(1 - x*x))."""
    # locals: 0=x(f64)
    f = WasmFunc([F64], [F64], [])

    # if x > 1.0 or x < -1.0: return NaN
    f.local_get(0).f64_const(1.0).f64_gt()
    f.local_get(0).f64_const(-1.0).f64_lt()
    f.i32_or().if_()
    f.f64_const(0.0).f64_const(0.0).f64_div().ret()
    f.end()

    # if x == 1.0: return pi/2
    f.local_get(0).f64_const(1.0).f64_eq().if_()
    f.f64_const(PI_2).ret()
    f.end()

    # if x == -1.0: return -pi/2
    f.local_get(0).f64_const(-1.0).f64_eq().if_()
    f.f64_const(-PI_2).ret()
    f.end()

    # return atan(x / sqrt(1.0 - x * x))
    f.local_get(0)
    f.f64_const(1.0).local_get(0).local_get(0).f64_mul().f64_sub().f64_sqrt()
    f.f64_div().call(fn_atan)
    return f


def build_leaf_math_acos(fn_atan: int = FN_LEAF_MATH_ATAN) -> WasmFunc:
    """(x: f64) -> f64: Math.acos(x) = pi/2 - atan(x / sqrt(1 - x*x))."""
    # locals: 0=x(f64)
    f = WasmFunc([F64], [F64], [])

    # if x > 1.0 or x < -1.0: return NaN
    f.local_get(0).f64_const(1.0).f64_gt()
    f.local_get(0).f64_const(-1.0).f64_lt()
    f.i32_or().if_()
    f.f64_const(0.0).f64_const(0.0).f64_div().ret()
    f.end()

    # if x == 1.0: return 0.0
    f.local_get(0).f64_const(1.0).f64_eq().if_()
    f.f64_const(0.0).ret()
    f.end()

    # if x == -1.0: return pi
    f.local_get(0).f64_const(-1.0).f64_eq().if_()
    f.f64_const(PI).ret()
    f.end()

    # return pi/2 - atan(x / sqrt(1.0 - x * x))
    f.f64_const(PI_2)
    f.local_get(0)
    f.f64_const(1.0).local_get(0).local_get(0).f64_mul().f64_sub().f64_sqrt()
    f.f64_div().call(fn_atan)
    f.f64_sub()
    return f


# --- from stdlib_math_extra5.py ---
"""Pure Wasm32 Math helpers: asinh, acosh, atanh."""



def build_leaf_math_asinh(fn_log: int = FN_LEAF_MATH_LOG) -> WasmFunc:
    """(x: f64) -> f64: Math.asinh(x) = -log(-x + sqrt(x*x + 1)) if x < 0 else log(x + sqrt(x*x + 1))."""
    f = WasmFunc([F64], [F64], [])
    f.local_get(0).f64_const(0.0).f64_lt().if_(F64)
    f.local_get(0).f64_neg()
    f.local_get(0).local_get(0).f64_mul().f64_const(1.0).f64_add().f64_sqrt()
    f.f64_add().call(fn_log).f64_neg()
    f.else_()
    f.local_get(0)
    f.local_get(0).local_get(0).f64_mul().f64_const(1.0).f64_add().f64_sqrt()
    f.f64_add().call(fn_log)
    f.end()
    return f


def build_leaf_math_acosh(fn_log: int = FN_LEAF_MATH_LOG) -> WasmFunc:
    """(x: f64) -> f64: Math.acosh(x) = NaN if x < 1 else log(x + sqrt(x*x - 1))."""
    f = WasmFunc([F64], [F64], [])
    f.local_get(0).f64_const(1.0).f64_lt().if_(F64)
    f.f64_const(0.0).f64_const(0.0).f64_div()
    f.else_()
    f.local_get(0)
    f.local_get(0).local_get(0).f64_mul().f64_const(1.0).f64_sub().f64_sqrt()
    f.f64_add().call(fn_log)
    f.end()
    return f


def build_leaf_math_atanh(fn_log: int = FN_LEAF_MATH_LOG) -> WasmFunc:
    """(x: f64) -> f64: Math.atanh(x) = 0.5 * log((1 + x) / (1 - x)) with domain/pole checks."""
    f = WasmFunc([F64], [F64], [])

    f.local_get(0).f64_abs().f64_const(1.0).f64_gt().if_()
    f.f64_const(0.0).f64_const(0.0).f64_div().ret()
    f.end()

    f.local_get(0).f64_const(1.0).f64_eq().if_()
    f.f64_const(1.0).f64_const(0.0).f64_div().ret()
    f.end()

    f.local_get(0).f64_const(-1.0).f64_eq().if_()
    f.f64_const(-1.0).f64_const(0.0).f64_div().ret()
    f.end()

    f.f64_const(0.5)
    f.f64_const(1.0).local_get(0).f64_add()
    f.f64_const(1.0).local_get(0).f64_sub()
    f.f64_div().call(fn_log).f64_mul()
    return f
