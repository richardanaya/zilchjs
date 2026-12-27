from .wasm_emit import WasmFunc, I32, F64
from .layout import TAG_BOOL, TAG_STR, TAG_OBJ

# ============================================================
# Pure ZeroLang Leaves (zero-store, 100% provable via
# `zero verify-wasm-leaf` under zerolang-wasm32-leaf-v1)
# ============================================================

def build_leaf_is_ws() -> WasmFunc:
    """ASCII whitespace: space (32), tab (9), LF (10), CR (13)."""
    f = WasmFunc([I32], [I32], [])
    f.local_get(0).i32_const(32).i32_eq()
    f.local_get(0).i32_const(9).i32_eq().i32_or()
    f.local_get(0).i32_const(10).i32_eq().i32_or()
    f.local_get(0).i32_const(13).i32_eq().i32_or()
    return f

def build_leaf_is_digit() -> WasmFunc:
    """ASCII decimal digit: '0'..'9'."""
    f = WasmFunc([I32], [I32], [])
    f.local_get(0).i32_const(48).i32_ge_s()
    f.local_get(0).i32_const(57).i32_le_s().i32_and()
    return f

def build_leaf_is_hex_digit() -> WasmFunc:
    """ASCII hex digit: '0'..'9' | 'a'..'f' | 'A'..'F'."""
    f = WasmFunc([I32], [I32], [])
    f.local_get(0).i32_const(48).i32_ge_s().local_get(0).i32_const(57).i32_le_s().i32_and()
    f.local_get(0).i32_const(97).i32_ge_s().local_get(0).i32_const(102).i32_le_s().i32_and().i32_or()
    f.local_get(0).i32_const(65).i32_ge_s().local_get(0).i32_const(70).i32_le_s().i32_and().i32_or()
    return f

def build_leaf_is_ident_start() -> WasmFunc:
    """a-z | A-Z | _ (95) | $ (36)."""
    f = WasmFunc([I32], [I32], [])
    f.local_get(0).i32_const(97).i32_ge_s().local_get(0).i32_const(122).i32_le_s().i32_and()
    f.local_get(0).i32_const(65).i32_ge_s().local_get(0).i32_const(90).i32_le_s().i32_and().i32_or()
    f.local_get(0).i32_const(95).i32_eq().i32_or()
    f.local_get(0).i32_const(36).i32_eq().i32_or()
    return f

def build_leaf_is_ident_part() -> WasmFunc:
    """a-z | A-Z | 0-9 | _ (95) | $ (36)."""
    f = WasmFunc([I32], [I32], [])
    f.local_get(0).i32_const(97).i32_ge_s().local_get(0).i32_const(122).i32_le_s().i32_and()
    f.local_get(0).i32_const(65).i32_ge_s().local_get(0).i32_const(90).i32_le_s().i32_and().i32_or()
    f.local_get(0).i32_const(48).i32_ge_s().local_get(0).i32_const(57).i32_le_s().i32_and().i32_or()
    f.local_get(0).i32_const(95).i32_eq().i32_or()
    f.local_get(0).i32_const(36).i32_eq().i32_or()
    return f

def build_leaf_is_truthy() -> WasmFunc:
    """ECMA-262 ToBoolean for (tag, f64)."""
    f = WasmFunc([I32, F64], [I32], [])
    f.local_get(0).i32_const(TAG_BOOL).i32_ge_s()
    f.local_get(1).f64_const(0.0).f64_ne()
    f.local_get(1).local_get(1).f64_eq()
    f.i32_and().i32_and()
    return f

def build_leaf_tag_is_heap_ref() -> WasmFunc:
    """True iff tag is a GC-managed heap arena reference (STR..OBJ)."""
    f = WasmFunc([I32], [I32], [])
    f.local_get(0).i32_const(TAG_STR).i32_ge_s()
    f.local_get(0).i32_const(TAG_OBJ).i32_le_s().i32_and()
    return f

def build_leaf_gc_word_off() -> WasmFunc:
    """Byte offset of the 32-bit bitset word for arena id: (id >> 5) << 2."""
    f = WasmFunc([I32], [I32], [])
    f.local_get(0).i32_const(5).i32_shr_u().i32_const(2).i32_shl()
    return f

def build_leaf_gc_bit_mask() -> WasmFunc:
    """Bit mask within the 32-bit bitset word for arena id: 1 << (id & 31)."""
    f = WasmFunc([I32], [I32], [])
    f.i32_const(1).local_get(0).i32_const(31).i32_and().i32_shl()
    return f

def build_leaf_u16_decode() -> WasmFunc:
    """Decode little-endian u16 from (lo, hi) bytes."""
    f = WasmFunc([I32, I32], [I32], [])
    f.local_get(0).local_get(1).i32_const(8).i32_shl().i32_or()
    return f

