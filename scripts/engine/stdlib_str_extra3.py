from .wasm_emit import WasmFunc, I32
from .layout import FN_STR_ALLOC

SCRATCH_CP = 0x0500


def build_stdlib_str_from_codepoint() -> WasmFunc:
    """stdlib_str_from_codepoint(cp: i32) -> i32: UTF-8 encode code point at 0x0500 and allocate string."""
    # params: 0=cp; locals: 1=nbytes
    f = WasmFunc([I32], [I32], [(1, I32)])
    CP, NBYTES = 0, 1

    f.local_get(CP).i32_const(0x80).i32_lt_s().if_()
    # 1-byte UTF-8: [cp]
    f.i32_const(SCRATCH_CP).local_get(CP).i32_store8()
    f.i32_const(1).local_set(NBYTES)
    f.else_()
    f.local_get(CP).i32_const(0x800).i32_lt_s().if_()
    # 2-byte UTF-8: [0xC0 | (cp >> 6), 0x80 | (cp & 0x3F)]
    f.i32_const(SCRATCH_CP).i32_const(0xC0).local_get(CP).i32_const(6).i32_shr_u().i32_or().i32_store8()
    f.i32_const(SCRATCH_CP + 1).i32_const(0x80).local_get(CP).i32_const(0x3F).i32_and().i32_or().i32_store8()
    f.i32_const(2).local_set(NBYTES)
    f.else_()
    f.local_get(CP).i32_const(0x10000).i32_lt_s().if_()
    # 3-byte UTF-8: [0xE0 | (cp >> 12), 0x80 | ((cp >> 6) & 0x3F), 0x80 | (cp & 0x3F)]
    f.i32_const(SCRATCH_CP).i32_const(0xE0).local_get(CP).i32_const(12).i32_shr_u().i32_or().i32_store8()
    f.i32_const(SCRATCH_CP + 1).i32_const(0x80).local_get(CP).i32_const(6).i32_shr_u().i32_const(0x3F).i32_and().i32_or().i32_store8()
    f.i32_const(SCRATCH_CP + 2).i32_const(0x80).local_get(CP).i32_const(0x3F).i32_and().i32_or().i32_store8()
    f.i32_const(3).local_set(NBYTES)
    f.else_()
    # 4-byte UTF-8: [0xF0 | (cp >> 18), 0x80 | ((cp >> 12) & 0x3F), 0x80 | ((cp >> 6) & 0x3F), 0x80 | (cp & 0x3F)]
    f.i32_const(SCRATCH_CP).i32_const(0xF0).local_get(CP).i32_const(18).i32_shr_u().i32_or().i32_store8()
    f.i32_const(SCRATCH_CP + 1).i32_const(0x80).local_get(CP).i32_const(12).i32_shr_u().i32_const(0x3F).i32_and().i32_or().i32_store8()
    f.i32_const(SCRATCH_CP + 2).i32_const(0x80).local_get(CP).i32_const(6).i32_shr_u().i32_const(0x3F).i32_and().i32_or().i32_store8()
    f.i32_const(SCRATCH_CP + 3).i32_const(0x80).local_get(CP).i32_const(0x3F).i32_and().i32_or().i32_store8()
    f.i32_const(4).local_set(NBYTES)
    f.end()
    f.end()
    f.end()

    f.i32_const(SCRATCH_CP).local_get(NBYTES).call(FN_STR_ALLOC)
    return f
