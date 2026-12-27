from .wasm_emit import WasmFunc, I32, F64
from .layout import *

# --- from stdlib_str_replace_all.py ---
# Max bytes in STR_DATA_BASE before PROM_TAG_BASE (0x17E00 - 0x11000 = 28160)
STR_DATA_CAP = 0x17E00 - STR_DATA_BASE


def build_stdlib_str_replace_all() -> WasmFunc:
    """stdlib_str_replace_all(str_idx: i32, search_idx: i32, rep_idx: i32) -> i32:
    Replaces all non-overlapping occurrences of search_idx in str_idx with rep_idx.
    """
    # params: 0=hay, 1=frm, 2=to
    # locals: 3=ho, 4=hl, 5=fo, 6=fl, 7=too, 8=tol, 9=i, 10=j, 11=nid, 12=ptr, 13=out, 14=max_out
    f = WasmFunc([I32, I32, I32], [I32], [(12, I32)])
    HAY, FRM, TO, HO, HL, FO, FL, TOO, TOL, I, J, NID, PTR, OUT, MAX_OUT = range(15)

    f.i32_const(STR_OFF_BASE).local_get(HAY).i32_const(2).i32_shl().i32_add().i32_load().local_set(HO)
    f.i32_const(STR_LEN_BASE).local_get(HAY).i32_const(2).i32_shl().i32_add().i32_load().local_set(HL)
    f.i32_const(STR_OFF_BASE).local_get(FRM).i32_const(2).i32_shl().i32_add().i32_load().local_set(FO)
    f.i32_const(STR_LEN_BASE).local_get(FRM).i32_const(2).i32_shl().i32_add().i32_load().local_set(FL)

    # Fast-path: empty search string or search longer than haystack
    f.local_get(FL).i32_const(0).i32_le_s().local_get(FL).local_get(HL).i32_gt_s().i32_or().if_()
    f.local_get(HAY).ret()
    f.end()

    f.i32_const(STR_OFF_BASE).local_get(TO).i32_const(2).i32_shl().i32_add().i32_load().local_set(TOO)
    f.i32_const(STR_LEN_BASE).local_get(TO).i32_const(2).i32_shl().i32_add().i32_load().local_set(TOL)

    f.i32_const(ST_STR_COUNT).i32_load().local_set(NID)
    f.i32_const(ST_STR_PTR).i32_load().local_set(PTR)
    f.i32_const(STR_DATA_CAP).local_get(PTR).i32_sub().local_set(MAX_OUT)

    f.i32_const(0).local_set(I)
    f.i32_const(0).local_set(OUT)

    # Main scan loop: while I < HL
    f.block().loop()
    f.local_get(I).local_get(HL).i32_ge_s().br_if(1)

    # Check for match at I if I + FL <= HL
    f.local_get(I).local_get(FL).i32_add().local_get(HL).i32_le_s().if_()
    f.i32_const(0).local_set(J)
    f.block().loop()
    f.local_get(J).local_get(FL).i32_ge_s().br_if(1)
    f.i32_const(STR_DATA_BASE).local_get(HO).i32_add().local_get(I).i32_add().local_get(J).i32_add().i32_load8_u()
    f.i32_const(STR_DATA_BASE).local_get(FO).i32_add().local_get(J).i32_add().i32_load8_u()
    f.i32_ne().br_if(1)
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(0)
    f.end().end()

    # If J == FL, emit replacement bytes and advance I by FL
    f.local_get(J).local_get(FL).i32_eq().if_()
    f.i32_const(0).local_set(J)
    f.block().loop()
    f.local_get(J).local_get(TOL).i32_ge_s().br_if(1)
    f.local_get(OUT).local_get(MAX_OUT).i32_lt_s().if_()
    f.i32_const(STR_DATA_BASE).local_get(PTR).i32_add().local_get(OUT).i32_add()
    f.i32_const(STR_DATA_BASE).local_get(TOO).i32_add().local_get(J).i32_add().i32_load8_u().i32_store8()
    f.local_get(OUT).i32_const(1).i32_add().local_set(OUT)
    f.end()
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(0)
    f.end().end()
    f.local_get(I).local_get(FL).i32_add().local_set(I)
    f.br(2)
    f.end()
    f.end()

    # No match at I: copy single byte and advance I by 1
    f.local_get(OUT).local_get(MAX_OUT).i32_lt_s().if_()
    f.i32_const(STR_DATA_BASE).local_get(PTR).i32_add().local_get(OUT).i32_add()
    f.i32_const(STR_DATA_BASE).local_get(HO).i32_add().local_get(I).i32_add().i32_load8_u().i32_store8()
    f.local_get(OUT).i32_const(1).i32_add().local_set(OUT)
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # Commit new string entry
    f.i32_const(STR_OFF_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(PTR).i32_store()
    f.i32_const(STR_LEN_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(OUT).i32_store()
    f.i32_const(ST_STR_PTR).local_get(PTR).local_get(OUT).i32_add().i32_store()
    f.i32_const(ST_STR_COUNT).local_get(NID).i32_const(1).i32_add().i32_store()
    f.local_get(NID)
    return f


# --- from stdlib_str_extra2.py ---
# ============================================================
# DOD Number Formatting Stdlib Helpers (toString(radix), toFixed)
# ============================================================

SCRATCH_BUF = 0x0500
SCRATCH_REV = 0x0580


def build_stdlib_num_to_radix() -> WasmFunc:
    """stdlib_num_to_radix(val: f64, radix: i32) -> i32 (str_id)"""
    # params: 0=val(f64), 1=radix(i32)
    # locals: 2=n, 3=neg, 4=pos, 5=dig, 6=len, 7=i
    f = WasmFunc([F64, I32], [I32], [(6, I32)])
    VAL, RADIX, N, NEG, POS, DIG, LEN, I = range(8)

    # Clamp/default radix to 10 if outside 2..36
    f.local_get(RADIX).i32_const(2).i32_lt_s()
    f.local_get(RADIX).i32_const(36).i32_gt_s().i32_or().if_()
    f.i32_const(10).local_set(RADIX)
    f.end()

    # Convert val to i32 and handle sign
    f.i32_const(0).local_set(NEG)
    f.local_get(VAL).i32_trunc_f64_s().local_tee(N).i32_const(0).i32_lt_s().if_()
    f.i32_const(1).local_set(NEG)
    f.i32_const(0).local_get(N).i32_sub().local_set(N)
    f.end()

    # Format digits backwards from SCRATCH_REV
    f.i32_const(SCRATCH_REV).local_set(POS)
    f.local_get(N).i32_eqz().if_()
    f.local_get(POS).i32_const(1).i32_sub().local_tee(POS).i32_const(48).i32_store8()
    f.else_()
    f.block().loop()
    f.local_get(N).i32_eqz().br_if(1)
    f.local_get(N).local_get(RADIX).i32_rem_s().local_set(DIG)
    f.local_get(N).local_get(RADIX).op(0x6D).local_set(N)
    f.local_get(POS).i32_const(1).i32_sub().local_tee(POS)
    f.local_get(DIG).i32_const(10).i32_lt_s().if_(I32)
    f.local_get(DIG).i32_const(48).i32_add()
    f.else_()
    f.local_get(DIG).i32_const(87).i32_add()
    f.end()
    f.i32_store8()
    f.br(0)
    f.end().end()
    f.end()

    # Prepend '-' if negative
    f.local_get(NEG).if_()
    f.local_get(POS).i32_const(1).i32_sub().local_tee(POS).i32_const(45).i32_store8()
    f.end()

    # Copy to SCRATCH_BUF (0x0500)
    f.i32_const(SCRATCH_REV).local_get(POS).i32_sub().local_set(LEN)
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)
    f.i32_const(SCRATCH_BUF).local_get(I).i32_add()
    f.local_get(POS).local_get(I).i32_add().i32_load8_u().i32_store8()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.i32_const(SCRATCH_BUF).local_get(LEN).call(FN_STR_ALLOC)
    return f


def build_stdlib_num_to_fixed() -> WasmFunc:
    """stdlib_num_to_fixed(val: f64, digits: i32) -> i32 (str_id)"""
    # params: 0=val(f64), 1=digits(i32)
    # locals: 2=neg, 3=len, 4=ipart, 5=pos, 6=i, 7=d (i32); 8=scale, 9=frac (f64)
    f = WasmFunc([F64, I32], [I32], [(6, I32), (2, F64)])
    VAL, DIGITS, NEG, LEN, IPART, POS, I, D, SCALE, FRAC = range(10)

    # Clamp digits to 0..10
    f.local_get(DIGITS).i32_const(0).i32_lt_s().if_()
    f.i32_const(0).local_set(DIGITS)
    f.end()
    f.local_get(DIGITS).i32_const(10).i32_gt_s().if_()
    f.i32_const(10).local_set(DIGITS)
    f.end()

    # Handle negative val
    f.i32_const(0).local_set(NEG)
    f.local_get(VAL).f64_const(0.0).f64_lt().if_()
    f.i32_const(1).local_set(NEG)
    f.local_get(VAL).f64_abs().local_set(VAL)
    f.end()

    # Compute scale = 10^digits
    f.f64_const(1.0).local_set(SCALE)
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(DIGITS).i32_ge_s().br_if(1)
    f.local_get(SCALE).f64_const(10.0).f64_mul().local_set(SCALE)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # Round val at digits decimal places: val = val + 0.5 / scale
    f.local_get(VAL).f64_const(0.5).local_get(SCALE).f64_div().f64_add().local_set(VAL)

    # Extract integer part and fractional part
    f.local_get(VAL).f64_floor().i32_trunc_f64_s().local_set(IPART)
    f.local_get(VAL).local_get(VAL).f64_floor().f64_sub().local_set(FRAC)

    # Write into SCRATCH_BUF (0x0500)
    f.i32_const(0).local_set(LEN)
    f.local_get(NEG).if_()
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add().i32_const(45).i32_store8()
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)
    f.end()

    # Format integer part backwards into SCRATCH_REV
    f.i32_const(SCRATCH_REV).local_set(POS)
    f.local_get(IPART).i32_eqz().if_()
    f.local_get(POS).i32_const(1).i32_sub().local_tee(POS).i32_const(48).i32_store8()
    f.else_()
    f.block().loop()
    f.local_get(IPART).i32_eqz().br_if(1)
    f.local_get(POS).i32_const(1).i32_sub().local_tee(POS)
    f.local_get(IPART).i32_const(10).i32_rem_s().i32_const(48).i32_add().i32_store8()
    f.local_get(IPART).i32_const(10).op(0x6D).local_set(IPART)
    f.br(0)
    f.end().end()
    f.end()

    # Copy integer digits to SCRATCH_BUF + LEN
    f.local_get(POS).local_set(I)
    f.block().loop()
    f.local_get(I).i32_const(SCRATCH_REV).i32_ge_s().br_if(1)
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add()
    f.local_get(I).i32_load8_u().i32_store8()
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # Fractional part if digits > 0
    f.local_get(DIGITS).i32_const(0).i32_gt_s().if_()
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add().i32_const(46).i32_store8()
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(DIGITS).i32_ge_s().br_if(1)
    f.local_get(FRAC).f64_const(10.0).f64_mul().local_set(FRAC)
    f.local_get(FRAC).f64_floor().i32_trunc_f64_s().local_set(D)
    f.local_get(D).i32_const(9).i32_gt_s().if_()
    f.i32_const(9).local_set(D)
    f.end()
    f.local_get(D).i32_const(0).i32_lt_s().if_()
    f.i32_const(0).local_set(D)
    f.end()
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add()
    f.local_get(D).i32_const(48).i32_add().i32_store8()
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)
    f.local_get(FRAC).local_get(D).f64_convert_i32_s().f64_sub().local_set(FRAC)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.end()

    f.i32_const(SCRATCH_BUF).local_get(LEN).call(FN_STR_ALLOC)
    return f


