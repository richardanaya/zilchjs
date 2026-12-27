"""WASM helper for ES2021 numeric separators (`_`, ASCII 95) in number/BigInt literals.

Supports decimal, hex (0x), binary (0b), octal (0o), and BigInt (e.g. 1_000n)
literals while rejecting leading, trailing, and consecutive underscores with -1.
"""

from .wasm_emit import WasmFunc


def _emit_is_radix_digit(f: WasmFunc, C: int, radix: int) -> None:
    """Push 1 if local C is a valid digit for `radix` (2, 8, 10, or 16), else 0."""
    if radix == 2:
        f.local_get(C).i32_const(48).i32_ge_s()
        f.local_get(C).i32_const(49).i32_le_s()
        f.i32_and()
    elif radix == 8:
        f.local_get(C).i32_const(48).i32_ge_s()
        f.local_get(C).i32_const(55).i32_le_s()
        f.i32_and()
    elif radix == 10:
        f.local_get(C).i32_const(48).i32_ge_s()
        f.local_get(C).i32_const(57).i32_le_s()
        f.i32_and()
    elif radix == 16:
        # '0'..'9'
        f.local_get(C).i32_const(48).i32_ge_s()
        f.local_get(C).i32_const(57).i32_le_s()
        f.i32_and()
        # 'a'..'f'
        f.local_get(C).i32_const(97).i32_ge_s()
        f.local_get(C).i32_const(102).i32_le_s()
        f.i32_and()
        f.i32_or()
        # 'A'..'F'
        f.local_get(C).i32_const(65).i32_ge_s()
        f.local_get(C).i32_const(70).i32_le_s()
        f.i32_and()
        f.i32_or()
    else:
        raise ValueError(f"Unsupported radix: {radix}")


def emit_lex_skip_num_sep(
    f: WasmFunc,
    I: int,
    END: int,
    C: int,
    radix: int = 10,
    prev_start: int | None = None,
) -> None:
    """Emit WASM instructions to validate and skip a `_` (95) numeric separator.

    Intended to be called inside a digit-scanning loop in `lexer.py` after
    checking `I < END`:
      - Loads `mem[I]` into `C`.
      - If `C == 95` (`_`):
        * Rejects a leading separator (`I == prev_start`, if `prev_start` is given)
          by returning `-1`.
        * Advances `I` by 1.
        * Rejects a trailing separator at EOF (`I >= END`) by returning `-1`.
        * Loads the next byte into `C`.
        * Rejects double underscores (`C == 95`) by returning `-1`.
        * Rejects a trailing separator before any non-digit (including `n`, `.`,
          `e`/`E`, whitespace, or operators) by returning `-1`.
      - On return, `I` points to a non-separator byte and `C` holds `mem[I]`.
    """
    f.local_get(I).i32_load8_u().local_tee(C).i32_const(95).i32_eq().if_()
    if prev_start is not None:
        f.local_get(I).local_get(prev_start).i32_eq().if_()
        f.i32_const(-1).ret()
        f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.local_get(I).local_get(END).i32_ge_s().if_()
    f.i32_const(-1).ret()
    f.end()
    f.local_get(I).i32_load8_u().local_set(C)
    f.local_get(C).i32_const(95).i32_eq().if_()
    f.i32_const(-1).ret()
    f.end()
    _emit_is_radix_digit(f, C, radix)
    f.i32_eqz().if_()
    f.i32_const(-1).ret()
    f.end()
    f.end()
