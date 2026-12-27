from .wasm_emit import WasmFunc, I32
from .layout import (
    STR_OFF_BASE, STR_LEN_BASE, STR_DATA_BASE, ST_STR_COUNT, ST_STR_PTR,
)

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
