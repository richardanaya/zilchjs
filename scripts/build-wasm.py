#!/usr/bin/env python3
"""
Build driver for zerolang-js-wasm.
Assembles build/js_vm.wasm and src/wasm32/*.hex from modular scripts/engine/*.py.
"""
import json
import os
from engine.wasm_emit import uleb, sleb, I32, F64
from engine.layout import *
from engine.leaves_pure import (
    build_leaf_is_ws, build_leaf_is_digit, build_leaf_is_hex_digit,
    build_leaf_is_ident_start, build_leaf_is_ident_part, build_leaf_is_truthy,
    build_leaf_tag_is_heap_ref, build_leaf_gc_word_off, build_leaf_gc_bit_mask,
    build_leaf_u16_decode, build_leaf_align8, build_leaf_pages_for_bytes,
    build_leaf_hex_val,
)
from engine.runtime import (
    build_leaf_strict_eq, build_leaf_emit_u8, build_leaf_to_number,
    build_leaf_loose_eq, build_leaf_patch_u16, build_leaf_find_local,
    build_leaf_find_upval, build_leaf_proto_lookup, build_leaf_alloc_obj,
    build_leaf_set_fn_pc, build_leaf_skip_ws_ptr, build_leaf_str_to_num,
    build_leaf_to_string, build_intern_ident, build_str_alloc,
    build_str_concat, build_str_eq, build_gc_mark,
    build_heap_grow, build_heap_alloc, build_rt_is_truthy, build_str_alloc_esc,
    build_gc_collect, build_alloc_obj_gc,
)
from engine.vm_regex_box import build_stdlib_new_regex_obj
from engine.stdlib import (
    build_stdlib_arr_sort, build_stdlib_obj_iter,
    build_stdlib_str_case, build_stdlib_str_match,
    build_stdlib_obj_assign, build_stdlib_str_replace,
    build_stdlib_arr_reverse, build_stdlib_arr_slice,
    build_stdlib_arr_concat, build_stdlib_str_repeat, build_stdlib_arr_flat,
    build_stdlib_str_pad, build_stdlib_arr_unshift,
    build_stdlib_str_trim_side, build_stdlib_arr_last_indexof,
)
from engine.stdlib_json import build_stdlib_json_parse_arr, build_stdlib_json_parse_obj
from engine.stdlib_regex import (
    build_stdlib_regex_match_here, build_stdlib_regex_test,
    build_stdlib_regex_search, build_stdlib_regex_exec,
)
from engine.stdlib_math import (
    build_leaf_math_clz32, build_leaf_math_imul, build_leaf_math_fround,
    build_leaf_math_sin, build_leaf_math_cos, build_leaf_math_exp, build_leaf_math_log,
    build_leaf_math_log2, build_leaf_math_log10, build_leaf_math_cbrt,
    build_leaf_math_hypot, build_leaf_math_atan,
    build_leaf_math_sinh, build_leaf_math_cosh, build_leaf_math_tanh,
    build_leaf_math_expm1, build_leaf_math_log1p,
    build_leaf_math_atan2, build_leaf_math_asin, build_leaf_math_acos,
    build_leaf_math_asinh, build_leaf_math_acosh, build_leaf_math_atanh,
)
from engine.stdlib_date import (
    build_stdlib_date_utc, build_stdlib_date_get_part,
    build_stdlib_date_to_iso, build_stdlib_date_parse,
)
from engine.stdlib_array import (
    build_stdlib_arr_splice, build_stdlib_arr_to_reversed,
    build_stdlib_arr_copy_within, build_stdlib_arr_to_sorted,
    build_stdlib_arr_with, build_stdlib_arr_to_spliced, build_stdlib_arr_keys, build_stdlib_arr_entries,
)
from engine.stdlib_string import (
    build_stdlib_str_replace_all, build_stdlib_num_to_radix, build_stdlib_num_to_fixed,
    build_stdlib_str_from_codepoint, build_stdlib_str_substr, build_stdlib_str_last_indexof,
    build_stdlib_encode_uri_comp, build_stdlib_decode_uri_comp,
    build_stdlib_btoa, build_stdlib_atob,
    build_stdlib_math_random, build_stdlib_str_locale_cmp,
    build_leaf_num_is_int, build_leaf_num_is_safe_int, build_stdlib_num_to_exp,
    build_stdlib_parse_int, build_stdlib_str_indexof_from,
)
from engine.stdlib_object import (
    build_stdlib_obj_from_entries, build_stdlib_str_codepoint_at,
    build_stdlib_obj_get_proto, build_stdlib_obj_set_proto,
    build_stdlib_obj_freeze, build_stdlib_obj_is_frozen,
    build_stdlib_obj_seal, build_stdlib_obj_is_sealed,
    build_stdlib_obj_prevent_ext, build_stdlib_obj_is_ext,
    build_stdlib_reflect_own_keys, build_stdlib_reflect_has,
    build_stdlib_obj_def_prop, build_stdlib_obj_get_desc, build_stdlib_is_proto_of,
    build_stdlib_obj_def_props, build_stdlib_obj_get_descs,
    build_stdlib_acc_new, build_stdlib_find_prim_method,
    build_stdlib_obj_can_mutate, build_stdlib_obj_can_delete,
    build_stdlib_reflect_get, build_stdlib_reflect_set, build_stdlib_reflect_del,
    build_stdlib_obj_get_own_syms, build_stdlib_new_error, build_stdlib_is_error,
    build_stdlib_deep_clone,
)
from engine.stdlib_fn_bind import build_stdlib_fn_bind, build_stdlib_fn_bind_prep
from engine.stdlib_proxy import build_proxy_new, build_proxy_find_trap, build_proxy_sym_to_str
from engine.stdlib_regex import (
    build_leaf_ascii_lower, build_stdlib_regex_match_here_flags,
    build_stdlib_regex_alt_search, build_stdlib_regex_alt_test,
    build_stdlib_regex_parse_flags, build_stdlib_regex_set_flags, build_stdlib_regex_split_flags,
    build_stdlib_str_replace_re, build_stdlib_regex_match_all,
    build_stdlib_str_split_re, build_stdlib_regex_flags_str,
)
from engine.stdlib_string import build_stdlib_num_to_precision
from engine.stdlib_generator import (
    build_gen_new, build_gen_result, build_gen_save, build_gen_restore,
)
from engine.stdlib_eval import build_stdlib_eval_compile
from engine.stdlib_collections import (
    build_stdlib_set_op, build_stdlib_set_from_arr,
    build_stdlib_set_delete, build_stdlib_set_clear,
    build_stdlib_map_has, build_stdlib_map_clear, build_stdlib_map_set,
)
from engine.stdlib_promise import (
    build_stdlib_promise_all, build_stdlib_promise_all_settled,
    build_stdlib_promise_race, build_stdlib_promise_any,
)
from engine.stdlib_typed_array import (
    build_stdlib_ta_fill, build_stdlib_ta_slice,
    build_stdlib_ta_reverse, build_stdlib_ta_indexof, build_stdlib_ta_join,
    build_stdlib_ta_set, build_stdlib_ta_last_indexof, build_stdlib_ta_at,
    build_stdlib_ta_byte_len, build_stdlib_ta_sort, build_stdlib_ta_copy_within,
    build_stdlib_ta_includes, build_stdlib_ta_to_reversed, build_stdlib_ta_to_sorted,
    build_stdlib_ta_with, build_stdlib_ta_to_hex, build_stdlib_ta_from_hex,
    build_stdlib_dv_get_i32, build_stdlib_dv_set_i32,
    build_stdlib_dv_get_f64, build_stdlib_dv_set_f64,
    build_stdlib_dv_get_u16, build_stdlib_dv_set_u16,
)
from engine.stdlib_date import (
    build_stdlib_date_to_utc_str, build_stdlib_date_to_date_str, build_stdlib_date_to_time_str,
)
from engine.stdlib_array import (
    build_stdlib_arr_from, build_stdlib_arr_flat_depth, build_stdlib_arr_includes_from,
)
from engine.stdlib_symbol_reg import build_stdlib_sym_for, build_stdlib_sym_key_for
from engine.stdlib_es2025_utils import build_stdlib_regex_escape, build_stdlib_math_sum_precise
from engine.stdlib_bigint_ops import build_stdlib_bigint_as_int_n
from engine.stdlib_str_raw import build_stdlib_str_to_codepoints
from engine.stdlib_math_f16 import build_leaf_math_f16round
from engine.stdlib_atomics import (
    build_stdlib_atomics_op, build_stdlib_atomics_cmpxchg,
    build_stdlib_atomics_wait, build_stdlib_atomics_notify,
)
from engine.leaves_mt import (
    build_leaf_mt_tls_base, build_leaf_mt_chunk_end,
    build_leaf_mt_sab_addr, build_leaf_mt_cacheline_addr,
)
from engine.vm_mt import build_vm_exec_mt
from engine.mt_pool import (
    build_mt_steal_loop, build_mt_dispatch,
    build_mt_pool_worker, build_mt_selftest, build_mt_pool_shutdown,
)
from engine.stdlib_bigint128 import (
    build_bi_parse, build_bi_neg, build_bi_binop,
    build_bi_eq, build_bi_to_str, build_bi_to_f64,
)
from engine.lex_scope import (
    build_lex_resolve_sym, build_lex_push_scope, build_lex_pop_scope,
    build_lex_bind_sym, build_lex_prescan_block,
)
from engine.stmt_dstr_rec import build_parse_dstr_pattern, build_stdlib_obj_rest
from engine.str_esc_unicode import build_str_alloc_esc_unicode
from engine.vm_toprim_sym_hint import build_stdlib_find_prim_v3
from engine.rt_float_str import build_leaf_to_string_v2
from engine.lexer import build_lex
from engine.compiler_expr import build_parse_expr
from engine.compiler_stmt import build_parse_stmt
from engine.vm import build_vm_exec, build_eval
from engine.opt_peephole import build_opt_peephole

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def section(sec_id: int, payload: bytes) -> bytes:
    return bytes([sec_id]) + uleb(len(payload)) + payload


