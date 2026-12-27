from .wasm_emit import WasmFunc, I32
from .layout import STR_OFF_BASE, STR_LEN_BASE, STR_DATA_BASE, FN_STR_ALLOC


def build_stdlib_str_substr() -> WasmFunc:
    """stdlib_str_substr(str_id: i32, start: i32, length: i32) -> i32:
    Returns a newly allocated substring starting at `start` (supports negative
    indices) with at most `length` bytes.
    """
    # params: 0=str_id, 1=start, 2=length
    # locals: 3=slen, 4=soff
    f = WasmFunc([I32, I32, I32], [I32], [(2, I32)])
    STR_ID, START, LENGTH, SLEN, SOFF = 0, 1, 2, 3, 4

    # slen = STR_LEN_BASE[str_id], soff = STR_OFF_BASE[str_id]
    f.local_get(STR_ID).i32_const(2).i32_shl().i32_load(STR_LEN_BASE).local_set(SLEN)
    f.local_get(STR_ID).i32_const(2).i32_shl().i32_load(STR_OFF_BASE).local_set(SOFF)

    # Normalize start:
    # if start < 0: start = max(slen + start, 0)
    f.local_get(START).i32_const(0).i32_lt_s().if_()
    f.local_get(SLEN).local_get(START).i32_add().local_tee(START)
    f.i32_const(0).i32_lt_s().if_()
    f.i32_const(0).local_set(START)
    f.end()
    f.else_()
    # if start > slen: start = slen
    f.local_get(START).local_get(SLEN).i32_gt_s().if_()
    f.local_get(SLEN).local_set(START)
    f.end()
    f.end()

    # Clamp length:
    # if length < 0: length = 0
    f.local_get(LENGTH).i32_const(0).i32_lt_s().if_()
    f.i32_const(0).local_set(LENGTH)
    f.end()

    # if length > slen - start: length = slen - start
    f.local_get(LENGTH).local_get(SLEN).local_get(START).i32_sub().i32_gt_s().if_()
    f.local_get(SLEN).local_get(START).i32_sub().local_set(LENGTH)
    f.end()

    # return FN_STR_ALLOC(STR_DATA_BASE + soff + start, length)
    f.i32_const(STR_DATA_BASE).local_get(SOFF).i32_add().local_get(START).i32_add()
    f.local_get(LENGTH)
    f.call(FN_STR_ALLOC)
    return f
