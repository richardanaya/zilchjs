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

# --- merged from stdlib_regex_ext.py ---
REGEX_FLAG_I = 1  # bit 0: case-insensitive ('i')


def build_leaf_ascii_lower() -> WasmFunc:
    """leaf_ascii_lower(ch: i32) -> i32:
    Pure leaf helper that lowercases ASCII 'A'..'Z' (65..90) to 'a'..'z' (97..122).
    Leaves all other byte/codepoint values unchanged.
    """
    f = WasmFunc([I32], [I32], [])
    f.local_get(0).i32_const(65).i32_ge_s()
    f.local_get(0).i32_const(90).i32_le_s().i32_and().if_()
    f.local_get(0).i32_const(32).i32_add().ret()
    f.end()
    f.local_get(0)
    return f


def build_stdlib_regex_match_here_flags(
    fn_match_here_flags: int = 0,
    fn_ascii_lower: int = 0,
) -> WasmFunc:
    """stdlib_regex_match_here_flags(pat_ptr: i32, pat_end: i32, txt_ptr: i32, txt_end: i32, flags: i32) -> i32.

    Backtracking NFA matcher supporting literals, '.', '$', '*', '+', '?', [...], [^...], \\d, \\w, \\s,
    plus `flags` bit 0 (REGEX_FLAG_I = 1) for ASCII case-insensitive matching.
    """
    # params: 0=pat_ptr, 1=pat_end, 2=txt_ptr, 3=txt_end, 4=flags
    # locals: 5=pc, 6=alen, 7=kind, 8=achar, 9=quant, 10=rpat, 11=tc, 12=ok,
    #         13=cstart, 14=cend, 15=cneg, 16=cp, 17=clo, 18=chi, 19=icase, 20=tclo
    f = WasmFunc([I32, I32, I32, I32, I32], [I32], [(16, I32)])
    (
        PP, PE, TP, TE, FLAGS,
        PC, ALEN, KIND, ACHAR, QUANT, RPAT, TC, OK,
        CSTART, CEND, CNEG, CP, CLO, CHI, ICASE, TCLO,
    ) = range(21)

    # Precompute icase = flags & 1
    f.local_get(FLAGS).i32_const(REGEX_FLAG_I).i32_and().local_set(ICASE)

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
    f.local_get(RPAT).local_get(PE).local_get(TP).local_get(TE).local_get(FLAGS).call(fn_match_here_flags).if_()
    f.i32_const(1).ret()
    f.end()
    f.end()

    f.local_get(TP).local_get(TE).i32_ge_s().if_().i32_const(0).ret().end()
    f.local_get(TP).i32_load8_u().local_set(TC)

    # Precompute TCLO = icase ? ascii_lower(TC) : TC
    f.local_get(ICASE).if_()
    f.local_get(TC).call(fn_ascii_lower).local_set(TCLO)
    f.else_()
    f.local_get(TC).local_set(TCLO)
    f.end()

    f.local_get(KIND).i32_eqz().if_()
    f.local_get(ICASE).if_()
    f.local_get(TCLO).local_get(ACHAR).call(fn_ascii_lower).i32_eq().local_set(OK)
    f.else_()
    f.local_get(TC).local_get(ACHAR).i32_eq().local_set(OK)
    f.end()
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
    f.local_get(ICASE).if_()
    f.local_get(CLO).call(fn_ascii_lower).local_set(CLO)
    f.local_get(CHI).call(fn_ascii_lower).local_set(CHI)
    f.end()
    f.local_get(TCLO).local_get(CLO).i32_ge_s()
    f.local_get(TCLO).local_get(CHI).i32_le_s().i32_and().if_()
    f.i32_const(1).local_set(OK)
    f.br(4)
    f.end()
    f.br(2)
    f.end().end()

    # Single char check
    f.local_get(ICASE).if_()
    f.local_get(CLO).call(fn_ascii_lower).local_set(CLO)
    f.end()
    f.local_get(TCLO).local_get(CLO).i32_eq().if_()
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


