"""Object.getOwnPropertySymbols(obj) stdlib helper.

Objects in the DOD heap store string-interned property keys (u8 in OBJ_PKEY_BASE);
they do not carry separate Symbol-keyed properties, so this allocates and returns
an empty DOD array (TAG_ARR).
"""

from .wasm_emit import WasmFunc, I32
from .layout import ST_ARR_COUNT, ST_ARR_ELEM_N, ARR_LEN_BASE, ARR_OFF_BASE


def build_stdlib_obj_get_own_syms() -> WasmFunc:
    """stdlib_obj_get_own_syms(obj_id: i32) -> i32: returns a newly allocated empty DOD array (arr_id)."""
    # params: 0=obj_id; locals: 1=nid, 2=doff
    f = WasmFunc([I32], [I32], [(2, I32)])
    OBJ, NID, DOFF = 0, 1, 2

    # Allocate empty DOD array: len = 0, off = current ST_ARR_ELEM_N
    f.i32_const(ST_ARR_COUNT).i32_load().local_set(NID)
    f.i32_const(ST_ARR_ELEM_N).i32_load().local_set(DOFF)
    f.i32_const(ARR_LEN_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().i32_const(0).i32_store()
    f.i32_const(ARR_OFF_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(DOFF).i32_store()
    f.i32_const(ST_ARR_COUNT).local_get(NID).i32_const(1).i32_add().i32_store()

    f.local_get(NID)
    return f
