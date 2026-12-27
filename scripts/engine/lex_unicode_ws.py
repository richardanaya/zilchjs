from .wasm_emit import WasmFunc


def emit_lex_skip_unicode_ws(f: WasmFunc, I: int, END: int, C: int):
    """Emit WASM instructions that advance I past any ECMAScript whitespace
    or line terminator starting at I (up to END), using C as a scratch i32 local.

    Skips in-place:
    - ASCII whitespace / line terminators: ' ' (0x20), '\\t' (0x09), '\\n' (0x0A),
      '\\v' (0x0B), '\\f' (0x0C), '\\r' (0x0D)
    - UTF-8 NBSP: 0xC2 0xA0 (U+00A0, 2 bytes)
    - UTF-8 LS / PS: 0xE2 0x80 0xA8 / 0xE2 0x80 0xA9 (U+2028 / U+2029, 3 bytes)
    - UTF-8 BOM / ZWNBSP: 0xEF 0xBB 0xBF (U+FEFF, 3 bytes)
    """
    f.block()
    f.loop()
    f.local_get(I).local_get(END).i32_ge_s().br_if(1)
    f.local_get(I).i32_load8_u().local_set(C)

    # ASCII whitespace: ' ' (0x20) or '\t'..'\r' (0x09..0x0D, includes \v 0x0B and \f 0x0C)
    f.local_get(C).i32_const(0x20).i32_eq()
    f.local_get(C).i32_const(0x09).i32_ge_s()
    f.local_get(C).i32_const(0x0D).i32_le_s().i32_and()
    f.i32_or().if_()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(1)
    f.end()

    # UTF-8 NBSP: 0xC2 0xA0 (2 bytes)
    f.local_get(C).i32_const(0xC2).i32_eq()
    f.local_get(I).i32_const(1).i32_add().local_get(END).i32_lt_s().i32_and().if_()
    f.local_get(I).i32_const(1).i32_add().i32_load8_u().i32_const(0xA0).i32_eq().if_()
    f.local_get(I).i32_const(2).i32_add().local_set(I)
    f.br(2)
    f.end()
    f.end()

    # UTF-8 LS / PS: 0xE2 0x80 0xA8 / 0xE2 0x80 0xA9 (3 bytes)
    f.local_get(C).i32_const(0xE2).i32_eq()
    f.local_get(I).i32_const(2).i32_add().local_get(END).i32_lt_s().i32_and().if_()
    f.local_get(I).i32_const(1).i32_add().i32_load8_u().i32_const(0x80).i32_eq()
    f.local_get(I).i32_const(2).i32_add().i32_load8_u().i32_const(0xA8).i32_eq()
    f.local_get(I).i32_const(2).i32_add().i32_load8_u().i32_const(0xA9).i32_eq().i32_or()
    f.i32_and().if_()
    f.local_get(I).i32_const(3).i32_add().local_set(I)
    f.br(2)
    f.end()
    f.end()

    # UTF-8 BOM (U+FEFF): 0xEF 0xBB 0xBF (3 bytes)
    f.local_get(C).i32_const(0xEF).i32_eq()
    f.local_get(I).i32_const(2).i32_add().local_get(END).i32_lt_s().i32_and().if_()
    f.local_get(I).i32_const(1).i32_add().i32_load8_u().i32_const(0xBB).i32_eq()
    f.local_get(I).i32_const(2).i32_add().i32_load8_u().i32_const(0xBF).i32_eq()
    f.i32_and().if_()
    f.local_get(I).i32_const(3).i32_add().local_set(I)
    f.br(2)
    f.end()
    f.end()

    f.end()
    f.end()