# --- from stdlib_str_extra3.py ---
SCRATCH_CP = 0x0500


def build_stdlib_str_from_codepoint() -> WasmFunc:
    """stdlib_str_from_codepoint(cp: i32) -> i32: UTF-8 encode code point at 0x0500 and allocate string."""
    # params: 0=cp; locals: 1=nbytes
    f = WasmFunc([I32], [I32], [(1, I32)])
    CP, NBYTES = 0, 1

    f.local_get(CP).i32_const(0x80).i32_lt_s().if_()
    # 1-byte UTF-8: [cp]
    f.i32_const(SCRATCH_CP).local_get(CP).i32_store8()
    f.i32_const(1).local_set(NBYTES)
    f.else_()
    f.local_get(CP).i32_const(0x800).i32_lt_s().if_()
    # 2-byte UTF-8: [0xC0 | (cp >> 6), 0x80 | (cp & 0x3F)]
    f.i32_const(SCRATCH_CP).i32_const(0xC0).local_get(CP).i32_const(6).i32_shr_u().i32_or().i32_store8()
    f.i32_const(SCRATCH_CP + 1).i32_const(0x80).local_get(CP).i32_const(0x3F).i32_and().i32_or().i32_store8()
    f.i32_const(2).local_set(NBYTES)
    f.else_()
    f.local_get(CP).i32_const(0x10000).i32_lt_s().if_()
    # 3-byte UTF-8: [0xE0 | (cp >> 12), 0x80 | ((cp >> 6) & 0x3F), 0x80 | (cp & 0x3F)]
    f.i32_const(SCRATCH_CP).i32_const(0xE0).local_get(CP).i32_const(12).i32_shr_u().i32_or().i32_store8()
    f.i32_const(SCRATCH_CP + 1).i32_const(0x80).local_get(CP).i32_const(6).i32_shr_u().i32_const(0x3F).i32_and().i32_or().i32_store8()
    f.i32_const(SCRATCH_CP + 2).i32_const(0x80).local_get(CP).i32_const(0x3F).i32_and().i32_or().i32_store8()
    f.i32_const(3).local_set(NBYTES)
    f.else_()
    # 4-byte UTF-8: [0xF0 | (cp >> 18), 0x80 | ((cp >> 12) & 0x3F), 0x80 | ((cp >> 6) & 0x3F), 0x80 | (cp & 0x3F)]
    f.i32_const(SCRATCH_CP).i32_const(0xF0).local_get(CP).i32_const(18).i32_shr_u().i32_or().i32_store8()
    f.i32_const(SCRATCH_CP + 1).i32_const(0x80).local_get(CP).i32_const(12).i32_shr_u().i32_const(0x3F).i32_and().i32_or().i32_store8()
    f.i32_const(SCRATCH_CP + 2).i32_const(0x80).local_get(CP).i32_const(6).i32_shr_u().i32_const(0x3F).i32_and().i32_or().i32_store8()
    f.i32_const(SCRATCH_CP + 3).i32_const(0x80).local_get(CP).i32_const(0x3F).i32_and().i32_or().i32_store8()
    f.i32_const(4).local_set(NBYTES)
    f.end()
    f.end()
    f.end()

    f.i32_const(SCRATCH_CP).local_get(NBYTES).call(FN_STR_ALLOC)
    return f


# --- from stdlib_str_substr.py ---
def build_stdlib_str_substr() -> WasmFunc:
    """stdlib_str_substr(str_id: i32, start: i32, length: i32) -> i32:
    Returns a newly allocated substring starting at `start` (supports negative
    indices) with at most `length` bytes.
    """
    # params: 0=str_id, 1=start, 2=length
    # locals: 3=slen, 4=soff
    f = WasmFunc([I32, I32, I32], [I32], [(2, I32)])
    STR_ID, START, LENGTH, SLEN, SOFF = 0, 1, 2, 3, 4

    # slen = STR_LEN_BASE[str_id], soff = STR_OFF_BASE[str_id]
    f.local_get(STR_ID).i32_const(2).i32_shl().i32_load(STR_LEN_BASE).local_set(SLEN)
    f.local_get(STR_ID).i32_const(2).i32_shl().i32_load(STR_OFF_BASE).local_set(SOFF)

    # Normalize start:
    # if start < 0: start = max(slen + start, 0)
    f.local_get(START).i32_const(0).i32_lt_s().if_()
    f.local_get(SLEN).local_get(START).i32_add().local_tee(START)
    f.i32_const(0).i32_lt_s().if_()
    f.i32_const(0).local_set(START)
    f.end()
    f.else_()
    # if start > slen: start = slen
    f.local_get(START).local_get(SLEN).i32_gt_s().if_()
    f.local_get(SLEN).local_set(START)
    f.end()
    f.end()

    # Clamp length:
    # if length < 0: length = 0
    f.local_get(LENGTH).i32_const(0).i32_lt_s().if_()
    f.i32_const(0).local_set(LENGTH)
    f.end()

    # if length > slen - start: length = slen - start
    f.local_get(LENGTH).local_get(SLEN).local_get(START).i32_sub().i32_gt_s().if_()
    f.local_get(SLEN).local_get(START).i32_sub().local_set(LENGTH)
    f.end()

    # return FN_STR_ALLOC(STR_DATA_BASE + soff + start, length)
    f.i32_const(STR_DATA_BASE).local_get(SOFF).i32_add().local_get(START).i32_add()
    f.local_get(LENGTH)
    f.call(FN_STR_ALLOC)
    return f


