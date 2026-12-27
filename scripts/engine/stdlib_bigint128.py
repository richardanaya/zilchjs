"""DOD 128-bit signed-magnitude BigInt engine (2048-slot SoA arena).

Linear memory layout (from layout.py):
  - BI_LO_BASE   = 0x5C000  (u64[2048])
  - BI_HI_BASE   = 0x05000  (u64[2048])
  - BI_SIGN_BASE = 0x45000  (u8[2048], 0 = non-negative, 1 = negative; zero always 0)
  - ST_BI_COUNT  = 0x45800  (u32, allocated slot count 0..2048)

Exports 6 WasmFunc builders matching FN_BI_* indices in layout.py:
  - build_bi_parse()  : (off: i32, len: i32) -> bi_id: i32
  - build_bi_neg()    : (bi_id: i32) -> new_bi_id: i32
  - build_bi_binop()  : (a_id: i32, b_id: i32, op: i32) -> res_id: i32 (-1 on div/mod by 0)
  - build_bi_eq()     : (a_id: i32, b_id: i32) -> i32 (0 | 1)
  - build_bi_to_str() : (bi_id: i32) -> str_id: i32
  - build_bi_to_f64() : (bi_id: i32) -> f64
"""

from .wasm_emit import WasmFunc, I32, I64, F64
from .layout import (
    BI_LO_BASE,
    BI_HI_BASE,
    BI_SIGN_BASE,
    ST_BI_COUNT,
    FN_STR_ALLOC,
)

# Scratch buffer end for decimal formatting: writes backwards in [0x2F78..0x2F9F]
# strictly inside the free scratch window 0x2F60..0x2F9F (64 bytes >= 40 max chars).
BI_STR_SCRATCH_END = 0x2FA0


def _emit_bi_alloc_store(
    f: WasmFunc, id_loc: int, lo_loc: int, hi_loc: int, sign_loc: int
) -> None:
    """Allocate a BigInt arena slot (< 2048), store (lo, hi, sign), leave slot in id_loc."""
    f.i32_const(ST_BI_COUNT).i32_load().local_tee(id_loc)
    f.i32_const(2048).i32_ge_u().if_()
    f.i32_const(2047).local_set(id_loc)
    f.else_()
    f.i32_const(ST_BI_COUNT).local_get(id_loc).i32_const(1).i32_add().i32_store()
    f.end()

    f.i32_const(BI_LO_BASE).local_get(id_loc).i32_const(3).i32_shl().i32_add()
    f.local_get(lo_loc).i64_store()
    f.i32_const(BI_HI_BASE).local_get(id_loc).i32_const(3).i32_shl().i32_add()
    f.local_get(hi_loc).i64_store()
    f.i32_const(BI_SIGN_BASE).local_get(id_loc).i32_add()
    f.local_get(sign_loc).i32_store8()


