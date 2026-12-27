from .wasm_emit import WasmFunc, I32, F64
from .layout import TAG_NUM

# ============================================================
# Pure ZeroLang Number Predicates (zero-store Wasm32 leaves)
# ============================================================

MAX_SAFE_INTEGER = 9007199254740991.0


def build_leaf_num_is_int() -> WasmFunc:
    """ECMA-262 Number.isInteger for (tag: i32, val: f64) -> i32."""
    f = WasmFunc([I32, F64], [I32], [])
    f.local_get(0).i32_const(TAG_NUM).i32_eq()
    f.local_get(1).local_get(1).f64_eq().i32_and()
    f.local_get(1).local_get(1).f64_sub().f64_const(0.0).f64_eq().i32_and()
    f.local_get(1).f64_floor().local_get(1).f64_eq().i32_and()
    return f


def build_leaf_num_is_safe_int() -> WasmFunc:
    """ECMA-262 Number.isSafeInteger for (tag: i32, val: f64) -> i32."""
    f = WasmFunc([I32, F64], [I32], [])
    f.local_get(0).i32_const(TAG_NUM).i32_eq()
    f.local_get(1).local_get(1).f64_sub().f64_const(0.0).f64_eq().i32_and()
    f.local_get(1).f64_floor().local_get(1).f64_eq().i32_and()
    f.local_get(1).f64_abs().f64_const(MAX_SAFE_INTEGER).f64_le().i32_and()
    return f
