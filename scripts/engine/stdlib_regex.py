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
    f.else_()
    f.local_get(ACHAR).i32_const(48).i32_eq().if_()  # '0' -> NUL (0x00)
    f.i32_const(0).local_set(ACHAR)
    f.end()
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
    f.local_get(CHI).i32_const(48).i32_eq().if_()  # '\0' -> NUL (0x00)
    f.i32_const(0).local_set(CHI)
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
    f.local_get(CHI).i32_const(48).i32_eq().if_()  # '\0' -> NUL (0x00)
    f.i32_const(0).local_set(CHI)
    f.end()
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
# RegExp flag bitmask constants
REGEX_FLAG_I = 1   # bit 0: 'i' (105) ignoreCase
REGEX_FLAG_G = 2   # bit 1: 'g' (103) global
REGEX_FLAG_M = 4   # bit 2: 'm' (109) multiline
REGEX_FLAG_S = 8   # bit 3: 's' (115) dotAll
REGEX_FLAG_U = 16  # bit 4: 'u' (117) unicode
REGEX_FLAG_Y = 32  # bit 5: 'y' (121) sticky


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


def _emit_is_lineterm_cp(f: WasmFunc, cp: int) -> None:
    """Push i32 (0 or 1): True iff cp is an ECMA-262 LineTerminator (LF, CR, LS, PS)."""
    f.local_get(cp).i32_const(10).i32_eq()
    f.local_get(cp).i32_const(13).i32_eq().i32_or()
    f.local_get(cp).i32_const(0x2028).i32_eq().i32_or()
    f.local_get(cp).i32_const(0x2029).i32_eq().i32_or()


def _emit_is_after_lineterm(f: WasmFunc, pos: int, tp: int, out_ok: int, t1: int) -> None:
    """Set out_ok = 1 iff pos == tp or pos is immediately after LF/CR/U+2028/U+2029."""
    f.i32_const(0).local_set(out_ok)
    f.local_get(pos).local_get(tp).i32_eq().if_()
    f.i32_const(1).local_set(out_ok)
    f.else_()
    f.local_get(pos).i32_const(1).i32_sub().i32_load8_u().local_tee(t1)
    f.i32_const(10).i32_eq().local_get(t1).i32_const(13).i32_eq().i32_or().if_()
    f.i32_const(1).local_set(out_ok)
    f.else_()
    f.local_get(pos).i32_const(3).i32_sub().local_get(tp).i32_ge_s()
    f.local_get(t1).i32_const(0xA8).i32_eq().local_get(t1).i32_const(0xA9).i32_eq().i32_or().i32_and().if_()
    f.local_get(pos).i32_const(2).i32_sub().i32_load8_u().i32_const(0x80).i32_eq()
    f.local_get(pos).i32_const(3).i32_sub().i32_load8_u().i32_const(0xE2).i32_eq().i32_and().if_()
    f.i32_const(1).local_set(out_ok)
    f.end().end().end().end()


def _emit_is_ws_cp(f: WasmFunc, cp: int) -> None:
    """Push i32 (0 or 1): True iff cp matches ECMA-262 RegExp \\s."""
    f.local_get(cp).i32_const(32).i32_eq()
    f.local_get(cp).i32_const(9).i32_ge_s().local_get(cp).i32_const(13).i32_le_s().i32_and().i32_or()
    f.local_get(cp).i32_const(0xA0).i32_eq().i32_or()
    f.local_get(cp).i32_const(0x1680).i32_eq().i32_or()
    f.local_get(cp).i32_const(0x2000).i32_ge_s().local_get(cp).i32_const(0x200A).i32_le_s().i32_and().i32_or()
    f.local_get(cp).i32_const(0x2028).i32_eq().i32_or()
    f.local_get(cp).i32_const(0x2029).i32_eq().i32_or()
    f.local_get(cp).i32_const(0x202F).i32_eq().i32_or()
    f.local_get(cp).i32_const(0x205F).i32_eq().i32_or()
    f.local_get(cp).i32_const(0x3000).i32_eq().i32_or()
    f.local_get(cp).i32_const(0xFEFF).i32_eq().i32_or()


def _emit_is_word_cp(f: WasmFunc, cp: int) -> None:
    """Push i32 (0 or 1): True iff cp is an ASCII RegExp word character [a-zA-Z0-9_]."""
    f.local_get(cp).call(FN_LEAF_IS_IDENT_PART)
    f.local_get(cp).i32_const(36).i32_ne().i32_and()


def _emit_canonicalize(f: WasmFunc, cp: int, icase: int, is_u: int, fn_ascii_lower: int) -> None:
    """Canonicalize codepoint local `cp` in-place according to `icase` and `is_u`."""
    f.local_get(icase).if_()
    f.local_get(cp).call(fn_ascii_lower).local_set(cp)
    f.local_get(is_u).if_()
    f.local_get(cp).i32_const(0x212A).i32_eq().if_()  # Kelvin sign -> 'k'
    f.i32_const(107).local_set(cp)
    f.else_()
    f.local_get(cp).i32_const(0x017F).i32_eq().if_()  # Long s -> 's'
    f.i32_const(115).local_set(cp)
    f.else_()
    f.local_get(cp).i32_const(0x10400).i32_ge_u()
    f.local_get(cp).i32_const(0x10427).i32_le_u().i32_and().if_()  # Deseret uppercase -> lowercase
    f.local_get(cp).i32_const(0x28).i32_add().local_set(cp)
    f.end().end().end()
    f.end()
    f.end()


def _emit_decode_utf8(
    f: WasmFunc,
    ptr: int,
    end: int,
    is_u: int,
    out_cp: int,
    out_len: int,
    t1: int,
    t2: int,
    t3: int,
) -> None:
    """Decode one UTF-8 / WTF-8 codepoint at [ptr, end) (requires ptr < end).

    When `is_u` is 1, combines adjacent WTF-8 surrogate pairs
    (`0xED 0xA0..0xAF xx` + `0xED 0xB0..0xBF xx`) into a single 21-bit astral
    codepoint with `out_len = 6`.
    Preserves `ptr`, `end`, `is_u`; clobbers only `out_cp`, `out_len`, `t1`, `t2`, `t3`.
    """
    f.local_get(ptr).i32_load8_u().local_set(out_cp)
    f.i32_const(1).local_set(out_len)

    f.local_get(out_cp).i32_const(0x80).i32_ge_u().if_()
    # 2-byte UTF-8: 0xC0..0xDF
    f.local_get(out_cp).i32_const(0xC0).i32_ge_u()
    f.local_get(out_cp).i32_const(0xDF).i32_le_u().i32_and()
    f.local_get(ptr).i32_const(1).i32_add().local_get(end).i32_lt_s().i32_and().if_()
    f.local_get(ptr).i32_const(1).i32_add().i32_load8_u().local_tee(t1)
    f.i32_const(0xC0).i32_and().i32_const(0x80).i32_eq().if_()
    f.local_get(out_cp).i32_const(0x1F).i32_and().i32_const(6).i32_shl()
    f.local_get(t1).i32_const(0x3F).i32_and().i32_or().local_set(out_cp)
    f.i32_const(2).local_set(out_len)
    f.end()
    f.else_()
    # 3-byte UTF-8 / WTF-8: 0xE0..0xEF
    f.local_get(out_cp).i32_const(0xE0).i32_ge_u()
    f.local_get(out_cp).i32_const(0xEF).i32_le_u().i32_and()
    f.local_get(ptr).i32_const(2).i32_add().local_get(end).i32_lt_s().i32_and().if_()
    f.local_get(ptr).i32_const(1).i32_add().i32_load8_u().local_set(t1)
    f.local_get(ptr).i32_const(2).i32_add().i32_load8_u().local_set(t2)
    f.local_get(t1).i32_const(0xC0).i32_and().i32_const(0x80).i32_eq()
    f.local_get(t2).i32_const(0xC0).i32_and().i32_const(0x80).i32_eq().i32_and().if_()
    f.local_get(out_cp).i32_const(0x0F).i32_and().i32_const(12).i32_shl()
    f.local_get(t1).i32_const(0x3F).i32_and().i32_const(6).i32_shl().i32_or()
    f.local_get(t2).i32_const(0x3F).i32_and().i32_or().local_set(out_cp)
    f.i32_const(3).local_set(out_len)
    # WTF-8 surrogate pair combining under /u: lead (0xD800..0xDBFF) + trail (0xDC00..0xDFFF)
    f.local_get(is_u)
    f.local_get(out_cp).i32_const(0xD800).i32_ge_u().i32_and()
    f.local_get(out_cp).i32_const(0xDBFF).i32_le_u().i32_and()
    f.local_get(ptr).i32_const(5).i32_add().local_get(end).i32_lt_s().i32_and().if_()
    f.local_get(ptr).i32_const(3).i32_add().i32_load8_u().i32_const(0xED).i32_eq()
    f.local_get(ptr).i32_const(4).i32_add().i32_load8_u().local_tee(t1)
    f.i32_const(0xB0).i32_ge_u().i32_and()
    f.local_get(t1).i32_const(0xBF).i32_le_u().i32_and()
    f.local_get(ptr).i32_const(5).i32_add().i32_load8_u().local_tee(t2)
    f.i32_const(0xC0).i32_and().i32_const(0x80).i32_eq().i32_and().if_()
    f.i32_const(0xD000)
    f.local_get(t1).i32_const(0x3F).i32_and().i32_const(6).i32_shl().i32_or()
    f.local_get(t2).i32_const(0x3F).i32_and().i32_or().local_set(t3)
    f.i32_const(0x10000)
    f.local_get(out_cp).i32_const(0xD800).i32_sub().i32_const(10).i32_shl().i32_add()
    f.local_get(t3).i32_const(0xDC00).i32_sub().i32_add().local_set(out_cp)
    f.i32_const(6).local_set(out_len)
    f.end()
    f.end()
    f.end()
    f.else_()
    # 4-byte UTF-8: 0xF0..0xF7
    f.local_get(out_cp).i32_const(0xF0).i32_ge_u()
    f.local_get(out_cp).i32_const(0xF7).i32_le_u().i32_and()
    f.local_get(ptr).i32_const(3).i32_add().local_get(end).i32_lt_s().i32_and().if_()
    f.local_get(ptr).i32_const(1).i32_add().i32_load8_u().local_set(t1)
    f.local_get(ptr).i32_const(2).i32_add().i32_load8_u().local_set(t2)
    f.local_get(ptr).i32_const(3).i32_add().i32_load8_u().local_set(t3)
    f.local_get(t1).i32_const(0xC0).i32_and().i32_const(0x80).i32_eq()
    f.local_get(t2).i32_const(0xC0).i32_and().i32_const(0x80).i32_eq().i32_and()
    f.local_get(t3).i32_const(0xC0).i32_and().i32_const(0x80).i32_eq().i32_and().if_()
    f.local_get(out_cp).i32_const(0x07).i32_and().i32_const(18).i32_shl()
    f.local_get(t1).i32_const(0x3F).i32_and().i32_const(12).i32_shl().i32_or()
    f.local_get(t2).i32_const(0x3F).i32_and().i32_const(6).i32_shl().i32_or()
    f.local_get(t3).i32_const(0x3F).i32_and().i32_or().local_set(out_cp)
    f.i32_const(4).local_set(out_len)
    f.end()
    f.end().end().end().end()


