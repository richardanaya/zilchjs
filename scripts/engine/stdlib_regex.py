from .wasm_emit import WasmFunc, I32, F64
from .layout import *

# --- from stdlib_regex.py ---
try:
    from .layout import FN_STDLIB_REGEX_HERE as _DEFAULT_FN_REGEX_HERE
except ImportError:
    _DEFAULT_FN_REGEX_HERE = 0

# ============================================================
# Minimal Regex Engine (literals, '.', '^', '$', '*', '+', '?', [...], [^...], \d, \w, \s)
# ============================================================

def build_stdlib_regex_match_here(fn_match_here: int = _DEFAULT_FN_REGEX_HERE) -> WasmFunc:
    """stdlib_regex_match_here(pat_ptr: i32, pat_end: i32, txt_ptr: i32, txt_end: i32) -> i32."""
    # params: 0=pat_ptr, 1=pat_end, 2=txt_ptr, 3=txt_end
    # locals: 4=pc, 5=alen, 6=kind, 7=achar, 8=quant, 9=rpat, 10=tc, 11=ok,
    #         12=cstart, 13=cend, 14=cneg, 15=cp, 16=clo, 17=chi
    f = WasmFunc([I32, I32, I32, I32], [I32], [(14, I32)])
    PP, PE, TP, TE, PC, ALEN, KIND, ACHAR, QUANT, RPAT, TC, OK, CSTART, CEND, CNEG, CP, CLO, CHI = range(18)

    f.block().loop()
    # End of pattern -> match
    f.local_get(PP).local_get(PE).i32_ge_s().if_().i32_const(1).ret().end()

    f.local_get(PP).i32_load8_u().local_set(PC)
    # '$' at end of pattern -> (txt_ptr == txt_end)
    f.local_get(PC).i32_const(36).i32_eq()
    f.local_get(PP).i32_const(1).i32_add().local_get(PE).i32_eq().i32_and().if_()
    f.local_get(TP).local_get(TE).i32_eq().ret()
    f.end()

    # Decode single atom: kind 0=literal, 1='.', 2='\d', 3='\w', 4='\s', 5='[...]'
    f.i32_const(1).local_set(ALEN)
    f.i32_const(0).local_set(KIND)
    f.local_get(PC).local_set(ACHAR)
    f.local_get(PC).i32_const(46).i32_eq().if_()
    f.i32_const(1).local_set(KIND)
    f.else_()
    f.local_get(PC).i32_const(92).i32_eq()
    f.local_get(PP).i32_const(1).i32_add().local_get(PE).i32_lt_s().i32_and().if_()
    f.i32_const(2).local_set(ALEN)
    f.local_get(PP).i32_const(1).i32_add().i32_load8_u().local_tee(ACHAR)
    f.i32_const(100).i32_eq().if_()  # 'd'
    f.i32_const(2).local_set(KIND)
    f.else_()
    f.local_get(ACHAR).i32_const(119).i32_eq().if_()  # 'w'
    f.i32_const(3).local_set(KIND)
    f.else_()
    f.local_get(ACHAR).i32_const(115).i32_eq().if_()  # 's'
    f.i32_const(4).local_set(KIND)
    f.end().end().end()
    f.else_()
    f.local_get(PC).i32_const(91).i32_eq().if_()  # '['
    f.i32_const(0).local_set(CNEG)
    f.local_get(PP).i32_const(1).i32_add().local_set(CSTART)
    f.local_get(CSTART).local_get(PE).i32_lt_s().if_()
    f.local_get(CSTART).i32_load8_u().i32_const(94).i32_eq().if_()  # '^'
    f.i32_const(1).local_set(CNEG)
    f.local_get(CSTART).i32_const(1).i32_add().local_set(CSTART)
    f.end().end()
    f.local_get(CSTART).local_set(CP)
    f.block().loop()
    f.local_get(CP).local_get(PE).i32_ge_s().br_if(1)
    f.local_get(CP).i32_load8_u().local_tee(PC).i32_const(93).i32_eq().br_if(1)  # ']'
    f.local_get(PC).i32_const(92).i32_eq()
    f.local_get(CP).i32_const(1).i32_add().local_get(PE).i32_lt_s().i32_and().if_()
    f.local_get(CP).i32_const(2).i32_add().local_set(CP)
    f.else_()
    f.local_get(CP).i32_const(1).i32_add().local_set(CP)
    f.end()
    f.br(0)
    f.end().end()
    f.local_get(CP).local_get(PE).i32_lt_s().if_()
    f.i32_const(5).local_set(KIND)
    f.local_get(CP).local_set(CEND)
    f.local_get(CP).local_get(PP).i32_sub().i32_const(1).i32_add().local_set(ALEN)
    f.end()
    f.end()
    f.end().end()

    # Check quantifier after atom: 0=none, 1='*', 2='+', 3='?'
    f.local_get(PP).local_get(ALEN).i32_add().local_set(RPAT)
    f.i32_const(0).local_set(QUANT)
    f.local_get(RPAT).local_get(PE).i32_lt_s().if_()
    f.local_get(RPAT).i32_load8_u().local_tee(PC)
    f.i32_const(42).i32_eq().if_()  # '*'
    f.i32_const(1).local_set(QUANT)
    f.local_get(RPAT).i32_const(1).i32_add().local_set(RPAT)
    f.else_()
    f.local_get(PC).i32_const(43).i32_eq().if_()  # '+'
    f.i32_const(2).local_set(QUANT)
    f.local_get(RPAT).i32_const(1).i32_add().local_set(RPAT)
    f.else_()
    f.local_get(PC).i32_const(63).i32_eq().if_()  # '?'
    f.i32_const(3).local_set(QUANT)
    f.local_get(RPAT).i32_const(1).i32_add().local_set(RPAT)
    f.end().end().end()
    f.end()

    # Match atom once (quant=0/2) or zero-or-more (quant=1) or zero-or-one (quant=3)
    f.block().loop()
    f.local_get(QUANT).i32_const(1).i32_eq()
    f.local_get(QUANT).i32_const(3).i32_eq().i32_or().if_()
    f.local_get(RPAT).local_get(PE).local_get(TP).local_get(TE).call(fn_match_here).if_()
    f.i32_const(1).ret()
    f.end()
    f.end()

    f.local_get(TP).local_get(TE).i32_ge_s().if_().i32_const(0).ret().end()
    f.local_get(TP).i32_load8_u().local_set(TC)

    f.local_get(KIND).i32_eqz().if_()
    f.local_get(TC).local_get(ACHAR).i32_eq().local_set(OK)
    f.else_()
    f.local_get(KIND).i32_const(1).i32_eq().if_()
    f.i32_const(1).local_set(OK)
    f.else_()
    f.local_get(KIND).i32_const(2).i32_eq().if_()
    f.local_get(TC).call(FN_LEAF_IS_DIGIT).local_set(OK)
    f.else_()
    f.local_get(KIND).i32_const(3).i32_eq().if_()
    f.local_get(TC).call(FN_LEAF_IS_IDENT_PART).local_set(OK)
    f.else_()
    f.local_get(KIND).i32_const(4).i32_eq().if_()
    f.local_get(TC).call(FN_LEAF_IS_WS).local_set(OK)
    f.else_()
    # Character class [CSTART, CEND), negated if CNEG=1
    f.i32_const(0).local_set(OK)
    f.local_get(CSTART).local_set(CP)
    f.block().loop()
    f.local_get(CP).local_get(CEND).i32_ge_s().br_if(1)
    f.local_get(CP).i32_load8_u().local_set(CLO)
    f.local_get(CLO).i32_const(92).i32_eq()
    f.local_get(CP).i32_const(1).i32_add().local_get(CEND).i32_lt_s().i32_and().if_()
    f.local_get(CP).i32_const(1).i32_add().i32_load8_u().local_set(CHI)
    f.local_get(CP).i32_const(2).i32_add().local_set(CP)
    f.local_get(CHI).i32_const(100).i32_eq().if_()  # '\d'
    f.local_get(TC).call(FN_LEAF_IS_DIGIT).if_()
    f.i32_const(1).local_set(OK)
    f.br(4)
    f.end()
    f.br(2)
    f.end()
    f.local_get(CHI).i32_const(119).i32_eq().if_()  # '\w'
    f.local_get(TC).call(FN_LEAF_IS_IDENT_PART).if_()
    f.i32_const(1).local_set(OK)
    f.br(4)
    f.end()
    f.br(2)
    f.end()
    f.local_get(CHI).i32_const(115).i32_eq().if_()  # '\s'
    f.local_get(TC).call(FN_LEAF_IS_WS).if_()
    f.i32_const(1).local_set(OK)
    f.br(4)
    f.end()
    f.br(2)
    f.end()
    f.local_get(CHI).local_set(CLO)
    f.else_()
    f.local_get(CP).i32_const(1).i32_add().local_set(CP)
    f.end()

    # Range check: CLO-CHI if CP+1 < CEND and mem[CP] == '-'
    f.local_get(CP).i32_const(1).i32_add().local_get(CEND).i32_lt_s().if_()
    f.local_get(CP).i32_load8_u().i32_const(45).i32_eq().if_()
    f.local_get(CP).i32_const(1).i32_add().i32_load8_u().local_set(CHI)
    f.local_get(CHI).i32_const(92).i32_eq()
    f.local_get(CP).i32_const(2).i32_add().local_get(CEND).i32_lt_s().i32_and().if_()
    f.local_get(CP).i32_const(2).i32_add().i32_load8_u().local_set(CHI)
    f.local_get(CP).i32_const(3).i32_add().local_set(CP)
    f.else_()
    f.local_get(CP).i32_const(2).i32_add().local_set(CP)
    f.end()
    f.local_get(TC).local_get(CLO).i32_ge_s()
    f.local_get(TC).local_get(CHI).i32_le_s().i32_and().if_()
    f.i32_const(1).local_set(OK)
    f.br(4)
    f.end()
    f.br(2)
    f.end().end()

    # Single char check
    f.local_get(TC).local_get(CLO).i32_eq().if_()
    f.i32_const(1).local_set(OK)
    f.br(2)
    f.end()
    f.br(0)
    f.end().end()
    f.local_get(OK).local_get(CNEG).i32_xor().local_set(OK)
    f.end().end().end().end().end()

    f.local_get(OK).i32_eqz().if_().i32_const(0).ret().end()
    f.local_get(TP).i32_const(1).i32_add().local_set(TP)
    f.local_get(QUANT).i32_eqz()
    f.local_get(QUANT).i32_const(3).i32_eq().i32_or().if_()
    f.local_get(RPAT).local_set(PP)
    f.br(3)
    f.end()
    f.i32_const(1).local_set(QUANT)
    f.br(0)
    f.end().end()

    f.br(0)
    f.end().end()
    f.i32_const(0)
    return f


