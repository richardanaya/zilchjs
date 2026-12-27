from .wasm_emit import WasmFunc, I32
from .layout import (
    STR_OFF_BASE,
    STR_LEN_BASE,
    STR_DATA_BASE,
    ST_STR_COUNT,
    ST_STR_PTR,
    FN_STDLIB_REGEX_HERE_FLAGS,
    FN_STDLIB_REGEX_SPLIT_FLAGS,
)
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
