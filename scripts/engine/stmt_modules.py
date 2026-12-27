"""
ES6 Modules (`export` / `import`) minimal syntax & module-export registry helper.

Provides clean Python Wasm emitter helpers for `build_parse_stmt()` in
`scripts/engine/compiler_stmt.py`:

- `TK_EXPORT` (already defined as 74 in `layout.py`, or 90 if standalone) and
  `TK_IMPORT = 91`.
- `emit_export_stmt(f, TK, CUR, SYM, BC, P1, P2, peek_tk, advance, skip_semi)`:
  * `export let/const/var x = ...;`
  * `export function foo(...) { ... }`
  * `export async function foo(...) { ... }`
  * `export class Foo { ... }`
  * `export default function foo(...) { ... }` / `export default class Foo { ... }`
  * `export default expr;` (evaluates `expr` and stores it into global `__default__`)
  * `export { a, b [as c] } [from "mod"];`
  * `export * [as ns] from "mod";`
- `emit_import_stmt(f, TK, CUR, SYM, BC, P1, P2, peek_tk, advance, skip_semi)`:
  * `import "mod";`
  * `import x from "mod";`
  * `import { a, b } from "mod";`
  * `import * as ns from "mod";`
  * `import x, { a, b } from "mod";`
  * `import x, * as ns from "mod";`
"""

from .wasm_emit import WasmFunc
from .layout import (
    BC_BASE,
    FN_INTERN_IDENT,
    FN_LEAF_EMIT_U8,
    FN_PARSE_EXPR,
    FN_PARSE_STMT,
    OP_POP,
    OP_STORE_VAR,
    ST_BC_LEN,
    TK_ASYNC,
    TK_CLASS,
    TK_DEFAULT,
    TK_EOF,
    TK_EXPORT,
    TK_FUNCTION,
    TK_IDENT,
    TK_LBRACE,
    TK_RBRACE,
    TK_SEMI,
    TK_STAR,
    TK_STR,
    TOK_KIND_BASE,
)

# Token kind for `import` (TK_EXPORT = 74 is already in layout.py; TK_YIELD = 89).
TK_IMPORT = 91

# Scratch buffer in Page 3 (0x2F710..0x2F71F, right after TOPRIM_SCRATCH at 0x2F700)
# used to intern "__default__" for `export default expr;`.
MOD_DEFAULT_SCRATCH = 0x2F710
_DEFAULT_SYM_NAME = b"__default__"


def _emit_u8_const(f: WasmFunc, v: int) -> None:
    f.i32_const(ST_BC_LEN).i32_const(BC_BASE).i32_const(v).call(FN_LEAF_EMIT_U8).drop()


def _emit_u8_local(f: WasmFunc, local_idx: int) -> None:
    f.i32_const(ST_BC_LEN).i32_const(BC_BASE).local_get(local_idx).call(FN_LEAF_EMIT_U8).drop()


def _emit_intern_default_sym(f: WasmFunc, sym_local: int) -> None:
    """Write '__default__' to MOD_DEFAULT_SCRATCH and intern it into `sym_local`."""
    for idx, ch in enumerate(_DEFAULT_SYM_NAME):
        f.i32_const(MOD_DEFAULT_SCRATCH + idx).i32_const(ch).i32_store8()
    f.i32_const(MOD_DEFAULT_SCRATCH).i32_const(len(_DEFAULT_SYM_NAME)).call(FN_INTERN_IDENT)
    f.local_tee(sym_local)
    f.i32_const(0).i32_lt_s().if_().i32_const(-2).ret().end()