def _emit_step_back_endp(f: WasmFunc, endp: int, pos: int, te: int, is_u: int, t1: int) -> None:
    """Decrement `endp` by one codepoint (never landing inside UTF-8 or splitting a /u WTF-8 pair)."""
    f.local_get(endp).i32_const(1).i32_sub().local_set(endp)
    f.block().loop()
    f.local_get(endp).local_get(pos).i32_le_s().br_if(1)
    f.local_get(endp).i32_load8_u().i32_const(0xC0).i32_and().i32_const(0x80).i32_ne().br_if(1)
    f.local_get(endp).i32_const(1).i32_sub().local_set(endp)
    f.br(0)
    f.end().end()
    f.local_get(is_u)
    f.local_get(endp).i32_const(3).i32_sub().local_get(pos).i32_ge_s().i32_and()
    f.local_get(endp).i32_const(2).i32_add().local_get(te).i32_lt_s().i32_and().if_()
    f.local_get(endp).i32_load8_u().i32_const(0xED).i32_eq()
    f.local_get(endp).i32_const(1).i32_add().i32_load8_u().local_tee(t1)
    f.i32_const(0xB0).i32_ge_u().i32_and()
    f.local_get(t1).i32_const(0xBF).i32_le_u().i32_and()
    f.local_get(endp).i32_const(3).i32_sub().i32_load8_u().i32_const(0xED).i32_eq().i32_and()
    f.local_get(endp).i32_const(2).i32_sub().i32_load8_u().local_tee(t1)
    f.i32_const(0xA0).i32_ge_u().i32_and()
    f.local_get(t1).i32_const(0xAF).i32_le_u().i32_and().if_()
    f.local_get(endp).i32_const(3).i32_sub().local_set(endp)
    f.end()
    f.end()


def _emit_is_4hex(f: WasmFunc, ptr: int, off: int) -> None:
    """Push i32 (0 or 1): True iff all 4 bytes at ptr+off..ptr+off+3 are ASCII hex digits."""
    for k in range(4):
        f.local_get(ptr).i32_const(off + k).i32_add().i32_load8_u().call(FN_LEAF_IS_HEX_DIGIT)
        if k > 0:
            f.i32_and()


def _emit_read_4hex(f: WasmFunc, ptr: int, off: int) -> None:
    """Push i32 16-bit value decoded from 4 ASCII hex digits at ptr+off..ptr+off+3."""
    for k, shift in ((0, 12), (1, 8), (2, 4), (3, 0)):
        f.local_get(ptr).i32_const(off + k).i32_add().i32_load8_u().call(FN_LEAF_HEX_VAL)
        if shift:
            f.i32_const(shift).i32_shl()
        if k > 0:
            f.i32_or()