def build_bi_parse() -> WasmFunc:
    """bi_parse(off: i32, len: i32) -> bi_id: i32

    Parses JS BigInt literal text [off .. off + len) (excluding trailing 'n',
    though an optional trailing 'n' is also safely stripped; supports decimal,
    0x/0X hex, 0b/0B binary, 0o/0O octal, and skips '_' numeric separators)
    into exact 128-bit unsigned magnitude (hi: u64, lo: u64) with sign = 0.
    """
    f = WasmFunc([I32, I32], [I32], [(8, I32), (7, I64)])
    (
        OFF, LEN,
        POS, END, RADIX, CH, DIG, SIGN, ID, SHIFT,
        LO, HI, LO2, HI2, LO8, HI8, TMP,
    ) = range(17)

    f.local_get(OFF).local_set(POS)
    f.local_get(OFF).local_get(LEN).i32_add().local_set(END)
    f.i32_const(0).local_set(SIGN)
    f.i64_const(0).local_set(LO)
    f.i64_const(0).local_set(HI)

    # Strip optional trailing 'n' (110) if present
    f.local_get(POS).local_get(END).i32_lt_s().if_()
    f.local_get(END).i32_const(1).i32_sub().i32_load8_u().i32_const(110).i32_eq().if_()
    f.local_get(END).i32_const(1).i32_sub().local_set(END)
    f.end().end()

    # Optional leading '-' (45) / '+' (43); unsigned literals leave SIGN = 0
    f.local_get(POS).local_get(END).i32_lt_s().if_()
    f.local_get(POS).i32_load8_u().local_tee(CH).i32_const(45).i32_eq().if_()
    f.i32_const(1).local_set(SIGN)
    f.local_get(POS).i32_const(1).i32_add().local_set(POS)
    f.else_()
    f.local_get(CH).i32_const(43).i32_eq().if_()
    f.local_get(POS).i32_const(1).i32_add().local_set(POS)
    f.end().end().end()

    # Detect radix prefix: 0x/0X (16), 0b/0B (2), 0o/0O (8), else decimal (10)
    f.i32_const(10).local_set(RADIX)
    f.i32_const(0).local_set(SHIFT)
    f.local_get(POS).i32_const(2).i32_add().local_get(END).i32_le_s().if_()
    f.local_get(POS).i32_load8_u().i32_const(48).i32_eq().if_()
    f.local_get(POS).i32_const(1).i32_add().i32_load8_u().local_set(CH)
    # 0x / 0X
    f.local_get(CH).i32_const(120).i32_eq()
    f.local_get(CH).i32_const(88).i32_eq().i32_or().if_()
    f.i32_const(16).local_set(RADIX)
    f.i32_const(4).local_set(SHIFT)
    f.local_get(POS).i32_const(2).i32_add().local_set(POS)
    f.else_()
    # 0b / 0B
    f.local_get(CH).i32_const(98).i32_eq()
    f.local_get(CH).i32_const(66).i32_eq().i32_or().if_()
    f.i32_const(2).local_set(RADIX)
    f.i32_const(1).local_set(SHIFT)
    f.local_get(POS).i32_const(2).i32_add().local_set(POS)
    f.else_()
    # 0o / 0O
    f.local_get(CH).i32_const(111).i32_eq()
    f.local_get(CH).i32_const(79).i32_eq().i32_or().if_()
    f.i32_const(8).local_set(RADIX)
    f.i32_const(3).local_set(SHIFT)
    f.local_get(POS).i32_const(2).i32_add().local_set(POS)
    f.end().end().end()
    f.end().end()

    # Main digit scan loop
    f.block().loop()
    f.local_get(POS).local_get(END).i32_ge_s().br_if(1)
    f.local_get(POS).i32_load8_u().local_set(CH)
    f.local_get(POS).i32_const(1).i32_add().local_set(POS)

    # Skip '_' (95) numeric separators
    f.local_get(CH).i32_const(95).i32_eq().br_if(0)

    # Decode digit in 0..15, or -1 if non-digit
    f.i32_const(-1).local_set(DIG)
    f.local_get(CH).i32_const(48).i32_ge_s()
    f.local_get(CH).i32_const(57).i32_le_s().i32_and().if_()
    f.local_get(CH).i32_const(48).i32_sub().local_set(DIG)
    f.else_()
    f.local_get(CH).i32_const(97).i32_ge_s()
    f.local_get(CH).i32_const(102).i32_le_s().i32_and().if_()
    f.local_get(CH).i32_const(87).i32_sub().local_set(DIG)
    f.else_()
    f.local_get(CH).i32_const(65).i32_ge_s()
    f.local_get(CH).i32_const(70).i32_le_s().i32_and().if_()
    f.local_get(CH).i32_const(55).i32_sub().local_set(DIG)
    f.end().end().end()

    # Break on invalid digit or digit >= RADIX
    f.local_get(DIG).i32_const(0).i32_lt_s()
    f.local_get(DIG).local_get(RADIX).i32_ge_s().i32_or().br_if(1)

    f.local_get(RADIX).i32_const(10).i32_eq().if_()
    # Exact 128-bit * 10 + DIG:
    # (HI2, LO2) = (HI, LO) << 1
    f.local_get(HI).i64_const(1).i64_shl()
    f.local_get(LO).i64_const(63).i64_shr_u().i64_or().local_set(HI2)
    f.local_get(LO).i64_const(1).i64_shl().local_set(LO2)
    # (HI8, LO8) = (HI, LO) << 3
    f.local_get(HI).i64_const(3).i64_shl()
    f.local_get(LO).i64_const(61).i64_shr_u().i64_or().local_set(HI8)
    f.local_get(LO).i64_const(3).i64_shl().local_set(LO8)
    # (HI, LO) = (HI2, LO2) + (HI8, LO8) with unsigned carry
    f.local_get(LO2).local_get(LO8).i64_add().local_tee(LO)
    f.local_get(LO2).i64_lt_u().i64_extend_i32_u()
    f.local_get(HI2).local_get(HI8).i64_add().i64_add().local_set(HI)
    # (HI, LO) += DIG with unsigned carry
    f.local_get(LO).local_get(DIG).i64_extend_i32_u().i64_add().local_tee(TMP)
    f.local_get(LO).i64_lt_u().i64_extend_i32_u()
    f.local_get(HI).i64_add().local_set(HI)
    f.local_get(TMP).local_set(LO)
    f.else_()
    # Exact 128-bit power-of-two shift: hex (4), oct (3), bin (1)
    f.local_get(HI).local_get(SHIFT).i64_extend_i32_u().i64_shl()
    f.local_get(LO).i32_const(64).local_get(SHIFT).i32_sub().i64_extend_i32_u().i64_shr_u()
    f.i64_or().local_set(HI)
    f.local_get(LO).local_get(SHIFT).i64_extend_i32_u().i64_shl()
    f.local_get(DIG).i64_extend_i32_u().i64_or().local_set(LO)
    f.end()

    f.br(0)
    f.end().end()

    # Normalize zero to sign = 0
    f.local_get(LO).local_get(HI).i64_or().i64_eqz().if_()
    f.i32_const(0).local_set(SIGN)
    f.end()

    _emit_bi_alloc_store(f, ID, LO, HI, SIGN)
    f.local_get(ID)
    return f


