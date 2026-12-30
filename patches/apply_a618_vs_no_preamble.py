#!/usr/bin/env python3
"""
A618 ULTRA: skip the single-threaded shader preamble for vertex shaders.

On A6xx, ir3's NIR preamble pass hoists uniform computations (uniform ALU math,
UBO-derived address math, etc.) into a "preamble" that the shader runs first in
a getone block on a single thread (SHPS / GETONE / SHPE) before every draw.
With many small draws that serial single-thread startup costs more than simply
running the math in the main shader across all threads.

This is the A618 reconstruction of the "vertex shaders no longer run uniform
math on a single thread before every draw" change from turnip_faux123 v1.3.1
("Like Qualcomm's driver, the math now runs in the shader across all threads").
Fragment / compute preambles are left untouched. Semantically safe: it only
skips an optimization pass (same code path as IR3_SHADER_DEBUG=nopreamble, but
restricted to the vertex stage).

Idempotent — safe to run multiple times.
"""
import sys

PATH = "src/freedreno/ir3/ir3_nir.c"
GUARD = "A618 ULTRA: VS no preamble --"

with open(PATH, "r") as f:
    content = f.read()

if GUARD in content:
    print("A618 ULTRA: VS no preamble already applied, skipping.")
    sys.exit(0)

old = """   if (so->compiler->has_preamble &&
       !(ir3_shader_debug & IR3_DBG_NOPREAMBLE))
      progress |= OPT(s, ir3_nir_opt_preamble, so);
"""
new = """   /* A618 ULTRA: VS no preamble -- run uniform math across all threads in the
    * main vertex shader instead of hoisting it into a single-thread getone
    * preamble before every draw. Fragment/compute preambles unchanged.
    */
   if (so->compiler->has_preamble &&
       so->type != MESA_SHADER_VERTEX &&
       !(ir3_shader_debug & IR3_DBG_NOPREAMBLE))
      progress |= OPT(s, ir3_nir_opt_preamble, so);
"""
if old not in content:
    print("ERROR: ir3_nir_opt_preamble call pattern not found in", PATH, file=sys.stderr)
    sys.exit(1)

content = content.replace(old, new, 1)

with open(PATH, "w") as f:
    f.write(content)

print("A618 ULTRA: disabled shader preamble for vertex shaders in", PATH)
