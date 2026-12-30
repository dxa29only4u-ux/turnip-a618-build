#!/usr/bin/env python3
"""
A618 EXTREME: make GMEM the default autotune choice.

Sets the default TU_AUTOTUNE_ALGO to PREFER_GMEM instead of BANDWIDTH.
PREFER_GMEM is applied only AFTER all correctness checks in
use_sysmem_rendering() (can't-fit-in-gmem, empty render area, tessellation,
XFB, primitives-generated queries, too many tiles, disable_gmem), so unlike
the blunt "return false" patch it never bypasses a required SYSMEM fallback.
TU_AUTOTUNE_ALGO in the environment still overrides the default.
"""
import re
import sys

PATH = "src/freedreno/vulkan/tu_autotune.cc"
GUARD = "/* A618 EXTREME: GMEM default */"

with open(PATH, "r") as f:
    content = f.read()

if GUARD in content:
    print("A618 EXTREME: GMEM default already applied, skipping.")
    sys.exit(0)

content, n = re.subn(
    r'(\n\s*DEFAULT = )BANDWIDTH(,\s*/\*[^\n]*?\*/)',
    r'\1PREFER_GMEM\2 /* A618 EXTREME: GMEM default */',
    content,
)
if n != 1:
    print("ERROR: default autotune algorithm pattern not found", file=sys.stderr)
    sys.exit(1)

with open(PATH, "w") as f:
    f.write(content)
print("A618 EXTREME: default autotune algorithm set to PREFER_GMEM")
