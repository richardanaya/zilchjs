"""Object integrity enforcement helpers for Object.freeze, Object.seal, and Object.preventExtensions.

Bitmask layout (64-bit bitmasks, 2 x i32 words each, indexed by obj_id 0..63):
  0x05E0..0x05E7 : NON_EXT_MASK_ADDR (Object.preventExtensions)
  0x05E8..0x05EF : SEAL_MASK_ADDR    (Object.seal)
  0x05F4..0x05FB : FREEZE_MASK_ADDR  (Object.freeze)
"""

from .wasm_emit import WasmFunc, I32

NON_EXT_MASK_ADDR = 0x05E0
SEAL_MASK_ADDR = 0x05E8
FREEZE_MASK_ADDR = 0x05F4


def build_stdlib_obj_can_mutate() -> WasmFunc:
    """stdlib_obj_can_mutate(obj_id: i32, is_existing: i32) -> i32:
    Returns 0 (deny) if:
      - obj_id is frozen (0x05F4), OR
      - is_existing == 0 (adding a new property) and obj_id is sealed (0x05E8) or non-extensible (0x05E0).
    Returns 1 (allow) otherwise.
    """
    # params: 0=obj_id, 1=is_existing
    # locals: 2=word_off, 3=bit
    f = WasmFunc([I32, I32], [I32], [(2, I32)])
    OBJ_ID, IS_EXISTING, WORD_OFF, BIT = 0, 1, 2, 3

    # Out-of-range obj_id (< 0 or >= 64): allow
    f.local_get(OBJ_ID).i32_const(0).i32_lt_s()
    f.local_get(OBJ_ID).i32_const(64).i32_ge_s()
    f.i32_or().if_()
    f.i32_const(1).ret()
    f.end()

    # word_off = (obj_id >> 5) << 2
    f.local_get(OBJ_ID).i32_const(5).i32_shr_u().i32_const(2).i32_shl()
    f.local_set(WORD_OFF)

    # bit = 1 << (obj_id & 31)
    f.i32_const(1).local_get(OBJ_ID).i32_const(31).i32_and().i32_shl()
    f.local_set(BIT)

    # If frozen -> deny (0)
    f.i32_const(FREEZE_MASK_ADDR).local_get(WORD_OFF).i32_add().i32_load()
    f.local_get(BIT).i32_and().if_()
    f.i32_const(0).ret()
    f.end()

    # If adding a new property (is_existing == 0), check sealed | non-extensible
    f.local_get(IS_EXISTING).i32_eqz().if_()
    f.i32_const(NON_EXT_MASK_ADDR).local_get(WORD_OFF).i32_add().i32_load()
    f.i32_const(SEAL_MASK_ADDR).local_get(WORD_OFF).i32_add().i32_load()
    f.i32_or()
    f.local_get(BIT).i32_and().if_()
    f.i32_const(0).ret()
    f.end()
    f.end()

    # Otherwise allow (1)
    f.i32_const(1)
    return f


def build_stdlib_obj_can_delete() -> WasmFunc:
    """stdlib_obj_can_delete(obj_id: i32) -> i32:
    Returns 0 (deny) if obj_id is frozen (0x05F4) or sealed (0x05E8).
    Returns 1 (allow) otherwise.
    """
    # params: 0=obj_id
    # locals: 1=word_off
    f = WasmFunc([I32], [I32], [(1, I32)])
    OBJ_ID, WORD_OFF = 0, 1

    # Out-of-range obj_id (< 0 or >= 64): allow
    f.local_get(OBJ_ID).i32_const(0).i32_lt_s()
    f.local_get(OBJ_ID).i32_const(64).i32_ge_s()
    f.i32_or().if_()
    f.i32_const(1).ret()
    f.end()

    # word_off = (obj_id >> 5) << 2
    f.local_get(OBJ_ID).i32_const(5).i32_shr_u().i32_const(2).i32_shl()
    f.local_set(WORD_OFF)

    # combined = mem[0x05E8 + word_off] | mem[0x05F4 + word_off]
    f.i32_const(SEAL_MASK_ADDR).local_get(WORD_OFF).i32_add().i32_load()
    f.i32_const(FREEZE_MASK_ADDR).local_get(WORD_OFF).i32_add().i32_load()
    f.i32_or()

    # return (combined & (1 << (obj_id & 31))) == 0
    f.i32_const(1).local_get(OBJ_ID).i32_const(31).i32_and().i32_shl()
    f.i32_and()
    f.i32_eqz()
    return f
