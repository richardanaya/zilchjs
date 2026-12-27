"""ES6 Global Symbol Registry: Symbol.for(key) and Symbol.keyFor(sym).

DOD Linear Memory Layout (Page 1 counter + Page 3 0x2EE00..0x2EEFF, 256 B):
  ST_SYM_REG_COUNT = 0xFEF8   # u32: number of registered symbols (0..32), cleared in build_eval()
  SYM_REG_KEY_BASE = 0x2EE00  # u32[32] (128 B): str_id of registered key
  SYM_REG_ID_BASE  = 0x2EE80  # u32[32] (128 B): symbol_id allocated from ST_SYMBOL_ID
"""

from .wasm_emit import WasmFunc, I32
from .layout import ST_SYMBOL_ID, FN_STR_EQ

ST_SYM_REG_COUNT = 0xFEF8
SYM_REG_KEY_BASE = 0x2EE00
SYM_REG_ID_BASE  = 0x2EE80
SYM_REG_MAX      = 32


def build_stdlib_sym_for() -> WasmFunc:
    """stdlib_sym_for(key_str_id: i32) -> i32 (symbol_id):
    Looks up key_str_id in the global symbol registry using FN_STR_EQ.
    If found, returns the existing symbol_id.
    Otherwise allocates sid = ST_SYMBOL_ID++, records (key_str_id, sid) if space
    remains (< 32), increments ST_SYM_REG_COUNT, and returns sid.
    """
    # params: 0=key_str_id
    # locals: 1=cnt, 2=i, 3=sid
    f = WasmFunc([I32], [I32], [(3, I32)])
    KEY, CNT, I, SID = 0, 1, 2, 3

    # cnt = mem[ST_SYM_REG_COUNT]
    f.i32_const(ST_SYM_REG_COUNT).i32_load().local_set(CNT)
    f.i32_const(0).local_set(I)

    # Scan 0..cnt-1 for matching key string
    f.block().loop()
    f.local_get(I).local_get(CNT).i32_ge_s().br_if(1)

    # if str_eq(SYM_REG_KEY_BASE[i], key_str_id) != 0 -> return SYM_REG_ID_BASE[i]
    f.i32_const(SYM_REG_KEY_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load()
    f.local_get(KEY)
    f.call(FN_STR_EQ)
    f.if_()
    f.i32_const(SYM_REG_ID_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load()
    f.ret()
    f.end()

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # Not found: allocate sid = ST_SYMBOL_ID++
    f.i32_const(ST_SYMBOL_ID).i32_load().local_set(SID)
    f.i32_const(ST_SYMBOL_ID).local_get(SID).i32_const(1).i32_add().i32_store()

    # Record in registry if cnt < SYM_REG_MAX
    f.local_get(CNT).i32_const(SYM_REG_MAX).i32_lt_s().if_()
    f.i32_const(SYM_REG_KEY_BASE).local_get(CNT).i32_const(2).i32_shl().i32_add()
    f.local_get(KEY).i32_store()
    f.i32_const(SYM_REG_ID_BASE).local_get(CNT).i32_const(2).i32_shl().i32_add()
    f.local_get(SID).i32_store()
    f.i32_const(ST_SYM_REG_COUNT).local_get(CNT).i32_const(1).i32_add().i32_store()
    f.end()

    f.local_get(SID)
    return f


def build_stdlib_sym_key_for() -> WasmFunc:
    """stdlib_sym_key_for(symbol_id: i32) -> i32 (str_id or -1):
    Scans 0..ST_SYM_REG_COUNT-1 for SYM_REG_ID_BASE[i] == symbol_id.
    Returns SYM_REG_KEY_BASE[i] if found, else -1 (VM pushes TAG_UNDEF).
    """
    # params: 0=symbol_id
    # locals: 1=cnt, 2=i
    f = WasmFunc([I32], [I32], [(2, I32)])
    SID, CNT, I = 0, 1, 2

    f.i32_const(ST_SYM_REG_COUNT).i32_load().local_set(CNT)
    f.i32_const(0).local_set(I)

    f.block().loop()
    f.local_get(I).local_get(CNT).i32_ge_s().br_if(1)

    f.i32_const(SYM_REG_ID_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load()
    f.local_get(SID).i32_eq().if_()
    f.i32_const(SYM_REG_KEY_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load()
    f.ret()
    f.end()

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.i32_const(-1)
    return f
