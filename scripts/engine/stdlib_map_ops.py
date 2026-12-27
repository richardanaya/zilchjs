from .wasm_emit import WasmFunc, I32
from .layout import *


def build_stdlib_map_has() -> WasmFunc:
    """Map.prototype.has(key): (obj_id: i32, key_str_id: i32) -> i32 (1 if present, else 0)."""
    # params: 0=obj_id, 1=key_str_id
    f = WasmFunc([I32, I32], [I32], [])
    OBJ_ID, KEY_STR_ID = 0, 1

    # FN_LEAF_PROTO_LOOKUP(obj_id, FN_INTERN_IDENT(STR_DATA_BASE + STR_OFF_BASE[key_str_id], STR_LEN_BASE[key_str_id]))
    f.local_get(OBJ_ID)
    f.i32_const(STR_DATA_BASE)
    f.i32_const(STR_OFF_BASE).local_get(KEY_STR_ID).i32_const(2).i32_shl().i32_add().i32_load().i32_add()
    f.i32_const(STR_LEN_BASE).local_get(KEY_STR_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_INTERN_IDENT)
    f.call(FN_LEAF_PROTO_LOOKUP)
    f.i32_const(0).i32_ge_s()
    return f


def build_stdlib_map_clear() -> WasmFunc:
    """Map.prototype.clear(): (obj_id: i32) -> i32 (sets OBJ_LEN_BASE[obj_id] = 0, returns 0)."""
    # params: 0=obj_id
    f = WasmFunc([I32], [I32], [])
    OBJ_ID = 0

    f.i32_const(OBJ_LEN_BASE).local_get(OBJ_ID).i32_const(2).i32_shl().i32_add()
    f.i32_const(0).i32_store()
    f.i32_const(0)
    return f
