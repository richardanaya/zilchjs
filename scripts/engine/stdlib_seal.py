from .wasm_emit import WasmFunc, I32
from .stdlib_freeze import FREEZE_MASK_ADDR

SEAL_MASK_ADDR = 0x05E8


def build_stdlib_obj_seal() -> WasmFunc:
    """stdlib_obj_seal(obj_id: i32) -> i32: mark obj_id (0..63) sealed in 64-bit bitmask at 0x05E8."""
    # params: 0=obj_id
    # locals: 1=word_addr
    f = WasmFunc([I32], [I32], [(1, I32)])
    OBJ_ID, WORD_ADDR = 0, 1

    # word_addr = 0x05E8 + ((obj_id >> 5) << 2)
    f.i32_const(SEAL_MASK_ADDR)
    f.local_get(OBJ_ID).i32_const(5).i32_shr_u().i32_const(2).i32_shl()
    f.i32_add().local_tee(WORD_ADDR)

    # mem[word_addr] |= (1 << (obj_id & 31))
    f.local_get(WORD_ADDR).i32_load()
    f.i32_const(1).local_get(OBJ_ID).i32_const(31).i32_and().i32_shl()
    f.i32_or()
    f.i32_store()

    f.local_get(OBJ_ID)
    return f


def build_stdlib_obj_is_sealed() -> WasmFunc:
    """stdlib_obj_is_sealed(obj_id: i32) -> i32: return 1 if obj_id (0..63) is sealed or frozen, else 0."""
    # params: 0=obj_id
    # locals: 1=word_off
    f = WasmFunc([I32], [I32], [(1, I32)])
    OBJ_ID, WORD_OFF = 0, 1

    # word_off = (obj_id >> 5) << 2
    f.local_get(OBJ_ID).i32_const(5).i32_shr_u().i32_const(2).i32_shl()
    f.local_set(WORD_OFF)

    # combined = mem[0x05E8 + word_off] | mem[0x05F4 + word_off]
    f.i32_const(SEAL_MASK_ADDR).local_get(WORD_OFF).i32_add().i32_load()
    f.i32_const(FREEZE_MASK_ADDR).local_get(WORD_OFF).i32_add().i32_load()
    f.i32_or()

    # (combined & (1 << (obj_id & 31))) != 0
    f.i32_const(1).local_get(OBJ_ID).i32_const(31).i32_and().i32_shl()
    f.i32_and()
    f.i32_const(0).i32_ne()
    return f
