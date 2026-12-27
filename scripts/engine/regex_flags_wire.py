"""RegExp `/pat/flags` flag storage & propagation helpers (DOD sidecar table).

Standalone module — do not modify existing files until ready to wire.

Design
------
In `lexer.py`, RegExp literals `/pattern/flags` are currently lexed as `TK_STR`
whose `SYMID` is a standard string ID in `0..511` (`STR_OFF_BASE` / `STR_LEN_BASE`
/ `STR_DATA_BASE`), while trailing flag characters (`g`, `i`, `m`, `s`, `u`, `y`)
are skipped and discarded.

Rather than mutating the pattern string bytes (which would break `.length`,
`str.replace`, `str.match`, `re.exec`, and plain string patterns), we store
per-string RegExp flags in a dedicated 512-byte DOD sidecar table in Page 3:

    STR_REGEX_FLAGS = 0x2EC00  # u8[512] (0x2EC00..0x2EDFF, zero overlap)

Because Wasm linear memory is zero-initialized, all normal strings and `/pat/`
literals without flags automatically have `flags == 0`, preserving 100%
backwards compatibility with existing regexes.

Flag bits (matching `stdlib_regex_ext.REGEX_FLAG_I`):
    REGEX_FLAG_I = 1  # 'i' (105) case-insensitive
    REGEX_FLAG_G = 2  # 'g' (103) global
    REGEX_FLAG_M = 4  # 'm' (109) multiline
    REGEX_FLAG_S = 8  # 's' (115) dotAll
"""

from .wasm_emit import WasmFunc, I32

# DOD sidecar table in Page 3 (0x2EC00..0x2EDFF, 512 bytes: 1 byte per str_id)
STR_REGEX_FLAGS = 0x2EC00
STR_REGEX_MAX   = 512

# RegExp flag bitmask constants
REGEX_FLAG_I = 1  # 'i' (105)
REGEX_FLAG_G = 2  # 'g' (103)
REGEX_FLAG_M = 4  # 'm' (109)
REGEX_FLAG_S = 8  # 's' (115)


def build_stdlib_regex_parse_flags() -> WasmFunc:
    """stdlib_regex_parse_flags(ptr: i32, end: i32) -> i32:
    Scans ASCII regex flag characters in linear memory `[ptr, end)` and
    returns their bitmask (REGEX_FLAG_I | G | M | S).
    """
    # params: 0=ptr, 1=end; locals: 2=flags, 3=ch
    f = WasmFunc([I32, I32], [I32], [(2, I32)])
    PTR, END, FLAGS, CH = 0, 1, 2, 3

    f.i32_const(0).local_set(FLAGS)
    f.block().loop()
    f.local_get(PTR).local_get(END).i32_ge_s().br_if(1)
    f.local_get(PTR).i32_load8_u().local_set(CH)

    f.local_get(CH).i32_const(105).i32_eq().if_()  # 'i'
    f.local_get(FLAGS).i32_const(REGEX_FLAG_I).i32_or().local_set(FLAGS)
    f.else_()
    f.local_get(CH).i32_const(103).i32_eq().if_()  # 'g'
    f.local_get(FLAGS).i32_const(REGEX_FLAG_G).i32_or().local_set(FLAGS)
    f.else_()
    f.local_get(CH).i32_const(109).i32_eq().if_()  # 'm'
    f.local_get(FLAGS).i32_const(REGEX_FLAG_M).i32_or().local_set(FLAGS)
    f.else_()
    f.local_get(CH).i32_const(115).i32_eq().if_()  # 's'
    f.local_get(FLAGS).i32_const(REGEX_FLAG_S).i32_or().local_set(FLAGS)
    f.end().end().end().end()

    f.local_get(PTR).i32_const(1).i32_add().local_set(PTR)
    f.br(0)
    f.end().end()

    f.local_get(FLAGS)
    return f


def build_stdlib_regex_set_flags() -> WasmFunc:
    """stdlib_regex_set_flags(str_id: i32, flags: i32) -> i32:
    Stores `flags` byte into `STR_REGEX_FLAGS[str_id]` if `0 <= str_id < 512`.
    Returns `flags`.
    """
    f = WasmFunc([I32, I32], [I32], [])
    STR_ID, FLAGS = 0, 1

    f.local_get(STR_ID).i32_const(0).i32_ge_s()
    f.local_get(STR_ID).i32_const(STR_REGEX_MAX).i32_lt_s().i32_and().if_()
    f.i32_const(STR_REGEX_FLAGS).local_get(STR_ID).i32_add()
    f.local_get(FLAGS).i32_store8()
    f.end()

    f.local_get(FLAGS)
    return f


def build_stdlib_regex_split_flags() -> WasmFunc:
    """stdlib_regex_split_flags(pat_str_id: i32) -> i32:
    Returns the RegExp flag bitmask associated with `pat_str_id` from
    `STR_REGEX_FLAGS[pat_str_id]`, or `0` if `pat_str_id` is out of range
    or has no flags.

    Drop-in replacement for the hardcoded `0` flags argument in `vm.py`
    for `OP_REGEX_TEST` and `OP_STR_SEARCH`.
    """
    f = WasmFunc([I32], [I32], [])
    PAT_ID = 0

    f.local_get(PAT_ID).i32_const(0).i32_ge_s()
    f.local_get(PAT_ID).i32_const(STR_REGEX_MAX).i32_lt_s().i32_and().if_()
    f.i32_const(STR_REGEX_FLAGS).local_get(PAT_ID).i32_add().i32_load8_u().ret()
    f.end()

    f.i32_const(0)
    return f
