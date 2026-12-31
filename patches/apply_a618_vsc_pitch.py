#!/usr/bin/env python3
"""
A618 TURBO-X v744: larger default VSC stream pitches (frame-time stability).

When a frame's geometry count exceeds the visibility-stream (VSC) pitch,
tu6_lazy_init_vsc() (tu_cmd_buffer.cc) sees the overflow flag, doubles the pitch,
and re-emits binning -- and because the tile grid depends on VSC size, an
overflow halves the tile grid and re-runs the binning pass for that frame. On
heavy scenes / many-enemy frames this is a one-frame spike: exactly the
"unstable frame time under load" behaviour.

The code already doubles the pitch adaptively and keeps the largest size, so the
penalty is paid only on the first heavier frame, but that first frame is the one
that stutters. Raising the *initial* (non-GMEM_WARMUP) pitch front-loads the
stream size and removes those warm-up spikes. This is what TU_DEBUG(GMEM_WARMUP)
does for benchmarking; here it is the default (smaller than warmup, tunable).

Memory tradeoff: VSC streams are pitched * num_vsc_pipes; draw/prim grow 4x from
0x1000/0x4000 to 0x4000/0x10000 dwords. Bounded, and streams live in the VSC
buffer (not GMEM). Env TU_A6XX_VSC_PITCH scales it (default 4, 1 = upstream,
e.g. =8 even larger). Reversible.

Idempotent, fails loudly if the pattern moves. Run from the Mesa tree root.
"""
import sys

PATH = "src/freedreno/vulkan/tu_device.cc"
GUARD = "A618 TURBO-X v744: larger default VSC pitches"

with open(PATH, "r") as f:
    content = f.read()

if GUARD in content:
    print("A618 TURBO-X v744: VSC pitch already applied, skipping.")
    sys.exit(0)

old = """   } else {
      device->vsc_draw_strm_pitch = 0x1000 + VSC_PAD;
      device->vsc_prim_strm_pitch = 0x4000 + VSC_PAD;
   }
"""
new = """   } else {
      /* A618 TURBO-X v744: larger default VSC pitches to avoid mid-frame re-bin spikes on
       * heavy/many-enemy scenes (TU_A6XX_VSC_PITCH scales; 1 = upstream, default 4). */
      int vsc_pitch = 4;
      const char *e = getenv("TU_A6XX_VSC_PITCH");
      if (e)
         vsc_pitch = atoi(e);
      device->vsc_draw_strm_pitch = 0x1000 * MAX2(vsc_pitch, 1) + VSC_PAD;
      device->vsc_prim_strm_pitch = 0x4000 * MAX2(vsc_pitch, 1) + VSC_PAD;
   }
"""
if old not in content:
    print("ERROR: default VSC pitch init pattern not found; rebase the patch", file=sys.stderr)
    sys.exit(1)

content = content.replace(old, new, 1)

with open(PATH, "w") as f:
    f.write(content)

print("A618 TURBO-X v744: raised default VSC stream pitches (x4, tunable) in", PATH)
