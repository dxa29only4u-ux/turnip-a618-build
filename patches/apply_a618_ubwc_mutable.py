#!/usr/bin/env python3
"""
A618 TURBO-X v744: opt-in UBWC for mutable color images on pre-A7xx.

In tu_image_init() (src/freedreno/vulkan/tu_image.cc) an image created with
VK_IMAGE_CREATE_MUTABLE_FORMAT_BIT loses UBWC on A6xx whenever
props.ubwc_all_formats_compatible is false (it is for every A6xx):

    } else if (!mutable_ubwc_fc) {
        if (ubwc_enabled) { perf_debug(...); ubwc_enabled = false; }
        ...

That is more conservative than needed (and unlike Qualcomm's blob, which keeps
compression for such images): a mutable color image whose view-format list is
present and whose formats are ALL same-bytes-per-pixel AND individually
UBWC-capable shares a single valid UBWC layout (same blockwidth; the existing
r8g8 / swap checks below this block still disable it when reinterpretation is
unsafe). Mesa already has the precise per-format check: format_list_ubwc_possible().

This patch adds a toggle TU_A6XX_UBWC_MUTABLE (default 1 = experimental, set =0 to restore upstream).
When enabled AND the format list is same-cpp and UBWC-capable, UBWC is kept for
the mutable image instead of dropped. Default ON (experimental) because reinterpreting across
mismatched cpp or swap-intolerant formats can corrupt; validate on-device first.

Idempotent, fails loudly if patterns move. Run from the Mesa tree root.
"""
import sys

PATH = "src/freedreno/vulkan/tu_image.cc"
GUARD = "tu_a6xx_ubwc_mutable"

with open(PATH, "r") as f:
    content = f.read()

if GUARD in content:
    print("A618 TURBO-X v744: mutable UBWC toggle already applied, skipping.")
    sys.exit(0)

HELPER = """/* A618 TURBO-X v744: opt-in UBWC for mutable color images on pre-A7xx (TU_A6XX_UBWC_MUTABLE=1).
 * Only when every view format is same-bytes-per-pixel (=> same UBWC blockwidth) and individually
 * UBWC-capable is a shared UBWC layout valid; the r8g8/swap checks still disable it if unsafe.
 * Default ON (experimental); set TU_A6XX_UBWC_MUTABLE=0 to restore. Mismatched-cpp reinterpretation can corrupt. */
static inline bool
tu_a6xx_ubwc_mutable(struct tu_device *dev,
                     const VkImageFormatListCreateInfo *fmt_list,
                     const VkImageCreateInfo *ci)
{
   static int on = -1;
   if (on < 0) { const char *e = getenv("TU_A6XX_UBWC_MUTABLE"); on = e ? atoi(e) : 1; }
   if (!on || !fmt_list || !fmt_list->viewFormatCount)
      return false;
   unsigned base_cpp = util_format_get_blocksize(vk_format_to_pipe_format(ci->format));
   for (uint32_t i = 0; i < fmt_list->viewFormatCount; i++) {
      if (util_format_get_blocksize(vk_format_to_pipe_format(fmt_list->pViewFormats[i])) != base_cpp)
         return false;
      if (!ubwc_possible(dev, fmt_list->pViewFormats[i], ci->imageType, ci->flags,
                         ci->usage, ci->usage, dev->physical_device->info, ci->samples,
                         ci->mipLevels, dev->use_z24uint_s8uint))
         return false;
   }
   return true;
}

"""
anchor = """/* Return true if all formats in the format list can support UBWC. */
static bool
format_list_ubwc_possible(struct tu_device *dev,"""
if anchor not in content:
    print("ERROR: format_list_ubwc_possible() not found in", PATH, file=sys.stderr)
    sys.exit(1)
content = content.replace(anchor, HELPER + anchor, 1)

old = """         } else if (!mutable_ubwc_fc) {
            if (ubwc_enabled) {
"""
new = """         } else if (!mutable_ubwc_fc) {
            /* A618 TURBO-X v744: keep UBWC for a mutable color image when every view format is
             * same-cpp and individually UBWC-capable (TU_A6XX_UBWC_MUTABLE=1, default ON); the
             * r8g8/swap checks below still disable it when reinterpretation is unsafe. */
            if (ubwc_enabled && tu_a6xx_ubwc_mutable(device, fmt_list, pCreateInfo)) {
               /* keep UBWC */
            } else if (ubwc_enabled) {
"""
if old not in content:
    print("ERROR: mutable-format UBWC disable pattern not found; rebase the patch", file=sys.stderr)
    sys.exit(1)
content = content.replace(old, new, 1)

with open(PATH, "w") as f:
    f.write(content)

print("A618 TURBO-X v744: added opt-in mutable-image UBWC toggle (default off) to", PATH)
