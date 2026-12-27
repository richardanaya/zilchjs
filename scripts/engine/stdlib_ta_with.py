"""TypedArray.prototype.with(index, value) (ES2023) as a DOD Wasm helper.

TypedArrays in zerolang-js-wasm (TAG_F32ARR) use the Page 3 DOD slab:
- F32_OFF_BASE  (u32[32]): byte offset into F32_DATA_BASE
- F32_LEN_BASE  (u32[32]): element count
- TA_KIND_BASE  (u8[32]):  0=Float32Array, 1=Uint8Array, 2=Int32Array, 3=Float64Array
- F32_DATA_BASE:           raw byte slab
"""

from .wasm_emit import WasmFunc, I32, F64
from .layout import (
    F32_OFF_BASE,
    F32_LEN_BASE,
    TA_KIND_BASE,
    F32_DATA_BASE,
    FN_STDLIB_TA_SLICE,
)


def build_stdlib_ta_with() -> WasmFunc:
    """stdlib_ta_with(ta_id: i32, idx: i32, val: f64) -> i32 (new_ta_id).

    Clones the TypedArray via FN_STDLIB_TA_SLICE(ta_id, 0, len), normalizes a
    negative idx relative to len, writes val at idx across all 4 TypedArray
    kinds (0=f32, 1=u8, 2=i32, 3=f64) if in bounds, and returns new_ta_id.
    """
    # params: 0=ta_id (i32), 1=idx (i32), 2=val (f64)
    # i32 locals: 3=len, 4=kind, 5=nid, 6=base
    f = WasmFunc([I32, I32, F64], [I32], [(4, I32)])
    TA_ID, IDX, VAL, LEN, KIND, NID, BASE = range(7)

    # len = F32_LEN_BASE[ta_id]
    f.i32_const(F32_LEN_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)

    # nid = stdlib_ta_slice(ta_id, 0, len)
    f.local_get(TA_ID).i32_const(0).local_get(LEN).call(FN_STDLIB_TA_SLICE).local_set(NID)

    # Normalize negative idx: if idx < 0 -> idx += len
    f.local_get(IDX).i32_const(0).i32_lt_s().if_()
    f.local_get(IDX).local_get(LEN).i32_add().local_set(IDX)
    f.end()

    # Write val at idx if 0 <= idx < len (unsigned comparison checks both bounds)
    f.local_get(IDX).local_get(LEN).i32_lt_u().if_()

    # kind = TA_KIND_BASE[nid]
    f.i32_const(TA_KIND_BASE).local_get(NID).i32_add().i32_load8_u().local_set(KIND)

    # base = F32_DATA_BASE + F32_OFF_BASE[nid]
    f.i32_const(F32_OFF_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(F32_DATA_BASE).i32_add().local_set(BASE)

    # Dispatch by kind: 0=Float32Array, 1=Uint8Array, 2=Int32Array, 3=Float64Array
    f.local_get(KIND).i32_eqz().if_()
    # kind 0: f32 (4B)
    f.local_get(BASE).local_get(IDX).i32_const(2).i32_shl().i32_add()
    f.local_get(VAL).f32_demote_f64()
    f.f32_store()
    f.else_()
    f.local_get(KIND).i32_const(1).i32_eq().if_()
    # kind 1: u8 (1B)
    f.local_get(BASE).local_get(IDX).i32_add()
    f.local_get(VAL).i32_trunc_f64_s()
    f.i32_store8()
    f.else_()
    f.local_get(KIND).i32_const(2).i32_eq().if_()
    # kind 2: i32 (4B)
    f.local_get(BASE).local_get(IDX).i32_const(2).i32_shl().i32_add()
    f.local_get(VAL).i32_trunc_f64_s()
    f.i32_store()
    f.else_()
    # kind 3: f64 (8B)
    f.local_get(BASE).local_get(IDX).i32_const(3).i32_shl().i32_add()
    f.local_get(VAL)
    f.f64_store()
    f.end().end().end()

    f.end()

    f.local_get(NID)
    return f
