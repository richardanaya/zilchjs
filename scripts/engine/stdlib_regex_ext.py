"""Extended RegExp support: ASCII case-folding leaf, `i` (case-insensitive) flag, and `|` alternation.

Standalone module — wire into layout.py and the WASM module builder by assigning function indices:
  - FN_LEAF_ASCII_LOWER         -> build_leaf_ascii_lower()
  - FN_STDLIB_REGEX_HERE_FLAGS  -> build_stdlib_regex_match_here_flags(FN_STDLIB_REGEX_HERE_FLAGS, FN_LEAF_ASCII_LOWER)
  - FN_STDLIB_REGEX_ALT_SEARCH  -> build_stdlib_regex_alt_search(FN_STDLIB_REGEX_HERE_FLAGS)
  - FN_STDLIB_REGEX_ALT_TEST    -> build_stdlib_regex_alt_test(FN_STDLIB_REGEX_ALT_SEARCH)
"""

from .wasm_emit import WasmFunc, I32
from .layout import *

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
