from .wasm_emit import WasmFunc, I32, F64
from .layout import *


def build_stdlib_map_set() -> WasmFunc:
    """Map.prototype.set: (obj_id: i32, key_str_id: i32, vtag: i32, vval: f64) -> i32.

    Sets own property key_str_id = (vtag, vval) on obj_id via FN_STDLIB_REFLECT_SET
    and returns obj_id for chaining.

    Note:
      - Map.prototype.get(k) reuses FN_STDLIB_REFLECT_GET directly:
        (obj_id: i32, key_str_id: i32) -> i32 (writes RES_TAG/RES_VAL, returns 0).
      - Map.prototype.delete(k) reuses FN_STDLIB_REFLECT_DEL directly:
        (obj_id: i32, key_str_id: i32) -> i32 (returns 1 if allowed/deleted else 0).
    """
    # params: 0=obj_id, 1=key_str_id, 2=vtag, 3=vval
    f = WasmFunc([I32, I32, I32, F64], [I32], [])
    OBJ, KSID, VTAG, VVAL = range(4)

    f.local_get(OBJ).local_get(KSID).local_get(VTAG).local_get(VVAL)
    f.call(FN_STDLIB_REFLECT_SET).drop()
    f.local_get(OBJ)
    return f
