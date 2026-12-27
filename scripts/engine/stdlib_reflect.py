from .wasm_emit import WasmFunc, I32
from .layout import (
    STR_DATA_BASE,
    STR_OFF_BASE,
    STR_LEN_BASE,
    FN_INTERN_IDENT,
    FN_LEAF_PROTO_LOOKUP,
    FN_STDLIB_OBJ_ITER,
)

# ============================================================
# Reflect.ownKeys & Reflect.has
# ============================================================


def build_stdlib_reflect_own_keys() -> WasmFunc:
    """Reflect.ownKeys: (obj_id: i32) -> i32 (array of own property key strings)."""
    f = WasmFunc([I32], [I32], [])
    f.local_get(0).i32_const(0).call(FN_STDLIB_OBJ_ITER)
    return f


def build_stdlib_reflect_has() -> WasmFunc:
    """Reflect.has: (obj_id: i32, key_str_id: i32) -> i32 (1 if property in obj/proto chain, else 0)."""
    f = WasmFunc([I32, I32], [I32], [])
    f.local_get(0)
    # ptr = STR_DATA_BASE + STR_OFF_BASE[key_str_id]
    f.i32_const(STR_DATA_BASE)
    f.i32_const(STR_OFF_BASE).local_get(1).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_add()
    # len = STR_LEN_BASE[key_str_id]
    f.i32_const(STR_LEN_BASE).local_get(1).i32_const(2).i32_shl().i32_add().i32_load()
    # sym_id = intern_ident(ptr, len)
    f.call(FN_INTERN_IDENT)
    # leaf_proto_lookup(obj_id, sym_id) >= 0
    f.call(FN_LEAF_PROTO_LOOKUP)
    f.i32_const(0).i32_ge_s()
    return f
