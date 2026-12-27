from .wasm_emit import WasmFunc, I32
from .layout import (
    STR_OFF_BASE,
    STR_LEN_BASE,
    STR_DATA_BASE,
    ST_ARR_COUNT,
    ST_ARR_ELEM_N,
    ARR_LEN_BASE,
    ARR_OFF_BASE,
    ARR_ETAG_BASE,
    ARR_EVAL_BASE,
    TAG_STR,
    FN_STR_ALLOC,
    FN_STDLIB_REGEX_HERE_FLAGS,
    FN_STDLIB_REGEX_SPLIT_FLAGS,
)

# Scratch buffer for pattern + '$' (matches build_stdlib_regex_exec convention)
_REGEX_SCRATCH = 0x0500


def build_stdlib_str_split_re(
    fn_match_here_flags: int = FN_STDLIB_REGEX_HERE_FLAGS,
    fn_split_flags: int = FN_STDLIB_REGEX_SPLIT_FLAGS,
) -> WasmFunc:
    """stdlib_str_split_re(txt_str_id: i32, pat_str_id: i32) -> i32:
    RegExp-powered String.prototype.split(/pat/i).
    - Reads flags via fn_split_flags(pat_str_id) (supporting /i).
    - Finds each match [pos, endp] of pat_str_id in txt_str_id using
      fn_match_here_flags, emits substring [last_end, pos) as TAG_STR into a
      new DOD TAG_ARR, and advances last_end = endp.
    - Handles zero-length matches safely by advancing pos + 1.
    - After the loop, emits the trailing substring [last_end, txt_end) and
      returns arr_id.
    """
    # params: 0=TXT, 1=PAT
    # locals: 2..17 (16 x i32)
    f = WasmFunc([I32, I32], [I32], [(16, I32)])
    (
        TXT, PAT,
        FLAGS, LAST_END, PP, PE, TP, TE, MAXP, ANCHORED,
        PLEN, SCR_END, POS, ENDP, SUB, EOFF, CNT, IDX,
    ) = range(18)

    # flags = fn_split_flags(pat_str_id)
    f.local_get(PAT).call(fn_split_flags).local_set(FLAGS)

    # Load pattern [PP, PE) and text [TP, TE) absolute memory pointers
    f.i32_const(STR_OFF_BASE).local_get(PAT).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add().local_set(PP)
    f.local_get(PP).i32_const(STR_LEN_BASE).local_get(PAT).i32_const(2).i32_shl().i32_add().i32_load().i32_add().local_set(PE)
    f.i32_const(STR_OFF_BASE).local_get(TXT).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add().local_set(TP)
    f.local_get(TP).i32_const(STR_LEN_BASE).local_get(TXT).i32_const(2).i32_shl().i32_add().i32_load().i32_add().local_set(TE)

    # Default search range: POS in [TP, TE] inclusive
    f.local_get(TE).local_set(MAXP)
    f.i32_const(0).local_set(ANCHORED)

    # Handle '^' start anchor: advance PP by 1 and restrict MAXP to TP
    f.local_get(PP).local_get(PE).i32_lt_s().if_()
    f.local_get(PP).i32_load8_u().i32_const(94).i32_eq().if_()
    f.local_get(PP).i32_const(1).i32_add().local_set(PP)
    f.local_get(TP).local_set(MAXP)
    f.i32_const(1).local_set(ANCHORED)
    f.end().end()

    # Copy pattern [PP, PE) to scratch buffer _REGEX_SCRATCH, appending '$' if not already ending in '$'
    f.local_get(PE).local_get(PP).i32_sub().local_set(PLEN)
    f.i32_const(0).local_set(IDX)
    f.block().loop()
    f.local_get(IDX).local_get(PLEN).i32_ge_s().br_if(1)
    f.i32_const(_REGEX_SCRATCH).local_get(IDX).i32_add()
    f.local_get(PP).local_get(IDX).i32_add().i32_load8_u().i32_store8()
    f.local_get(IDX).i32_const(1).i32_add().local_set(IDX)
    f.br(0)
    f.end().end()

    f.i32_const(_REGEX_SCRATCH).local_get(PLEN).i32_add().local_set(SCR_END)
    f.local_get(PLEN).i32_eqz().if_()
    f.local_get(SCR_END).i32_const(36).i32_store8()
    f.local_get(SCR_END).i32_const(1).i32_add().local_set(SCR_END)
    f.else_()
    f.local_get(PE).i32_const(1).i32_sub().i32_load8_u().i32_const(36).i32_ne().if_()
    f.local_get(SCR_END).i32_const(36).i32_store8()
    f.local_get(SCR_END).i32_const(1).i32_add().local_set(SCR_END)
    f.end()
    f.end()

    # Reserve array element start offset
    f.i32_const(ST_ARR_ELEM_N).i32_load().local_set(EOFF)
    f.i32_const(0).local_set(CNT)
    f.local_get(TP).local_set(LAST_END)
    f.local_get(TP).local_set(POS)

    # Main scan loop: POS in [TP, MAXP]
    f.block().loop()
    f.local_get(POS).local_get(MAXP).i32_gt_s().br_if(1)

    # Check if pattern matches at POS within [POS, TE)
    f.local_get(PP).local_get(PE).local_get(POS).local_get(TE).local_get(FLAGS).call(fn_match_here_flags).if_()
    # Greedy longest match: scan ENDP from TE down to POS
    f.local_get(TE).local_set(ENDP)
    f.block().loop()
    f.local_get(ENDP).local_get(POS).i32_le_s().br_if(1)
    f.i32_const(_REGEX_SCRATCH).local_get(SCR_END).local_get(POS).local_get(ENDP).local_get(FLAGS).call(fn_match_here_flags).br_if(1)
    f.local_get(ENDP).i32_const(1).i32_sub().local_set(ENDP)
    f.br(0)
    f.end().end()

    # Allocate substring [LAST_END, POS) before this match
    f.local_get(LAST_END).local_get(POS).local_get(LAST_END).i32_sub().call(FN_STR_ALLOC).local_set(SUB)

    # Append SUB to array element buffer at EOFF + CNT
    f.local_get(EOFF).local_get(CNT).i32_add().local_set(IDX)
    f.i32_const(ARR_ETAG_BASE).local_get(IDX).i32_add().i32_const(TAG_STR).i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(IDX).i32_const(3).i32_shl().i32_add()
    f.local_get(SUB).f64_convert_i32_s().f64_store()
    f.local_get(CNT).i32_const(1).i32_add().local_set(CNT)

    # Advance LAST_END to ENDP
    f.local_get(ENDP).local_set(LAST_END)

    # If anchored ('^'), stop after first match
    f.local_get(ANCHORED).br_if(2)

    # Advance POS past match (or +1 on zero-length match)
    f.local_get(ENDP).local_get(POS).i32_gt_s().if_()
    f.local_get(ENDP).local_set(POS)
    f.br(2)  # continue main scan loop
    f.else_()
    f.local_get(POS).local_get(TE).i32_ge_s().br_if(3)  # end of text -> exit main scan block
    f.local_get(POS).i32_const(1).i32_add().local_set(POS)
    f.br(2)  # continue main scan loop
    f.end()
    f.end()

    # No match at POS: advance POS by 1
    f.local_get(POS).i32_const(1).i32_add().local_set(POS)
    f.br(0)
    f.end().end()

    # Emit trailing substring [LAST_END, TE)
    f.local_get(LAST_END).local_get(TE).local_get(LAST_END).i32_sub().call(FN_STR_ALLOC).local_set(SUB)
    f.local_get(EOFF).local_get(CNT).i32_add().local_set(IDX)
    f.i32_const(ARR_ETAG_BASE).local_get(IDX).i32_add().i32_const(TAG_STR).i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(IDX).i32_const(3).i32_shl().i32_add()
    f.local_get(SUB).f64_convert_i32_s().f64_store()
    f.local_get(CNT).i32_const(1).i32_add().local_set(CNT)

    # Commit JS Array in DOD array table (reuse IDX as arr_id)
    f.i32_const(ST_ARR_COUNT).i32_load().local_set(IDX)
    f.i32_const(ARR_LEN_BASE).local_get(IDX).i32_const(2).i32_shl().i32_add().local_get(CNT).i32_store()
    f.i32_const(ARR_OFF_BASE).local_get(IDX).i32_const(2).i32_shl().i32_add().local_get(EOFF).i32_store()
    f.i32_const(ST_ARR_COUNT).local_get(IDX).i32_const(1).i32_add().i32_store()
    f.i32_const(ST_ARR_ELEM_N).local_get(EOFF).local_get(CNT).i32_add().i32_store()
    f.local_get(IDX)
    return f