def _emit_decode_pat_escape(
    f: WasmFunc,
    ptr: int,
    end: int,
    is_u: int,
    in_class: bool,
    out_kind: int,
    out_cp: int,
    out_len: int,
    t1: int,
    t2: int,
    t3: int,
    t4: int,
) -> None:
    """Decode a backslash escape starting at `ptr` (mem[ptr] == '\\\\', ptr + 1 < end).

    Outputs:
      - `out_kind`: 0=literal cp, 2=\\d, 3=\\w, 4=\\s, 6=\\D, 7=\\W, 8=\\S
      - `out_cp`: decoded codepoint (when out_kind == 0)
      - `out_len`: total pattern bytes consumed (2, 4, 6, 12, braced, or 1+utf8_len)
    Supports \\d/\\D/\\w/\\W/\\s/\\S, \\0/\\t/\\n/\\v/\\f/\\r(/\\b in class), \\xHH,
    \\uHHHH (with /u surrogate pair combining), and /u braced \\u{H+}.
    """
    f.i32_const(0).local_set(out_kind)
    f.i32_const(2).local_set(out_len)
    f.local_get(ptr).i32_const(1).i32_add().i32_load8_u().local_tee(out_cp)

    # Character class escapes: d(2), D(6), w(3), W(7), s(4), S(8)
    f.i32_const(100).i32_eq().if_()  # 'd'
    f.i32_const(2).local_set(out_kind)
    f.else_()
    f.local_get(out_cp).i32_const(68).i32_eq().if_()  # 'D'
    f.i32_const(6).local_set(out_kind)
    f.else_()
    f.local_get(out_cp).i32_const(119).i32_eq().if_()  # 'w'
    f.i32_const(3).local_set(out_kind)
    f.else_()
    f.local_get(out_cp).i32_const(87).i32_eq().if_()  # 'W'
    f.i32_const(7).local_set(out_kind)
    f.else_()
    f.local_get(out_cp).i32_const(115).i32_eq().if_()  # 's'
    f.i32_const(4).local_set(out_kind)
    f.else_()
    f.local_get(out_cp).i32_const(83).i32_eq().if_()  # 'S'
    f.i32_const(8).local_set(out_kind)
    f.else_()
    # Control escapes
    f.local_get(out_cp).i32_const(48).i32_eq().if_()  # '0' -> NUL
    f.i32_const(0).local_set(out_cp)
    f.else_()
    f.local_get(out_cp).i32_const(116).i32_eq().if_()  # 't' -> TAB
    f.i32_const(9).local_set(out_cp)
    f.else_()
    f.local_get(out_cp).i32_const(110).i32_eq().if_()  # 'n' -> LF
    f.i32_const(10).local_set(out_cp)
    f.else_()
    f.local_get(out_cp).i32_const(118).i32_eq().if_()  # 'v' -> VT
    f.i32_const(11).local_set(out_cp)
    f.else_()
    f.local_get(out_cp).i32_const(102).i32_eq().if_()  # 'f' -> FF
    f.i32_const(12).local_set(out_cp)
    f.else_()
    f.local_get(out_cp).i32_const(114).i32_eq().if_()  # 'r' -> CR
    f.i32_const(13).local_set(out_cp)
    f.else_()
    if in_class:
        f.local_get(out_cp).i32_const(98).i32_eq().if_()  # 'b' -> BS inside [...]
        f.i32_const(8).local_set(out_cp)
        f.else_()
    # \xHH
    f.local_get(out_cp).i32_const(120).i32_eq().if_()  # 'x'
    f.local_get(ptr).i32_const(3).i32_add().local_get(end).i32_lt_s().if_()
    f.local_get(ptr).i32_const(2).i32_add().i32_load8_u().call(FN_LEAF_IS_HEX_DIGIT)
    f.local_get(ptr).i32_const(3).i32_add().i32_load8_u().call(FN_LEAF_IS_HEX_DIGIT).i32_and().if_()
    f.local_get(ptr).i32_const(2).i32_add().i32_load8_u().call(FN_LEAF_HEX_VAL).i32_const(4).i32_shl()
    f.local_get(ptr).i32_const(3).i32_add().i32_load8_u().call(FN_LEAF_HEX_VAL).i32_or().local_set(out_cp)
    f.i32_const(4).local_set(out_len)
    f.end().end()
    f.else_()
    # \u{H+} (under /u) or \uHHHH (with /u surrogate pair combining)
    f.local_get(out_cp).i32_const(117).i32_eq().if_()  # 'u'
    f.local_get(is_u)
    f.local_get(ptr).i32_const(2).i32_add().local_get(end).i32_lt_s().i32_and().if_()
    f.local_get(ptr).i32_const(2).i32_add().i32_load8_u().i32_const(123).i32_eq().if_()  # '{'
    f.local_get(ptr).i32_const(3).i32_add().local_set(t1)  # cursor
    f.i32_const(0).local_set(t2)                           # value
    f.i32_const(0).local_set(t3)                           # digit count
    f.i32_const(1).local_set(t4)                           # valid flag
    f.block().loop()
    f.local_get(t1).local_get(end).i32_ge_s().if_()
    f.i32_const(0).local_set(t4)
    f.br(2)
    f.end()
    f.local_get(t1).i32_load8_u().local_tee(out_cp).i32_const(125).i32_eq().br_if(1)  # '}'
    f.local_get(out_cp).call(FN_LEAF_IS_HEX_DIGIT).i32_eqz().if_()
    f.i32_const(0).local_set(t4)
    f.br(2)
    f.end()
    f.local_get(t2).i32_const(0x10FFFF).i32_le_u().if_()
    f.local_get(t2).i32_const(4).i32_shl()
    f.local_get(out_cp).call(FN_LEAF_HEX_VAL).i32_or().local_set(t2)
    f.end()
    f.local_get(t3).i32_const(1).i32_add().local_set(t3)
    f.local_get(t1).i32_const(1).i32_add().local_set(t1)
    f.br(0)
    f.end().end()
    f.local_get(t4).local_get(t3).i32_const(0).i32_gt_s().i32_and()
    f.local_get(t1).local_get(end).i32_lt_s().i32_and().if_()
    f.local_get(t2).local_set(out_cp)
    f.local_get(t1).i32_const(1).i32_add().local_get(ptr).i32_sub().local_set(out_len)
    f.else_()
    f.i32_const(117).local_set(out_cp)
    f.end()
    f.end()
    f.end()
    # If not matched as \u{H+} (out_len still == 2), try \uHHHH
    f.local_get(out_len).i32_const(2).i32_eq()
    f.local_get(ptr).i32_const(5).i32_add().local_get(end).i32_lt_s().i32_and().if_()
    _emit_is_4hex(f, ptr, 2)
    f.if_()
    _emit_read_4hex(f, ptr, 2)
    f.local_tee(t2).local_set(out_cp)
    f.i32_const(6).local_set(out_len)
    # Surrogate pair \uD800..\uDBFF\uDC00..\uDFFF under /u
    f.local_get(is_u)
    f.local_get(t2).i32_const(0xD800).i32_ge_u().i32_and()
    f.local_get(t2).i32_const(0xDBFF).i32_le_u().i32_and()
    f.local_get(ptr).i32_const(11).i32_add().local_get(end).i32_lt_s().i32_and().if_()
    f.local_get(ptr).i32_const(6).i32_add().i32_load8_u().i32_const(92).i32_eq()
    f.local_get(ptr).i32_const(7).i32_add().i32_load8_u().i32_const(117).i32_eq().i32_and().if_()
    _emit_is_4hex(f, ptr, 8)
    f.if_()
    _emit_read_4hex(f, ptr, 8)
    f.local_tee(t3)
    f.i32_const(0xDC00).i32_ge_u()
    f.local_get(t3).i32_const(0xDFFF).i32_le_u().i32_and().if_()
    f.i32_const(0x10000)
    f.local_get(t2).i32_const(0xD800).i32_sub().i32_const(10).i32_shl().i32_add()
    f.local_get(t3).i32_const(0xDC00).i32_sub().i32_add().local_set(out_cp)
    f.i32_const(12).local_set(out_len)
    f.end().end().end().end().end().end()
    f.else_()
    # Identity escape (handle multi-byte UTF-8 after '\')
    f.local_get(out_cp).i32_const(0x80).i32_ge_u().if_()
    f.local_get(ptr).i32_const(1).i32_add().local_set(t4)
    _emit_decode_utf8(f, t4, end, is_u, out_cp, out_len, t1, t2, t3)
    f.local_get(out_len).i32_const(1).i32_add().local_set(out_len)
    f.end()
    f.end().end()
    if in_class:
        f.end()
    # Close 12 preceding else/if blocks (d, D, w, W, s, S, 0, t, n, v, f, r)
    for _ in range(12):
        f.end()


def _emit_match_char_class_escape(
    f: WasmFunc,
    kind: int,
    tc: int,
    tclo: int,
    out_ok: int,
) -> None:
    """Match shorthand class escape kind in {2:\\d, 6:\\D, 3:\\w, 7:\\W, 4:\\s, 8:\\S}."""
    f.local_get(kind).i32_const(2).i32_eq().if_()
    f.local_get(tc).call(FN_LEAF_IS_DIGIT).local_set(out_ok)
    f.else_()
    f.local_get(kind).i32_const(6).i32_eq().if_()
    f.local_get(tc).call(FN_LEAF_IS_DIGIT).i32_eqz().local_set(out_ok)
    f.else_()
    f.local_get(kind).i32_const(3).i32_eq().if_()
    _emit_is_word_cp(f, tclo)
    f.local_set(out_ok)
    f.else_()
    f.local_get(kind).i32_const(7).i32_eq().if_()
    _emit_is_word_cp(f, tclo)
    f.i32_eqz().local_set(out_ok)
    f.else_()
    f.local_get(kind).i32_const(4).i32_eq().if_()
    _emit_is_ws_cp(f, tc)
    f.local_set(out_ok)
    f.else_()
    _emit_is_ws_cp(f, tc)
    f.i32_eqz().local_set(out_ok)
    f.end().end().end().end().end()


def _emit_in_range_ci(
    f: WasmFunc,
    tc: int,
    tclo: int,
    clo: int,
    chi: int,
    icase: int,
    is_u: int,
    out_ok: int,
) -> None:
    """Set out_ok = 1 iff tc (or a case-equivalent under icase/is_u) is in [clo, chi]."""
    f.local_get(tc).local_get(clo).i32_ge_s()
    f.local_get(tc).local_get(chi).i32_le_s().i32_and().if_()
    f.i32_const(1).local_set(out_ok)
    f.else_()
    f.local_get(icase).if_()
    f.local_get(tclo).i32_const(97).i32_ge_s()
    f.local_get(tclo).i32_const(122).i32_le_s().i32_and().if_()
    # Check lowercase tclo, uppercase tclo - 32, and under /iu: U+212A ('k') / U+017F ('s')
    f.local_get(tclo).local_get(clo).i32_ge_s().local_get(tclo).local_get(chi).i32_le_s().i32_and()
    f.local_get(tclo).i32_const(32).i32_sub().local_get(clo).i32_ge_s()
    f.local_get(tclo).i32_const(32).i32_sub().local_get(chi).i32_le_s().i32_and().i32_or()
    f.local_get(is_u).local_get(tclo).i32_const(107).i32_eq().i32_and()
    f.i32_const(0x212A).local_get(clo).i32_ge_s().i32_and()
    f.i32_const(0x212A).local_get(chi).i32_le_s().i32_and().i32_or()
    f.local_get(is_u).local_get(tclo).i32_const(115).i32_eq().i32_and()
    f.i32_const(0x017F).local_get(clo).i32_ge_s().i32_and()
    f.i32_const(0x017F).local_get(chi).i32_le_s().i32_and().i32_or()
    f.if_()
    f.i32_const(1).local_set(out_ok)
    f.end()
    f.else_()
    f.local_get(is_u)
    f.local_get(tclo).i32_const(0x10428).i32_ge_u().i32_and()
    f.local_get(tclo).i32_const(0x1044F).i32_le_u().i32_and().if_()
    f.local_get(tclo).local_get(clo).i32_ge_s().local_get(tclo).local_get(chi).i32_le_s().i32_and()
    f.local_get(tclo).i32_const(0x28).i32_sub().local_get(clo).i32_ge_s()
    f.local_get(tclo).i32_const(0x28).i32_sub().local_get(chi).i32_le_s().i32_and().i32_or().if_()
    f.i32_const(1).local_set(out_ok)
    f.end()
    f.end().end()
    f.end()
    f.end()