# --- from stdlib_str_last_idx.py ---
def build_stdlib_str_last_indexof() -> WasmFunc:
    """stdlib_str_last_indexof(str_id: i32, sub_id: i32) -> i32:
    Finds the last occurrence of sub_id in str_id and returns its 0-based index,
    or -1 if not found. Returns str_len if sub_len == 0.
    """
    # params: 0=str_id, 1=sub_id
    # locals: 2=slen, 3=soff, 4=sublen, 5=suboff, 6=pos, 7=j
    f = WasmFunc([I32, I32], [I32], [(6, I32)])
    STR_ID, SUB_ID = 0, 1
    SLEN, SOFF, SUBLEN, SUBOFF, POS, J = 2, 3, 4, 5, 6, 7

    # slen, soff = STR_LEN_BASE[str_id], STR_OFF_BASE[str_id]
    f.local_get(STR_ID).i32_const(2).i32_shl().i32_load(STR_LEN_BASE).local_set(SLEN)
    f.local_get(STR_ID).i32_const(2).i32_shl().i32_load(STR_OFF_BASE).local_set(SOFF)

    # sublen, suboff = STR_LEN_BASE[sub_id], STR_OFF_BASE[sub_id]
    f.local_get(SUB_ID).i32_const(2).i32_shl().i32_load(STR_LEN_BASE).local_set(SUBLEN)
    f.local_get(SUB_ID).i32_const(2).i32_shl().i32_load(STR_OFF_BASE).local_set(SUBOFF)

    # if sublen == 0: return slen
    f.local_get(SUBLEN).i32_eqz().if_()
    f.local_get(SLEN).ret()
    f.end()

    # if sublen > slen: return -1
    f.local_get(SUBLEN).local_get(SLEN).i32_gt_s().if_()
    f.i32_const(-1).ret()
    f.end()

    # pos = slen - sublen
    f.local_get(SLEN).local_get(SUBLEN).i32_sub().local_set(POS)

    # scan pos from slen - sublen down to 0
    f.block()
    f.loop()
    f.local_get(POS).i32_const(0).i32_lt_s().br_if(1)

    f.i32_const(0).local_set(J)
    f.block()
    f.loop()
    # if j >= sublen: match found -> return pos
    f.local_get(J).local_get(SUBLEN).i32_ge_s().if_()
    f.local_get(POS).ret()
    f.end()

    # compare STR_DATA_BASE[soff + pos + j] vs STR_DATA_BASE[suboff + j]
    f.local_get(SOFF).local_get(POS).i32_add().local_get(J).i32_add().i32_load8_u(STR_DATA_BASE)
    f.local_get(SUBOFF).local_get(J).i32_add().i32_load8_u(STR_DATA_BASE)
    f.i32_ne().br_if(1)

    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(0)
    f.end()  # inner loop
    f.end()  # mismatch block

    f.local_get(POS).i32_const(1).i32_sub().local_set(POS)
    f.br(0)
    f.end()  # outer loop
    f.end()  # outer block

    f.i32_const(-1)
    return f


# --- from stdlib_uri.py ---
SCRATCH_URI = 0x0500
SCRATCH_CAP = 512


def build_stdlib_encode_uri_comp() -> WasmFunc:
    """stdlib_encode_uri_comp(str_id: i32) -> i32: encodeURIComponent into scratch 0x0500."""
    # params: 0=sid; locals: 1=off, 2=len, 3=i, 4=out, 5=c, 6=nib
    f = WasmFunc([I32], [I32], [(6, I32)])
    SID, OFF, LEN, I, OUT, C, NIB = range(7)

    f.i32_const(STR_OFF_BASE).local_get(SID).i32_const(2).i32_shl().i32_add().i32_load().local_set(OFF)
    f.i32_const(STR_LEN_BASE).local_get(SID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    f.i32_const(0).local_set(I)
    f.i32_const(0).local_set(OUT)

    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)
    f.i32_const(STR_DATA_BASE).local_get(OFF).i32_add().local_get(I).i32_add().i32_load8_u().local_set(C)

    # Check unescaped: A-Z (65..90), a-z (97..122), 0-9 (48..57),
    # '-' (45), '_' (95), '.' (46), '!' (33), '~' (126), '*' (42), '\'' (39), '(' (40), ')' (41)
    f.local_get(C).i32_const(65).i32_ge_s().local_get(C).i32_const(90).i32_le_s().i32_and()
    f.local_get(C).i32_const(97).i32_ge_s().local_get(C).i32_const(122).i32_le_s().i32_and().i32_or()
    f.local_get(C).i32_const(48).i32_ge_s().local_get(C).i32_const(57).i32_le_s().i32_and().i32_or()
    f.local_get(C).i32_const(45).i32_eq().i32_or()
    f.local_get(C).i32_const(95).i32_eq().i32_or()
    f.local_get(C).i32_const(46).i32_eq().i32_or()
    f.local_get(C).i32_const(33).i32_eq().i32_or()
    f.local_get(C).i32_const(126).i32_eq().i32_or()
    f.local_get(C).i32_const(42).i32_eq().i32_or()
    f.local_get(C).i32_const(39).i32_eq().i32_or()
    f.local_get(C).i32_const(40).i32_eq().i32_or()
    f.local_get(C).i32_const(41).i32_eq().i32_or()
    f.if_()
    # Copy byte as-is if within 512-byte cap
    f.local_get(OUT).i32_const(SCRATCH_CAP).i32_ge_s().br_if(2)
    f.i32_const(SCRATCH_URI).local_get(OUT).i32_add().local_get(C).i32_store8()
    f.local_get(OUT).i32_const(1).i32_add().local_set(OUT)
    f.else_()
    # Encode as %XX if 3 bytes fit within 512-byte cap
    f.local_get(OUT).i32_const(SCRATCH_CAP - 3).i32_gt_s().br_if(2)
    f.i32_const(SCRATCH_URI).local_get(OUT).i32_add().i32_const(37).i32_store8()
    # High nibble
    f.local_get(C).i32_const(4).i32_shr_u().i32_const(15).i32_and().local_set(NIB)
    f.i32_const(SCRATCH_URI + 1).local_get(OUT).i32_add()
    f.local_get(NIB).i32_const(10).i32_lt_s().if_(I32)
    f.local_get(NIB).i32_const(48).i32_add()
    f.else_()
    f.local_get(NIB).i32_const(55).i32_add()
    f.end().i32_store8()
    # Low nibble
    f.local_get(C).i32_const(15).i32_and().local_set(NIB)
    f.i32_const(SCRATCH_URI + 2).local_get(OUT).i32_add()
    f.local_get(NIB).i32_const(10).i32_lt_s().if_(I32)
    f.local_get(NIB).i32_const(48).i32_add()
    f.else_()
    f.local_get(NIB).i32_const(55).i32_add()
    f.end().i32_store8()
    f.local_get(OUT).i32_const(3).i32_add().local_set(OUT)
    f.end()

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.i32_const(SCRATCH_URI).local_get(OUT).call(FN_STR_ALLOC)
    return f