def build_stdlib_regex_test(fn_match_here: int = _DEFAULT_FN_REGEX_HERE) -> WasmFunc:
    """stdlib_regex_test(pat_str_id: i32, txt_str_id: i32) -> i32: tests if pattern matches anywhere in text."""
    # params: 0=pat_id, 1=txt_id; locals: 2=pat_ptr, 3=pat_end, 4=txt_ptr, 5=txt_end
    f = WasmFunc([I32, I32], [I32], [(4, I32)])
    PAT, TXT, PP, PE, TP, TE = range(6)

    f.i32_const(STR_OFF_BASE).local_get(PAT).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add().local_set(PP)
    f.local_get(PP).i32_const(STR_LEN_BASE).local_get(PAT).i32_const(2).i32_shl().i32_add().i32_load().i32_add().local_set(PE)
    f.i32_const(STR_OFF_BASE).local_get(TXT).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add().local_set(TP)
    f.local_get(TP).i32_const(STR_LEN_BASE).local_get(TXT).i32_const(2).i32_shl().i32_add().i32_load().i32_add().local_set(TE)

    # Anchored at start with '^'
    f.local_get(PP).local_get(PE).i32_lt_s().if_()
    f.local_get(PP).i32_load8_u().i32_const(94).i32_eq().if_()
    f.local_get(PP).i32_const(1).i32_add().local_get(PE).local_get(TP).local_get(TE).call(fn_match_here).ret()
    f.end().end()

    # Try matching at every position 0..txt_len
    f.block().loop()
    f.local_get(PP).local_get(PE).local_get(TP).local_get(TE).call(fn_match_here).if_()
    f.i32_const(1).ret()
    f.end()
    f.local_get(TP).local_get(TE).i32_ge_s().br_if(1)
    f.local_get(TP).i32_const(1).i32_add().local_set(TP)
    f.br(0)
    f.end().end()

    f.i32_const(0)
    return f