def build_stdlib_regex_match_here_flags(
    fn_match_here_flags: int = 0,
    fn_ascii_lower: int = 0,
) -> WasmFunc:
    """stdlib_regex_match_here_flags(pat_ptr: i32, pat_end: i32, txt_ptr: i32, txt_end: i32, flags: i32) -> i32.

    Backtracking NFA matcher supporting literals, '.', '$', '*', '+', '?', '{n}', '{n,}', '{n,m}',
    [...], [^...], \\d/\\D/\\w/\\W/\\s/\\S, \\xHH, \\uHHHH (+ /u surrogate pairs), \\u{H+},
    UTF-8 / WTF-8 decoding under /u, /i & /iu case folding (U+212A, U+017F), /m multiline '$',
    and /s dotAll '.'.
    """
    names = (
        "PP", "PE", "TP", "TE", "FLAGS",
        "PC", "ALEN", "KIND", "ACHAR", "RPAT", "TC", "TSTEP", "OK",
        "CSTART", "CEND", "CNEG", "CP", "CLO", "CHI", "CKIND", "CLEN",
        "ICASE", "IS_M", "IS_S", "IS_U", "TCLO",
        "QMIN", "QMAX", "QCNT", "T1", "T2", "T3", "T4",
    )
    f = WasmFunc([I32, I32, I32, I32, I32], [I32], [(len(names) - 5, I32)])
    (
        PP, PE, TP, TE, FLAGS,
        PC, ALEN, KIND, ACHAR, RPAT, TC, TSTEP, OK,
        CSTART, CEND, CNEG, CP, CLO, CHI, CKIND, CLEN,
        ICASE, IS_M, IS_S, IS_U, TCLO,
        QMIN, QMAX, QCNT, T1, T2, T3, T4,
    ) = range(len(names))

    # Normalize boolean flags to 0 or 1
    f.local_get(FLAGS).i32_const(REGEX_FLAG_I).i32_and().i32_const(0).i32_ne().local_set(ICASE)
    f.local_get(FLAGS).i32_const(REGEX_FLAG_M).i32_and().i32_const(0).i32_ne().local_set(IS_M)
    f.local_get(FLAGS).i32_const(REGEX_FLAG_S).i32_and().i32_const(0).i32_ne().local_set(IS_S)
    f.local_get(FLAGS).i32_const(REGEX_FLAG_U).i32_and().i32_const(0).i32_ne().local_set(IS_U)

    f.block().loop()  # outer_block (1), outer_loop (0)
    # End of pattern -> match
    f.local_get(PP).local_get(PE).i32_ge_s().if_().i32_const(1).ret().end()

    f.local_get(PP).i32_load8_u().local_set(PC)

    # '$' end-of-input / end-of-line assertion
    f.local_get(PC).i32_const(36).i32_eq().if_()  # depth 0=if$, 1=outer_loop
    f.i32_const(0).local_set(OK)
    f.local_get(TP).local_get(TE).i32_eq().if_()
    f.i32_const(1).local_set(OK)
    f.else_()
    f.local_get(IS_M).if_()
    _emit_decode_utf8(f, TP, TE, IS_U, TC, TSTEP, T1, T2, T3)
    _emit_is_lineterm_cp(f, TC)
    f.local_set(OK)
    f.end()
    f.end()
    f.local_get(OK).i32_eqz().if_().i32_const(0).ret().end()
    f.local_get(PP).i32_const(1).i32_add().local_set(PP)
    f.br(1)  # continue outer_loop
    f.end()

    # Grouping wrappers: '(', '(?:', '(?<name>', and ')'
    f.local_get(PC).i32_const(40).i32_eq().if_()  # '('
    f.local_get(PP).i32_const(1).i32_add().local_set(PP)
    f.local_get(PP).i32_const(1).i32_add().local_get(PE).i32_lt_s().if_()
    f.local_get(PP).i32_load8_u().i32_const(63).i32_eq().if_()  # '?'
    f.local_get(PP).i32_const(1).i32_add().i32_load8_u().local_tee(T1)
    f.i32_const(58).i32_eq().if_()  # '(?:'
    f.local_get(PP).i32_const(2).i32_add().local_set(PP)
    f.else_()
    f.local_get(T1).i32_const(60).i32_eq().if_()  # '(?<name>'
    f.local_get(PP).i32_const(2).i32_add().local_set(T2)
    f.block().loop()
    f.local_get(T2).local_get(PE).i32_ge_s().br_if(1)
    f.local_get(T2).i32_load8_u().i32_const(62).i32_eq().if_()  # '>'
    f.local_get(T2).i32_const(1).i32_add().local_set(PP)
    f.br(2)
    f.end()
    f.local_get(T2).i32_const(1).i32_add().local_set(T2)
    f.br(0)
    f.end().end()
    f.end().end().end().end()
    f.br(1)  # continue outer_loop
    f.end()

    f.local_get(PC).i32_const(41).i32_eq().if_()  # ')'
    f.local_get(PP).i32_const(1).i32_add().local_set(PP)
    f.br(1)  # continue outer_loop
    f.end()

    # Named backreference '\k<name>': forward/unmatched reference matches empty string
    f.local_get(PC).i32_const(92).i32_eq()
    f.local_get(PP).i32_const(2).i32_add().local_get(PE).i32_lt_s().i32_and().if_()
    f.local_get(PP).i32_const(1).i32_add().i32_load8_u().i32_const(107).i32_eq()  # 'k'
    f.local_get(PP).i32_const(2).i32_add().i32_load8_u().i32_const(60).i32_eq().i32_and().if_()  # '<'
    f.local_get(PP).i32_const(3).i32_add().local_set(T2)
    f.block().loop()
    f.local_get(T2).local_get(PE).i32_ge_s().br_if(1)
    f.local_get(T2).i32_load8_u().i32_const(62).i32_eq().if_()  # '>'
    f.local_get(T2).i32_const(1).i32_add().local_set(PP)
    f.br(5)  # continue outer_loop (0:if_> 1:loop 2:block 3:if_k< 4:if_\ 5:outer_loop)
    f.end()
    f.local_get(T2).i32_const(1).i32_add().local_set(T2)
    f.br(0)
    f.end().end()
    f.end().end()

    # Decode single atom:
    # KIND: 0=literal, 1='.', 2=\d, 3=\w, 4=\s, 5=[...], 6=\D, 7=\W, 8=\S
    f.local_get(PC).i32_const(46).i32_eq().if_()  # '.'
    f.i32_const(1).local_set(KIND)
    f.i32_const(1).local_set(ALEN)
    f.else_()
    f.local_get(PC).i32_const(92).i32_eq()
    f.local_get(PP).i32_const(1).i32_add().local_get(PE).i32_lt_s().i32_and().if_()  # '\...'
    _emit_decode_pat_escape(f, PP, PE, IS_U, False, KIND, ACHAR, ALEN, T1, T2, T3, T4)
    f.else_()
    f.local_get(PC).i32_const(91).i32_eq().if_()  # '[...]'
    f.i32_const(0).local_set(KIND)
    f.i32_const(91).local_set(ACHAR)
    f.i32_const(1).local_set(ALEN)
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
    f.else_()
    # Literal ASCII or UTF-8 / WTF-8 codepoint
    f.i32_const(0).local_set(KIND)
    _emit_decode_utf8(f, PP, PE, IS_U, ACHAR, ALEN, T1, T2, T3)
    f.end().end().end()

    # Pre-canonicalize literal atom ACHAR once
    f.local_get(KIND).i32_eqz().if_()
    _emit_canonicalize(f, ACHAR, ICASE, IS_U, fn_ascii_lower)
    f.end()

    # Parse quantifier after atom: default QMIN=1, QMAX=1 (-1 means unbounded)
    f.local_get(PP).local_get(ALEN).i32_add().local_set(RPAT)
    f.i32_const(1).local_set(QMIN)
    f.i32_const(1).local_set(QMAX)
    f.i32_const(0).local_set(T4)  # has_quant flag
    f.local_get(RPAT).local_get(PE).i32_lt_s().if_()
    f.local_get(RPAT).i32_load8_u().local_tee(PC)
    f.i32_const(42).i32_eq().if_()  # '*'
    f.i32_const(0).local_set(QMIN)
    f.i32_const(-1).local_set(QMAX)
    f.local_get(RPAT).i32_const(1).i32_add().local_set(RPAT)
    f.i32_const(1).local_set(T4)
    f.else_()
    f.local_get(PC).i32_const(43).i32_eq().if_()  # '+'
    f.i32_const(1).local_set(QMIN)
    f.i32_const(-1).local_set(QMAX)
    f.local_get(RPAT).i32_const(1).i32_add().local_set(RPAT)
    f.i32_const(1).local_set(T4)
    f.else_()
    f.local_get(PC).i32_const(63).i32_eq().if_()  # '?'
    f.i32_const(0).local_set(QMIN)
    f.i32_const(1).local_set(QMAX)
    f.local_get(RPAT).i32_const(1).i32_add().local_set(RPAT)
    f.i32_const(1).local_set(T4)
    f.else_()
    f.local_get(PC).i32_const(123).i32_eq().if_()  # '{n}', '{n,}', '{n,m}'
    f.local_get(RPAT).i32_const(1).i32_add().local_set(T1)  # qp
    f.i32_const(0).local_set(T2)                            # n1
    f.i32_const(0).local_set(T3)                            # d1
    f.block().loop()
    f.local_get(T1).local_get(PE).i32_ge_s().br_if(1)
    f.local_get(T1).i32_load8_u().local_tee(PC).call(FN_LEAF_IS_DIGIT).i32_eqz().br_if(1)
    f.local_get(T2).i32_const(10).i32_mul().local_get(PC).i32_const(48).i32_sub().i32_add().local_set(T2)
    f.local_get(T3).i32_const(1).i32_add().local_set(T3)
    f.local_get(T1).i32_const(1).i32_add().local_set(T1)
    f.br(0)
    f.end().end()
    f.local_get(T3).i32_const(0).i32_gt_s()
    f.local_get(T1).local_get(PE).i32_lt_s().i32_and().if_()
    f.local_get(T1).i32_load8_u().local_tee(PC).i32_const(125).i32_eq().if_()  # '}' -> {n}
    f.local_get(T2).local_set(QMIN)
    f.local_get(T2).local_set(QMAX)
    f.local_get(T1).i32_const(1).i32_add().local_set(RPAT)
    f.i32_const(1).local_set(T4)
    f.else_()
    f.local_get(PC).i32_const(44).i32_eq().if_()  # ',' -> {n,} or {n,m}
    f.local_get(T1).i32_const(1).i32_add().local_set(T1)
    f.i32_const(0).local_set(QCNT)  # reuse QCNT as n2
    f.i32_const(0).local_set(T3)    # d2
    f.block().loop()
    f.local_get(T1).local_get(PE).i32_ge_s().br_if(1)
    f.local_get(T1).i32_load8_u().local_tee(PC).call(FN_LEAF_IS_DIGIT).i32_eqz().br_if(1)
    f.local_get(QCNT).i32_const(10).i32_mul().local_get(PC).i32_const(48).i32_sub().i32_add().local_set(QCNT)
    f.local_get(T3).i32_const(1).i32_add().local_set(T3)
    f.local_get(T1).i32_const(1).i32_add().local_set(T1)
    f.br(0)
    f.end().end()
    f.local_get(T1).local_get(PE).i32_lt_s().if_()
    f.local_get(T1).i32_load8_u().i32_const(125).i32_eq().if_()  # '}'
    f.local_get(T2).local_set(QMIN)
    f.local_get(T3).i32_eqz().if_(I32)
    f.i32_const(-1)
    f.else_()
    f.local_get(QCNT)
    f.end().local_set(QMAX)
    f.local_get(T1).i32_const(1).i32_add().local_set(RPAT)
    f.i32_const(1).local_set(T4)
    f.end().end()
    f.end().end()
    f.end()
    f.end().end().end().end()
    # Optional non-greedy '?' modifier after a quantifier
    f.local_get(T4).local_get(RPAT).local_get(PE).i32_lt_s().i32_and().if_()
    f.local_get(RPAT).i32_load8_u().i32_const(63).i32_eq().if_()
    f.local_get(RPAT).i32_const(1).i32_add().local_set(RPAT)
    f.end().end()
    f.end()

    # Invalid bounded range QMAX >= 0 && QMIN > QMAX -> fail
    f.local_get(QMAX).i32_const(0).i32_ge_s()
    f.local_get(QMIN).local_get(QMAX).i32_gt_s().i32_and().if_().i32_const(0).ret().end()

    # Unified quantifier loop: match atom QMIN..QMAX times
    f.i32_const(0).local_set(QCNT)
    f.block().loop()  # q_block (1), q_loop (0)
    # 1. Reached exact upper bound QMAX -> move on to RPAT
    f.local_get(QCNT).local_get(QMAX).i32_eq().br_if(1)
    # 2. Reached lower bound QMIN -> try matching rest [RPAT, PE)
    f.local_get(QCNT).local_get(QMIN).i32_ge_s().if_()
    f.local_get(RPAT).local_get(PE).local_get(TP).local_get(TE).local_get(FLAGS).call(fn_match_here_flags).if_()
    f.i32_const(1).ret()
    f.end()
    f.end()

    # 3. Match one more copy of atom at [TP, TE)
    f.local_get(TP).local_get(TE).i32_ge_s().if_().i32_const(0).ret().end()
    _emit_decode_utf8(f, TP, TE, IS_U, TC, TSTEP, T1, T2, T3)
    f.local_get(TC).local_set(TCLO)
    _emit_canonicalize(f, TCLO, ICASE, IS_U, fn_ascii_lower)

    f.local_get(KIND).i32_eqz().if_()  # literal (ACHAR already canonicalized)
    f.local_get(TCLO).local_get(ACHAR).i32_eq().local_set(OK)
    f.else_()
    f.local_get(KIND).i32_const(1).i32_eq().if_()  # '.'
    f.local_get(IS_S).if_()
    f.i32_const(1).local_set(OK)
    f.else_()
    _emit_is_lineterm_cp(f, TC)
    f.i32_eqz().local_set(OK)
    f.end()
    f.else_()
    f.local_get(KIND).i32_const(5).i32_eq().if_()  # '[...]'
    f.i32_const(0).local_set(OK)
    f.local_get(CSTART).local_set(CP)
    f.block().loop()  # c_block (1), c_loop (0)
    f.local_get(CP).local_get(CEND).i32_ge_s().br_if(1)
    f.local_get(CP).i32_load8_u().i32_const(92).i32_eq()
    f.local_get(CP).i32_const(1).i32_add().local_get(CEND).i32_lt_s().i32_and().if_()
    _emit_decode_pat_escape(f, CP, CEND, IS_U, True, CKIND, CLO, CLEN, T1, T2, T3, T4)
    f.else_()
    f.i32_const(0).local_set(CKIND)
    _emit_decode_utf8(f, CP, CEND, IS_U, CLO, CLEN, T1, T2, T3)
    f.end()
    f.local_get(CP).local_get(CLEN).i32_add().local_set(CP)

    # Shorthand escape inside [...] (\d/\D/\w/\W/\s/\S)
    f.local_get(CKIND).if_()  # 0=if, 1=c_loop, 2=c_block
    _emit_match_char_class_escape(f, CKIND, TC, TCLO, OK)
    f.local_get(OK).br_if(2)  # break c_block
    f.br(1)                   # continue c_loop
    f.end()

    # Range check CLO-CHI if CP+1 < CEND and mem[CP] == '-'
    f.local_get(CP).i32_const(1).i32_add().local_get(CEND).i32_lt_s().if_()  # depth 1 from inner if
    f.local_get(CP).i32_load8_u().i32_const(45).i32_eq().if_()               # 0=if-, 1=if<, 2=c_loop, 3=c_block
    f.local_get(CP).i32_const(1).i32_add().local_set(CP)
    f.local_get(CP).i32_load8_u().i32_const(92).i32_eq()
    f.local_get(CP).i32_const(1).i32_add().local_get(CEND).i32_lt_s().i32_and().if_()
    _emit_decode_pat_escape(f, CP, CEND, IS_U, True, CKIND, CHI, CLEN, T1, T2, T3, T4)
    f.else_()
    _emit_decode_utf8(f, CP, CEND, IS_U, CHI, CLEN, T1, T2, T3)
    f.end()
    f.local_get(CP).local_get(CLEN).i32_add().local_set(CP)
    _emit_in_range_ci(f, TC, TCLO, CLO, CHI, ICASE, IS_U, OK)
    f.local_get(OK).br_if(3)  # break c_block
    f.br(2)                   # continue c_loop
    f.end().end()

    # Single codepoint check
    _emit_canonicalize(f, CLO, ICASE, IS_U, fn_ascii_lower)
    f.local_get(TCLO).local_get(CLO).i32_eq().if_()  # 0=if, 1=c_loop, 2=c_block
    f.i32_const(1).local_set(OK)
    f.br(2)  # break c_block
    f.end()
    f.br(0)  # continue c_loop
    f.end().end()  # end c_loop, c_block
    f.local_get(OK).local_get(CNEG).i32_xor().local_set(OK)
    f.else_()
    # Shorthand escape atom: \d(2), \D(6), \w(3), \W(7), \s(4), \S(8)
    _emit_match_char_class_escape(f, KIND, TC, TCLO, OK)
    f.end().end().end()

    f.local_get(OK).i32_eqz().if_().i32_const(0).ret().end()
    f.local_get(TP).local_get(TSTEP).i32_add().local_set(TP)
    f.local_get(QCNT).i32_const(1).i32_add().local_set(QCNT)
    f.br(0)  # continue q_loop
    f.end().end()  # end q_loop, q_block

    f.local_get(RPAT).local_set(PP)
    f.br(0)  # continue outer_loop
    f.end().end()  # end outer_loop, outer_block
    f.i32_const(0)
    return f


