"""Set.prototype.delete(val) and Set.prototype.clear() as DOD Wasm helpers.

Sets in zerolang-js-wasm are represented as DOD arrays (TAG_ARR).
"""

from .wasm_emit import WasmFunc, I32, F64
from .layout import (
    ARR_LEN_BASE,
    ARR_OFF_BASE,
    ARR_ETAG_BASE,
    ARR_EVAL_BASE,
    FN_LEAF_STRICT_EQ,
)


def build_stdlib_set_delete() -> WasmFunc:
    """stdlib_set_delete(set_arr_id: i32, val_tag: i32, val_f64: f64) -> i32.

    Scans set_arr_id for an element equal to (val_tag, val_f64) via
    FN_LEAF_STRICT_EQ. If found at index i, shifts elements i+1..len-1
    left by 1, decrements ARR_LEN_BASE[set_arr_id], and returns 1 (true).
    Otherwise returns 0 (false).
    """
    # params: 0=set_arr_id, 1=val_tag, 2=val_f64
    # i32 locals: 3=len, 4=off, 5=i, 6=j
    f = WasmFunc([I32, I32, F64], [I32], [(4, I32)])
    SET_ID, VAL_TAG, VAL_F64, LEN, OFF, I, J = range(7)

    # Load length and element offset of set_arr_id
    f.i32_const(ARR_LEN_BASE).local_get(SET_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    f.i32_const(ARR_OFF_BASE).local_get(SET_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(OFF)

    # Scan i = 0 .. LEN - 1
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)

    # Compare elem[i] with (VAL_TAG, VAL_F64)
    f.i32_const(ARR_ETAG_BASE).local_get(OFF).local_get(I).i32_add().i32_add().i32_load8_u()
    f.i32_const(ARR_EVAL_BASE).local_get(OFF).local_get(I).i32_add().i32_const(3).i32_shl().i32_add().f64_load()
    f.local_get(VAL_TAG).local_get(VAL_F64).call(FN_LEAF_STRICT_EQ).if_()

    # Found at index I: shift elements I+1..LEN-1 left by 1
    f.local_get(I).local_set(J)
    f.block().loop()
    f.local_get(J).i32_const(1).i32_add().local_get(LEN).i32_ge_s().br_if(1)

    # ARR_ETAG_BASE[OFF + J] = ARR_ETAG_BASE[OFF + J + 1]
    f.i32_const(ARR_ETAG_BASE).local_get(OFF).local_get(J).i32_add().i32_add()
    f.i32_const(ARR_ETAG_BASE).local_get(OFF).local_get(J).i32_add().i32_const(1).i32_add().i32_add().i32_load8_u()
    f.i32_store8()

    # ARR_EVAL_BASE[OFF + J] = ARR_EVAL_BASE[OFF + J + 1]
    f.i32_const(ARR_EVAL_BASE).local_get(OFF).local_get(J).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(ARR_EVAL_BASE).local_get(OFF).local_get(J).i32_add().i32_const(1).i32_add().i32_const(3).i32_shl().i32_add().f64_load()
    f.f64_store()

    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(0)
    f.end().end()

    # Decrement ARR_LEN_BASE[set_arr_id]
    f.i32_const(ARR_LEN_BASE).local_get(SET_ID).i32_const(2).i32_shl().i32_add()
    f.local_get(LEN).i32_const(1).i32_sub()
    f.i32_store()

    f.i32_const(1).ret()
    f.end()

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # Not found
    f.i32_const(0)
    return f


def build_stdlib_set_clear() -> WasmFunc:
    """stdlib_set_clear(set_arr_id: i32) -> i32.

    Sets ARR_LEN_BASE[set_arr_id] = 0 and returns 0.
    """
    f = WasmFunc([I32], [I32], [])
    SET_ID = 0

    f.i32_const(ARR_LEN_BASE).local_get(SET_ID).i32_const(2).i32_shl().i32_add()
    f.i32_const(0)
    f.i32_store()

    f.i32_const(0)
    return f
