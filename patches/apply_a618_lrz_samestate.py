#!/usr/bin/env python3
"""
A618 Turbo-X + LRZ/SAMESTATE: Early depth rejection (LRZ) kept across render
passes (TU_LRZ_KEEP, default 1; =0 restores upstream) and repeated-bind state
skips (TU_SAMESTATE, default 1; =0 restores upstream), ported from
seph1709/turnip-a6xx-ubwc v3 (Mesa main fe24cba) and checked to apply on our
base 8e3d04e2.

Only these two optimizations are ported -- the v3 patch's UBWC, cheaper-zero-
clear, depth-only-strip, storage-image-UBWC and feedback-loop changes are NOT
included.

Applies patches/a618-lrz-keep-samestate.patch with patch(1). Idempotent.
"""
import os
import subprocess
import sys

PATCH_REL = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                         "a618-lrz-keep-samestate.patch")

GUARD_CC = "TU_SAMESTATE"
GUARD_LRZ = "dir_written"

for guard, path in ((GUARD_CC, "src/freedreno/vulkan/tu_cmd_buffer.cc"),
                    (GUARD_LRZ, "src/freedreno/vulkan/tu_lrz.h")):
    if not os.path.exists(path):
        print(f"ERROR: {path} not found in Mesa tree", file=sys.stderr)
        sys.exit(1)
    if guard in open(path).read():
        print("A618 LRZ/SAMESTATE already applied, skipping.")
        sys.exit(0)

with open(PATCH_REL, "rb") as f:
    patch = f.read()

r = subprocess.run(
    ["patch", "-p1", "-N", "--fuzz=2", "--no-backup-if-mismatch"],
    input=patch)

if r.returncode != 0:
    print("ERROR: a618-lrz-keep-samestate.patch did not apply cleanly",
          file=sys.stderr)
    sys.exit(r.returncode)

# Verify the results are present in the tree.
if not ("TU_SAMESTATE" in open("src/freedreno/vulkan/tu_cmd_buffer.cc").read()
        and "dir_written" in open("src/freedreno/vulkan/tu_lrz.h").read()):
    print("ERROR: LRZ/SAMESTATE markers missing after patch", file=sys.stderr)
    sys.exit(1)

print("A618 LRZ/SAMESTATE: applied a618-lrz-keep-samestate.patch")