def build_stdlib_regex_search(fn_match_here: int = _DEFAULT_FN_REGEX_HERE) -> WasmFunc:
    """stdlib_regex_search(pat_str_id: i32, txt_str_id: i32) -> i32: returns 0-based start index of first match, or -1."""
    # params: 0=pat_id, 1=txt_id; locals: 2=pat_ptr, 3=pat_end, 4=txt_ptr, 5=txt_end, 6=txt_start
    f = WasmFunc([I32, I32], [I32], [(5, I32)])
    PAT, TXT, PP, PE, TP, TE, TP0 = range(7)

    f.i32_const(STR_OFF_BASE).local_get(PAT).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add().local_set(PP)
    f.local_get(PP).i32_const(STR_LEN_BASE).local_get(PAT).i32_const(2).i32_shl().i32_add().i32_load().i32_add().local_set(PE)
    f.i32_const(STR_OFF_BASE).local_get(TXT).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add().local_tee(TP).local_set(TP0)
    f.local_get(TP).i32_const(STR_LEN_BASE).local_get(TXT).i32_const(2).i32_shl().i32_add().i32_load().i32_add().local_set(TE)

    # Anchored at start with '^'
    f.local_get(PP).local_get(PE).i32_lt_s().if_()
    f.local_get(PP).i32_load8_u().i32_const(94).i32_eq().if_()
    f.local_get(PP).i32_const(1).i32_add().local_get(PE).local_get(TP).local_get(TE).call(fn_match_here).if_()
    f.i32_const(0).ret()
    f.end()
    f.i32_const(-1).ret()
    f.end().end()

    # Try matching at every position 0..txt_len
    f.block().loop()
    f.local_get(PP).local_get(PE).local_get(TP).local_get(TE).call(fn_match_here).if_()
    f.local_get(TP).local_get(TP0).i32_sub().ret()
    f.end()
    f.local_get(TP).local_get(TE).i32_ge_s().br_if(1)
    f.local_get(TP).i32_const(1).i32_add().local_set(TP)
    f.br(0)
    f.end().end()

    f.i32_const(-1)
    return f


# --- from stdlib_regex_exec.py ---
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
