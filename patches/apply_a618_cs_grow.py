#!/usr/bin/env python3
"""
A618 TURBO-X v744: larger initial command stream.

The main IB1 command stream (cmd_buffer->cs) and the per-draw draw-state stream
(draw_cs) start at 4096 dwords (16 KB). When a frame outgrows that, tu_cs_reserve
grows the stream by allocating a brand-new BO (tu_bo_init_new) + a fresh mmap
(tu_cs.cc tu_cs_grow / tu_cs_add_bo) -- GEM-alloc + mmap syscalls on the CPU
path. High-draw-count and DXVK/vkd3d workloads frequently cross the initial
size, paying this growth repeatedly.

Raising the initial size (grow streams 4096->16384, tile store 2048->8192; the
SUB_STREAM sub_cs is left as-is) is a plain source-level constant change: no
behavior change, just fewer grow/realloc syscalls on the CPU path, at the cost
of modest up-front BO memory per command buffer (tu_cs allocates lazily and
tu_cs_reset keeps the largest BO). Modest bump kept to avoid memory bloat.
This maps to the v744 "command buffer generation / CPU overhead" objective.
Reversible.

Idempotent, fails loudly if the pattern moves. Run from the Mesa tree root.
"""
import sys

PATH = "src/freedreno/vulkan/tu_cmd_buffer.cc"
GUARD = "A618 TURBO-X v744: larger initial CS"

with open(PATH, "r") as f:
    content = f.read()

if GUARD in content:
    print("A618 TURBO-X v744: initial CS size bump already applied, skipping.")
    sys.exit(0)

old = """   tu_cs_init_ib1(&cmd_buffer->cs, device, TU_CS_MODE_GROW, 4096, "cmd cs");
   tu_cs_init(&cmd_buffer->draw_cs, device, TU_CS_MODE_GROW, 4096, "draw cs");
   tu_cs_init(&cmd_buffer->tile_store_cs, device, TU_CS_MODE_GROW, 2048, "tile store cs");
   tu_cs_init(&cmd_buffer->draw_epilogue_cs, device, TU_CS_MODE_GROW, 4096, "draw epilogue cs");
   tu_cs_init(&cmd_buffer->sub_cs, device, TU_CS_MODE_SUB_STREAM, 2048, "draw sub cs");
   tu_cs_init(&cmd_buffer->pre_chain.draw_cs, device, TU_CS_MODE_GROW, 4096, "prechain draw cs");
   tu_cs_init(&cmd_buffer->pre_chain.draw_epilogue_cs, device, TU_CS_MODE_GROW, 4096, "prechain draw epiligoue cs");
"""
new = """   /* A618 TURBO-X v744: larger initial CS -- fewer grow-realloc mmap syscalls on CPU-heavy frames */
   tu_cs_init_ib1(&cmd_buffer->cs, device, TU_CS_MODE_GROW, 16384, "cmd cs");
   tu_cs_init(&cmd_buffer->draw_cs, device, TU_CS_MODE_GROW, 16384, "draw cs");
   tu_cs_init(&cmd_buffer->tile_store_cs, device, TU_CS_MODE_GROW, 8192, "tile store cs");
   tu_cs_init(&cmd_buffer->draw_epilogue_cs, device, TU_CS_MODE_GROW, 16384, "draw epilogue cs");
   tu_cs_init(&cmd_buffer->sub_cs, device, TU_CS_MODE_SUB_STREAM, 2048, "draw sub cs");
   tu_cs_init(&cmd_buffer->pre_chain.draw_cs, device, TU_CS_MODE_GROW, 16384, "prechain draw cs");
   tu_cs_init(&cmd_buffer->pre_chain.draw_epilogue_cs, device, TU_CS_MODE_GROW, 16384, "prechain draw epiligoue cs");
"""
if old not in content:
    print("ERROR: initial cmd cs / draw cs init pattern not found; rebase the patch", file=sys.stderr)
    sys.exit(1)

content = content.replace(old, new, 1)

with open(PATH, "w") as f:
    f.write(content)

print("A618 TURBO-X v744: raised initial cmd/draw CS size to 16384 dwords in", PATH)