def build_stdlib_regex_alt_search(fn_match_here_flags: int = 0) -> WasmFunc:
    """stdlib_regex_alt_search(pat_str_id: i32, txt_str_id: i32, flags: i32) -> i32:
    Splits pattern on top-level unescaped '|' outside '[...]' character classes,
    trying each branch left-to-right (supporting '^' start anchor and '$' end anchor per branch).
    Returns 0-based start index of first match, or -1 if no branch matches.
    """
    # params: 0=pat_id, 1=txt_id, 2=flags
    # locals: 3=pat_ptr, 4=pat_end, 5=txt_ptr, 6=txt_end, 7=txt_start,
    #         8=bstart, 9=bend, 10=in_class, 11=ch
    f = WasmFunc([I32, I32, I32], [I32], [(9, I32)])
    PAT, TXT, FLAGS, PP, PE, TP, TE, TP0, BSTART, BEND, IN_CLASS, CH = range(12)

    # Load pattern [PP, PE) and text [TP0, TE)
    f.i32_const(STR_OFF_BASE).local_get(PAT).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add().local_set(PP)
    f.local_get(PP).i32_const(STR_LEN_BASE).local_get(PAT).i32_const(2).i32_shl().i32_add().i32_load().i32_add().local_set(PE)
    f.i32_const(STR_OFF_BASE).local_get(TXT).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add().local_set(TP0)
    f.local_get(TP0).i32_const(STR_LEN_BASE).local_get(TXT).i32_const(2).i32_shl().i32_add().i32_load().i32_add().local_set(TE)

    # Iterate over top-level '|' branches: [BSTART, BEND)
    f.local_get(PP).local_set(BSTART)
    f.block().loop()

    # Scan forward from BSTART to find next unescaped '|' outside '[...]'
    f.local_get(BSTART).local_set(BEND)
    f.i32_const(0).local_set(IN_CLASS)
    f.block().loop()
    f.local_get(BEND).local_get(PE).i32_ge_s().br_if(1)
    f.local_get(BEND).i32_load8_u().local_set(CH)
    # Escape '\'
    f.local_get(CH).i32_const(92).i32_eq().if_()
    f.local_get(BEND).i32_const(1).i32_add().local_get(PE).i32_lt_s().if_()
    f.local_get(BEND).i32_const(2).i32_add().local_set(BEND)
    f.else_()
    f.local_get(BEND).i32_const(1).i32_add().local_set(BEND)
    f.end()
    f.br(1)
    f.end()
    # Inside '[...]'
    f.local_get(IN_CLASS).if_()
    f.local_get(CH).i32_const(93).i32_eq().if_()  # ']'
    f.i32_const(0).local_set(IN_CLASS)
    f.end()
    f.local_get(BEND).i32_const(1).i32_add().local_set(BEND)
    f.br(1)
    f.end()
    # Outside '[...]'
    f.local_get(CH).i32_const(91).i32_eq().if_()  # '['
    f.i32_const(1).local_set(IN_CLASS)
    f.local_get(BEND).i32_const(1).i32_add().local_set(BEND)
    f.br(1)
    f.end()
    f.local_get(CH).i32_const(124).i32_eq().br_if(1)  # '|'
    f.local_get(BEND).i32_const(1).i32_add().local_set(BEND)
    f.br(0)
    f.end().end()

    # Try matching branch [BSTART, BEND) against text [TP0, TE)
    f.local_get(BSTART).local_get(BEND).i32_lt_s()
    f.local_get(BSTART).i32_load8_u().i32_const(94).i32_eq().i32_and().if_()  # '^' anchor
    f.local_get(BSTART).i32_const(1).i32_add().local_get(BEND)
    f.local_get(TP0).local_get(TE).local_get(FLAGS).call(fn_match_here_flags).if_()
    f.i32_const(0).ret()
    f.end()
    f.else_()
    # Unanchored branch: try every position TP in [TP0, TE]
    f.local_get(TP0).local_set(TP)
    f.block().loop()
    f.local_get(BSTART).local_get(BEND).local_get(TP).local_get(TE).local_get(FLAGS).call(fn_match_here_flags).if_()
    f.local_get(TP).local_get(TP0).i32_sub().ret()
    f.end()
    f.local_get(TP).local_get(TE).i32_ge_s().br_if(1)
    f.local_get(TP).i32_const(1).i32_add().local_set(TP)
    f.br(0)
    f.end().end()
    f.end()

    # Advance past '|' or exit if at end of pattern
    f.local_get(BEND).local_get(PE).i32_ge_s().br_if(1)
    f.local_get(BEND).i32_const(1).i32_add().local_set(BSTART)
    f.br(0)
    f.end().end()

    f.i32_const(-1)
    return f