def build_stdlib_decode_uri_comp() -> WasmFunc:
    """stdlib_decode_uri_comp(str_id: i32) -> i32: decodeURIComponent into scratch 0x0500."""
    # params: 0=sid; locals: 1=off, 2=len, 3=i, 4=out, 5=c, 6=h1, 7=h2
    f = WasmFunc([I32], [I32], [(7, I32)])
    SID, OFF, LEN, I, OUT, C, H1, H2 = range(8)

    f.i32_const(STR_OFF_BASE).local_get(SID).i32_const(2).i32_shl().i32_add().i32_load().local_set(OFF)
    f.i32_const(STR_LEN_BASE).local_get(SID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    f.i32_const(0).local_set(I)
    f.i32_const(0).local_set(OUT)

    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)
    f.local_get(OUT).i32_const(SCRATCH_CAP).i32_ge_s().br_if(1)
    f.i32_const(STR_DATA_BASE).local_get(OFF).i32_add().local_get(I).i32_add().i32_load8_u().local_set(C)

    # Check if '%' and i + 2 < len
    f.local_get(C).i32_const(37).i32_eq()
    f.local_get(I).i32_const(2).i32_add().local_get(LEN).i32_lt_s()
    f.i32_and().if_()
    f.i32_const(STR_DATA_BASE).local_get(OFF).i32_add().local_get(I).i32_add().i32_const(1).i32_add().i32_load8_u().local_set(H1)
    f.i32_const(STR_DATA_BASE).local_get(OFF).i32_add().local_get(I).i32_add().i32_const(2).i32_add().i32_load8_u().local_set(H2)
    f.local_get(H1).call(FN_LEAF_IS_HEX_DIGIT)
    f.local_get(H2).call(FN_LEAF_IS_HEX_DIGIT)
    f.i32_and().if_()
    # Decode %XX -> single byte
    f.i32_const(SCRATCH_URI).local_get(OUT).i32_add()
    f.local_get(H1).call(FN_LEAF_HEX_VAL).i32_const(4).i32_shl()
    f.local_get(H2).call(FN_LEAF_HEX_VAL).i32_or()
    f.i32_store8()
    f.local_get(OUT).i32_const(1).i32_add().local_set(OUT)
    f.local_get(I).i32_const(3).i32_add().local_set(I)
    f.else_()
    # Invalid hex after '%': copy '%' as-is
    f.i32_const(SCRATCH_URI).local_get(OUT).i32_add().local_get(C).i32_store8()
    f.local_get(OUT).i32_const(1).i32_add().local_set(OUT)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.end()
    f.else_()
    # Regular byte: copy as-is
    f.i32_const(SCRATCH_URI).local_get(OUT).i32_add().local_get(C).i32_store8()
    f.local_get(OUT).i32_const(1).i32_add().local_set(OUT)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.end()

    f.br(0)
    f.end().end()

    f.i32_const(SCRATCH_URI).local_get(OUT).call(FN_STR_ALLOC)
    return f


# --- from stdlib_base64.py ---
SCRATCH_B64 = 0x0500
SCRATCH_CAP = 512


def _emit_b64_char(f: WasmFunc, v_local: int) -> None:
    """Emit Wasm32 code that maps 6-bit value in v_local (0..63) to Base64 ASCII on stack."""
    f.local_get(v_local).i32_const(26).i32_lt_s().if_(I32)
    f.local_get(v_local).i32_const(65).i32_add()
    f.else_()
    f.local_get(v_local).i32_const(52).i32_lt_s().if_(I32)
    f.local_get(v_local).i32_const(71).i32_add()
    f.else_()
    f.local_get(v_local).i32_const(62).i32_lt_s().if_(I32)
    f.local_get(v_local).i32_const(4).i32_sub()
    f.else_()
    f.local_get(v_local).i32_const(62).i32_eq().if_(I32)
    f.i32_const(43)
    f.else_()
    f.i32_const(47)
    f.end().end().end().end()


def build_stdlib_btoa() -> WasmFunc:
    """stdlib_btoa(str_id: i32) -> i32: encode bytes to Base64 in scratch 0x0500."""
    # params: 0=sid; locals: 1=off, 2=len, 3=i, 4=out, 5=rem, 6=b0, 7=b1, 8=b2, 9=triple, 10=v
    f = WasmFunc([I32], [I32], [(10, I32)])
    SID, OFF, LEN, I, OUT, REM, B0, B1, B2, TRIPLE, V = range(11)

    f.i32_const(STR_OFF_BASE).local_get(SID).i32_const(2).i32_shl().i32_add().i32_load().local_set(OFF)
    f.i32_const(STR_LEN_BASE).local_get(SID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    f.i32_const(0).local_set(I)
    f.i32_const(0).local_set(OUT)

    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)
    f.local_get(OUT).i32_const(SCRATCH_CAP - 4).i32_gt_s().br_if(1)

    f.local_get(LEN).local_get(I).i32_sub().local_set(REM)
    f.i32_const(STR_DATA_BASE).local_get(OFF).i32_add().local_get(I).i32_add().i32_load8_u().local_set(B0)

    f.local_get(REM).i32_const(2).i32_ge_s().if_(I32)
    f.i32_const(STR_DATA_BASE).local_get(OFF).i32_add().local_get(I).i32_add().i32_const(1).i32_add().i32_load8_u()
    f.else_()
    f.i32_const(0)
    f.end().local_set(B1)

    f.local_get(REM).i32_const(3).i32_ge_s().if_(I32)
    f.i32_const(STR_DATA_BASE).local_get(OFF).i32_add().local_get(I).i32_add().i32_const(2).i32_add().i32_load8_u()
    f.else_()
    f.i32_const(0)
    f.end().local_set(B2)

    # triple = (b0 << 16) | (b1 << 8) | b2
    f.local_get(B0).i32_const(16).i32_shl()
    f.local_get(B1).i32_const(8).i32_shl().i32_or()
    f.local_get(B2).i32_or().local_set(TRIPLE)

    # out[0] = b64[(triple >> 18) & 63]
    f.local_get(TRIPLE).i32_const(18).i32_shr_u().i32_const(63).i32_and().local_set(V)
    f.i32_const(SCRATCH_B64).local_get(OUT).i32_add()
    _emit_b64_char(f, V)
    f.i32_store8()

    # out[1] = b64[(triple >> 12) & 63]
    f.local_get(TRIPLE).i32_const(12).i32_shr_u().i32_const(63).i32_and().local_set(V)
    f.i32_const(SCRATCH_B64 + 1).local_get(OUT).i32_add()
    _emit_b64_char(f, V)
    f.i32_store8()

    # out[2] = rem >= 2 ? b64[(triple >> 6) & 63] : '='
    f.i32_const(SCRATCH_B64 + 2).local_get(OUT).i32_add()
    f.local_get(REM).i32_const(2).i32_ge_s().if_(I32)
    f.local_get(TRIPLE).i32_const(6).i32_shr_u().i32_const(63).i32_and().local_set(V)
    _emit_b64_char(f, V)
    f.else_()
    f.i32_const(61)
    f.end().i32_store8()

    # out[3] = rem >= 3 ? b64[triple & 63] : '='
    f.i32_const(SCRATCH_B64 + 3).local_get(OUT).i32_add()
    f.local_get(REM).i32_const(3).i32_ge_s().if_(I32)
    f.local_get(TRIPLE).i32_const(63).i32_and().local_set(V)
    _emit_b64_char(f, V)
    f.else_()
    f.i32_const(61)
    f.end().i32_store8()

    f.local_get(OUT).i32_const(4).i32_add().local_set(OUT)
    f.local_get(I).i32_const(3).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.i32_const(SCRATCH_B64).local_get(OUT).call(FN_STR_ALLOC)
    return f


