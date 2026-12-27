#!/usr/bin/env python3
"""
Packs each standalone pure leaf into a 1-page wasm32-core module,
proves it with `zero verify-wasm-leaf`, and writes manifest.json (zerolang-manifest-v2).
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

from engine.wasm_emit import uleb, I32, F64
from engine.leaves_pure import (
    build_leaf_is_ws, build_leaf_is_digit, build_leaf_is_hex_digit,
    build_leaf_is_ident_start, build_leaf_is_ident_part, build_leaf_is_truthy,
    build_leaf_tag_is_heap_ref, build_leaf_gc_word_off, build_leaf_gc_bit_mask,
    build_leaf_u16_decode, build_leaf_align8, build_leaf_pages_for_bytes,
    build_leaf_hex_val, build_leaf_in_range, build_leaf_is_regex_quant,
    build_leaf_bit_word_off, build_leaf_bit_mask,
    build_leaf_regex_flag_bit, build_leaf_clamp_i32, build_leaf_ta_elem_shift,
)
from engine.stdlib_math import (
    build_leaf_math_clz32, build_leaf_math_imul, build_leaf_math_fround,
    build_leaf_math_sin, build_leaf_math_cos,
    build_leaf_math_cbrt, build_leaf_math_hypot, build_leaf_math_atan,
)
from engine.stdlib_string import build_leaf_num_is_int, build_leaf_num_is_safe_int
from engine.stdlib_date import build_stdlib_date_utc
from engine.stdlib_regex import build_leaf_ascii_lower
from engine.stdlib_math_f16 import build_leaf_math_f16round
from engine.leaves_ic import (
    build_leaf_ic_pack, build_leaf_ic_match, build_leaf_both_num,
)
from engine.leaves_mt import (
    build_leaf_mt_tls_base, build_leaf_mt_chunk_end,
    build_leaf_mt_sab_addr, build_leaf_mt_cacheline_addr,
)
from engine.leaves_perf import (
    build_leaf_loop_can_fast, build_leaf_arr_idx_safe, build_leaf_hot_fn_ok,
    PERF_LEAF_SPECS,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ZERO = "/home/wizard/.zerolang/bin/zero"

def section(sec_id: int, payload: bytes) -> bytes:
    return bytes([sec_id]) + uleb(len(payload)) + payload

def pack_single_leaf(name: str, fn) -> bytes:
    ps, rs = fn.params, fn.results
    type_sec = b"\x01\x60" + uleb(len(ps)) + bytes(ps) + uleb(len(rs)) + bytes(rs)
    func_sec = b"\x01\x00"
    mem_sec  = b"\x01\x01\x01\x01"  # 1 page (within zerolang-wasm32-leaf-v1 ceiling)
    nb = name.encode()
    exp_sec  = b"\x02\x06memory\x02\x00" + uleb(len(nb)) + nb + b"\x00\x00"
    body = fn.encode_body()
    code_sec = b"\x01" + uleb(len(body)) + body
    return (
        b"\x00asm\x01\x00\x00\x00"
        + section(1, type_sec)
        + section(3, func_sec)
        + section(5, mem_sec)
        + section(7, exp_sec)
        + section(10, code_sec)
    )

def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return "sha256:" + h.hexdigest()

def main():
    leaves = [
        ("leaf_is_ws",           build_leaf_is_ws()),
        ("leaf_is_digit",        build_leaf_is_digit()),
        ("leaf_is_hex_digit",    build_leaf_is_hex_digit()),
        ("leaf_is_ident_start",  build_leaf_is_ident_start()),
        ("leaf_is_ident_part",   build_leaf_is_ident_part()),
        ("leaf_is_truthy",       build_leaf_is_truthy()),
        ("leaf_tag_is_heap_ref", build_leaf_tag_is_heap_ref()),
        ("leaf_gc_word_off",     build_leaf_gc_word_off()),
        ("leaf_gc_bit_mask",     build_leaf_gc_bit_mask()),
        ("leaf_u16_decode",       build_leaf_u16_decode()),
        ("leaf_align8",           build_leaf_align8()),
        ("leaf_pages_for_bytes",  build_leaf_pages_for_bytes()),
        ("leaf_hex_val",          build_leaf_hex_val()),
        ("leaf_in_range",         build_leaf_in_range()),
        ("leaf_is_regex_quant",   build_leaf_is_regex_quant()),
        ("leaf_bit_word_off",     build_leaf_bit_word_off()),
        ("leaf_bit_mask",         build_leaf_bit_mask()),
        ("leaf_math_clz32",       build_leaf_math_clz32()),
        ("leaf_math_imul",        build_leaf_math_imul()),
        ("leaf_math_fround",      build_leaf_math_fround()),
        ("leaf_math_sin",         build_leaf_math_sin()),
        ("leaf_math_cos",         build_leaf_math_cos()),
        ("leaf_math_cbrt",        build_leaf_math_cbrt()),
        ("leaf_math_hypot",       build_leaf_math_hypot()),
        ("leaf_math_atan",        build_leaf_math_atan()),
        ("leaf_num_is_int",       build_leaf_num_is_int()),
        ("leaf_num_is_safe",      build_leaf_num_is_safe_int()),
        ("stdlib_date_utc",       build_stdlib_date_utc()),
        ("leaf_ascii_lower",      build_leaf_ascii_lower()),
        ("leaf_regex_flag_bit",   build_leaf_regex_flag_bit()),
        ("leaf_clamp_i32",        build_leaf_clamp_i32()),
        ("leaf_math_f16round",    build_leaf_math_f16round()),
        ("leaf_ta_elem_shift",    build_leaf_ta_elem_shift()),
        ("leaf_ic_pack",          build_leaf_ic_pack()),
        ("leaf_ic_match",         build_leaf_ic_match()),
        ("leaf_both_num",         build_leaf_both_num()),
        ("leaf_mt_tls_base",      build_leaf_mt_tls_base()),
        ("leaf_mt_chunk_end",     build_leaf_mt_chunk_end()),
        ("leaf_mt_sab_addr",      build_leaf_mt_sab_addr()),
        ("leaf_mt_cacheline_addr", build_leaf_mt_cacheline_addr()),
        ("leaf_loop_can_fast",    build_leaf_loop_can_fast()),
        ("leaf_arr_idx_safe",     build_leaf_arr_idx_safe()),
        ("leaf_hot_fn_ok",        build_leaf_hot_fn_ok()),
    ]

    verified = []
    proved = []
    failed = []
    prove_failed = []
    spec_dir = os.path.join(ROOT, "specs")
    with tempfile.TemporaryDirectory() as td:
        def check_one(item):
            name, fn = item
            wasm = pack_single_leaf(name, fn)
            p = os.path.join(td, f"{name}.wasm")
            with open(p, "wb") as f:
                f.write(wasm)
            res = subprocess.run([ZERO, "verify-wasm-leaf", "--wasm", p], capture_output=True, text=True)
            data = json.loads(res.stdout)
            v_ok = {"name": name, "bytes": len(fn.encode_body()), "sha256": data["leaf"]["sha256"]} if data.get("ok") else None
            v_err = None if data.get("ok") else {"name": name, "code": data.get("code"), "message": data.get("message")}

            p_ok, p_err = None, None
            spec_path = os.path.join(spec_dir, f"{name}.spec.json")
            if not os.path.exists(spec_path) and name in PERF_LEAF_SPECS:
                spec_path = os.path.join(td, f"{name}.spec.json")
                with open(spec_path, "w") as sf:
                    json.dump(PERF_LEAF_SPECS[name], sf, indent=2)
                    sf.write("\n")
            if os.path.exists(spec_path):
                hp = os.path.join(td, f"{name}.hex")
                with open(hp, "w") as f:
                    f.write(wasm.hex())
                pres = subprocess.run(
                    [ZERO, "--experimental=prove", "prove", "--hex", hp, "--spec", spec_path, "--target", "wasm32", "--func", name],
                    capture_output=True, text=True,
                )
                pdata = json.loads(pres.stdout) if pres.stdout.strip().startswith("{") else {"ok": False, "message": pres.stderr.strip()}
                if pdata.get("ok") and pdata.get("verdict") == "PROVED":
                    p_ok = {
                        "name": name,
                        "solver": pdata.get("solver"),
                        "spec_sha256": pdata.get("spec_sha256"),
                        "vc_set_sha256": pdata.get("vc_set_sha256"),
                        "seal": pdata.get("seal"),
                    }
                else:
                    p_err = {"name": name, "code": pdata.get("code"), "message": pdata.get("message")}
            return v_ok, v_err, p_ok, p_err

        with ThreadPoolExecutor(max_workers=os.cpu_count() or 4) as ex:
            for v_ok, v_err, p_ok, p_err in ex.map(check_one, leaves):
                if v_ok: verified.append(v_ok)
                if v_err: failed.append(v_err)
                if p_ok: proved.append(p_ok)
                if p_err: prove_failed.append(p_err)

    print(f"zero verify-wasm-leaf: {len(verified)}/{len(leaves)} leaves verified")
    for f in failed:
        print(f"  NOTE {f['name']}: {f['code']} - {f['message']}")
    print(f"zero prove (z3):       {len(proved)}/{len(proved) + len(prove_failed)} spec'd leaves PROVED")
    for f in prove_failed:
        print(f"  FAIL {f['name']}: {f['code']} - {f['message']}")

    manifest = {
        "schema": "zerolang-manifest-v2",
        "target": "wasm32-core",
        "abi": "zerolang-wasm32-leaf-v1",
        "bundle_digest": sha256_file(os.path.join(ROOT, "build", "js_vm.wasm")),
        "mt_worker_digest": sha256_file(os.path.join(ROOT, "build", "js_mt_worker.wasm")),
        "tests_digest": sha256_file(os.path.join(ROOT, "tests", "public.json")),
        "intent_digest": sha256_file(os.path.join(ROOT, "intent.md")),
        "project_digest": sha256_file(os.path.join(ROOT, "project.json")),
        "verified_leaves": verified,
        "proved_leaves": proved,
    }
    if "--dry-run" in sys.argv:
        return
    out = os.path.join(ROOT, "manifest.json")
    with open(out, "w") as mf:
        json.dump(manifest, mf, indent=2)
        mf.write("\n")
    print(f"Wrote {out}")

if __name__ == "__main__":
    main()