def main():
    funcs = [
        ("leaf_is_ws",           build_leaf_is_ws(),           0),  # (i32) -> i32
        ("leaf_is_digit",        build_leaf_is_digit(),        0),  # (i32) -> i32
        ("leaf_is_hex_digit",    build_leaf_is_hex_digit(),    0),  # (i32) -> i32
        ("leaf_is_ident_start",  build_leaf_is_ident_start(),  0),  # (i32) -> i32
        ("leaf_is_ident_part",   build_leaf_is_ident_part(),   0),  # (i32) -> i32
        ("leaf_is_truthy",       build_leaf_is_truthy(),       1),  # (i32, f64) -> i32
        ("leaf_tag_is_heap_ref", build_leaf_tag_is_heap_ref(), 0),  # (i32) -> i32
        ("leaf_gc_word_off",     build_leaf_gc_word_off(),     0),  # (i32) -> i32
        ("leaf_gc_bit_mask",     build_leaf_gc_bit_mask(),     0),  # (i32) -> i32
        ("leaf_u16_decode",       build_leaf_u16_decode(),       4),  # (i32, i32) -> i32
        ("leaf_align8",           build_leaf_align8(),           0),  # (i32) -> i32
        ("leaf_pages_for_bytes",  build_leaf_pages_for_bytes(),  0),  # (i32) -> i32
        ("leaf_hex_val",          build_leaf_hex_val(),          0),  # (i32) -> i32
        ("leaf_strict_eq",       build_leaf_strict_eq(),       2),  # (i32, f64, i32, f64) -> i32
        ("leaf_emit_u8",         build_leaf_emit_u8(),         3),  # (i32, i32, i32) -> i32
        ("leaf_to_number",       build_leaf_to_number(),       6),  # (i32, f64) -> f64
        ("leaf_loose_eq",        build_leaf_loose_eq(),        2),  # (i32, f64, i32, f64) -> i32
        ("leaf_patch_u16",       build_leaf_patch_u16(),       3),  # (i32, i32, i32) -> i32
        ("leaf_find_local",      build_leaf_find_local(),      0),  # (i32) -> i32
        ("leaf_find_upval",      build_leaf_find_upval(),      0),  # (i32) -> i32
        ("leaf_proto_lookup",    build_leaf_proto_lookup(),    4),  # (i32, i32) -> i32
        ("leaf_alloc_obj",       build_leaf_alloc_obj(),       0),  # (i32) -> i32
        ("leaf_set_fn_pc",       build_leaf_set_fn_pc(),       4),  # (i32, i32) -> i32
        ("leaf_skip_ws_ptr",     build_leaf_skip_ws_ptr(),     4),  # (i32, i32) -> i32
        ("leaf_str_to_num",      build_leaf_str_to_num(),      7),  # (i32) -> f64
        ("leaf_to_string",       build_leaf_to_string_v2(),    1),  # (i32, f64) -> i32
        ("intern_ident",         build_intern_ident(),         4),  # (i32, i32) -> i32
        ("str_alloc",            build_str_alloc(),            4),  # (i32, i32) -> i32
        ("str_concat",           build_str_concat(),           4),  # (i32, i32) -> i32
        ("str_eq",               build_str_eq(),               4),  # (i32, i32) -> i32
        ("gc_mark",              build_gc_mark(),              5),  # () -> i32
        ("heap_grow",            build_heap_grow(),            0),  # (i32) -> i32
        ("heap_alloc",           build_heap_alloc(),           0),  # (i32) -> i32
        ("stdlib_arr_sort",      build_stdlib_arr_sort(),      0),  # (i32) -> i32
        ("stdlib_obj_iter",      build_stdlib_obj_iter(),      4),  # (i32, i32) -> i32
        ("stdlib_str_case",      build_stdlib_str_case(),      4),  # (i32, i32) -> i32
        ("stdlib_str_match",     build_stdlib_str_match(),     3),  # (i32, i32, i32) -> i32
        ("stdlib_obj_assign",    build_stdlib_obj_assign(),    4),  # (i32, i32) -> i32
        ("stdlib_str_replace",   build_stdlib_str_replace(),   3),  # (i32, i32, i32) -> i32
        ("rt_is_truthy",         build_rt_is_truthy(),         1),  # (i32, f64) -> i32
        ("stdlib_arr_reverse",   build_stdlib_arr_reverse(),   0),  # (i32) -> i32
        ("stdlib_arr_slice",     build_stdlib_arr_slice(),     3),  # (i32, i32, i32) -> i32
        ("stdlib_arr_concat",    build_stdlib_arr_concat(),    4),  # (i32, i32) -> i32
        ("stdlib_str_repeat",    build_stdlib_str_repeat(),    4),  # (i32, i32) -> i32
        ("stdlib_arr_flat",      build_stdlib_arr_flat_depth(FN_STDLIB_ARR_FLAT), 4),  # (i32, i32) -> i32
        ("str_alloc_esc",        build_str_alloc_esc_unicode(), 4),  # (i32, i32) -> i32
        ("stdlib_str_pad",       build_stdlib_str_pad(),       8),  # (i32, i32, i32, i32) -> i32
        ("stdlib_arr_unshift",   build_stdlib_arr_unshift(),   9),  # (i32, i32, f64) -> i32
        ("stdlib_str_trim_side", build_stdlib_str_trim_side(), 4),  # (i32, i32) -> i32
        ("stdlib_arr_last_idx",  build_stdlib_arr_last_indexof(), 9),  # (i32, i32, f64) -> i32
        ("stdlib_json_arr",      build_stdlib_json_parse_arr(), 0),  # (i32) -> i32
        ("stdlib_regex_here",    build_stdlib_regex_match_here(FN_STDLIB_REGEX_HERE), 8),  # (i32, i32, i32, i32) -> i32
        ("stdlib_regex_test",    build_stdlib_regex_test(FN_STDLIB_REGEX_HERE), 4),  # (i32, i32) -> i32
        ("stdlib_json_obj",      build_stdlib_json_parse_obj(), 0),  # (i32) -> i32
        ("stdlib_regex_search",  build_stdlib_regex_search(FN_STDLIB_REGEX_HERE), 4),  # (i32, i32) -> i32
        ("stdlib_arr_splice",    build_stdlib_arr_splice(),     3),  # (i32, i32, i32) -> i32
        ("stdlib_regex_exec",    build_stdlib_regex_match_all(FN_STDLIB_REGEX_HERE_FLAGS, FN_STDLIB_REGEX_SPLIT_FLAGS), 4), # (i32,i32)->i32
        ("stdlib_str_rep_all",   build_stdlib_str_replace_all(), 3),  # (i32, i32, i32) -> i32
        ("leaf_math_clz32",      build_leaf_math_clz32(),       0),  # (i32) -> i32
        ("leaf_math_imul",       build_leaf_math_imul(),        4),  # (i32, i32) -> i32
        ("leaf_math_fround",     build_leaf_math_fround(),     10),  # (f64) -> f64
        ("leaf_math_sin",        build_leaf_math_sin(),        10),  # (f64) -> f64
        ("leaf_math_cos",        build_leaf_math_cos(),        10),  # (f64) -> f64
        ("leaf_math_exp",        build_leaf_math_exp(),        10),  # (f64) -> f64
        ("leaf_math_log",        build_leaf_math_log(),        10),  # (f64) -> f64
        ("stdlib_date_utc",      build_stdlib_date_utc(),      11),  # (i32, i32, i32) -> f64
        ("stdlib_date_part",     build_stdlib_date_get_part(), 12),  # (f64, i32) -> i32
        ("stdlib_obj_from_ent",  build_stdlib_obj_from_entries(), 0),  # (i32) -> i32
        ("stdlib_str_cp_at",     build_stdlib_str_codepoint_at(), 4),  # (i32, i32) -> i32
        ("leaf_math_log2",       build_leaf_math_log2(FN_LEAF_MATH_LOG), 10),  # (f64) -> f64
        ("leaf_math_log10",      build_leaf_math_log10(FN_LEAF_MATH_LOG), 10), # (f64) -> f64
        ("leaf_math_cbrt",       build_leaf_math_cbrt(),       10),  # (f64) -> f64
        ("leaf_math_hypot",      build_leaf_math_hypot(),      13),  # (f64, f64) -> f64
        ("leaf_math_atan",       build_leaf_math_atan(),       10),  # (f64) -> f64
        ("stdlib_num_radix",     build_stdlib_num_to_radix(),  12),  # (f64, i32) -> i32
        ("stdlib_num_fixed",     build_stdlib_num_to_fixed(),  12),  # (f64, i32) -> i32
        ("stdlib_arr_torev",     build_stdlib_arr_to_reversed(), 0), # (i32) -> i32
        ("stdlib_arr_cpwith",    build_stdlib_arr_copy_within(), 8), # (i32, i32, i32, i32) -> i32
        ("stdlib_arr_tosort",    build_stdlib_arr_to_sorted(),  0),  # (i32) -> i32
        ("stdlib_arr_with",      build_stdlib_arr_with(),      14),  # (i32, i32, i32, f64) -> i32
        ("leaf_math_sinh",       build_leaf_math_sinh(FN_LEAF_MATH_EXP), 10),  # (f64) -> f64
        ("leaf_math_cosh",       build_leaf_math_cosh(FN_LEAF_MATH_EXP), 10),  # (f64) -> f64
        ("leaf_math_tanh",       build_leaf_math_tanh(FN_LEAF_MATH_EXP), 10),  # (f64) -> f64
        ("leaf_math_expm1",      build_leaf_math_expm1(FN_LEAF_MATH_EXP), 10), # (f64) -> f64
        ("leaf_math_log1p",      build_leaf_math_log1p(FN_LEAF_MATH_LOG), 10), # (f64) -> f64
        ("leaf_math_atan2",      build_leaf_math_atan2(FN_LEAF_MATH_ATAN), 13), # (f64, f64) -> f64
        ("leaf_math_asin",       build_leaf_math_asin(FN_LEAF_MATH_ATAN), 10),  # (f64) -> f64
        ("leaf_math_acos",       build_leaf_math_acos(FN_LEAF_MATH_ATAN), 10),  # (f64) -> f64
        ("stdlib_enc_uri",       build_stdlib_encode_uri_comp(), 0),  # (i32) -> i32
        ("stdlib_dec_uri",       build_stdlib_decode_uri_comp(), 0),  # (i32) -> i32
        ("stdlib_btoa",          build_stdlib_btoa(),           0),   # (i32) -> i32
        ("stdlib_atob",          build_stdlib_atob(),           0),   # (i32) -> i32
        ("leaf_num_is_int",      build_leaf_num_is_int(),       1),   # (i32, f64) -> i32
        ("leaf_num_is_safe",     build_leaf_num_is_safe_int(),  1),   # (i32, f64) -> i32
        ("stdlib_arr_tosplice",  build_stdlib_arr_to_spliced(), 3),   # (i32, i32, i32) -> i32
        ("stdlib_str_from_cp",   build_stdlib_str_from_codepoint(), 0), # (i32) -> i32
        ("leaf_math_asinh",      build_leaf_math_asinh(FN_LEAF_MATH_LOG), 10), # (f64) -> f64
        ("leaf_math_acosh",      build_leaf_math_acosh(FN_LEAF_MATH_LOG), 10), # (f64) -> f64
        ("leaf_math_atanh",      build_leaf_math_atanh(FN_LEAF_MATH_LOG), 10), # (f64) -> f64
        ("stdlib_math_rand",     build_stdlib_math_random(),   15),  # () -> f64
        ("stdlib_str_lcmp",      build_stdlib_str_locale_cmp(), 4),  # (i32, i32) -> i32
        ("stdlib_get_proto",     build_stdlib_obj_get_proto(),  0),  # (i32) -> i32
        ("stdlib_set_proto",     build_stdlib_obj_set_proto(),  4),  # (i32, i32) -> i32
        ("stdlib_obj_freeze",    build_stdlib_obj_freeze(),     0),  # (i32) -> i32
        ("stdlib_obj_is_frozen", build_stdlib_obj_is_frozen(),  0),  # (i32) -> i32
        ("stdlib_reflect_keys",  build_stdlib_reflect_own_keys(), 0), # (i32) -> i32
        ("stdlib_reflect_has",   build_stdlib_reflect_has(),    4),  # (i32, i32) -> i32
        ("stdlib_str_substr",    build_stdlib_str_substr(),     3),  # (i32, i32, i32) -> i32
        ("stdlib_obj_seal",      build_stdlib_obj_seal(),       0),  # (i32) -> i32
        ("stdlib_obj_is_sealed", build_stdlib_obj_is_sealed(),  0),  # (i32) -> i32
        ("stdlib_str_last_idx",  build_stdlib_str_last_indexof(), 4), # (i32, i32) -> i32
        ("stdlib_obj_prev_ext",  build_stdlib_obj_prevent_ext(),  0), # (i32) -> i32
        ("stdlib_obj_is_ext",    build_stdlib_obj_is_ext(),       0), # (i32) -> i32
        ("stdlib_date_iso",      build_stdlib_date_to_iso(FN_STDLIB_DATE_PART), 16), # (f64) -> i32
        ("stdlib_date_parse",    build_stdlib_date_parse(FN_STDLIB_DATE_UTC), 7),    # (i32) -> f64
        ("stdlib_def_prop",      build_stdlib_obj_def_prop(), 3),                     # (i32, i32, i32) -> i32
        ("stdlib_get_desc",      build_stdlib_obj_get_desc(), 4),                     # (i32, i32) -> i32
        ("stdlib_num_exp",       build_stdlib_num_to_exp(),  12),                     # (f64, i32) -> i32
        ("stdlib_parse_int",     build_stdlib_parse_int(),   17),                     # (i32, i32) -> f64
        ("stdlib_str_idx_from",  build_stdlib_str_indexof_from(), 3),                 # (i32, i32, i32) -> i32
        ("stdlib_is_proto_of",   build_stdlib_is_proto_of(),  4),                     # (i32, i32) -> i32
        ("stdlib_arr_keys",      build_stdlib_arr_keys(),     0),                     # (i32) -> i32
        ("stdlib_arr_entries",   build_stdlib_arr_entries(),  0),                     # (i32) -> i32
        ("stdlib_obj_def_props", build_stdlib_obj_def_props(), 4),                    # (i32, i32) -> i32
        ("stdlib_obj_get_descs", build_stdlib_obj_get_descs(), 0),                    # (i32) -> i32
        ("stdlib_fn_bind",       build_stdlib_fn_bind(),       3),                    # (i32, i32, i32) -> i32
        ("stdlib_fn_bind_prep",  build_stdlib_fn_bind_prep(),  3),                    # (i32, i32, i32) -> i32
        ("stdlib_proxy_new",     build_proxy_new(),            2),                    # (i32, f64, i32, f64) -> i32
        ("stdlib_proxy_trap",    build_proxy_find_trap(),      4),                    # (i32, i32) -> i32
        ("stdlib_proxy_sym_str", build_proxy_sym_to_str(),     0),                    # (i32) -> i32
        ("stdlib_acc_new",       build_stdlib_acc_new(),       4),                    # (i32, i32) -> i32
        ("leaf_ascii_lower",     build_leaf_ascii_lower(),     0),                    # (i32) -> i32
        ("stdlib_regex_here_fl", build_stdlib_regex_match_here_flags(FN_STDLIB_REGEX_HERE_FLAGS, FN_LEAF_ASCII_LOWER), 18), # (i32*5)->i32
        ("stdlib_regex_alt_s",   build_stdlib_regex_alt_search(FN_STDLIB_REGEX_HERE_FLAGS), 3), # (i32, i32, i32) -> i32
        ("stdlib_regex_alt_t",   build_stdlib_regex_alt_test(FN_STDLIB_REGEX_ALT_SEARCH),   3), # (i32, i32, i32) -> i32
        ("stdlib_num_prec",      build_stdlib_num_to_precision(), 12),                # (f64, i32) -> i32
        ("stdlib_find_prim",     build_stdlib_find_prim_v3(),      4),                # (i32, i32) -> i32
        ("stdlib_gen_new",       build_gen_new(),                  19),               # (i32,i32,i32,f64,i32,i32)->i32
        ("stdlib_gen_result",    build_gen_result(),               20),               # (i32, f64, i32) -> i32
        ("stdlib_gen_save",      build_gen_save(),                 21),               # (i32, i32, i32, i32) -> ()
        ("stdlib_gen_restore",   build_gen_restore(),               4),               # (i32, i32) -> i32
        ("stdlib_eval_compile",  build_stdlib_eval_compile(),       0),               # (i32) -> i32
        ("stdlib_re_parse_fl",   build_stdlib_regex_parse_flags(),  4),               # (i32, i32) -> i32
        ("stdlib_re_set_fl",     build_stdlib_regex_set_flags(),    4),               # (i32, i32) -> i32
        ("stdlib_re_split_fl",   build_stdlib_regex_split_flags(),  0),               # (i32) -> i32
        ("stdlib_set_op",        build_stdlib_set_op(),             3),               # (i32, i32, i32) -> i32
        ("stdlib_new_error",     build_stdlib_new_error(),          9),               # (i32, i32, f64) -> i32
        ("stdlib_set_from_arr",  build_stdlib_set_from_arr(),       0),               # (i32) -> i32
        ("stdlib_obj_can_mut",   build_stdlib_obj_can_mutate(),     4),               # (i32, i32) -> i32
        ("stdlib_obj_can_del",   build_stdlib_obj_can_delete(),     0),               # (i32) -> i32
        ("stdlib_str_rep_re",    build_stdlib_str_replace_re(FN_STDLIB_REGEX_HERE_FLAGS, FN_STDLIB_REGEX_SPLIT_FLAGS), 3), # (i32,i32,i32)->i32
        ("stdlib_arr_from",      build_stdlib_arr_from(),           4),               # (i32, i32) -> i32
        ("stdlib_promise_all",   build_stdlib_promise_all(),        0),               # (i32) -> i32
        ("stdlib_set_delete",    build_stdlib_set_delete(),         9),               # (i32, i32, f64) -> i32
        ("stdlib_set_clear",     build_stdlib_set_clear(),          0),               # (i32) -> i32
        ("stdlib_deep_clone",    build_stdlib_deep_clone(FN_STDLIB_DEEP_CLONE), 22),  # (i32, f64, i32) -> f64
        ("stdlib_prom_settled",  build_stdlib_promise_all_settled(), 0),              # (i32) -> i32
        ("stdlib_prom_race",     build_stdlib_promise_race(),        0),              # (i32) -> i32
        ("stdlib_ta_fill",       build_stdlib_ta_fill(),             1),              # (i32, f64) -> i32
        ("stdlib_str_split_re",  build_stdlib_str_split_re(FN_STDLIB_REGEX_HERE_FLAGS, FN_STDLIB_REGEX_SPLIT_FLAGS), 4), # (i32,i32)->i32
        ("stdlib_ta_slice",      build_stdlib_ta_slice(),            3),              # (i32, i32, i32) -> i32
        ("stdlib_date_utcstr",   build_stdlib_date_to_utc_str(FN_STDLIB_DATE_PART), 16), # (f64) -> i32
        ("stdlib_ta_reverse",    build_stdlib_ta_reverse(),          0),              # (i32) -> i32
        ("stdlib_ta_indexof",    build_stdlib_ta_indexof(),          1),              # (i32, f64) -> i32
        ("stdlib_sym_for",       build_stdlib_sym_for(),             0),              # (i32) -> i32
        ("stdlib_sym_key_for",   build_stdlib_sym_key_for(),         0),              # (i32) -> i32
        ("stdlib_map_has",       build_stdlib_map_has(),             4),              # (i32, i32) -> i32
        ("stdlib_map_clear",     build_stdlib_map_clear(),           0),              # (i32) -> i32
        ("stdlib_re_flags_str",  build_stdlib_regex_flags_str(),     0),              # (i32) -> i32
        ("stdlib_date_datestr",  build_stdlib_date_to_date_str(FN_STDLIB_DATE_PART), 16), # (f64) -> i32
        ("stdlib_date_timestr",  build_stdlib_date_to_time_str(FN_STDLIB_DATE_PART), 16), # (f64) -> i32
        ("stdlib_ta_join",       build_stdlib_ta_join(),             4),              # (i32, i32) -> i32
        ("stdlib_re_escape",     build_stdlib_regex_escape(),        0),              # (i32) -> i32
        ("stdlib_math_sum_p",    build_stdlib_math_sum_precise(),    7),              # (i32) -> f64
        ("stdlib_reflect_get",   build_stdlib_reflect_get(),         4),              # (i32, i32) -> i32
        ("stdlib_reflect_set",   build_stdlib_reflect_set(),        14),              # (i32, i32, i32, f64) -> i32
        ("stdlib_reflect_del",   build_stdlib_reflect_del(),         4),              # (i32, i32) -> i32
        ("stdlib_bigint_asn",    build_stdlib_bigint_as_int_n(),    22),              # (i32, f64, i32) -> f64
        ("stdlib_map_set",       build_stdlib_map_set(),            14),              # (i32, i32, i32, f64) -> i32
        ("stdlib_ta_set",        build_stdlib_ta_set(),              8),              # (i32, i32, i32, i32) -> i32
        ("stdlib_ta_last_idx",   build_stdlib_ta_last_indexof(),     1),              # (i32, f64) -> i32
        ("stdlib_ta_at",         build_stdlib_ta_at(),              17),              # (i32, i32) -> f64
        ("stdlib_is_error",      build_stdlib_is_error(),            4),              # (i32, i32) -> i32
        ("stdlib_prom_any",      build_stdlib_promise_any(),         0),              # (i32) -> i32
        ("stdlib_ta_byte_len",   build_stdlib_ta_byte_len(),         0),              # (i32) -> i32
        ("stdlib_ta_sort",       build_stdlib_ta_sort(),             0),              # (i32) -> i32
        ("stdlib_ta_cpwith",     build_stdlib_ta_copy_within(),      8),              # (i32, i32, i32, i32) -> i32
        ("stdlib_ta_includes",   build_stdlib_ta_includes(),         1),              # (i32, f64) -> i32
        ("stdlib_arr_inc_from",  build_stdlib_arr_includes_from(),  23),              # (i32, i32, f64, i32) -> i32
        ("stdlib_dv_get_i32",    build_stdlib_dv_get_i32(),          3),              # (i32, i32, i32) -> i32
        ("stdlib_dv_set_i32",    build_stdlib_dv_set_i32(),          8),              # (i32, i32, i32, i32) -> i32
        ("stdlib_str_cp_arr",    build_stdlib_str_to_codepoints(),   0),              # (i32) -> i32
        ("stdlib_ta_torev",      build_stdlib_ta_to_reversed(),      0),              # (i32) -> i32
        ("stdlib_ta_tosort",     build_stdlib_ta_to_sorted(),        0),              # (i32) -> i32
        ("stdlib_ta_with",       build_stdlib_ta_with(),             9),              # (i32, i32, f64) -> i32
        ("stdlib_ta_to_hex",     build_stdlib_ta_to_hex(),           0),              # (i32) -> i32
        ("stdlib_ta_from_hex",   build_stdlib_ta_from_hex(),         0),              # (i32) -> i32
        ("leaf_math_f16round",   build_leaf_math_f16round(),        10),              # (f64) -> f64
        ("stdlib_dv_get_f64",    build_stdlib_dv_get_f64(),         11),              # (i32, i32, i32) -> f64
        ("stdlib_dv_set_f64",    build_stdlib_dv_set_f64(),         23),              # (i32, i32, f64, i32) -> i32
        ("stdlib_dv_get_u16",    build_stdlib_dv_get_u16(),          3),              # (i32, i32, i32) -> i32
        ("stdlib_dv_set_u16",    build_stdlib_dv_set_u16(),          8),              # (i32, i32, i32, i32) -> i32
        ("stdlib_obj_syms",      build_stdlib_obj_get_own_syms(),    0),              # (i32) -> i32
        ("stdlib_atomics_op",    build_stdlib_atomics_op(False),     8),              # (i32, i32, i32, i32) -> i32
        ("stdlib_atomics_cas",   build_stdlib_atomics_cmpxchg(False), 8),             # (i32, i32, i32, i32) -> i32
        ("lex",                  build_lex(),                  4),  # (i32, i32) -> i32
        ("parse_expr",           build_parse_expr(),           0),  # (i32) -> i32
        ("parse_stmt",           build_parse_stmt(),           5),  # () -> i32
        ("vm_exec",              build_vm_exec(),              5),  # () -> i32
        ("eval",                 build_eval(),                 4),  # (i32, i32) -> i32
        ("opt_peephole",         build_opt_peephole(),        24),  # (i32, i32) -> ()
        ("leaf_mt_tls_base",     build_leaf_mt_tls_base(),     0),  # (i32) -> i32
        ("leaf_mt_chunk_end",    build_leaf_mt_chunk_end(),    3),  # (i32, i32, i32) -> i32
        ("leaf_mt_sab_addr",     build_leaf_mt_sab_addr(),     4),  # (i32, i32) -> i32
        ("leaf_mt_cacheline_addr", build_leaf_mt_cacheline_addr(), 0), # (i32) -> i32
        ("stdlib_atomics_wait",  build_stdlib_atomics_wait(False), 14), # (i32, i32, i32, f64) -> i32
        ("stdlib_atomics_notify", build_stdlib_atomics_notify(False), 3), # (i32, i32, i32) -> i32
        ("vm_exec_mt",           build_vm_exec_mt(False),     25),  # (i32, i32, i32, f64, f64) -> f64
        ("mt_steal_loop",        build_mt_steal_loop(False),   0),  # (i32) -> i32
        ("mt_dispatch",          build_mt_dispatch(False),    26),  # (i32, i32, i32, i32, i32) -> f64
        ("mt_pool_worker",       build_mt_pool_worker(False),  0),  # (i32) -> i32
        ("mt_selftest_parallel_vm", build_mt_selftest(False),  5),  # () -> i32
        ("mt_pool_shutdown",     build_mt_pool_shutdown(False), 5), # () -> i32
        ("bi_parse",             build_bi_parse(),             4),  # (i32, i32) -> i32
        ("bi_neg",               build_bi_neg(),               0),  # (i32) -> i32
        ("bi_binop",             build_bi_binop(),             3),  # (i32, i32, i32) -> i32
        ("bi_eq",                build_bi_eq(),                4),  # (i32, i32) -> i32
        ("bi_to_str",            build_bi_to_str(),            0),  # (i32) -> i32
        ("bi_to_f64",            build_bi_to_f64(),            7),  # (i32) -> f64
        ("lex_resolve_sym",      build_lex_resolve_sym(),      0),  # (i32) -> i32
        ("lex_push_scope",       build_lex_push_scope(),       5),  # () -> i32
        ("lex_pop_scope",        build_lex_pop_scope(),        5),  # () -> i32
        ("lex_bind_sym",         build_lex_bind_sym(),         0),  # (i32) -> i32
        ("lex_prescan_block",    build_lex_prescan_block(),    4),  # (i32, i32) -> i32
        ("parse_dstr_pat",       build_parse_dstr_pattern(),   0),  # (i32) -> i32
        ("stdlib_obj_rest",      build_stdlib_obj_rest(),      4),  # (i32, i32) -> i32
        ("gc_collect",           build_gc_collect(),           4),  # (i32, i32) -> i32
        ("alloc_obj_gc",         build_alloc_obj_gc(),         0),  # (i32) -> i32
        ("new_regex_obj",        build_stdlib_new_regex_obj(), 0),  # (i32) -> i32
    ]

    types = [
        ([I32],                [I32]),  # 0
        ([I32, F64],           [I32]),  # 1
        ([I32, F64, I32, F64], [I32]),  # 2
        ([I32, I32, I32],      [I32]),  # 3
        ([I32, I32],           [I32]),  # 4
        ([],                   [I32]),  # 5
        ([I32, F64],           [F64]),  # 6
        ([I32],                [F64]),  # 7
        ([I32, I32, I32, I32], [I32]),  # 8
        ([I32, I32, F64],      [I32]),  # 9
        ([F64],                [F64]),  # 10
        ([I32, I32, I32],      [F64]),  # 11
        ([F64, I32],           [I32]),  # 12
        ([F64, F64],           [F64]),  # 13
        ([I32, I32, I32, F64], [I32]),  # 14
        ([],                   [F64]),  # 15
        ([F64],                [I32]),  # 16
        ([I32, I32],           [F64]),  # 17
        ([I32, I32, I32, I32, I32], [I32]), # 18
        ([I32, I32, I32, F64, I32, I32], [I32]), # 19
        ([I32, F64, I32], [I32]),           # 20
        ([I32, I32, I32, I32], []),         # 21
        ([I32, F64, I32], [F64]),           # 22
        ([I32, I32, F64, I32], [I32]),      # 23
        ([I32, I32], []),                   # 24
        ([I32, I32, I32, F64, F64], [F64]), # 25: vm_exec_mt
        ([I32, I32, I32, I32, I32], [F64]), # 26: mt_dispatch
    ]
    type_sec = bytearray(uleb(len(types)))
    for ps, rs in types:
        type_sec.append(0x60)
        type_sec.extend(uleb(len(ps)) + bytes(ps))
        type_sec.extend(uleb(len(rs)) + bytes(rs))

    func_sec = bytearray(uleb(len(funcs)))
    for _, _, tidx in funcs:
        func_sec.extend(uleb(tidx))

    mem_sec = b"\x01\x01\x08\x80\x01"  # 6..128 pages (384 KB initial, grows dynamically up to 8 MB)

    exports = [
        (b"memory",     0x02, 0),
        (b"lex",        0x00, FN_LEX),
        (b"eval",       0x00, FN_EVAL),
        (b"gc_mark",    0x00, FN_GC_MARK),
        (b"heap_grow",  0x00, FN_HEAP_GROW),
        (b"heap_alloc", 0x00, FN_HEAP_ALLOC),
    ]
    exp_sec = bytearray(uleb(len(exports)))
    for name, kind, idx in exports:
        exp_sec.extend(uleb(len(name)) + name + bytes([kind]) + uleb(idx))

    os.makedirs(os.path.join(ROOT, "build"), exist_ok=True)
    os.makedirs(os.path.join(ROOT, "src", "wasm32"), exist_ok=True)

    code_sec = bytearray(uleb(len(funcs)))
    lengths = {}
    for name, fn, _ in funcs:
        body = fn.encode_body()
        lengths[name] = len(body)
        code_sec.extend(uleb(len(body)) + body)
        hex_path = os.path.join(ROOT, "src", "wasm32", f"{name}.hex")
        with open(hex_path, "w") as hf:
            hf.write(f"# {name} ({len(body)} bytes)\n")
            for i in range(0, len(body), 32):
                hf.write(body[i:i+32].hex() + "\n")

    # Data section: static typeof & Atomics.wait status strings at TYPEOF_DATA (0x2F00..0x2F59)
    typeof_bytes = b"undefinedobjectbooleannumberstringnulltruefalseNaNsymbolfunctionbigintoknot-equaltimed-out"
    data_payload = b"\x01\x00\x41" + sleb(TYPEOF_DATA) + b"\x0B" + uleb(len(typeof_bytes)) + typeof_bytes

    wasm = (
        b"\x00asm\x01\x00\x00\x00"
        + section(1, bytes(type_sec))
        + section(3, bytes(func_sec))
        + section(5, mem_sec)
        + section(7, bytes(exp_sec))
        + section(10, bytes(code_sec))
        + section(11, data_payload)
    )

    out_wasm = os.path.join(ROOT, "build", "js_vm.wasm")
    with open(out_wasm, "wb") as wf:
        wf.write(wasm)

    # Also emit build/js_vm_shared.wasm (imported shared memory 24..256 pages = 1.5..16 MB + full WASM Threads/Atomics)
    imp_sec = b"\x01\x03env\x06memory\x02\x03" + uleb(24) + uleb(256)
    shared_exports = [
        (b"lex",                      0x00, FN_LEX),
        (b"eval",                     0x00, FN_EVAL),
        (b"gc_mark",                  0x00, FN_GC_MARK),
        (b"vm_exec_mt",               0x00, FN_VM_EXEC_MT),
        (b"mt_steal_loop",            0x00, FN_MT_STEAL_LOOP),
        (b"mt_dispatch",              0x00, FN_MT_DISPATCH),
        (b"mt_pool_worker",           0x00, FN_MT_POOL_WORKER),
        (b"mt_pool_shutdown",         0x00, FN_MT_POOL_SHUTDOWN),
        (b"mt_selftest_parallel_vm",  0x00, FN_MT_SELFTEST),
    ]
    shared_exp = bytearray(uleb(len(shared_exports)))
    for name, kind, idx in shared_exports:
        shared_exp.extend(uleb(len(name)) + name + bytes([kind]) + uleb(idx))
    atomic_overrides = {
        "gc_mark":                 build_gc_mark(atomic=True),
        "stdlib_atomics_op":       build_stdlib_atomics_op(atomic=True),
        "stdlib_atomics_cas":      build_stdlib_atomics_cmpxchg(atomic=True),
        "stdlib_atomics_wait":     build_stdlib_atomics_wait(atomic=True),
        "stdlib_atomics_notify":   build_stdlib_atomics_notify(atomic=True),
        "vm_exec_mt":              build_vm_exec_mt(atomic=True),
        "mt_steal_loop":           build_mt_steal_loop(atomic=True),
        "mt_dispatch":             build_mt_dispatch(atomic=True),
        "mt_pool_worker":          build_mt_pool_worker(atomic=True),
        "mt_selftest_parallel_vm": build_mt_selftest(atomic=True),
        "mt_pool_shutdown":        build_mt_pool_shutdown(atomic=True),
    }
    shared_code = bytearray(uleb(len(funcs)))
    for name, fn, _ in funcs:
        body = atomic_overrides.get(name, fn).encode_body()
        shared_code.extend(uleb(len(body)) + body)
    shared_wasm = (
        b"\x00asm\x01\x00\x00\x00"
        + section(1, bytes(type_sec))
        + section(2, imp_sec)
        + section(3, bytes(func_sec))
        + section(7, bytes(shared_exp))
        + section(10, bytes(shared_code))
        + section(11, data_payload)
    )
    out_shared = os.path.join(ROOT, "build", "js_vm_shared.wasm")
    with open(out_shared, "wb") as sf:
        sf.write(shared_wasm)

    proj_path = os.path.join(ROOT, "project.json")
    with open(proj_path, "r") as pf:
        proj = json.load(pf)
    for r in proj["ranges"]:
        if r["range_id"] in lengths:
            r["used_length"] = lengths[r["range_id"]]
    with open(proj_path, "w") as pf:
        json.dump(proj, pf, indent=2)
        pf.write("\n")

    print(f"Built {out_wasm} ({len(wasm)} bytes): {lengths}")


if __name__ == "__main__":
    main()
