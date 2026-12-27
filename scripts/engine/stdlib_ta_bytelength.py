"""TypedArray.prototype.byteLength as a DOD Wasm helper.

TypedArrays in zerolang-js-wasm (TAG_F32ARR) use the Page 3 DOD slab:
- F32_LEN_BASE  (u32[32]): element count
- TA_KIND_BASE  (u8[32]):  0=Float32Array, 1=Uint8Array, 2=Int32Array, 3=Float64Array
"""

from .wasm_emit import WasmFunc, I32
from .layout import (
    F32_LEN_BASE,
    TA_KIND_BASE,
)


def build_stdlib_ta_byte_len() -> WasmFunc:
    """stdlib_ta_byte_len(ta_id: i32) -> i32 (byteLength).

    Returns F32_LEN_BASE[ta_id] << elem_shift, where elem_shift is:
    - 0 for kind 1 (Uint8Array, 1 byte/elem)
    - 3 for kind 3 (Float64Array, 8 bytes/elem)
    - 2 for kinds 0/2 (Float32Array/Int32Array, 4 bytes/elem)
    """
    # params: 0=ta_id
    # i32 locals: 1=kind, 2=elem_shift
    f = WasmFunc([I32], [I32], [(2, I32)])
    TA_ID, KIND, ELEM_SHIFT = range(3)

    # kind = TA_KIND_BASE[ta_id]
    f.i32_const(TA_KIND_BASE).local_get(TA_ID).i32_add().i32_load8_u().local_set(KIND)

    # elem_shift: 0 for kind 1 (Uint8Array, 1B), 3 for kind 3 (Float64Array, 8B),
    #             2 for kinds 0/2 (Float32Array/Int32Array, 4B)
    f.local_get(KIND).i32_const(1).i32_eq().if_()
    f.i32_const(0).local_set(ELEM_SHIFT)
    f.else_()
    f.local_get(KIND).i32_const(3).i32_eq().if_()
    f.i32_const(3).local_set(ELEM_SHIFT)
    f.else_()
    f.i32_const(2).local_set(ELEM_SHIFT)
    f.end().end()

    # return F32_LEN_BASE[ta_id] << elem_shift
    f.i32_const(F32_LEN_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.local_get(ELEM_SHIFT).i32_shl()
    return f
