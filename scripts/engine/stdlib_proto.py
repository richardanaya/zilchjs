from .wasm_emit import WasmFunc, I32
from .layout import OBJ_PROTO_BASE

# ============================================================
# Object Prototype Get / Set (DOD OBJ_PROTO_BASE i32[64])
# ============================================================


def build_stdlib_obj_get_proto() -> WasmFunc:
    """Object.getPrototypeOf: (obj_id: i32) -> i32 (OBJ_PROTO_BASE[obj_id])."""
    f = WasmFunc([I32], [I32], [])
    f.i32_const(OBJ_PROTO_BASE).local_get(0).i32_const(2).i32_shl().i32_add().i32_load()
    return f


def build_stdlib_obj_set_proto() -> WasmFunc:
    """Object.setPrototypeOf: (obj_id: i32, proto_id: i32) -> i32 (returns obj_id)."""
    f = WasmFunc([I32, I32], [I32], [])
    f.i32_const(OBJ_PROTO_BASE).local_get(0).i32_const(2).i32_shl().i32_add()
    f.local_get(1).i32_store()
    f.local_get(0)
    return f