def build_bi_neg() -> WasmFunc:
    """bi_neg(bi_id: i32) -> new_bi_id: i32

    Negates a 128-bit BigInt, keeping -0n normalized to sign = 0.
    """
    f = WasmFunc([I32], [I32], [(2, I32), (2, I64)])
    A, SIGN, ID, LO, HI = range(5)

    f.i32_const(BI_LO_BASE).local_get(A).i32_const(3).i32_shl().i32_add().i64_load().local_set(LO)
    f.i32_const(BI_HI_BASE).local_get(A).i32_const(3).i32_shl().i32_add().i64_load().local_set(HI)
    f.i32_const(BI_SIGN_BASE).local_get(A).i32_add().i32_load8_u().local_set(SIGN)

    f.local_get(LO).local_get(HI).i64_or().i64_eqz().if_()
    f.i32_const(0).local_set(SIGN)
    f.else_()
    f.local_get(SIGN).i32_const(1).i32_xor().local_set(SIGN)
    f.end()

    _emit_bi_alloc_store(f, ID, LO, HI, SIGN)
    f.local_get(ID)
    return f


def build_bi_binop() -> WasmFunc:
    """bi_binop(a_id: i32, b_id: i32, op: i32) -> res_id: i32

    op: 0 = add, 1 = sub, 2 = mul, 3 = div, 4 = mod.
    Returns -1 on division/modulo by zero (caller throws RangeError).
    """
    f = WasmFunc([I32, I32, I32], [I32], [(5, I32), (15, I64)])
    (
        A, B, OP,
        ASIGN, BSIGN, RSIGN, ID, I,
        ALO, AHI, BLO, BHI, RLO, RHI,
        A0, A1, B0, B1, P00, P01, P10, P11, MID,
    ) = range(23)
    # Reuse scratch i64 locals for div/mod & borrow
    QLO, QHI, REMLO, REMHI, INBIT, BORROW = A0, A1, B0, B1, P00, P01

    # Load operand A
    f.i32_const(BI_LO_BASE).local_get(A).i32_const(3).i32_shl().i32_add().i64_load().local_set(ALO)
    f.i32_const(BI_HI_BASE).local_get(A).i32_const(3).i32_shl().i32_add().i64_load().local_set(AHI)
    f.i32_const(BI_SIGN_BASE).local_get(A).i32_add().i32_load8_u().local_set(ASIGN)
    # Load operand B
    f.i32_const(BI_LO_BASE).local_get(B).i32_const(3).i32_shl().i32_add().i64_load().local_set(BLO)
    f.i32_const(BI_HI_BASE).local_get(B).i32_const(3).i32_shl().i32_add().i64_load().local_set(BHI)
    f.i32_const(BI_SIGN_BASE).local_get(B).i32_add().i32_load8_u().local_set(BSIGN)

    # sub (op == 1): flip b_sign (if b != 0) and fall into add (op = 0)
    f.local_get(OP).i32_const(1).i32_eq().if_()
    f.local_get(BLO).local_get(BHI).i64_or().i64_eqz().i32_eqz().if_()
    f.local_get(BSIGN).i32_const(1).i32_xor().local_set(BSIGN)
    f.end()
    f.i32_const(0).local_set(OP)
    f.end()

    f.local_get(OP).i32_eqz().if_()
    # --- ADD (op == 0) ---
    f.local_get(ASIGN).local_get(BSIGN).i32_eq().if_()
    # Same sign: 128-bit unsigned addition
    f.local_get(ALO).local_get(BLO).i64_add().local_tee(RLO)
    f.local_get(ALO).i64_lt_u().i64_extend_i32_u()
    f.local_get(AHI).local_get(BHI).i64_add().i64_add().local_set(RHI)
    f.local_get(ASIGN).local_set(RSIGN)
    f.else_()
    # Opposite signs: compare unsigned magnitudes |a| >= |b|
    f.local_get(AHI).local_get(BHI).i64_gt_u()
    f.local_get(AHI).local_get(BHI).i64_eq()
    f.local_get(ALO).local_get(BLO).i64_ge_u().i32_and()
    f.i32_or().if_()
    # |a| >= |b|
    f.local_get(ALO).local_get(BLO).i64_lt_u().i64_extend_i32_u().local_set(BORROW)
    f.local_get(ALO).local_get(BLO).i64_sub().local_set(RLO)
    f.local_get(AHI).local_get(BHI).i64_sub().local_get(BORROW).i64_sub().local_set(RHI)
    f.local_get(ASIGN).local_set(RSIGN)
    f.else_()
    # |b| > |a|
    f.local_get(BLO).local_get(ALO).i64_lt_u().i64_extend_i32_u().local_set(BORROW)
    f.local_get(BLO).local_get(ALO).i64_sub().local_set(RLO)
    f.local_get(BHI).local_get(AHI).i64_sub().local_get(BORROW).i64_sub().local_set(RHI)
    f.local_get(BSIGN).local_set(RSIGN)
    f.end()
    f.end()

    f.else_()
    f.local_get(OP).i32_const(2).i32_eq().if_()
    # --- MUL (op == 2): exact 128-bit product mod 2^128 ---
    f.local_get(ALO).i64_const(0xFFFFFFFF).i64_and().local_set(A0)
    f.local_get(ALO).i64_const(32).i64_shr_u().local_set(A1)
    f.local_get(BLO).i64_const(0xFFFFFFFF).i64_and().local_set(B0)
    f.local_get(BLO).i64_const(32).i64_shr_u().local_set(B1)

    f.local_get(A0).local_get(B0).i64_mul().local_set(P00)
    f.local_get(A0).local_get(B1).i64_mul().local_set(P01)
    f.local_get(A1).local_get(B0).i64_mul().local_set(P10)
    f.local_get(A1).local_get(B1).i64_mul().local_set(P11)

    # mid = (p00 >> 32) + (p01 & 0xFFFFFFFF) + (p10 & 0xFFFFFFFF)
    f.local_get(P00).i64_const(32).i64_shr_u()
    f.local_get(P01).i64_const(0xFFFFFFFF).i64_and().i64_add()
    f.local_get(P10).i64_const(0xFFFFFFFF).i64_and().i64_add()
    f.local_set(MID)

    # r_lo = (p00 & 0xFFFFFFFF) | (mid << 32)
    f.local_get(P00).i64_const(0xFFFFFFFF).i64_and()
    f.local_get(MID).i64_const(32).i64_shl().i64_or().local_set(RLO)

    # r_hi = p11 + (p01 >> 32) + (p10 >> 32) + (mid >> 32) + a_hi*b_lo + a_lo*b_hi
    f.local_get(P11)
    f.local_get(P01).i64_const(32).i64_shr_u().i64_add()
    f.local_get(P10).i64_const(32).i64_shr_u().i64_add()
    f.local_get(MID).i64_const(32).i64_shr_u().i64_add()
    f.local_get(AHI).local_get(BLO).i64_mul().i64_add()
    f.local_get(ALO).local_get(BHI).i64_mul().i64_add()
    f.local_set(RHI)

    f.local_get(ASIGN).local_get(BSIGN).i32_xor().local_set(RSIGN)

    f.else_()
    # --- DIV (op == 3) & MOD (op == 4) ---
    # Division by zero -> return -1
    f.local_get(BLO).local_get(BHI).i64_or().i64_eqz().if_()
    f.i32_const(-1).ret()
    f.end()

    # Fast path when both operands fit in u64 (a_hi == 0 && b_hi == 0)
    f.local_get(AHI).local_get(BHI).i64_or().i64_eqz().if_()
    f.local_get(OP).i32_const(3).i32_eq().if_()
    f.local_get(ALO).local_get(BLO).i64_div_u().local_set(RLO)
    f.else_()
    f.local_get(ALO).local_get(BLO).i64_rem_u().local_set(RLO)
    f.end()
    f.i64_const(0).local_set(RHI)
    f.else_()
    # Full 128-bit unsigned binary long division (128 iterations)
    f.i64_const(0).local_set(QLO)
    f.i64_const(0).local_set(QHI)
    f.i64_const(0).local_set(REMLO)
    f.i64_const(0).local_set(REMHI)
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).i32_const(128).i32_ge_s().br_if(1)
    # Extract MSB of dividend (AHI, ALO) and shift dividend left by 1
    f.local_get(AHI).i64_const(63).i64_shr_u().local_set(INBIT)
    f.local_get(AHI).i64_const(1).i64_shl()
    f.local_get(ALO).i64_const(63).i64_shr_u().i64_or().local_set(AHI)
    f.local_get(ALO).i64_const(1).i64_shl().local_set(ALO)
    # Shift remainder left by 1 and bring in MSB of dividend
    f.local_get(REMHI).i64_const(1).i64_shl()
    f.local_get(REMLO).i64_const(63).i64_shr_u().i64_or().local_set(REMHI)
    f.local_get(REMLO).i64_const(1).i64_shl().local_get(INBIT).i64_or().local_set(REMLO)
    # Shift quotient left by 1
    f.local_get(QHI).i64_const(1).i64_shl()
    f.local_get(QLO).i64_const(63).i64_shr_u().i64_or().local_set(QHI)
    f.local_get(QLO).i64_const(1).i64_shl().local_set(QLO)
    # If rem >= b: rem -= b; q |= 1
    f.local_get(REMHI).local_get(BHI).i64_gt_u()
    f.local_get(REMHI).local_get(BHI).i64_eq()
    f.local_get(REMLO).local_get(BLO).i64_ge_u().i32_and()
    f.i32_or().if_()
    f.local_get(REMLO).local_get(BLO).i64_lt_u().i64_extend_i32_u().local_set(BORROW)
    f.local_get(REMLO).local_get(BLO).i64_sub().local_set(REMLO)
    f.local_get(REMHI).local_get(BHI).i64_sub().local_get(BORROW).i64_sub().local_set(REMHI)
    f.local_get(QLO).i64_const(1).i64_or().local_set(QLO)
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.local_get(OP).i32_const(3).i32_eq().if_()
    f.local_get(QLO).local_set(RLO)
    f.local_get(QHI).local_set(RHI)
    f.else_()
    f.local_get(REMLO).local_set(RLO)
    f.local_get(REMHI).local_set(RHI)
    f.end()
    f.end()

    # Truncated toward zero: div sign = a_sign ^ b_sign, mod sign = a_sign
    f.local_get(OP).i32_const(3).i32_eq().if_()
    f.local_get(ASIGN).local_get(BSIGN).i32_xor().local_set(RSIGN)
    f.else_()
    f.local_get(ASIGN).local_set(RSIGN)
    f.end()
    f.end()
    f.end()

    # Normalize zero: if r_lo == 0 && r_hi == 0, force r_sign = 0
    f.local_get(RLO).local_get(RHI).i64_or().i64_eqz().if_()
    f.i32_const(0).local_set(RSIGN)
    f.end()

    _emit_bi_alloc_store(f, ID, RLO, RHI, RSIGN)
    f.local_get(ID)
    return f


