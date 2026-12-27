"""RegExp.prototype.source & RegExp.prototype.flags helpers.

In ZeroLang JS, RegExp literals and `new RegExp(pattern, flags)` are represented
as `TAG_STR` values whose string content is the pattern (`source`) and whose
flag bitmask is stored in the `STR_REGEX_FLAGS[pat_str_id]` sidecar table
(0x2EC00, 1 byte per str_id).

- `.source` on a `TAG_STR` returns `pat_str_id` itself (the pattern string).
- `.flags` on a `TAG_STR` calls `build_stdlib_regex_flags_str()` to build the
  canonical alphabetical flags string (e.g. `"gi"`, `"gims"`, `""`).
"""

from .wasm_emit import WasmFunc, I32
from .layout import (
    ERR_SCRATCH,
    FN_STR_ALLOC,
    FN_STDLIB_REGEX_SPLIT_FLAGS,
)
from .stdlib_regex import (
    REGEX_FLAG_I,
    REGEX_FLAG_G,
    REGEX_FLAG_M,
    REGEX_FLAG_S,
)


def build_stdlib_regex_flags_str(
    fn_split_flags: int = FN_STDLIB_REGEX_SPLIT_FLAGS,
) -> WasmFunc:
    """stdlib_regex_flags_str(pat_str_id: i32) -> i32 (str_id).

    Reads `flags = FN_STDLIB_REGEX_SPLIT_FLAGS(pat_str_id)`, writes the
    canonical alphabetical flag characters into `ERR_SCRATCH` (0x2E1F0):
      - 'g' (103) if flags & REGEX_FLAG_G (2)
      - 'i' (105) if flags & REGEX_FLAG_I (1)
      - 'm' (109) if flags & REGEX_FLAG_M (4)
      - 's' (115) if flags & REGEX_FLAG_S (8)
    and allocates a new string via `FN_STR_ALLOC(ERR_SCRATCH, len)`.
    """
    # params: 0=pat_str_id; locals: 1=flags, 2=out_len
    f = WasmFunc([I32], [I32], [(2, I32)])
    PAT_ID, FLAGS, OUT_LEN = 0, 1, 2

    f.local_get(PAT_ID).call(fn_split_flags).local_set(FLAGS)
    f.i32_const(0).local_set(OUT_LEN)

    for mask, ch in (
        (REGEX_FLAG_G, ord("g")),  # 2, 103
        (REGEX_FLAG_I, ord("i")),  # 1, 105
        (REGEX_FLAG_M, ord("m")),  # 4, 109
        (REGEX_FLAG_S, ord("s")),  # 8, 115
    ):
        f.local_get(FLAGS).i32_const(mask).i32_and().if_()
        f.i32_const(ERR_SCRATCH).local_get(OUT_LEN).i32_add()
        f.i32_const(ch).i32_store8()
        f.local_get(OUT_LEN).i32_const(1).i32_add().local_set(OUT_LEN)
        f.end()

    f.i32_const(ERR_SCRATCH).local_get(OUT_LEN).call(FN_STR_ALLOC)
    return f