def build_stdlib_regex_alt_search(fn_match_here_flags: int = 0) -> WasmFunc:
    """stdlib_regex_alt_search(pat_str_id: i32, txt_str_id: i32, flags: i32) -> i32:
    Splits pattern on top-level unescaped '|' outside '[...]' character classes,
    trying each branch left-to-right (supporting '^' start anchor with /m multiline
    and '$' end anchor per branch, plus /u UTF-8/WTF-8 codepoint stepping).
    Returns 0-based byte offset of first match, or -1 if no branch matches.
    """
    names = (
        "PAT", "TXT", "FLAGS",
        "PP", "PE", "TP", "TE", "TP0", "BSTART", "BEND", "IN_CLASS", "CH",
        "IS_M", "IS_U", "CP", "STEP", "T1", "T2", "T3",
    )
    f = WasmFunc([I32, I32, I32], [I32], [(len(names) - 3, I32)])
    (
        PAT, TXT, FLAGS,
        PP, PE, TP, TE, TP0, BSTART, BEND, IN_CLASS, CH,
        IS_M, IS_U, CP, STEP, T1, T2, T3,
    ) = range(len(names))

    f.local_get(FLAGS).i32_const(REGEX_FLAG_M).i32_and().i32_const(0).i32_ne().local_set(IS_M)
    f.local_get(FLAGS).i32_const(REGEX_FLAG_U).i32_and().i32_const(0).i32_ne().local_set(IS_U)

    # Load pattern [PP, PE) and text [TP0, TE)
    f.i32_const(STR_OFF_BASE).local_get(PAT).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add().local_set(PP)
    f.local_get(PP).i32_const(STR_LEN_BASE).local_get(PAT).i32_const(2).i32_shl().i32_add().i32_load().i32_add().local_set(PE)
    f.i32_const(STR_OFF_BASE).local_get(TXT).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add().local_tee(TP0).local_set(TP)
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
    # Under /m (multiline): also try matching right after each LineTerminator
    f.local_get(IS_M).if_()
    f.local_get(TP0).local_set(TP)
    f.block().loop()
    f.local_get(TP).local_get(TE).i32_ge_s().br_if(1)
    _emit_decode_utf8(f, TP, TE, IS_U, CP, STEP, T1, T2, T3)
    f.local_get(TP).local_get(STEP).i32_add().local_set(TP)
    _emit_is_lineterm_cp(f, CP)
    f.if_()
    f.local_get(BSTART).i32_const(1).i32_add().local_get(BEND)
    f.local_get(TP).local_get(TE).local_get(FLAGS).call(fn_match_here_flags).if_()
    f.local_get(TP).local_get(TP0).i32_sub().ret()
    f.end()
    f.end()
    f.br(0)
    f.end().end()
    f.end()
    f.else_()
    # Unanchored branch: try every codepoint position TP in [TP0, TE]
    f.local_get(TP0).local_set(TP)
    f.block().loop()
    f.local_get(BSTART).local_get(BEND).local_get(TP).local_get(TE).local_get(FLAGS).call(fn_match_here_flags).if_()
    f.local_get(TP).local_get(TP0).i32_sub().ret()
    f.end()
    f.local_get(TP).local_get(TE).i32_ge_s().br_if(1)
    _emit_decode_utf8(f, TP, TE, IS_U, CP, STEP, T1, T2, T3)
    f.local_get(TP).local_get(STEP).i32_add().local_set(TP)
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