def build_stdlib_atob() -> WasmFunc:
    """stdlib_atob(str_id: i32) -> i32: decode Base64 string into raw bytes in scratch 0x0500."""
    # params: 0=sid; locals: 1=off, 2=len, 3=i, 4=out, 5=c, 6=v, 7=acc, 8=bits
    f = WasmFunc([I32], [I32], [(8, I32)])
    SID, OFF, LEN, I, OUT, C, V, ACC, BITS = range(9)

    f.i32_const(STR_OFF_BASE).local_get(SID).i32_const(2).i32_shl().i32_add().i32_load().local_set(OFF)
    f.i32_const(STR_LEN_BASE).local_get(SID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    f.i32_const(0).local_set(I)
    f.i32_const(0).local_set(OUT)
    f.i32_const(0).local_set(ACC)
    f.i32_const(0).local_set(BITS)

    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)
    f.i32_const(STR_DATA_BASE).local_get(OFF).i32_add().local_get(I).i32_add().i32_load8_u().local_set(C)

    # Decode ASCII char C -> 6-bit value V (0..63), or -1 for '=' / non-Base64
    f.local_get(C).i32_const(65).i32_ge_s().local_get(C).i32_const(90).i32_le_s().i32_and().if_(I32)
    f.local_get(C).i32_const(65).i32_sub()
    f.else_()
    f.local_get(C).i32_const(97).i32_ge_s().local_get(C).i32_const(122).i32_le_s().i32_and().if_(I32)
    f.local_get(C).i32_const(71).i32_sub()
    f.else_()
    f.local_get(C).i32_const(48).i32_ge_s().local_get(C).i32_const(57).i32_le_s().i32_and().if_(I32)
    f.local_get(C).i32_const(4).i32_add()
    f.else_()
    f.local_get(C).i32_const(43).i32_eq().if_(I32)
    f.i32_const(62)
    f.else_()
    f.local_get(C).i32_const(47).i32_eq().if_(I32)
    f.i32_const(63)
    f.else_()
    f.i32_const(-1)
    f.end().end().end().end().end().local_set(V)

    f.local_get(V).i32_const(0).i32_ge_s().if_()
    f.local_get(ACC).i32_const(6).i32_shl().local_get(V).i32_or().local_set(ACC)
    f.local_get(BITS).i32_const(6).i32_add().local_set(BITS)
    f.local_get(BITS).i32_const(8).i32_ge_s().if_()
    f.local_get(BITS).i32_const(8).i32_sub().local_set(BITS)
    f.local_get(OUT).i32_const(SCRATCH_CAP).i32_lt_s().if_()
    f.i32_const(SCRATCH_B64).local_get(OUT).i32_add()
    f.local_get(ACC).local_get(BITS).i32_shr_u().i32_const(255).i32_and()
    f.i32_store8()
    f.local_get(OUT).i32_const(1).i32_add().local_set(OUT)
    f.end()
    f.end()
    f.end()

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.i32_const(SCRATCH_B64).local_get(OUT).call(FN_STR_ALLOC)
    return f


# --- from stdlib_prng.py ---
PRNG_STATE_ADDR = 0x2F910
PRNG_DEFAULT_SEED = 0x92D68CA2 - (1 << 32)  # 2463534242 as signed i32


def build_stdlib_math_random() -> WasmFunc:
    """stdlib_math_random() -> f64: xorshift32 PRNG returning a float in [0.0, 1.0)."""
    # locals: 0=s
    f = WasmFunc([], [F64], [(1, I32)])
    S = 0

    f.i32_const(PRNG_STATE_ADDR).i32_load().local_tee(S)
    f.i32_eqz().if_()
    f.i32_const(PRNG_DEFAULT_SEED).local_set(S)
    f.end()

    # s ^= s << 13
    f.local_get(S).local_get(S).i32_const(13).i32_shl().i32_xor().local_set(S)
    # s ^= s >>> 17
    f.local_get(S).local_get(S).i32_const(17).i32_shr_u().i32_xor().local_set(S)
    # s ^= s << 5
    f.local_get(S).local_get(S).i32_const(5).i32_shl().i32_xor().local_set(S)

    f.i32_const(PRNG_STATE_ADDR).local_get(S).i32_store()

    # f64.convert_i32_u(s) / 4294967296.0
    f.local_get(S).op(0xB8).f64_const(4294967296.0).f64_div()
    return f


