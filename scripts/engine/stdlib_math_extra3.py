"""Pure Wasm32 Math helpers: sinh, cosh, tanh, expm1, log1p."""

from .layout import FN_LEAF_MATH_EXP, FN_LEAF_MATH_LOG
from .wasm_emit import F64, WasmFunc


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
