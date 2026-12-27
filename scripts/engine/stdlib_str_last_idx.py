from .wasm_emit import WasmFunc, I32
from .layout import STR_OFF_BASE, STR_LEN_BASE, STR_DATA_BASE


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