def build_stdlib_regex_parse_flags() -> WasmFunc:
    """stdlib_regex_parse_flags(ptr: i32, end: i32) -> i32:
    Scans ASCII regex flag characters in linear memory `[ptr, end)` and
    returns their bitmask (REGEX_FLAG_I | G | M | S | U | Y).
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
    f.else_()
    f.local_get(CH).i32_const(117).i32_eq().if_()  # 'u'
    f.local_get(FLAGS).i32_const(REGEX_FLAG_U).i32_or().local_set(FLAGS)
    f.else_()
    f.local_get(CH).i32_const(121).i32_eq().if_()  # 'y'
    f.local_get(FLAGS).i32_const(REGEX_FLAG_Y).i32_or().local_set(FLAGS)
    f.end().end().end().end().end().end()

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

# Scratch buffer for pattern + '$' (matches build_stdlib_regex_exec convention)
_REGEX_SCRATCH = 0x0500


def build_stdlib_str_replace_re(
    fn_match_here_flags: int = FN_STDLIB_REGEX_HERE_FLAGS,
    fn_split_flags: int = FN_STDLIB_REGEX_SPLIT_FLAGS,
) -> WasmFunc:
    """stdlib_str_replace_re(str_id: i32, pat_str_id: i32, rep_str_id: i32) -> i32:
    RegExp-powered String.prototype.replace(re, replacement).
    Supports /g, /i, /m, /s, /u flags via STR_REGEX_FLAGS sidecar.
    Returns the new str_id (or str_id unchanged if no match).
    """
    names = (
        "STR", "PAT", "REP",
        "FLAGS", "IS_G", "IS_M", "IS_U", "PP", "PE", "TP", "TE", "RP", "RE",
        "ANCHORED", "SCR_END", "POS", "ENDP", "OUT_OFF", "OUT_LEN",
        "MATCHED", "I", "NID", "PLEN", "CAN_TRY", "CP", "STEP", "T1", "T2", "T3",
    )
    f = WasmFunc([I32, I32, I32], [I32], [(len(names) - 3, I32)])
    (
        STR, PAT, REP,
        FLAGS, IS_G, IS_M, IS_U, PP, PE, TP, TE, RP, RE,
        ANCHORED, SCR_END, POS, ENDP, OUT_OFF, OUT_LEN,
        MATCHED, I, NID, PLEN, CAN_TRY, CP, STEP, T1, T2, T3,
    ) = range(len(names))

    # flags = stdlib_regex_split_flags(pat_str_id)
    f.local_get(PAT).call(fn_split_flags).local_set(FLAGS)
    f.local_get(FLAGS).i32_const(REGEX_FLAG_G).i32_and().i32_const(0).i32_ne().local_set(IS_G)
    f.local_get(FLAGS).i32_const(REGEX_FLAG_M).i32_and().i32_const(0).i32_ne().local_set(IS_M)
    f.local_get(FLAGS).i32_const(REGEX_FLAG_U).i32_and().i32_const(0).i32_ne().local_set(IS_U)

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

    # Copy pattern [PP, PE) to scratch buffer _REGEX_SCRATCH, appending '$' if not already ending in unescaped '$'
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
    f.local_get(PLEN).i32_eqz().if_()
    f.local_get(SCR_END).i32_const(36).i32_store8()
    f.local_get(SCR_END).i32_const(1).i32_add().local_set(SCR_END)
    f.else_()
    f.local_get(PE).i32_const(1).i32_sub().i32_load8_u().i32_const(36).i32_ne()
    f.local_get(PLEN).i32_const(2).i32_ge_s()
    f.local_get(PE).i32_const(2).i32_sub().i32_load8_u().i32_const(92).i32_eq().i32_and().i32_or().if_()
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

    # Check if anchor allows trying at POS
    f.local_get(ANCHORED).i32_eqz().if_()
    f.i32_const(1).local_set(CAN_TRY)
    f.else_()
    f.local_get(IS_M).if_()
    _emit_is_after_lineterm(f, POS, TP, CAN_TRY, T1)
    f.else_()
    f.local_get(POS).local_get(TP).i32_eq().local_set(CAN_TRY)
    f.end().end()

    f.local_get(CAN_TRY).if_()
    f.local_get(PP).local_get(PE).local_get(POS).local_get(TE).local_get(FLAGS).call(fn_match_here_flags).if_()
    # Greedy longest match: scan ENDP from TE down to POS (clear REGEX_FLAG_M for synthetic '$')
    f.local_get(TE).local_set(ENDP)
    f.block().loop()
    f.local_get(ENDP).local_get(POS).i32_le_s().br_if(1)
    f.i32_const(_REGEX_SCRATCH).local_get(SCR_END).local_get(POS).local_get(ENDP)
    f.local_get(FLAGS).i32_const(-5).i32_and().call(fn_match_here_flags).br_if(1)
    _emit_step_back_endp(f, ENDP, POS, TE, IS_U, T1)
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

    # If not global (or non-multiline anchored): copy remaining tail [ENDP, TE) and exit loop
    f.local_get(IS_G).i32_eqz()
    f.local_get(ANCHORED).local_get(IS_M).i32_eqz().i32_and().i32_or().if_()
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

    # Global mode: advance POS past match (or emit 1 codepoint on zero-length match)
    f.local_get(ENDP).local_get(POS).i32_gt_s().if_()
    f.local_get(ENDP).local_set(POS)
    f.br(3)  # continue main scan loop
    f.else_()
    f.local_get(POS).local_get(TE).i32_ge_s().br_if(4)  # end of text -> exit main scan block
    _emit_decode_utf8(f, POS, TE, IS_U, CP, STEP, T1, T2, T3)
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(STEP).i32_ge_s().br_if(1)
    f.i32_const(STR_DATA_BASE).local_get(OUT_OFF).i32_add().local_get(OUT_LEN).i32_add()
    f.local_get(POS).local_get(I).i32_add().i32_load8_u().i32_store8()
    f.local_get(OUT_LEN).i32_const(1).i32_add().local_set(OUT_LEN)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.local_get(POS).local_get(STEP).i32_add().local_set(POS)
    f.br(3)  # continue main scan loop
    f.end()
    f.end()
    f.end()

    # No match at POS: if POS >= TE exit, else copy 1 codepoint and advance
    f.local_get(POS).local_get(TE).i32_ge_s().br_if(1)
    _emit_decode_utf8(f, POS, TE, IS_U, CP, STEP, T1, T2, T3)
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(STEP).i32_ge_s().br_if(1)
    f.i32_const(STR_DATA_BASE).local_get(OUT_OFF).i32_add().local_get(OUT_LEN).i32_add()
    f.local_get(POS).local_get(I).i32_add().i32_load8_u().i32_store8()
    f.local_get(OUT_LEN).i32_const(1).i32_add().local_set(OUT_LEN)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.local_get(POS).local_get(STEP).i32_add().local_set(POS)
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


def build_stdlib_regex_match_all(
    fn_match_here_flags: int = FN_STDLIB_REGEX_HERE_FLAGS,
    fn_split_flags: int = FN_STDLIB_REGEX_SPLIT_FLAGS,
) -> WasmFunc:
    """stdlib_regex_match_all(txt_str_id: i32, pat_str_id: i32) -> i32:
    RegExp-powered String.prototype.match(/pat/gi) and RegExp.prototype.exec(str).
    Supports /g, /i, /m, /s, /u flags via STR_REGEX_FLAGS sidecar, including
    codepoint-aligned stepping so inverted Unicode classes never split multi-byte chars.
    """
    names = (
        "TXT", "PAT",
        "FLAGS", "IS_G", "IS_M", "IS_U", "PP", "PE", "TP", "TE", "MAXP", "ANCHORED",
        "PLEN", "SCR_END", "POS", "ENDP", "SUB", "EOFF", "CNT", "IDX",
        "CAN_TRY", "CP", "STEP", "T1", "T2", "T3",
    )
    f = WasmFunc([I32, I32], [I32], [(len(names) - 2, I32)])
    (
        TXT, PAT,
        FLAGS, IS_G, IS_M, IS_U, PP, PE, TP, TE, MAXP, ANCHORED,
        PLEN, SCR_END, POS, ENDP, SUB, EOFF, CNT, IDX,
        CAN_TRY, CP, STEP, T1, T2, T3,
    ) = range(len(names))

    # flags = fn_split_flags(pat_str_id)
    f.local_get(PAT).call(fn_split_flags).local_set(FLAGS)
    f.local_get(FLAGS).i32_const(REGEX_FLAG_G).i32_and().i32_const(0).i32_ne().local_set(IS_G)
    f.local_get(FLAGS).i32_const(REGEX_FLAG_M).i32_and().i32_const(0).i32_ne().local_set(IS_M)
    f.local_get(FLAGS).i32_const(REGEX_FLAG_U).i32_and().i32_const(0).i32_ne().local_set(IS_U)

    # Load pattern [PP, PE) and text [TP, TE) absolute memory pointers
    f.i32_const(STR_OFF_BASE).local_get(PAT).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add().local_set(PP)
    f.local_get(PP).i32_const(STR_LEN_BASE).local_get(PAT).i32_const(2).i32_shl().i32_add().i32_load().i32_add().local_set(PE)
    f.i32_const(STR_OFF_BASE).local_get(TXT).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add().local_set(TP)
    f.local_get(TP).i32_const(STR_LEN_BASE).local_get(TXT).i32_const(2).i32_shl().i32_add().i32_load().i32_add().local_set(TE)

    # Default search range: POS in [TP, TE] inclusive
    f.local_get(TE).local_set(MAXP)
    f.i32_const(0).local_set(ANCHORED)

    # Handle '^' start anchor: advance PP by 1; restrict MAXP to TP unless /m
    f.local_get(PP).local_get(PE).i32_lt_s().if_()
    f.local_get(PP).i32_load8_u().i32_const(94).i32_eq().if_()
    f.local_get(PP).i32_const(1).i32_add().local_set(PP)
    f.i32_const(1).local_set(ANCHORED)
    f.local_get(IS_M).i32_eqz().if_()
    f.local_get(TP).local_set(MAXP)
    f.end()
    f.end().end()

    # Copy pattern [PP, PE) to scratch buffer _REGEX_SCRATCH, appending '$' if not already ending in unescaped '$'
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
    f.local_get(PE).i32_const(1).i32_sub().i32_load8_u().i32_const(36).i32_ne()
    f.local_get(PLEN).i32_const(2).i32_ge_s()
    f.local_get(PE).i32_const(2).i32_sub().i32_load8_u().i32_const(92).i32_eq().i32_and().i32_or().if_()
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

    # Check if anchor allows trying at POS
    f.local_get(ANCHORED).i32_eqz().if_()
    f.i32_const(1).local_set(CAN_TRY)
    f.else_()
    f.local_get(IS_M).if_()
    _emit_is_after_lineterm(f, POS, TP, CAN_TRY, T1)
    f.else_()
    f.local_get(POS).local_get(TP).i32_eq().local_set(CAN_TRY)
    f.end().end()

    f.local_get(CAN_TRY).if_()
    # Check if pattern matches at POS within [POS, TE)
    f.local_get(PP).local_get(PE).local_get(POS).local_get(TE).local_get(FLAGS).call(fn_match_here_flags).if_()
    # Greedy longest match: scan ENDP from TE down to POS (clear REGEX_FLAG_M for synthetic '$')
    f.local_get(TE).local_set(ENDP)
    f.block().loop()
    f.local_get(ENDP).local_get(POS).i32_le_s().br_if(1)
    f.i32_const(_REGEX_SCRATCH).local_get(SCR_END).local_get(POS).local_get(ENDP)
    f.local_get(FLAGS).i32_const(-5).i32_and().call(fn_match_here_flags).br_if(1)
    _emit_step_back_endp(f, ENDP, POS, TE, IS_U, T1)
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

    # If not global (or non-multiline anchored), stop after first match
    # depths: 0=if(match), 1=if(CAN_TRY), 2=main_loop, 3=main_block
    f.local_get(IS_G).i32_eqz()
    f.local_get(ANCHORED).local_get(IS_M).i32_eqz().i32_and().i32_or().br_if(3)

    # Global mode: advance POS past match (or +1 codepoint on zero-length match)
    f.local_get(ENDP).local_get(POS).i32_gt_s().if_()
    f.local_get(ENDP).local_set(POS)
    f.br(3)  # continue main_loop (0=if, 1=if(match), 2=if(CAN_TRY), 3=main_loop)
    f.else_()
    f.local_get(POS).local_get(TE).i32_ge_s().br_if(4)  # exit main_block
    _emit_decode_utf8(f, POS, TE, IS_U, CP, STEP, T1, T2, T3)
    f.local_get(POS).local_get(STEP).i32_add().local_set(POS)
    f.br(3)  # continue main_loop
    f.end()
    f.end()
    f.end()

    # No match at POS: exit if POS >= TE, else advance POS by 1 codepoint
    f.local_get(POS).local_get(TE).i32_ge_s().br_if(1)
    _emit_decode_utf8(f, POS, TE, IS_U, CP, STEP, T1, T2, T3)
    f.local_get(POS).local_get(STEP).i32_add().local_set(POS)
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


def build_stdlib_str_split_re(
    fn_match_here_flags: int = FN_STDLIB_REGEX_HERE_FLAGS,
    fn_split_flags: int = FN_STDLIB_REGEX_SPLIT_FLAGS,
) -> WasmFunc:
    """stdlib_str_split_re(txt_str_id: i32, pat_str_id: i32) -> i32:
    RegExp-powered String.prototype.split(/pat/imsu).
    """
    names = (
        "TXT", "PAT",
        "FLAGS", "IS_M", "IS_U", "LAST_END", "PP", "PE", "TP", "TE", "MAXP", "ANCHORED",
        "PLEN", "SCR_END", "POS", "ENDP", "SUB", "EOFF", "CNT", "IDX",
        "CAN_TRY", "CP", "STEP", "T1", "T2", "T3",
    )
    f = WasmFunc([I32, I32], [I32], [(len(names) - 2, I32)])
    (
        TXT, PAT,
        FLAGS, IS_M, IS_U, LAST_END, PP, PE, TP, TE, MAXP, ANCHORED,
        PLEN, SCR_END, POS, ENDP, SUB, EOFF, CNT, IDX,
        CAN_TRY, CP, STEP, T1, T2, T3,
    ) = range(len(names))

    # flags = fn_split_flags(pat_str_id)
    f.local_get(PAT).call(fn_split_flags).local_set(FLAGS)
    f.local_get(FLAGS).i32_const(REGEX_FLAG_M).i32_and().i32_const(0).i32_ne().local_set(IS_M)
    f.local_get(FLAGS).i32_const(REGEX_FLAG_U).i32_and().i32_const(0).i32_ne().local_set(IS_U)

    # Load pattern [PP, PE) and text [TP, TE) absolute memory pointers
    f.i32_const(STR_OFF_BASE).local_get(PAT).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add().local_set(PP)
    f.local_get(PP).i32_const(STR_LEN_BASE).local_get(PAT).i32_const(2).i32_shl().i32_add().i32_load().i32_add().local_set(PE)
    f.i32_const(STR_OFF_BASE).local_get(TXT).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add().local_set(TP)
    f.local_get(TP).i32_const(STR_LEN_BASE).local_get(TXT).i32_const(2).i32_shl().i32_add().i32_load().i32_add().local_set(TE)

    # Default search range: POS in [TP, TE] inclusive
    f.local_get(TE).local_set(MAXP)
    f.i32_const(0).local_set(ANCHORED)

    # Handle '^' start anchor
    f.local_get(PP).local_get(PE).i32_lt_s().if_()
    f.local_get(PP).i32_load8_u().i32_const(94).i32_eq().if_()
    f.local_get(PP).i32_const(1).i32_add().local_set(PP)
    f.i32_const(1).local_set(ANCHORED)
    f.local_get(IS_M).i32_eqz().if_()
    f.local_get(TP).local_set(MAXP)
    f.end()
    f.end().end()

    # Copy pattern [PP, PE) to scratch buffer _REGEX_SCRATCH, appending '$' if not already ending in unescaped '$'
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
    f.local_get(PE).i32_const(1).i32_sub().i32_load8_u().i32_const(36).i32_ne()
    f.local_get(PLEN).i32_const(2).i32_ge_s()
    f.local_get(PE).i32_const(2).i32_sub().i32_load8_u().i32_const(92).i32_eq().i32_and().i32_or().if_()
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

    # Check if anchor allows trying at POS
    f.local_get(ANCHORED).i32_eqz().if_()
    f.i32_const(1).local_set(CAN_TRY)
    f.else_()
    f.local_get(IS_M).if_()
    _emit_is_after_lineterm(f, POS, TP, CAN_TRY, T1)
    f.else_()
    f.local_get(POS).local_get(TP).i32_eq().local_set(CAN_TRY)
    f.end().end()

    f.local_get(CAN_TRY).if_()
    # Check if pattern matches at POS within [POS, TE)
    f.local_get(PP).local_get(PE).local_get(POS).local_get(TE).local_get(FLAGS).call(fn_match_here_flags).if_()
    # Greedy longest match: scan ENDP from TE down to POS (clear REGEX_FLAG_M for synthetic '$')
    f.local_get(TE).local_set(ENDP)
    f.block().loop()
    f.local_get(ENDP).local_get(POS).i32_le_s().br_if(1)
    f.i32_const(_REGEX_SCRATCH).local_get(SCR_END).local_get(POS).local_get(ENDP)
    f.local_get(FLAGS).i32_const(-5).i32_and().call(fn_match_here_flags).br_if(1)
    _emit_step_back_endp(f, ENDP, POS, TE, IS_U, T1)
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

    # If non-multiline anchored ('^'), stop after first match
    # depths: 0=if(match), 1=if(CAN_TRY), 2=main_loop, 3=main_block
    f.local_get(ANCHORED).local_get(IS_M).i32_eqz().i32_and().br_if(3)

    # Advance POS past match (or +1 codepoint on zero-length match)
    f.local_get(ENDP).local_get(POS).i32_gt_s().if_()
    f.local_get(ENDP).local_set(POS)
    f.br(3)  # continue main_loop
    f.else_()
    f.local_get(POS).local_get(TE).i32_ge_s().br_if(4)  # exit main_block
    _emit_decode_utf8(f, POS, TE, IS_U, CP, STEP, T1, T2, T3)
    f.local_get(POS).local_get(STEP).i32_add().local_set(POS)
    f.br(3)  # continue main_loop
    f.end()
    f.end()
    f.end()

    # No match at POS: exit if POS >= TE, else advance POS by 1 codepoint
    f.local_get(POS).local_get(TE).i32_ge_s().br_if(1)
    _emit_decode_utf8(f, POS, TE, IS_U, CP, STEP, T1, T2, T3)
    f.local_get(POS).local_get(STEP).i32_add().local_set(POS)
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
      - 'u' (117) if flags & REGEX_FLAG_U (16)
      - 'y' (121) if flags & REGEX_FLAG_Y (32)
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
        (REGEX_FLAG_U, ord("u")),  # 16, 117
        (REGEX_FLAG_Y, ord("y")),  # 32, 121
    ):
        f.local_get(FLAGS).i32_const(mask).i32_and().if_()
        f.i32_const(ERR_SCRATCH).local_get(OUT_LEN).i32_add()
        f.i32_const(ch).i32_store8()
        f.local_get(OUT_LEN).i32_const(1).i32_add().local_set(OUT_LEN)
        f.end()

    f.i32_const(ERR_SCRATCH).local_get(OUT_LEN).call(FN_STR_ALLOC)
    return f