def build_stdlib_str_locale_cmp() -> WasmFunc:
    """stdlib_str_locale_cmp(a_id: i32, b_id: i32) -> i32: lexicographical byte comparison."""
    # params: 0=a_id, 1=b_id
    # locals: 2=off_a, 3=len_a, 4=off_b, 5=len_b, 6=min_len, 7=i, 8=ba, 9=bb
    f = WasmFunc([I32, I32], [I32], [(8, I32)])
    A_ID, B_ID = 0, 1
    OFF_A, LEN_A, OFF_B, LEN_B, MIN_LEN, I, BA, BB = 2, 3, 4, 5, 6, 7, 8, 9

    f.i32_const(STR_OFF_BASE).local_get(A_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(OFF_A)
    f.i32_const(STR_LEN_BASE).local_get(A_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN_A)
    f.i32_const(STR_OFF_BASE).local_get(B_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(OFF_B)
    f.i32_const(STR_LEN_BASE).local_get(B_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN_B)

    f.local_get(LEN_A).local_get(LEN_B).i32_lt_s().if_()
    f.local_get(LEN_A).local_set(MIN_LEN)
    f.else_()
    f.local_get(LEN_B).local_set(MIN_LEN)
    f.end()

    f.i32_const(0).local_set(I)
    f.block()
    f.loop()
    f.local_get(I).local_get(MIN_LEN).i32_ge_s().br_if(1)

    f.i32_const(STR_DATA_BASE).local_get(OFF_A).i32_add().local_get(I).i32_add().i32_load8_u().local_set(BA)
    f.i32_const(STR_DATA_BASE).local_get(OFF_B).i32_add().local_get(I).i32_add().i32_load8_u().local_set(BB)

    f.local_get(BA).local_get(BB).i32_lt_s().if_()
    f.i32_const(-1).ret()
    f.end()

    f.local_get(BA).local_get(BB).i32_gt_s().if_()
    f.i32_const(1).ret()
    f.end()

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end()
    f.end()

    f.local_get(LEN_A).local_get(LEN_B).i32_lt_s().if_()
    f.i32_const(-1).ret()
    f.end()

    f.local_get(LEN_A).local_get(LEN_B).i32_gt_s().if_()
    f.i32_const(1).ret()
    f.end()

    f.i32_const(0)
    return f


# --- from stdlib_num_extra.py ---
# ============================================================
# Pure ZeroLang Number Predicates (zero-store Wasm32 leaves)
# ============================================================

MAX_SAFE_INTEGER = 9007199254740991.0


def build_leaf_num_is_int() -> WasmFunc:
    """ECMA-262 Number.isInteger for (tag: i32, val: f64) -> i32."""
    f = WasmFunc([I32, F64], [I32], [])
    f.local_get(0).i32_const(TAG_NUM).i32_eq()
    f.local_get(1).local_get(1).f64_eq().i32_and()
    f.local_get(1).local_get(1).f64_sub().f64_const(0.0).f64_eq().i32_and()
    f.local_get(1).f64_floor().local_get(1).f64_eq().i32_and()
    return f


def build_leaf_num_is_safe_int() -> WasmFunc:
    """ECMA-262 Number.isSafeInteger for (tag: i32, val: f64) -> i32."""
    f = WasmFunc([I32, F64], [I32], [])
    f.local_get(0).i32_const(TAG_NUM).i32_eq()
    f.local_get(1).local_get(1).f64_sub().f64_const(0.0).f64_eq().i32_and()
    f.local_get(1).f64_floor().local_get(1).f64_eq().i32_and()
    f.local_get(1).f64_abs().f64_const(MAX_SAFE_INTEGER).f64_le().i32_and()
    return f


# --- from stdlib_num_exp.py ---
# ============================================================
# DOD Number Formatting Stdlib Helper (toExponential)
# ============================================================

SCRATCH_BUF = 0x0500
SCRATCH_REV = 0x0580


def build_stdlib_num_to_exp() -> WasmFunc:
    """stdlib_num_to_exp(val: f64, digits: i32) -> i32 (str_id)"""
    # params: 0=val(f64), 1=digits(i32)
    # locals: 2=neg, 3=len, 4=exp, 5=pos, 6=i, 7=d (i32); 8=mant, 9=scale, 10=frac (f64)
    f = WasmFunc([F64, I32], [I32], [(6, I32), (3, F64)])
    VAL, DIGITS, NEG, LEN, EXP, POS, I, D, MANT, SCALE, FRAC = range(11)

    # Clamp digits to 0..10
    f.local_get(DIGITS).i32_const(0).i32_lt_s().if_()
    f.i32_const(0).local_set(DIGITS)
    f.end()
    f.local_get(DIGITS).i32_const(10).i32_gt_s().if_()
    f.i32_const(10).local_set(DIGITS)
    f.end()

    # Handle negative val
    f.i32_const(0).local_set(NEG)
    f.local_get(VAL).f64_const(0.0).f64_lt().if_()
    f.i32_const(1).local_set(NEG)
    f.local_get(VAL).f64_abs().local_set(VAL)
    f.end()

    # Normalize mant into [1.0, 10.0) and track exp (val == 0.0 -> exp = 0, mant = 0.0)
    f.i32_const(0).local_set(EXP)
    f.local_get(VAL).local_set(MANT)
    f.f64_const(0.0).local_get(MANT).f64_lt().if_()
    # While mant >= 10.0: mant /= 10.0, exp += 1
    f.block().loop()
    f.local_get(MANT).f64_const(10.0).f64_lt().br_if(1)
    f.local_get(MANT).f64_const(10.0).f64_div().local_set(MANT)
    f.local_get(EXP).i32_const(1).i32_add().local_set(EXP)
    f.br(0)
    f.end().end()
    # While mant < 1.0: mant *= 10.0, exp -= 1
    f.block().loop()
    f.local_get(MANT).f64_const(1.0).f64_lt().i32_eqz().br_if(1)
    f.local_get(MANT).f64_const(10.0).f64_mul().local_set(MANT)
    f.local_get(EXP).i32_const(1).i32_sub().local_set(EXP)
    f.br(0)
    f.end().end()
    f.end()

    # Compute scale = 10^digits and round mant at digits decimal places
    f.f64_const(1.0).local_set(SCALE)
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(DIGITS).i32_ge_s().br_if(1)
    f.local_get(SCALE).f64_const(10.0).f64_mul().local_set(SCALE)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.f64_const(0.0).local_get(MANT).f64_lt().if_()
    f.local_get(MANT).f64_const(0.5).local_get(SCALE).f64_div().f64_add().local_set(MANT)
    f.local_get(MANT).f64_const(10.0).f64_lt().i32_eqz().if_()
    f.local_get(MANT).f64_const(10.0).f64_div().local_set(MANT)
    f.local_get(EXP).i32_const(1).i32_add().local_set(EXP)
    f.end()
    f.end()

    # Write into SCRATCH_BUF (0x0500)
    f.i32_const(0).local_set(LEN)
    f.local_get(NEG).if_()
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add().i32_const(45).i32_store8()
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)
    f.end()

    # Leading digit
    f.local_get(MANT).f64_floor().i32_trunc_f64_s().local_set(D)
    f.local_get(D).i32_const(9).i32_gt_s().if_()
    f.i32_const(9).local_set(D)
    f.end()
    f.local_get(D).i32_const(0).i32_lt_s().if_()
    f.i32_const(0).local_set(D)
    f.end()
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add()
    f.local_get(D).i32_const(48).i32_add().i32_store8()
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)
    f.local_get(MANT).local_get(D).f64_convert_i32_s().f64_sub().local_set(FRAC)

    # Fractional digits if digits > 0
    f.local_get(DIGITS).i32_const(0).i32_gt_s().if_()
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add().i32_const(46).i32_store8()
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(DIGITS).i32_ge_s().br_if(1)
    f.local_get(FRAC).f64_const(10.0).f64_mul().local_set(FRAC)
    f.local_get(FRAC).f64_floor().i32_trunc_f64_s().local_set(D)
    f.local_get(D).i32_const(9).i32_gt_s().if_()
    f.i32_const(9).local_set(D)
    f.end()
    f.local_get(D).i32_const(0).i32_lt_s().if_()
    f.i32_const(0).local_set(D)
    f.end()
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add()
    f.local_get(D).i32_const(48).i32_add().i32_store8()
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)
    f.local_get(FRAC).local_get(D).f64_convert_i32_s().f64_sub().local_set(FRAC)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.end()

    # Write 'e' and sign ('+' or '-')
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add().i32_const(101).i32_store8()
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)
    f.local_get(EXP).i32_const(0).i32_lt_s().if_()
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add().i32_const(45).i32_store8()
    f.i32_const(0).local_get(EXP).i32_sub().local_set(EXP)
    f.else_()
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add().i32_const(43).i32_store8()
    f.end()
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)

    # Format abs(exp) backwards into SCRATCH_REV
    f.i32_const(SCRATCH_REV).local_set(POS)
    f.local_get(EXP).i32_eqz().if_()
    f.local_get(POS).i32_const(1).i32_sub().local_tee(POS).i32_const(48).i32_store8()
    f.else_()
    f.block().loop()
    f.local_get(EXP).i32_eqz().br_if(1)
    f.local_get(POS).i32_const(1).i32_sub().local_tee(POS)
    f.local_get(EXP).i32_const(10).i32_rem_s().i32_const(48).i32_add().i32_store8()
    f.local_get(EXP).i32_const(10).op(0x6D).local_set(EXP)
    f.br(0)
    f.end().end()
    f.end()

    # Copy exponent digits to SCRATCH_BUF + LEN
    f.local_get(POS).local_set(I)
    f.block().loop()
    f.local_get(I).i32_const(SCRATCH_REV).i32_ge_s().br_if(1)
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add()
    f.local_get(I).i32_load8_u().i32_store8()
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.i32_const(SCRATCH_BUF).local_get(LEN).call(FN_STR_ALLOC)
    return f


# --- from stdlib_parse_int.py ---
def build_stdlib_parse_int() -> WasmFunc:
    """(str_id: i32, radix: i32) -> f64

    ECMA-262 parseInt(string, radix):
    - Skips leading whitespace via FN_LEAF_IS_WS.
    - Handles optional '+' or '-' sign.
    - If radix == 0: detects '0x'/'0X' -> radix 16 (advances 2), else radix 10.
    - If radix == 16 and starts with '0x'/'0X': advances 2.
    - If radix < 2 or radix > 36: returns NaN.
    - Parses digits in base radix; returns NaN if no digits parsed.
    - Applies sign and returns f64 result.
    """
    # params: 0=str_id, 1=radix
    # locals: 2=ptr, 3=end, 4=neg, 5=c, 6=d, 7=ndigits (i32); 8=acc (f64)
    f = WasmFunc([I32, I32], [F64], [(6, I32), (1, F64)])

    # ptr = STR_DATA_BASE + STR_OFF_BASE[str_id]
    f.local_get(0).i32_const(2).i32_shl().i32_load(STR_OFF_BASE)
    f.i32_const(STR_DATA_BASE).i32_add().local_tee(2)

    # end = ptr + STR_LEN_BASE[str_id]
    f.local_get(0).i32_const(2).i32_shl().i32_load(STR_LEN_BASE)
    f.i32_add().local_set(3)

    # Skip leading whitespace
    f.block().loop()
    f.local_get(2).local_get(3).i32_ge_s().br_if(1)
    f.local_get(2).i32_load8_u().call(FN_LEAF_IS_WS).i32_eqz().br_if(1)
    f.local_get(2).i32_const(1).i32_add().local_set(2)
    f.br(0)
    f.end().end()

    # Optional '+' (43) or '-' (45)
    f.local_get(2).local_get(3).i32_lt_s().if_()
    f.local_get(2).i32_load8_u().local_tee(5)
    f.i32_const(45).i32_eq().if_()
    f.i32_const(1).local_set(4)
    f.local_get(2).i32_const(1).i32_add().local_set(2)
    f.else_()
    f.local_get(5).i32_const(43).i32_eq().if_()
    f.local_get(2).i32_const(1).i32_add().local_set(2)
    f.end()
    f.end()
    f.end()

    # Handle radix == 0 or radix == 16 with "0x" / "0X"
    f.local_get(1).i32_eqz().if_()
    # radix == 0: check for "0x" / "0X"
    f.local_get(2).i32_const(1).i32_add().local_get(3).i32_lt_s().if_()
    f.local_get(2).i32_load8_u().i32_const(48).i32_eq().if_()
    f.local_get(2).i32_const(1).i32_add().i32_load8_u().local_tee(5)
    f.i32_const(120).i32_eq()
    f.local_get(5).i32_const(88).i32_eq().i32_or().if_()
    f.i32_const(16).local_set(1)
    f.local_get(2).i32_const(2).i32_add().local_set(2)
    f.end()
    f.end()
    f.end()
    # if still 0, default to 10
    f.local_get(1).i32_eqz().if_()
    f.i32_const(10).local_set(1)
    f.end()
    f.else_()
    f.local_get(1).i32_const(16).i32_eq().if_()
    f.local_get(2).i32_const(1).i32_add().local_get(3).i32_lt_s().if_()
    f.local_get(2).i32_load8_u().i32_const(48).i32_eq().if_()
    f.local_get(2).i32_const(1).i32_add().i32_load8_u().local_tee(5)
    f.i32_const(120).i32_eq()
    f.local_get(5).i32_const(88).i32_eq().i32_or().if_()
    f.local_get(2).i32_const(2).i32_add().local_set(2)
    f.end()
    f.end()
    f.end()
    f.end()
    f.end()

    # If radix < 2 or radix > 36: return NaN
    f.local_get(1).i32_const(2).i32_lt_s()
    f.local_get(1).i32_const(36).i32_gt_s().i32_or().if_()
    f.f64_const(0.0).f64_const(0.0).f64_div().ret()
    f.end()

    # Parse digits
    f.block().loop()
    f.local_get(2).local_get(3).i32_ge_s().br_if(1)
    f.local_get(2).i32_load8_u().local_set(5)
    f.i32_const(-1).local_set(6)

    # '0'-'9' (48..57)
    f.local_get(5).i32_const(48).i32_ge_s()
    f.local_get(5).i32_const(57).i32_le_s().i32_and().if_()
    f.local_get(5).i32_const(48).i32_sub().local_set(6)
    f.else_()
    # 'a'-'z' (97..122)
    f.local_get(5).i32_const(97).i32_ge_s()
    f.local_get(5).i32_const(122).i32_le_s().i32_and().if_()
    f.local_get(5).i32_const(87).i32_sub().local_set(6)
    f.else_()
    # 'A'-'Z' (65..90)
    f.local_get(5).i32_const(65).i32_ge_s()
    f.local_get(5).i32_const(90).i32_le_s().i32_and().if_()
    f.local_get(5).i32_const(55).i32_sub().local_set(6)
    f.end()
    f.end()
    f.end()

    # if d < 0 or d >= radix: break
    f.local_get(6).i32_const(0).i32_lt_s()
    f.local_get(6).local_get(1).i32_ge_s().i32_or().br_if(1)

    # acc = acc * f64(radix) + f64(d)
    f.local_get(8).local_get(1).f64_convert_i32_s().f64_mul()
    f.local_get(6).f64_convert_i32_s().f64_add().local_set(8)

    # ndigits += 1; ptr += 1
    f.local_get(7).i32_const(1).i32_add().local_set(7)
    f.local_get(2).i32_const(1).i32_add().local_set(2)
    f.br(0)
    f.end().end()

    # If ndigits == 0: return NaN
    f.local_get(7).i32_eqz().if_()
    f.f64_const(0.0).f64_const(0.0).f64_div().ret()
    f.end()

    # Apply sign and return acc
    f.local_get(4).if_(F64)
    f.local_get(8).f64_neg()
    f.else_()
    f.local_get(8)
    f.end()
    return f


