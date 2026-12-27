"""TypedArray.prototype.set(src, offset) as a DOD Wasm helper.

TypedArrays in zerolang-js-wasm (TAG_F32ARR) use the Page 3 DOD slab:
- F32_OFF_BASE  (u32[32]): byte offset into F32_DATA_BASE
- F32_LEN_BASE  (u32[32]): element count
- TA_KIND_BASE  (u8[32]):  0=Float32Array, 1=Uint8Array, 2=Int32Array, 3=Float64Array
- F32_DATA_BASE:           raw byte slab

Arrays (TAG_ARR) use the Pages 3-5 DOD arena:
- ARR_LEN_BASE  (u32[1024]): element count
- ARR_OFF_BASE  (u32[1024]): starting element index into ARR_EVAL_BASE
- ARR_EVAL_BASE (f64[8192]): element values
"""

from .wasm_emit import WasmFunc, I32, F64
from .layout import (
    F32_OFF_BASE,
    F32_LEN_BASE,
    TA_KIND_BASE,
    F32_DATA_BASE,
    ARR_LEN_BASE,
    ARR_OFF_BASE,
    ARR_EVAL_BASE,
    TAG_ARR,
    TAG_F32ARR,
)


def build_stdlib_ta_set() -> WasmFunc:
    """stdlib_ta_set(dst_ta_id: i32, src_tag: i32, src_id: i32, offset: i32) -> i32.

    Copies elements from src (TAG_ARR or TAG_F32ARR) into dst_ta_id starting at
    offset, converting across all 4 TypedArray kinds (0=Float32Array,
    1=Uint8Array, 2=Int32Array, 3=Float64Array). Clamps to destination bounds,
    handles overlapping self-copies safely, and returns 0.
    """
    # params: 0=dst_ta_id, 1=src_tag, 2=src_id, 3=offset (all i32)
    # i32 locals:
    #   4=dst_len, 5=dst_base, 6=dst_kind,
    #   7=src_len, 8=src_base_or_off, 9=src_kind,
    #   10=n, 11=i, 12=step, 13=dst_idx
    # f64 locals:
    #   14=val
    f = WasmFunc([I32, I32, I32, I32], [I32], [(10, I32), (1, F64)])
    (
        DST_ID, SRC_TAG, SRC_ID, OFFSET,
        DST_LEN, DST_BASE, DST_KIND,
        SRC_LEN, SRC_BASE, SRC_KIND,
        N, I, STEP, DST_IDX,
        VAL,
    ) = range(15)

    # Load destination metadata
    # dst_len = F32_LEN_BASE[dst_ta_id]
    f.i32_const(F32_LEN_BASE).local_get(DST_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(DST_LEN)
    # dst_base = F32_DATA_BASE + F32_OFF_BASE[dst_ta_id]
    f.i32_const(F32_OFF_BASE).local_get(DST_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(F32_DATA_BASE).i32_add().local_set(DST_BASE)
    # dst_kind = TA_KIND_BASE[dst_ta_id]
    f.i32_const(TA_KIND_BASE).local_get(DST_ID).i32_add().i32_load8_u().local_set(DST_KIND)

    # Early exit if offset < 0 or offset >= dst_len
    f.local_get(OFFSET).i32_const(0).i32_lt_s().if_()
    f.i32_const(0).ret()
    f.end()
    f.local_get(OFFSET).local_get(DST_LEN).i32_ge_s().if_()
    f.i32_const(0).ret()
    f.end()

    # Load source metadata based on src_tag
    f.local_get(SRC_TAG).i32_const(TAG_ARR).i32_eq().if_()
    # TAG_ARR: src_len = ARR_LEN_BASE[src_id], src_base = ARR_OFF_BASE[src_id] (elem index)
    f.i32_const(ARR_LEN_BASE).local_get(SRC_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(SRC_LEN)
    f.i32_const(ARR_OFF_BASE).local_get(SRC_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(SRC_BASE)
    f.else_()
    f.local_get(SRC_TAG).i32_const(TAG_F32ARR).i32_eq().if_()
    # TAG_F32ARR: src_len = F32_LEN_BASE[src_id], src_base = F32_DATA_BASE + F32_OFF_BASE[src_id], src_kind = TA_KIND_BASE[src_id]
    f.i32_const(F32_LEN_BASE).local_get(SRC_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(SRC_LEN)
    f.i32_const(F32_OFF_BASE).local_get(SRC_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(F32_DATA_BASE).i32_add().local_set(SRC_BASE)
    f.i32_const(TA_KIND_BASE).local_get(SRC_ID).i32_add().i32_load8_u().local_set(SRC_KIND)
    f.else_()
    # Unsupported source tag
    f.i32_const(0).ret()
    f.end().end()

    # Clamp copy count n = min(src_len, dst_len - offset)
    f.local_get(DST_LEN).local_get(OFFSET).i32_sub().local_set(N)
    f.local_get(SRC_LEN).local_get(N).i32_lt_s().if_()
    f.local_get(SRC_LEN).local_set(N)
    f.end()

    f.local_get(N).i32_const(0).i32_le_s().if_()
    f.i32_const(0).ret()
    f.end()

    # Default forward iteration: i = 0, step = 1
    f.i32_const(0).local_set(I)
    f.i32_const(1).local_set(STEP)

    # If overlapping self-copy (TAG_F32ARR, same base, offset > 0), iterate backward
    f.local_get(SRC_TAG).i32_const(TAG_F32ARR).i32_eq().if_()
    f.local_get(SRC_BASE).local_get(DST_BASE).i32_eq().if_()
    f.local_get(OFFSET).i32_const(0).i32_gt_s().if_()
    f.local_get(N).i32_const(1).i32_sub().local_set(I)
    f.i32_const(-1).local_set(STEP)
    f.end().end().end()

    # Copy loop
    f.block().loop()
    f.local_get(I).i32_const(0).i32_lt_s().br_if(1)
    f.local_get(I).local_get(N).i32_ge_s().br_if(1)

    # 1. Read val: f64 from source[i]
    f.local_get(SRC_TAG).i32_const(TAG_ARR).i32_eq().if_()
    # TAG_ARR: ARR_EVAL_BASE + ((src_base + i) << 3)
    f.i32_const(ARR_EVAL_BASE)
    f.local_get(SRC_BASE).local_get(I).i32_add().i32_const(3).i32_shl().i32_add()
    f.f64_load().local_set(VAL)
    f.else_()
    # TAG_F32ARR: dispatch on src_kind
    f.local_get(SRC_KIND).i32_eqz().if_()
    # kind 0: Float32Array
    f.local_get(SRC_BASE).local_get(I).i32_const(2).i32_shl().i32_add().f32_load().f64_promote_f32().local_set(VAL)
    f.else_()
    f.local_get(SRC_KIND).i32_const(1).i32_eq().if_()
    # kind 1: Uint8Array
    f.local_get(SRC_BASE).local_get(I).i32_add().i32_load8_u().f64_convert_i32_s().local_set(VAL)
    f.else_()
    f.local_get(SRC_KIND).i32_const(2).i32_eq().if_()
    # kind 2: Int32Array
    f.local_get(SRC_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().f64_convert_i32_s().local_set(VAL)
    f.else_()
    # kind 3: Float64Array
    f.local_get(SRC_BASE).local_get(I).i32_const(3).i32_shl().i32_add().f64_load().local_set(VAL)
    f.end().end().end()
    f.end()

    # 2. Write val: f64 to dst[offset + i]
    f.local_get(OFFSET).local_get(I).i32_add().local_set(DST_IDX)

    f.local_get(DST_KIND).i32_eqz().if_()
    # kind 0: Float32Array
    f.local_get(DST_BASE).local_get(DST_IDX).i32_const(2).i32_shl().i32_add()
    f.local_get(VAL).f32_demote_f64().f32_store()
    f.else_()
    f.local_get(DST_KIND).i32_const(1).i32_eq().if_()
    # kind 1: Uint8Array
    f.local_get(DST_BASE).local_get(DST_IDX).i32_add()
    f.local_get(VAL).i32_trunc_f64_s().i32_store8()
    f.else_()
    f.local_get(DST_KIND).i32_const(2).i32_eq().if_()
    # kind 2: Int32Array
    f.local_get(DST_BASE).local_get(DST_IDX).i32_const(2).i32_shl().i32_add()
    f.local_get(VAL).i32_trunc_f64_s().i32_store()
    f.else_()
    # kind 3: Float64Array
    f.local_get(DST_BASE).local_get(DST_IDX).i32_const(3).i32_shl().i32_add()
    f.local_get(VAL).f64_store()
    f.end().end().end()

    # i += step
    f.local_get(I).local_get(STEP).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.i32_const(0)
    return f
