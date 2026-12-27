from .wasm_emit import WasmFunc, I32
from .layout import (
    ST_STR_COUNT,
    ST_STR_PTR,
    STR_OFF_BASE,
    STR_LEN_BASE,
    STR_DATA_BASE,
    FN_LEAF_HEX_VAL,
)


def build_str_alloc_esc_unicode() -> WasmFunc:
    """str_alloc_esc_unicode(src_ptr: i32, src_len: i32) -> i32

    Drop-in replacement for build_str_alloc_esc() that decodes JS string escapes:
    - Line continuations: \\<LF>, \\<CR>
    - Single-char escapes: \\n, \\t, \\r, \\b, \\f, \\v, \\0, and verbatim (\\", \\', \\\\, etc.)
    - \\xHH (2 hex digits via FN_LEAF_HEX_VAL) -> 1 raw byte
    - \\uHHHH (4 hex digits via FN_LEAF_HEX_VAL) -> UTF-8 encoded 1..3 bytes:
        < 0x80  -> 1 byte  (0xxxxxxx)
        < 0x800 -> 2 bytes (110xxxxx 10xxxxxx)
        else    -> 3 bytes (1110xxxx 10xxxxxx 10xxxxxx)
    """
    # params: 0=src, 1=len; locals: 2=id, 3=ptr, 4=i, 5=out_len, 6=c, 7=v, 8=k, 9=d
    f = WasmFunc([I32, I32], [I32], [(8, I32)])
    SRC, LEN, ID, PTR, I, OLEN, C, V, K, D = range(10)

    f.i32_const(ST_STR_COUNT).i32_load().local_set(ID)
    f.i32_const(ST_STR_PTR).i32_load().local_set(PTR)
    f.i32_const(STR_OFF_BASE).local_get(ID).i32_const(2).i32_shl().i32_add().local_get(PTR).i32_store()
    f.i32_const(0).local_set(I)
    f.i32_const(0).local_set(OLEN)

    def emit_byte(val_fn):
        f.i32_const(STR_DATA_BASE).local_get(PTR).i32_add().local_get(OLEN).i32_add()
        val_fn()
        f.i32_store8()
        f.local_get(OLEN).i32_const(1).i32_add().local_set(OLEN)

    def parse_hex_digits(count: int):
        f.i32_const(count).local_set(K)
        f.i32_const(0).local_set(V)
        f.block().loop()
        f.local_get(K).i32_eqz().local_get(I).local_get(LEN).i32_ge_s().i32_or().br_if(1)
        f.local_get(SRC).local_get(I).i32_add().i32_load8_u().local_set(D)
        f.local_get(V).i32_const(4).i32_shl()
        f.local_get(D).call(FN_LEAF_HEX_VAL)
        f.i32_or().local_set(V)
        f.local_get(I).i32_const(1).i32_add().local_set(I)
        f.local_get(K).i32_const(1).i32_sub().local_set(K)
        f.br(0)
        f.end().end()

    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)
    f.local_get(SRC).local_get(I).i32_add().i32_load8_u().local_tee(C)
    f.i32_const(92).i32_eq().local_get(I).i32_const(1).i32_add().local_get(LEN).i32_lt_s().i32_and().if_()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.local_get(SRC).local_get(I).i32_add().i32_load8_u().local_set(C)
    f.local_get(I).i32_const(1).i32_add().local_set(I)

    # Line continuation \<LF> or \<CR>
    f.local_get(C).i32_const(10).i32_eq().local_get(C).i32_const(13).i32_eq().i32_or().if_()
    f.br(2)
    f.end()

    # \xHH (2 hex digits) -> 1 byte
    f.local_get(C).i32_const(120).i32_eq().if_()
    parse_hex_digits(2)
    emit_byte(lambda: f.local_get(V).i32_const(0xFF).i32_and())
    f.br(2)
    f.end()

    # \uHHHH (4 hex digits) -> UTF-8 encoded 1..3 bytes
    f.local_get(C).i32_const(117).i32_eq().if_()
    parse_hex_digits(4)
    f.local_get(V).i32_const(0x80).i32_lt_u().if_()
    emit_byte(lambda: f.local_get(V))
    f.else_()
    f.local_get(V).i32_const(0x800).i32_lt_u().if_()
    emit_byte(lambda: f.local_get(V).i32_const(6).i32_shr_u().i32_const(0xC0).i32_or())
    emit_byte(lambda: f.local_get(V).i32_const(0x3F).i32_and().i32_const(0x80).i32_or())
    f.else_()
    emit_byte(lambda: f.local_get(V).i32_const(12).i32_shr_u().i32_const(0xE0).i32_or())
    emit_byte(lambda: f.local_get(V).i32_const(6).i32_shr_u().i32_const(0x3F).i32_and().i32_const(0x80).i32_or())
    emit_byte(lambda: f.local_get(V).i32_const(0x3F).i32_and().i32_const(0x80).i32_or())
    f.end().end()
    f.br(2)
    f.end()

    # Single-char escapes: n(10), t(9), r(13), b(8), f(12), v(11), 0(0)
    for ch, out_b in [(110, 10), (116, 9), (114, 13), (98, 8), (102, 12), (118, 11), (48, 0)]:
        f.local_get(C).i32_const(ch).i32_eq().if_()
        emit_byte(lambda b=out_b: f.i32_const(b))
        f.br(2)
        f.end()

    # Default: emit escaped char verbatim (\", \', \\, \A, \8)
    emit_byte(lambda: f.local_get(C))
    f.else_()
    emit_byte(lambda: f.local_get(C))
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.end()
    f.br(0)
    f.end().end()

    f.i32_const(STR_LEN_BASE).local_get(ID).i32_const(2).i32_shl().i32_add().local_get(OLEN).i32_store()
    f.i32_const(ST_STR_PTR).local_get(PTR).local_get(OLEN).i32_add().i32_store()
    f.i32_const(ST_STR_COUNT).local_get(ID).i32_const(1).i32_add().i32_store()
    f.local_get(ID)
    return f