def build_bi_eq() -> WasmFunc:
    """bi_eq(a_id: i32, b_id: i32) -> i32 (1 iff exact 128-bit signed-magnitude match)."""
    f = WasmFunc([I32, I32], [I32], [])
    A, B = 0, 1

    f.i32_const(BI_SIGN_BASE).local_get(A).i32_add().i32_load8_u()
    f.i32_const(BI_SIGN_BASE).local_get(B).i32_add().i32_load8_u()
    f.i32_eq()
    f.i32_const(BI_LO_BASE).local_get(A).i32_const(3).i32_shl().i32_add().i64_load()
    f.i32_const(BI_LO_BASE).local_get(B).i32_const(3).i32_shl().i32_add().i64_load()
    f.i64_eq()
    f.i32_and()
    f.i32_const(BI_HI_BASE).local_get(A).i32_const(3).i32_shl().i32_add().i64_load()
    f.i32_const(BI_HI_BASE).local_get(B).i32_const(3).i32_shl().i32_add().i64_load()
    f.i64_eq()
    f.i32_and()
    return f


def build_bi_to_str() -> WasmFunc:
    """bi_to_str(bi_id: i32) -> str_id: i32

    Formats exact 128-bit signed decimal string in scratch buffer 0x2F60..0x2F9F
    (writing backwards from 0x2FA0) and interns it via FN_STR_ALLOC.
    """
    f = WasmFunc([I32], [I32], [(2, I32), (8, I64)])
    A, SIGN, POS, LO, HI, QHI, RHI, T1, Q1, R1, T0 = range(11)

    f.i32_const(BI_LO_BASE).local_get(A).i32_const(3).i32_shl().i32_add().i64_load().local_set(LO)
    f.i32_const(BI_HI_BASE).local_get(A).i32_const(3).i32_shl().i32_add().i64_load().local_set(HI)
    f.i32_const(BI_SIGN_BASE).local_get(A).i32_add().i32_load8_u().local_set(SIGN)

    f.i32_const(BI_STR_SCRATCH_END).local_set(POS)

    f.local_get(LO).local_get(HI).i64_or().i64_eqz().if_()
    # Value is 0 -> "0"
    f.local_get(POS).i32_const(1).i32_sub().local_tee(POS).i32_const(48).i32_store8()
    f.else_()
    # Repeated exact 128-bit divmod by 10
    f.block().loop()
    f.local_get(LO).local_get(HI).i64_or().i64_eqz().br_if(1)
    # q_hi = hi / 10, r_hi = hi % 10
    f.local_get(HI).i64_const(10).i64_div_u().local_set(QHI)
    f.local_get(HI).i64_const(10).i64_rem_u().local_set(RHI)
    # t1 = (r_hi << 32) | (lo >> 32); q1 = t1 / 10; r1 = t1 % 10
    f.local_get(RHI).i64_const(32).i64_shl()
    f.local_get(LO).i64_const(32).i64_shr_u().i64_or().local_set(T1)
    f.local_get(T1).i64_const(10).i64_div_u().local_set(Q1)
    f.local_get(T1).i64_const(10).i64_rem_u().local_set(R1)
    # t0 = (r1 << 32) | (lo & 0xFFFFFFFF); q0 = t0 / 10; digit = t0 % 10
    f.local_get(R1).i64_const(32).i64_shl()
    f.local_get(LO).i64_const(0xFFFFFFFF).i64_and().i64_or().local_set(T0)
    # lo = (q1 << 32) | q0; hi = q_hi
    f.local_get(Q1).i64_const(32).i64_shl()
    f.local_get(T0).i64_const(10).i64_div_u().i64_or().local_set(LO)
    f.local_get(QHI).local_set(HI)
    # Store ASCII digit backwards
    f.local_get(POS).i32_const(1).i32_sub().local_tee(POS)
    f.local_get(T0).i64_const(10).i64_rem_u().i32_wrap_i64().i32_const(48).i32_add().i32_store8()
    f.br(0)
    f.end().end()

    # Prepend '-' if negative
    f.local_get(SIGN).if_()
    f.local_get(POS).i32_const(1).i32_sub().local_tee(POS).i32_const(45).i32_store8()
    f.end()
    f.end()

    f.local_get(POS).i32_const(BI_STR_SCRATCH_END).local_get(POS).i32_sub().call(FN_STR_ALLOC)
    return f


def build_bi_to_f64() -> WasmFunc:
    """bi_to_f64(bi_id: i32) -> f64

    Converts 128-bit signed-magnitude BigInt to IEEE-754 f64.
    """
    f = WasmFunc([I32], [F64], [(1, I32), (1, F64)])
    A, SIGN, VAL = range(3)

    f.i32_const(BI_HI_BASE).local_get(A).i32_const(3).i32_shl().i32_add().i64_load()
    f.f64_convert_i64_u().f64_const(18446744073709551616.0).f64_mul()
    f.i32_const(BI_LO_BASE).local_get(A).i32_const(3).i32_shl().i32_add().i64_load()
    f.f64_convert_i64_u().f64_add().local_set(VAL)

    f.i32_const(BI_SIGN_BASE).local_get(A).i32_add().i32_load8_u().local_set(SIGN)
    f.local_get(SIGN).if_()
    f.local_get(VAL).f64_neg().local_set(VAL)
    f.end()

    f.local_get(VAL)
    return f