# --- from stdlib_str_idx_from.py ---
def build_stdlib_str_indexof_from() -> WasmFunc:
    """stdlib_str_indexof_from(str_id: i32, sub_id: i32, from_idx: i32) -> i32:
    Finds the first occurrence of sub_id in str_id at or after from_idx and
    returns its 0-based index, or -1 if not found.
    Clamps negative from_idx to 0; returns min(from_idx, str_len) if sub_len == 0.
    """
    # params: 0=str_id, 1=sub_id, 2=from_idx
    # locals: 3=slen, 4=soff, 5=sublen, 6=suboff, 7=limit, 8=pos, 9=j
    f = WasmFunc([I32, I32, I32], [I32], [(7, I32)])
    STR_ID, SUB_ID, FROM_IDX = 0, 1, 2
    SLEN, SOFF, SUBLEN, SUBOFF, LIMIT, POS, J = 3, 4, 5, 6, 7, 8, 9

    # slen, soff = STR_LEN_BASE[str_id], STR_OFF_BASE[str_id]
    f.local_get(STR_ID).i32_const(2).i32_shl().i32_load(STR_LEN_BASE).local_set(SLEN)
    f.local_get(STR_ID).i32_const(2).i32_shl().i32_load(STR_OFF_BASE).local_set(SOFF)

    # sublen, suboff = STR_LEN_BASE[sub_id], STR_OFF_BASE[sub_id]
    f.local_get(SUB_ID).i32_const(2).i32_shl().i32_load(STR_LEN_BASE).local_set(SUBLEN)
    f.local_get(SUB_ID).i32_const(2).i32_shl().i32_load(STR_OFF_BASE).local_set(SUBOFF)

    # clamp from_idx < 0 -> 0
    f.local_get(FROM_IDX).i32_const(0).i32_lt_s().if_()
    f.i32_const(0).local_set(FROM_IDX)
    f.end()

    # if sublen == 0: return min(from_idx, slen)
    f.local_get(SUBLEN).i32_eqz().if_()
    f.local_get(FROM_IDX).local_get(SLEN).i32_lt_s().if_()
    f.local_get(FROM_IDX).ret()
    f.end()
    f.local_get(SLEN).ret()
    f.end()

    # limit = slen - sublen; if from_idx > limit: return -1
    f.local_get(SLEN).local_get(SUBLEN).i32_sub().local_set(LIMIT)
    f.local_get(FROM_IDX).local_get(LIMIT).i32_gt_s().if_()
    f.i32_const(-1).ret()
    f.end()

    # scan pos from from_idx to slen - sublen inclusive
    f.local_get(FROM_IDX).local_set(POS)
    f.block()
    f.loop()
    f.local_get(POS).local_get(LIMIT).i32_gt_s().br_if(1)

    f.i32_const(0).local_set(J)
    f.block()
    f.loop()
    # if j >= sublen: match found -> return pos
    f.local_get(J).local_get(SUBLEN).i32_ge_s().if_()
    f.local_get(POS).ret()
    f.end()

    # compare STR_DATA_BASE[soff + pos + j] vs STR_DATA_BASE[suboff + j]
    f.local_get(SOFF).local_get(POS).i32_add().local_get(J).i32_add().i32_load8_u(STR_DATA_BASE)
    f.local_get(SUBOFF).local_get(J).i32_add().i32_load8_u(STR_DATA_BASE)
    f.i32_ne().br_if(1)

    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(0)
    f.end()  # inner loop
    f.end()  # mismatch block

    f.local_get(POS).i32_const(1).i32_add().local_set(POS)
    f.br(0)
    f.end()  # outer loop
    f.end()  # outer block

    f.i32_const(-1)
    return f

# --- merged from stdlib_number_ext.py ---
SCRATCH_BUF = 0x0500
SCRATCH_DIGITS = 0x0540
SCRATCH_REV = 0x0580