def build_leaf_align8() -> WasmFunc:
    """Round byte size up to 8-byte alignment: (n + 7) & -8."""
    f = WasmFunc([I32], [I32], [])
    f.local_get(0).i32_const(7).i32_add().i32_const(-8).i32_and()
    return f

def build_leaf_pages_for_bytes() -> WasmFunc:
    """Compute Wasm 64 KB page count for delta bytes: (delta + 65535) >> 16."""
    f = WasmFunc([I32], [I32], [])
    f.local_get(0).i32_const(65535).i32_add().i32_const(16).i32_shr_u()
    return f

def build_leaf_hex_val() -> WasmFunc:
    """Convert ASCII hex digit ('0'-'9', 'a'-'f', 'A'-'F') to 0..15."""
    f = WasmFunc([I32], [I32], [])
    f.local_get(0).i32_const(48).i32_ge_s().local_get(0).i32_const(57).i32_le_s().i32_and().if_(I32)
    f.local_get(0).i32_const(48).i32_sub()
    f.else_()
    f.local_get(0).i32_const(97).i32_ge_s().local_get(0).i32_const(102).i32_le_s().i32_and().if_(I32)
    f.local_get(0).i32_const(87).i32_sub()
    f.else_()
    f.local_get(0).i32_const(55).i32_sub()
    f.end().end()
    return f

def build_leaf_in_range() -> WasmFunc:
    """True iff lo <= c <= hi."""
    f = WasmFunc([I32, I32, I32], [I32], [])
    f.local_get(0).local_get(1).i32_ge_s()
    f.local_get(0).local_get(2).i32_le_s().i32_and()
    return f

def build_leaf_is_regex_quant() -> WasmFunc:
    """True iff c is a regex quantifier: '*' (42), '+' (43), or '?' (63)."""
    f = WasmFunc([I32], [I32], [])
    f.local_get(0).i32_const(42).i32_eq()
    f.local_get(0).i32_const(43).i32_eq().i32_or()
    f.local_get(0).i32_const(63).i32_eq().i32_or()
    return f


def build_leaf_bit_word_off() -> WasmFunc:
    """leaf_bit_word_off(id: i32) -> i32: byte offset ((id >> 5) << 2) for 32-bit flag bitmasks."""
    f = WasmFunc([I32], [I32], [])
    f.local_get(0).i32_const(5).i32_shr_u().i32_const(2).i32_shl()
    return f


def build_leaf_bit_mask() -> WasmFunc:
    """leaf_bit_mask(id: i32) -> i32: bit mask (1 << (id & 31)) for 32-bit flag bitmasks."""
    f = WasmFunc([I32], [I32], [])
    f.i32_const(1).local_get(0).i32_const(31).i32_and().i32_shl()
    return f


def build_leaf_regex_flag_bit() -> WasmFunc:
    """leaf_regex_flag_bit(ch: i32) -> i32: 'i'->1, 'g'->2, 'm'->4, 's'->8, else 0."""
    f = WasmFunc([I32], [I32], [])
    f.local_get(0).i32_const(105).i32_eq().if_(I32)
    f.i32_const(1)
    f.else_()
    f.local_get(0).i32_const(103).i32_eq().if_(I32)
    f.i32_const(2)
    f.else_()
    f.local_get(0).i32_const(109).i32_eq().if_(I32)
    f.i32_const(4)
    f.else_()
    f.local_get(0).i32_const(115).i32_eq().if_(I32)
    f.i32_const(8)
    f.else_()
    f.i32_const(0)
    f.end().end().end().end()
    return f


def build_leaf_clamp_i32() -> WasmFunc:
    """leaf_clamp_i32(x: i32, lo: i32, hi: i32) -> i32: clamps x to [lo, hi] (unsigned)."""
    f = WasmFunc([I32, I32, I32], [I32], [])
    f.local_get(0).local_get(1).i32_lt_u().if_(I32)
    f.local_get(1)
    f.else_()
    f.local_get(0).local_get(2).i32_gt_u().if_(I32)
    f.local_get(2)
    f.else_()
    f.local_get(0)
    f.end().end()
    return f


def build_leaf_ta_elem_shift() -> WasmFunc:
    """leaf_ta_elem_shift(kind: i32) -> i32: 1 (Uint8)->0, 3 (Float64)->3, else (Float32/Int32)->2."""
    f = WasmFunc([I32], [I32], [])
    f.local_get(0).i32_const(1).i32_eq().if_(I32)
    f.i32_const(0)
    f.else_()
    f.local_get(0).i32_const(3).i32_eq().if_(I32)
    f.i32_const(3)
    f.else_()
    f.i32_const(2)
    f.end().end()
    return f
