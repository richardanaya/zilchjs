from .wasm_emit import WasmFunc, I32
from .layout import (
    STR_OFF_BASE, STR_LEN_BASE, STR_DATA_BASE,
    ARR_LEN_BASE, ARR_OFF_BASE, ARR_ETAG_BASE, ARR_EVAL_BASE,
    ST_ARR_COUNT, ST_ARR_ELEM_N, TAG_STR,
    FN_STR_ALLOC, FN_STDLIB_REGEX_HERE,
)


def build_stdlib_regex_exec(fn_match_here: int = FN_STDLIB_REGEX_HERE) -> WasmFunc:
    """stdlib_regex_exec(str_idx: i32, re_idx: i32) -> i32:
    Matches regex pattern re_idx against str_idx.
    Returns a 1-element JS Array containing the matched substring, or -1 if no match.
    """
    # params: 0=str_idx, 1=re_idx
    # locals: 2=pat_ptr, 3=pat_end, 4=txt_ptr, 5=txt_end, 6=max_pos,
    #         7=pos, 8=end_ptr, 9=sub_id, 10=arr_id, 11=elem_off
    f = WasmFunc([I32, I32], [I32], [(10, I32)])
    STR, RE, PP, PE, TP, TE, MAXP, POS, ENDP, SUB, AID, EOFF = range(12)

    # Load pattern [PP, PE) and text [TP, TE) absolute memory pointers
    f.i32_const(STR_OFF_BASE).local_get(RE).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add().local_set(PP)
    f.local_get(PP).i32_const(STR_LEN_BASE).local_get(RE).i32_const(2).i32_shl().i32_add().i32_load().i32_add().local_set(PE)
    f.i32_const(STR_OFF_BASE).local_get(STR).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add().local_set(TP)
    f.local_get(TP).i32_const(STR_LEN_BASE).local_get(STR).i32_const(2).i32_shl().i32_add().i32_load().i32_add().local_set(TE)

    # Default search range: pos in [TP, TE] inclusive
    f.local_get(TE).local_set(MAXP)

    # Handle '^' start anchor: advance PP by 1 and restrict max_pos to TP
    f.local_get(PP).local_get(PE).i32_lt_s().if_()
    f.local_get(PP).i32_load8_u().i32_const(94).i32_eq().if_()
    f.local_get(PP).i32_const(1).i32_add().local_set(PP)
    f.local_get(TP).local_set(MAXP)
    f.end().end()

    # Scan pos from TP to MAXP (inclusive)
    f.local_get(TP).local_set(POS)
    f.block().loop()
    f.local_get(POS).local_get(MAXP).i32_gt_s().br_if(1)

    # Check if pattern matches at POS within [POS, TE)
    f.local_get(PP).local_get(PE).local_get(POS).local_get(TE).call(fn_match_here).if_()
    # Copy pattern [PP, PE) + '$' to scratch buffer 0x0500 to find greedy longest end_ptr
    f.i32_const(0).local_set(SUB)
    f.block().loop()
    f.local_get(PP).local_get(SUB).i32_add().local_get(PE).i32_ge_s().br_if(1)
    f.i32_const(0x0500).local_get(SUB).i32_add()
    f.local_get(PP).local_get(SUB).i32_add().i32_load8_u().i32_store8()
    f.local_get(SUB).i32_const(1).i32_add().local_set(SUB)
    f.br(0)
    f.end().end()
    f.i32_const(0x0500).local_get(SUB).i32_add().i32_const(36).i32_store8()  # '$'
    # Scan ENDP from TE down to POS for greedy longest match
    f.local_get(TE).local_set(ENDP)
    f.block().loop()
    f.local_get(ENDP).local_get(POS).i32_le_s().br_if(1)
    f.i32_const(0x0500).i32_const(0x0501).local_get(SUB).i32_add().local_get(POS).local_get(ENDP).call(fn_match_here).br_if(1)
    f.local_get(ENDP).i32_const(1).i32_sub().local_set(ENDP)
    f.br(0)
    f.end().end()

    # Allocate matched substring [POS, ENDP)
    f.local_get(POS).local_get(ENDP).local_get(POS).i32_sub().call(FN_STR_ALLOC).local_set(SUB)

    # Allocate 1-element JS Array: [sub_id]
    f.i32_const(ST_ARR_COUNT).i32_load().local_set(AID)
    f.i32_const(ST_ARR_ELEM_N).i32_load().local_set(EOFF)
    f.i32_const(ARR_LEN_BASE).local_get(AID).i32_const(2).i32_shl().i32_add().i32_const(1).i32_store()
    f.i32_const(ARR_OFF_BASE).local_get(AID).i32_const(2).i32_shl().i32_add().local_get(EOFF).i32_store()
    f.i32_const(ST_ARR_COUNT).local_get(AID).i32_const(1).i32_add().i32_store()
    f.i32_const(ST_ARR_ELEM_N).local_get(EOFF).i32_const(1).i32_add().i32_store()
    f.i32_const(ARR_ETAG_BASE).local_get(EOFF).i32_add().i32_const(TAG_STR).i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(EOFF).i32_const(3).i32_shl().i32_add()
    f.local_get(SUB).f64_convert_i32_s().f64_store()
    f.local_get(AID).ret()
    f.end()

    f.local_get(POS).i32_const(1).i32_add().local_set(POS)
    f.br(0)
    f.end().end()

    f.i32_const(-1)
    return f
