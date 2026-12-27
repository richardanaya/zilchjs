from .wasm_emit import WasmFunc, I32

# ============================================================
# Pure ZeroLang Inline-Cache & Fast-Path Leaves (zero-store,
# 100% provable via `zero verify-wasm-leaf` & `zero prove`
# under zerolang-wasm32-leaf-v1)
# ============================================================


def build_leaf_ic_pack() -> WasmFunc:
    """leaf_ic_pack(obj_id: i32, prop_k: i32) -> i32:
    Pack inline-cache entry: 0x8000 | ((obj_id & 0x1FF) << 4) | (prop_k & 0xF).
    """
    f = WasmFunc([I32, I32], [I32], [])
    f.i32_const(0x8000)
    f.local_get(0).i32_const(0x1FF).i32_and().i32_const(4).i32_shl().i32_or()
    f.local_get(1).i32_const(0xF).i32_and().i32_or()
    return f


def build_leaf_ic_match() -> WasmFunc:
    """leaf_ic_match(entry: i32, obj_id: i32) -> i32:
    Return 1 iff ((entry >>> 4) == (0x800 | (obj_id & 0x1FF))), else 0.
    """
    f = WasmFunc([I32, I32], [I32], [])
    f.local_get(0).i32_const(4).i32_shr_u()
    f.i32_const(0x800).local_get(1).i32_const(0x1FF).i32_and().i32_or()
    f.i32_eq()
    return f


def build_leaf_both_num() -> WasmFunc:
    """leaf_both_num(ta: i32, tb: i32) -> i32:
    Return 1 iff (((ta - 3) | (tb - 3)) == 0) (equiv. ta == 3 && tb == 3), else 0.
    """
    f = WasmFunc([I32, I32], [I32], [])
    f.local_get(0).i32_const(3).i32_sub()
    f.local_get(1).i32_const(3).i32_sub()
    f.i32_or().i32_eqz()
    return f