def build_stdlib_num_to_precision() -> WasmFunc:
    """stdlib_num_to_precision(val: f64, prec: i32) -> i32 (str_id)

    ECMA-262 Number.prototype.toPrecision(precision):
    Formats an f64 to `prec` significant digits (clamped to 1..21) as a JS string.
    Handles NaN, Infinity, -Infinity, zero, negative numbers, fixed notation,
    and exponential notation (when exp < -6 or exp >= prec).
    """
    # params: 0=val(f64), 1=prec(i32)
    # locals: 2=neg, 3=len, 4=exp, 5=pos, 6=i, 7=d (i32); 8=mant, 9=scale (f64)
    f = WasmFunc([F64, I32], [I32], [(6, I32), (2, F64)])
    VAL, PREC, NEG, LEN, EXP, POS, I, D, MANT, SCALE = range(10)

    # NaN check: val != val -> "NaN"
    f.local_get(VAL).local_get(VAL).f64_ne().if_()
    f.i32_const(SCRATCH_BUF).i32_const(78).i32_store8()       # 'N'
    f.i32_const(SCRATCH_BUF + 1).i32_const(97).i32_store8()   # 'a'
    f.i32_const(SCRATCH_BUF + 2).i32_const(78).i32_store8()   # 'N'
    f.i32_const(SCRATCH_BUF).i32_const(3).call(FN_STR_ALLOC).ret()
    f.end()

    # Handle sign
    f.i32_const(0).local_set(NEG)
    f.local_get(VAL).f64_const(0.0).f64_lt().if_()
    f.i32_const(1).local_set(NEG)
    f.local_get(VAL).f64_abs().local_set(VAL)
    f.end()

    # Infinity check: val - val != 0.0 -> "Infinity" or "-Infinity"
    f.local_get(VAL).local_get(VAL).f64_sub().f64_const(0.0).f64_ne().if_()
    f.i32_const(0).local_set(LEN)
    f.local_get(NEG).if_()
    f.i32_const(SCRATCH_BUF).i32_const(45).i32_store8()       # '-'
    f.i32_const(1).local_set(LEN)
    f.end()
    for ch in b"Infinity":
        f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add().i32_const(ch).i32_store8()
        f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)
    f.i32_const(SCRATCH_BUF).local_get(LEN).call(FN_STR_ALLOC).ret()
    f.end()

    # Clamp prec to 1..21
    f.local_get(PREC).i32_const(1).i32_lt_s().if_()
    f.i32_const(1).local_set(PREC)
    f.end()
    f.local_get(PREC).i32_const(21).i32_gt_s().if_()
    f.i32_const(21).local_set(PREC)
    f.end()

    # Normalize mant into [1.0, 10.0) and track exp (val == 0.0 -> exp = 0, mant = 0.0)
    f.i32_const(0).local_set(EXP)
    f.local_get(VAL).local_set(MANT)
    f.f64_const(0.0).local_get(MANT).f64_lt().if_()
    # While mant >= 10.0: mant /= 10.0, exp += 1
    f.block().loop()
    f.local_get(MANT).f64_const(10.0).f64_lt().br_if(1)
    f.local_get(MANT).f64_const(10.0).f64_div().local_set(MANT)
    f.local_get(EXP).i32_const(1).i32_add().local_set(EXP)
    f.br(0)
    f.end().end()
    # While mant < 1.0: mant *= 10.0, exp -= 1
    f.block().loop()
    f.local_get(MANT).f64_const(1.0).f64_lt().i32_eqz().br_if(1)
    f.local_get(MANT).f64_const(10.0).f64_mul().local_set(MANT)
    f.local_get(EXP).i32_const(1).i32_sub().local_set(EXP)
    f.br(0)
    f.end().end()

    # Round mant to prec significant digits (prec - 1 fractional digits)
    f.f64_const(1.0).local_set(SCALE)
    f.i32_const(1).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(PREC).i32_ge_s().br_if(1)
    f.local_get(SCALE).f64_const(10.0).f64_mul().local_set(SCALE)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.local_get(MANT).f64_const(0.5).local_get(SCALE).f64_div().f64_add().local_set(MANT)
    f.local_get(MANT).f64_const(10.0).f64_lt().i32_eqz().if_()
    f.local_get(MANT).f64_const(10.0).f64_div().local_set(MANT)
    f.local_get(EXP).i32_const(1).i32_add().local_set(EXP)
    f.end()
    f.end()

    # Extract `prec` significant ASCII digits into SCRATCH_DIGITS
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(PREC).i32_ge_s().br_if(1)
    f.local_get(MANT).f64_floor().i32_trunc_f64_s().local_set(D)
    f.local_get(D).i32_const(9).i32_gt_s().if_()
    f.i32_const(9).local_set(D)
    f.end()
    f.local_get(D).i32_const(0).i32_lt_s().if_()
    f.i32_const(0).local_set(D)
    f.end()
    f.i32_const(SCRATCH_DIGITS).local_get(I).i32_add()
    f.local_get(D).i32_const(48).i32_add().i32_store8()
    f.local_get(MANT).local_get(D).f64_convert_i32_s().f64_sub().f64_const(10.0).f64_mul().local_set(MANT)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # Begin writing formatted output into SCRATCH_BUF
    f.i32_const(0).local_set(LEN)
    f.local_get(NEG).if_()
    f.i32_const(SCRATCH_BUF).i32_const(45).i32_store8()  # '-'
    f.i32_const(1).local_set(LEN)
    f.end()

    # Case A: Exponential notation when exp < -6 or exp >= prec
    f.local_get(EXP).i32_const(-6).i32_lt_s()
    f.local_get(EXP).local_get(PREC).i32_ge_s().i32_or().if_()

    # Write first digit
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add()
    f.i32_const(SCRATCH_DIGITS).i32_load8_u().i32_store8()
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)

    # If prec > 1: write '.' and remaining digits[1..prec-1]
    f.local_get(PREC).i32_const(1).i32_gt_s().if_()
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add().i32_const(46).i32_store8()  # '.'
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)
    f.i32_const(1).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(PREC).i32_ge_s().br_if(1)
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add()
    f.i32_const(SCRATCH_DIGITS).local_get(I).i32_add().i32_load8_u().i32_store8()
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.end()

    # Write 'e' and sign ('+' or '-')
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add().i32_const(101).i32_store8()  # 'e'
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)
    f.local_get(EXP).i32_const(0).i32_lt_s().if_()
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add().i32_const(45).i32_store8()   # '-'
    f.i32_const(0).local_get(EXP).i32_sub().local_set(EXP)
    f.else_()
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add().i32_const(43).i32_store8()   # '+'
    f.end()
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)

    # Format abs(exp) backwards into SCRATCH_REV
    f.i32_const(SCRATCH_REV).local_set(POS)
    f.local_get(EXP).i32_eqz().if_()
    f.local_get(POS).i32_const(1).i32_sub().local_tee(POS).i32_const(48).i32_store8()
    f.else_()
    f.block().loop()
    f.local_get(EXP).i32_eqz().br_if(1)
    f.local_get(POS).i32_const(1).i32_sub().local_tee(POS)
    f.local_get(EXP).i32_const(10).i32_rem_s().i32_const(48).i32_add().i32_store8()
    f.local_get(EXP).i32_const(10).op(0x6D).local_set(EXP)  # i32.div_s
    f.br(0)
    f.end().end()
    f.end()

    # Copy exponent digits to SCRATCH_BUF + LEN
    f.local_get(POS).local_set(I)
    f.block().loop()
    f.local_get(I).i32_const(SCRATCH_REV).i32_ge_s().br_if(1)
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add()
    f.local_get(I).i32_load8_u().i32_store8()
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.else_()
    # Fixed notation: -6 <= exp < prec
    f.local_get(EXP).i32_const(0).i32_ge_s().if_()
    # Case B: 0 <= exp < prec
    # Integer part: digits[0..exp]
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(EXP).i32_gt_s().br_if(1)
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add()
    f.i32_const(SCRATCH_DIGITS).local_get(I).i32_add().i32_load8_u().i32_store8()
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # Fractional part if exp + 1 < prec: '.' + digits[exp+1..prec-1]
    f.local_get(EXP).i32_const(1).i32_add().local_get(PREC).i32_lt_s().if_()
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add().i32_const(46).i32_store8()  # '.'
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)
    f.local_get(EXP).i32_const(1).i32_add().local_set(I)
    f.block().loop()
    f.local_get(I).local_get(PREC).i32_ge_s().br_if(1)
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add()
    f.i32_const(SCRATCH_DIGITS).local_get(I).i32_add().i32_load8_u().i32_store8()
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.end()

    f.else_()
    # Case C: -6 <= exp < 0 -> "0." + (-exp - 1) zeros + digits[0..prec-1]
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add().i32_const(48).i32_store8()  # '0'
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add().i32_const(46).i32_store8()  # '.'
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)

    # Leading zeros: count = -exp - 1
    f.i32_const(0).local_set(I)
    f.i32_const(-1).local_get(EXP).i32_sub().local_set(POS)
    f.block().loop()
    f.local_get(I).local_get(POS).i32_ge_s().br_if(1)
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add().i32_const(48).i32_store8()  # '0'
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # Significant digits[0..prec-1]
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(PREC).i32_ge_s().br_if(1)
    f.i32_const(SCRATCH_BUF).local_get(LEN).i32_add()
    f.i32_const(SCRATCH_DIGITS).local_get(I).i32_add().i32_load8_u().i32_store8()
    f.local_get(LEN).i32_const(1).i32_add().local_set(LEN)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.end()
    f.end()

    f.i32_const(SCRATCH_BUF).local_get(LEN).call(FN_STR_ALLOC)
    return f
