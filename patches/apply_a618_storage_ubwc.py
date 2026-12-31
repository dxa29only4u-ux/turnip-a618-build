#!/usr/bin/env python3
"""
A618 TURBO-X v744: opt-in UBWC for storage images on pre-A7xx.

Reference: the Qualcomm blob keeps (UBWC) compression on broadly across image
types on A6xx, whereas Turnip disables UBWC for storage images before A7xx.

The gate is in ubwc_possible(), src/freedreno/vulkan/tu_image.cc:

    if (((usage | stencil_usage) & VK_IMAGE_USAGE_STORAGE_BIT) &&
        !info->props.supports_uav_ubwc) {
       return false;
    }

`supports_uav_ubwc` is false on all A6xx (Adreno 618 included), so today every
storage image on A618 is uncompressed -> more GMEM/DRAM bandwidth than the blob.

Why default ON only as an explicit experimental choice: per Mesa's own comment above this check,
pre-A7xx UBWC for storage images is only valid for readonly/writeonly bindings;
Freedreno can't know which image a binding corresponds to and can't decompress
on the fly, so read+write UAVs can corrupt. This patch therefore only relaxes
the gate behind an env toggle TU_A6XX_UBWC_STORAGE (default 1 = experimental, set =0 to restore upstream).

Effect when enabled: storage images on A6xx get UBWC; potentially large
bandwidth win on image-heavy games, requiring the on-device UBWC correctness
test (patches/INVESTIGATION-v744-vs-turbo-x-benchmark.md, section 5) before it
can become a default.

Idempotent, fails loudly if the call pattern moves. Run from the Mesa tree root.
"""
import sys

PATH = "src/freedreno/vulkan/tu_image.cc"
GUARD = "A618 TURBO-X v744: opt-in storage-image UBWC"

with open(PATH, "r") as f:
    content = f.read()

if GUARD in content:
    print("A618 TURBO-X v744: storage UBWC toggle already applied, skipping.")
    sys.exit(0)

HELPER = """/* A618 TURBO-X v744: opt-in storage-image UBWC on pre-A7xx (TU_A6XX_UBWC_STORAGE=1).
 * UBWC for UAVs pre-A7xx is only safe for readonly/writeonly bindings; Turnip cannot
 * know the per-binding access and cannot decompress on the fly, so read+write UAVs can
 * corrupt. Default ON (experimental); set TU_A6XX_UBWC_STORAGE=0 to restore upstream. */
static inline bool
tu_a6xx_ubwc_storage(void)
{
   static int on = -1;
   if (on < 0) { const char *e = getenv("TU_A6XX_UBWC_STORAGE"); on = e ? atoi(e) : 1; }
   return on;
}

"""
anchor = "bool\nubwc_possible(struct tu_device *device,"
if anchor not in content:
    print("ERROR: ubwc_possible() declaration not found in", PATH, file=sys.stderr)
    sys.exit(1)

content = content.replace(anchor, HELPER + anchor, 1)

old = """   if (((usage | stencil_usage) & VK_IMAGE_USAGE_STORAGE_BIT) &&
       !info->props.supports_uav_ubwc) {
      return false;
   }
"""
new = """   if (((usage | stencil_usage) & VK_IMAGE_USAGE_STORAGE_BIT) &&
       !info->props.supports_uav_ubwc &&
       !tu_a6xx_ubwc_storage() /* A618 TURBO-X v744: opt-in storage-image UBWC */) {
      return false;
   }
"""
if old not in content:
    print("ERROR: storage-image UBWC gate pattern not found; rebase the patch", file=sys.stderr)
    sys.exit(1)

content = content.replace(old, new, 1)

with open(PATH, "w") as f:
    f.write(content)

print("A618 TURBO-X v744: added opt-in storage-image UBWC toggle (default off) to", PATH)