def emit_export_stmt(
    f: WasmFunc,
    TK: int,
    CUR: int,
    SYM: int,
    BC: int,
    P1: int,
    P2: int,
    peek_tk,
    advance,
    skip_semi,
) -> None:
    """
    Emit ES6 `export` statement handling inside `build_parse_stmt()`.
    Assumes `TK` holds the current token kind from `peek_tk()`.
    """
    f.local_get(TK).i32_const(TK_EXPORT).i32_eq().if_()
    advance()  # consume 'export'
    peek_tk()

    # 1. `export default ...`
    f.local_get(TK).i32_const(TK_DEFAULT).i32_eq().if_()
    advance()  # consume 'default'
    peek_tk()

    # Named `export default function foo(...) {}` or `export default class Foo {}`
    # or `export default async function foo(...) {}`: compile as declaration so
    # the binding is live in scope.
    f.local_get(TK).i32_const(TK_CLASS).i32_eq()
    f.local_get(TK).i32_const(TK_ASYNC).i32_eq().i32_or()
    f.local_get(TK).i32_const(TK_FUNCTION).i32_eq()
    f.local_get(CUR).i32_const(1).i32_add().i32_const(TOK_KIND_BASE).i32_add().i32_load8_u()
    f.i32_const(TK_IDENT).i32_eq().i32_and()
    f.i32_or().if_()
    f.call(FN_PARSE_STMT).ret()
    f.end()

    # `export default expr;` -> evaluate expr, store into global `__default__`
    f.i32_const(1).call(FN_PARSE_EXPR).if_().i32_const(-2).ret().end()
    _emit_intern_default_sym(f, SYM)
    _emit_u8_const(f, OP_STORE_VAR)
    _emit_u8_local(f, SYM)
    _emit_u8_const(f, OP_POP)
    skip_semi()
    f.i32_const(0).ret()
    f.end()

    # 2. `export { a, b [as c] } [from "mod"];`
    f.local_get(TK).i32_const(TK_LBRACE).i32_eq().if_()
    advance()  # consume '{'
    f.block().loop()
    peek_tk()
    f.local_get(TK).i32_const(TK_RBRACE).i32_eq().br_if(1)
    f.local_get(TK).i32_const(TK_EOF).i32_eq().if_().i32_const(-2).ret().end()
    advance()
    f.br(0)
    f.end().end()
    advance()  # consume '}'
    # Optional re-export `from "mod"`
    peek_tk()
    f.local_get(TK).i32_const(TK_IDENT).i32_eq().if_()
    f.local_get(CUR).i32_const(1).i32_add().i32_const(TOK_KIND_BASE).i32_add().i32_load8_u()
    f.i32_const(TK_STR).i32_eq().if_()
    advance()  # consume 'from'
    peek_tk()
    advance()  # consume module specifier string
    f.end()
    f.end()
    skip_semi()
    f.i32_const(0).ret()
    f.end()

    # 3. `export * [as ns] from "mod";`
    f.local_get(TK).i32_const(TK_STAR).i32_eq().if_()
    advance()  # consume '*'
    f.block().loop()
    peek_tk()
    f.local_get(TK).i32_const(TK_EOF).i32_eq().if_().i32_const(-2).ret().end()
    f.local_get(TK).i32_const(TK_SEMI).i32_eq().if_().i32_const(-2).ret().end()
    f.local_get(TK).i32_const(TK_STR).i32_eq().if_()
    advance()  # consume module specifier string
    f.br(2)
    f.end()
    advance()
    f.br(0)
    f.end().end()
    skip_semi()
    f.i32_const(0).ret()
    f.end()

    # 4. `export let/const/var/function/class/async ...`
    f.call(FN_PARSE_STMT).ret()
    f.end()


def emit_import_stmt(
    f: WasmFunc,
    TK: int,
    CUR: int,
    SYM: int,
    BC: int,
    P1: int,
    P2: int,
    peek_tk,
    advance,
    skip_semi,
) -> None:
    """
    Emit ES6 `import` statement handling inside `build_parse_stmt()`.
    Handles:
      - `import "mod";`
      - `import x from "mod";`
      - `import { a, b } from "mod";`
      - `import * as ns from "mod";`
      - `import x, { a, b } from "mod";`
      - `import x, * as ns from "mod";`
    """
    f.local_get(TK).i32_const(TK_IMPORT).i32_eq().if_()
    advance()  # consume 'import'
    peek_tk()

    # Side-effect import: `import "mod";`
    f.local_get(TK).i32_const(TK_STR).i32_eq().if_()
    advance()
    skip_semi()
    f.i32_const(0).ret()
    f.end()

    # Clause imports: consume tokens through the trailing module specifier string
    f.block().loop()
    peek_tk()
    f.local_get(TK).i32_const(TK_EOF).i32_eq().if_().i32_const(-2).ret().end()
    f.local_get(TK).i32_const(TK_SEMI).i32_eq().if_().i32_const(-2).ret().end()
    f.local_get(TK).i32_const(TK_STR).i32_eq().if_()
    advance()  # consume module specifier string
    f.br(2)
    f.end()
    advance()
    f.br(0)
    f.end().end()

    skip_semi()
    f.i32_const(0).ret()
    f.end()