def build_stdlib_regex_alt_test(fn_alt_search: int = 0) -> WasmFunc:
    """stdlib_regex_alt_test(pat_str_id: i32, txt_str_id: i32, flags: i32) -> i32:
    Returns 1 if pattern matches anywhere in text (with `|` alternation and `flags`), else 0.
    """
    f = WasmFunc([I32, I32, I32], [I32], [])
    f.local_get(0).local_get(1).local_get(2).call(fn_alt_search).i32_const(0).i32_ge_s()
    return f

# --- merged from regex_flags_wire.py ---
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

# --- merged from stdlib_regex_replace.py ---
from .stdlib_regex import REGEX_FLAG_G

# Scratch buffer for pattern + '$' (matches build_stdlib_regex_exec convention)
_REGEX_SCRATCH = 0x0500


def build_stdlib_str_replace_re(
    fn_match_here_flags: int = FN_STDLIB_REGEX_HERE_FLAGS,
    fn_split_flags: int = FN_STDLIB_REGEX_SPLIT_FLAGS,
) -> WasmFunc:
    """stdlib_str_replace_re(str_id: i32, pat_str_id: i32, rep_str_id: i32) -> i32:
    RegExp-powered String.prototype.replace(re, replacement).
    Supports /g (global) and /i (case-insensitive) flags via STR_REGEX_FLAGS sidecar.
    Returns the new str_id (or str_id unchanged if no match).
    """
    # params: 0=STR, 1=PAT, 2=REP
    # locals: 3..20 (18 x i32)
    f = WasmFunc([I32, I32, I32], [I32], [(18, I32)])
    (
        STR, PAT, REP,
        FLAGS, IS_G, PP, PE, TP, TE, RP, RE,
        ANCHORED, SCR_END, POS, ENDP, OUT_OFF, OUT_LEN,
        MATCHED, I, NID, PLEN,
    ) = range(21)

    # flags = stdlib_regex_split_flags(pat_str_id); is_g = flags & REGEX_FLAG_G
    f.local_get(PAT).call(fn_split_flags).local_tee(FLAGS)
    f.i32_const(REGEX_FLAG_G).i32_and().local_set(IS_G)

    # Load absolute memory ranges: [TP, TE), [PP, PE), [RP, RE)
    f.i32_const(STR_OFF_BASE).local_get(STR).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add().local_set(TP)
    f.local_get(TP).i32_const(STR_LEN_BASE).local_get(STR).i32_const(2).i32_shl().i32_add().i32_load().i32_add().local_set(TE)
    f.i32_const(STR_OFF_BASE).local_get(PAT).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add().local_set(PP)
    f.local_get(PP).i32_const(STR_LEN_BASE).local_get(PAT).i32_const(2).i32_shl().i32_add().i32_load().i32_add().local_set(PE)
    f.i32_const(STR_OFF_BASE).local_get(REP).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add().local_set(RP)
    f.local_get(RP).i32_const(STR_LEN_BASE).local_get(REP).i32_const(2).i32_shl().i32_add().i32_load().i32_add().local_set(RE)

    # Handle '^' start anchor
    f.i32_const(0).local_set(ANCHORED)
    f.local_get(PP).local_get(PE).i32_lt_s().if_()
    f.local_get(PP).i32_load8_u().i32_const(94).i32_eq().if_()
    f.local_get(PP).i32_const(1).i32_add().local_set(PP)
    f.i32_const(1).local_set(ANCHORED)
    f.end().end()

    # Copy pattern [PP, PE) to scratch buffer _REGEX_SCRATCH, appending '$' if not already ending in '$'
    f.local_get(PE).local_get(PP).i32_sub().local_set(PLEN)
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(PLEN).i32_ge_s().br_if(1)
    f.i32_const(_REGEX_SCRATCH).local_get(I).i32_add()
    f.local_get(PP).local_get(I).i32_add().i32_load8_u().i32_store8()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.i32_const(_REGEX_SCRATCH).local_get(PLEN).i32_add().local_set(SCR_END)
    # Append '$' unless pattern is non-empty and already ends with '$' (36)
    f.local_get(PLEN).i32_eqz().if_()
    f.local_get(SCR_END).i32_const(36).i32_store8()
    f.local_get(SCR_END).i32_const(1).i32_add().local_set(SCR_END)
    f.else_()
    f.local_get(PE).i32_const(1).i32_sub().i32_load8_u().i32_const(36).i32_ne().if_()
    f.local_get(SCR_END).i32_const(36).i32_store8()
    f.local_get(SCR_END).i32_const(1).i32_add().local_set(SCR_END)
    f.end()
    f.end()

    # Output buffer starts at STR_DATA_BASE + ST_STR_PTR
    f.i32_const(ST_STR_PTR).i32_load().local_set(OUT_OFF)
    f.i32_const(0).local_set(OUT_LEN)
    f.i32_const(0).local_set(MATCHED)
    f.local_get(TP).local_set(POS)

    # Main scan loop: POS in [TP, TE]
    f.block().loop()
    f.local_get(POS).local_get(TE).i32_gt_s().br_if(1)

    # Try matching at POS (only if not anchored, or POS == TP)
    f.local_get(ANCHORED).i32_eqz()
    f.local_get(POS).local_get(TP).i32_eq().i32_or().if_()
    f.local_get(PP).local_get(PE).local_get(POS).local_get(TE).local_get(FLAGS).call(fn_match_here_flags).if_()
    # Greedy longest match: scan ENDP from TE down to POS
    f.local_get(TE).local_set(ENDP)
    f.block().loop()
    f.local_get(ENDP).local_get(POS).i32_le_s().br_if(1)
    f.i32_const(_REGEX_SCRATCH).local_get(SCR_END).local_get(POS).local_get(ENDP).local_get(FLAGS).call(fn_match_here_flags).br_if(1)
    f.local_get(ENDP).i32_const(1).i32_sub().local_set(ENDP)
    f.br(0)
    f.end().end()

    # Append replacement [RP, RE) to output
    f.local_get(RP).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(RE).i32_ge_s().br_if(1)
    f.i32_const(STR_DATA_BASE).local_get(OUT_OFF).i32_add().local_get(OUT_LEN).i32_add()
    f.local_get(I).i32_load8_u().i32_store8()
    f.local_get(OUT_LEN).i32_const(1).i32_add().local_set(OUT_LEN)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.i32_const(1).local_set(MATCHED)

    # If not global (or anchored): copy remaining tail [ENDP, TE) and exit loop
    f.local_get(IS_G).i32_eqz().local_get(ANCHORED).i32_or().if_()
    f.local_get(ENDP).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(TE).i32_ge_s().br_if(1)
    f.i32_const(STR_DATA_BASE).local_get(OUT_OFF).i32_add().local_get(OUT_LEN).i32_add()
    f.local_get(I).i32_load8_u().i32_store8()
    f.local_get(OUT_LEN).i32_const(1).i32_add().local_set(OUT_LEN)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.br(4)  # exit main scan block
    f.end()

    # Global mode: advance POS past match (or emit 1 byte on zero-length match)
    f.local_get(ENDP).local_get(POS).i32_gt_s().if_()
    f.local_get(ENDP).local_set(POS)
    f.br(3)  # continue main scan loop
    f.else_()
    f.local_get(POS).local_get(TE).i32_ge_s().br_if(4)  # end of text -> exit main scan block
    f.i32_const(STR_DATA_BASE).local_get(OUT_OFF).i32_add().local_get(OUT_LEN).i32_add()
    f.local_get(POS).i32_load8_u().i32_store8()
    f.local_get(OUT_LEN).i32_const(1).i32_add().local_set(OUT_LEN)
    f.local_get(POS).i32_const(1).i32_add().local_set(POS)
    f.br(3)  # continue main scan loop
    f.end()
    f.end()
    f.end()

    # No match at POS: if POS >= TE exit, else copy 1 byte and advance
    f.local_get(POS).local_get(TE).i32_ge_s().br_if(1)
    f.i32_const(STR_DATA_BASE).local_get(OUT_OFF).i32_add().local_get(OUT_LEN).i32_add()
    f.local_get(POS).i32_load8_u().i32_store8()
    f.local_get(OUT_LEN).i32_const(1).i32_add().local_set(OUT_LEN)
    f.local_get(POS).i32_const(1).i32_add().local_set(POS)
    f.br(0)
    f.end().end()

    # If nothing matched, return original str_id without allocating
    f.local_get(MATCHED).i32_eqz().if_()
    f.local_get(STR).ret()
    f.end()

    # Commit newly written string in DOD string table
    f.i32_const(ST_STR_COUNT).i32_load().local_set(NID)
    f.i32_const(STR_OFF_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(OUT_OFF).i32_store()
    f.i32_const(STR_LEN_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(OUT_LEN).i32_store()
    f.i32_const(ST_STR_PTR).local_get(OUT_OFF).local_get(OUT_LEN).i32_add().i32_store()
    f.i32_const(ST_STR_COUNT).local_get(NID).i32_const(1).i32_add().i32_store()
    f.local_get(NID)
    return f

# --- merged from stdlib_regex_match_g.py ---
from .stdlib_regex import REGEX_FLAG_G

# Scratch buffer for pattern + '$' (matches build_stdlib_regex_exec convention)
_REGEX_SCRATCH = 0x0500


def build_stdlib_regex_match_all(
    fn_match_here_flags: int = FN_STDLIB_REGEX_HERE_FLAGS,
    fn_split_flags: int = FN_STDLIB_REGEX_SPLIT_FLAGS,
) -> WasmFunc:
    """stdlib_regex_match_all(txt_str_id: i32, pat_str_id: i32) -> i32:
    RegExp-powered String.prototype.match(/pat/gi).
    - Reads flags via fn_split_flags(pat_str_id).
    - If flags & REGEX_FLAG_G: finds all non-overlapping matches in txt_str_id,
      allocates a TAG_ARR of matched substrings (via FN_STR_ALLOC), and returns
      arr_id (or -1 if 0 matches).
    - If not global: finds the first match (respecting /i), allocates a
      1-element TAG_ARR [match], and returns arr_id (or -1 if no match).
    """
    # params: 0=TXT, 1=PAT
    # locals: 2..17 (16 x i32)
    f = WasmFunc([I32, I32], [I32], [(16, I32)])
    (
        TXT, PAT,
        FLAGS, IS_G, PP, PE, TP, TE, MAXP, ANCHORED,
        PLEN, SCR_END, POS, ENDP, SUB, EOFF, CNT, IDX,
    ) = range(18)

    # flags = fn_split_flags(pat_str_id); is_g = flags & REGEX_FLAG_G
    f.local_get(PAT).call(fn_split_flags).local_tee(FLAGS)
    f.i32_const(REGEX_FLAG_G).i32_and().local_set(IS_G)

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

    # Reserve array element start offset; commit only if CNT > 0
    f.i32_const(ST_ARR_ELEM_N).i32_load().local_set(EOFF)
    f.i32_const(0).local_set(CNT)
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

    # Allocate matched substring [POS, ENDP)
    f.local_get(POS).local_get(ENDP).local_get(POS).i32_sub().call(FN_STR_ALLOC).local_set(SUB)

    # Append SUB to array element buffer at EOFF + CNT
    f.local_get(EOFF).local_get(CNT).i32_add().local_set(IDX)
    f.i32_const(ARR_ETAG_BASE).local_get(IDX).i32_add().i32_const(TAG_STR).i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(IDX).i32_const(3).i32_shl().i32_add()
    f.local_get(SUB).f64_convert_i32_s().f64_store()
    f.local_get(CNT).i32_const(1).i32_add().local_set(CNT)

    # If not global (or anchored), stop after first match
    f.local_get(IS_G).i32_eqz().local_get(ANCHORED).i32_or().br_if(2)

    # Global mode: advance POS past match (or +1 on zero-length match)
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

    # If 0 matches, return -1 without allocating an array
    f.local_get(CNT).i32_eqz().if_()
    f.i32_const(-1).ret()
    f.end()

    # Commit JS Array in DOD array table (reuse IDX as arr_id)
    f.i32_const(ST_ARR_COUNT).i32_load().local_set(IDX)
    f.i32_const(ARR_LEN_BASE).local_get(IDX).i32_const(2).i32_shl().i32_add().local_get(CNT).i32_store()
    f.i32_const(ARR_OFF_BASE).local_get(IDX).i32_const(2).i32_shl().i32_add().local_get(EOFF).i32_store()
    f.i32_const(ST_ARR_COUNT).local_get(IDX).i32_const(1).i32_add().i32_store()
    f.i32_const(ST_ARR_ELEM_N).local_get(EOFF).local_get(CNT).i32_add().i32_store()
    f.local_get(IDX)
    return f

# --- merged from stdlib_regex_split.py ---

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

# --- merged from stdlib_regex_props.py ---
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
