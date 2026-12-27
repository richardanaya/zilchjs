"""TypedArray.prototype.copyWithin(target, start, end) as a DOD Wasm helper.

TypedArrays in zerolang-js-wasm (TAG_F32ARR) use the Page 3 DOD slab:
- F32_OFF_BASE  (u32[32]): byte offset into F32_DATA_BASE
- F32_LEN_BASE  (u32[32]): element count
- TA_KIND_BASE  (u8[32]):  0=Float32Array, 1=Uint8Array, 2=Int32Array, 3=Float64Array
- F32_DATA_BASE:           raw byte slab
"""

from .wasm_emit import WasmFunc, I32
from .layout import (
    F32_OFF_BASE,
    F32_LEN_BASE,
    TA_KIND_BASE,
    F32_DATA_BASE,
)


def _emit_clamp_index(f: WasmFunc, idx_local: int, len_local: int) -> None:
    """Clamp idx_local in-place: negative -> max(0, len + idx), else min(len, idx)."""
    f.local_get(idx_local).i32_const(0).i32_lt_s().if_()
    f.local_get(idx_local).local_get(len_local).i32_add().local_tee(idx_local)
    f.i32_const(0).i32_lt_s().if_()
    f.i32_const(0).local_set(idx_local)
    f.end()
    f.else_()
    f.local_get(idx_local).local_get(len_local).i32_gt_s().if_()
    f.local_get(len_local).local_set(idx_local)
    f.end()
    f.end()


def build_stdlib_ta_copy_within() -> WasmFunc:
    """stdlib_ta_copy_within(ta_id: i32, target: i32, start: i32, end: i32) -> i32 (ta_id).

    Clamps target/start/end (supporting negative indices relative to len),
    computes count = min(end - start, len - target), and performs an in-place
    byte copy across all 4 TypedArray kinds (forward when target < start,
    backward when target > start to handle overlapping regions). Returns ta_id.
    """
    # params: 0=ta_id, 1=target, 2=start, 3=end
    # i32 locals: 4=len, 5=kind, 6=elem_shift, 7=count, 8=rem,
    #             9=nbytes, 10=base_ptr, 11=src_ptr, 12=dst_ptr, 13=i
    f = WasmFunc([I32, I32, I32, I32], [I32], [(10, I32)])
    (
        TA_ID, TARGET, START, END,
        LEN, KIND, ELEM_SHIFT, COUNT, REM,
        NBYTES, BASE_PTR, SRC_PTR, DST_PTR, I,
    ) = range(14)

    # len = F32_LEN_BASE[ta_id]
    f.i32_const(F32_LEN_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    # kind = TA_KIND_BASE[ta_id]
    f.i32_const(TA_KIND_BASE).local_get(TA_ID).i32_add().i32_load8_u().local_set(KIND)

    # Clamp target, start, end to [0, len]
    _emit_clamp_index(f, TARGET, LEN)
    _emit_clamp_index(f, START, LEN)
    _emit_clamp_index(f, END, LEN)

    # count = min(end - start, len - target)
    f.local_get(END).local_get(START).i32_sub().local_set(COUNT)
    f.local_get(LEN).local_get(TARGET).i32_sub().local_set(REM)
    f.local_get(REM).local_get(COUNT).i32_lt_s().if_()
    f.local_get(REM).local_set(COUNT)
    f.end()

    # Only copy when count > 0 and target != start
    f.local_get(COUNT).i32_const(0).i32_gt_s()
    f.local_get(TARGET).local_get(START).i32_ne()
    f.i32_and().if_()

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

    # nbytes = count << elem_shift
    f.local_get(COUNT).local_get(ELEM_SHIFT).i32_shl().local_set(NBYTES)

    # base_ptr = F32_DATA_BASE + F32_OFF_BASE[ta_id]
    f.i32_const(F32_OFF_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(F32_DATA_BASE).i32_add().local_set(BASE_PTR)

    # src_ptr = base_ptr + (start << elem_shift)
    f.local_get(BASE_PTR)
    f.local_get(START).local_get(ELEM_SHIFT).i32_shl().i32_add()
    f.local_set(SRC_PTR)

    # dst_ptr = base_ptr + (target << elem_shift)
    f.local_get(BASE_PTR)
    f.local_get(TARGET).local_get(ELEM_SHIFT).i32_shl().i32_add()
    f.local_set(DST_PTR)

    # Overlap-safe byte copy: backward if target > start, forward if target < start
    f.local_get(TARGET).local_get(START).i32_gt_s().if_()

    # Backward copy: i = nbytes - 1 down to 0
    f.local_get(NBYTES).i32_const(1).i32_sub().local_set(I)
    f.block().loop()
    f.local_get(I).i32_const(0).i32_lt_s().br_if(1)
    f.local_get(DST_PTR).local_get(I).i32_add()
    f.local_get(SRC_PTR).local_get(I).i32_add().i32_load8_u()
    f.i32_store8()
    f.local_get(I).i32_const(1).i32_sub().local_set(I)
    f.br(0)
    f.end().end()

    f.else_()

    # Forward copy: i = 0 up to nbytes - 1
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(NBYTES).i32_ge_s().br_if(1)
    f.local_get(DST_PTR).local_get(I).i32_add()
    f.local_get(SRC_PTR).local_get(I).i32_add().i32_load8_u()
    f.i32_store8()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.end()  # end target > start
    f.end()  # end count > 0 && target != start

    f.local_get(TA_ID)
    return f
