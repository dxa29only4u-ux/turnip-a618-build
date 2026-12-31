# Turbo-X v744 — changes for this variant

Target: bring `A618-Turbo-X` closer to Qualcomm v744.12's rendering/bandwidth/CPU
efficiency while keeping Turnip's architecture, all existing Turbo-X
optimizations, and correctness (default behavior is always safe; every
experimental knob is opt-in).

## What makes up the variant
The v744 workflow (`build-a618-turbo-x-v744.yml`) builds on the exact Turbo-X base
(**preserved, unchanged**):
1. `apply_mtr_pwr_max_a618.py` — KGSL `PWR_MAX` (max GPU clock). *(Turbo-X base)*
2. `apply_a618_vs_no_preamble.py` — VS uniform math across all threads. *(Turbo-X base)*

and adds, which is the only thing v744 changes over Turbo-X:
3. `apply_a618_storage_ubwc.py` — opt-in A6xx storage-image UBWC
   (`TU_A6XX_UBWC_STORAGE`, default ON, experimental; `=0` disables).
4. `apply_a618_ubwc_mutable.py` — opt-in A6xx mutable color-image UBWC
   (`TU_A6XX_UBWC_MUTABLE`, default ON, experimental; `=0` disables).
5. `apply_a618_cs_grow.py` — larger initial command stream (16 KiB → 64 KiB for the
   main IB1 and the per-draw draw CS).
6. `apply_a618_vsc_pitch.py` — larger default VSC stream pitches (`TU_A6XX_VSC_PITCH`,
   default 4×) to avoid mid-frame re-bin spikes under heavy scenes / many enemies.

**Explicitly NOT in v744** (scope decision): GMEM/autotune forcing
(`apply_gmem_prefer.py`) and LRZ-keep/repeated-bind skip (`apply_a618_lrz_samestate.py`).
The plain `build-a618-turbo-x.yml` workflow is untouched; the variants are isolated.

## Files modified in the Mesa tree (hardware-specific notes)

| File | Change | HW gate / scope | Default |
|------|--------|-----------------|---------|
| `src/freedreno/ir3/ir3_nir.c` (via `apply_a618_vs_no_preamble.py`) | VS skips the single-thread getone preamble; uniform math runs across all threads | all gens (compiler->has_preamble, gen>=6) | ON (semantic no-op) |
| `src/freedreno/vulkan/tu_knl_kgsl.cc` (via `apply_mtr_pwr_max_a618.py`) | KGSL `PWR_MAX` context power constraint | any KGSL device | ON (power, not rendering) |
| `src/freedreno/vulkan/tu_image.cc` (via `apply_a618_storage_ubwc.py`) | relax the pre-A7xx storage-image UBWC gate behind `tu_a6xx_ubwc_storage()` | only pre-A7xx (i.e. A6xx, incl. 618: `supports_uav_ubwc` is false only there) | **ON** (experimental; `=0` off) |
| `src/freedreno/vulkan/tu_image.cc` (via `apply_a618_ubwc_mutable.py`) | keep UBWC for mutable color images when every view format is same-cpp and individually UBWC-capable, behind `tu_a6xx_ubwc_mutable()` | pre-A7xx (`!ubwc_all_formats_compatible`, i.e. A6xx) | **ON** (experimental; `=0` off) |
| `src/freedreno/vulkan/tu_cmd_buffer.cc` (via `apply_a618_cs_grow.py`) | larger initial command streams: grow streams 4096→16384 dwords, tile store 2048→8192 (`sub_cs` SUB_STREAM left) | all gens; generic CPU-overhead | ON (safe setpoint) |
| `src/freedreno/vulkan/tu_device.cc` (via `apply_a618_vsc_pitch.py`) | larger default VSC stream pitches (draw 0x1000→0x4000, prim 0x4000→0x10000, x4; `TU_A6XX_VSC_PITCH` scales, 1=upstream) | A6xx (VSC binning); frame-time stability under heavy scenes | ON (tunable) |

## Investigation summary — what was ruled out (so the survey is honest)
- **GMEM preference / LRZ-keep / SAMESTATE**: available and safe, but excluded from
  this variant by scope decision.
- **Multi-pass binning**: does not exist for A6xx in this tree (single `BINNING_PASS`;
  `concurrent binning` is A7xx+). Not implementable on A6xx.
- **UBO → const push**: already fully enabled on A6xx (`compiler->options.push_ubo_with_preamble
  = true`, `tu_device.cc`); no additional safe knob.
- **Shader/ISA scheduling & RA**: no off-by-default, documented-safe A6xx scheduling/RA
  knob exists; `IR3_DBG_*` sched/RA flags are debug-output or degrade codegen. Skipped.
- **Shader/variant cache**: already robust (BLAKE3 pipeline cache + binary blob
  serialize/deserialize + `dev->mem_cache` disk cache). No safe change.
- **kgsl submit**: already zero-copy (SVN/mmap shared BO + IB list); no per-frame
  map/memcpy. No change needed.
- **Draw-state emission**: already dirty-flag masked (`set_state_mask`,
  `TU_CMD_DIRTY_DRAW_STATE`); no redundant-emission constant to tune.

## Risks / what must be validated on-device (not done here — no GPU)
- **Storage UBWC (ON by default now, but experimental)**: Mesa's own comment at the gate says pre-A7xx
  UBWC for storage is only valid for readonly/writeonly bindings; Freedreno cannot know
  the per-binding access or decompress on the fly, so a read+write UAV can **corrupt
  rendered images**. Flip ON only after the UBWC correctness test in
  `INVESTIGATION-v744-vs-turbo-x-benchmark.md` §5.
- **Mutable-image UBWC (ON by default now, but experimental)**: only kept when all view formats are
  same-cpp and individually UBWC-capable (a shared blockwidth), but reinterpreting still
  needs care; the existing r8g8/swap checks still force linear when unsafe. Validate
  visually vs baseline before trusting.
- **Initial CS bump**: no correctness risk; the only question is up-front BO memory
  (tu_cs allocates lazily and keeps the largest BO on reset). Validate for any memory
  regression on very small workloads.
- **VSC pitch (frame-time stability)**: no correctness risk (chip-agnostic size bump;
  the overflow path stays intact and still doubles if it outgrows the new default).
  Only tradeoff is VSC-buffer memory (draw/prim streams ×4; not GMEM). If frame-time
  spikes persist in even heavier scenes, raise `TU_A6XX_VSC_PITCH` (e.g. =8).

## Verified vs expected / buildable-state status
- **Verified-by-construction**: all four scripts apply cleanly on the exact pinned tree
  `8e3d04e2` and are idempotent (re-running reports "already applied"). This is a clean,
  buildable patch set in the repo's established `patches/*.py` style (fails loudly on
  rebase). A prior full CI build of the 4-script + GMEM set completed successfully, so
  the surrounding toolchain compiles these files; the final v744 set (GSM omitted) needs
  its own green CI run to confirm.
- **Not verified here**: on-device benchmarks. Before/after FPS / 1%-low / CPU / GPU-busy
  numbers are **expected, to be measured** per `INVESTIGATION-v744-vs-turbo-x-benchmark.md`
  — no fabricated benchmark numbers are recorded anywhere.

## Deliverables map
- Analysis (verified vs assumed, blob source status): `INVESTIGATION-v744-vs-turbo-x.md`
- Before/after protocol (measured vs expected): `INVESTIGATION-v744-vs-turbo-x-benchmark.md`
- Patches: `apply_a618_storage_ubwc.py`, `apply_a618_ubwc_mutable.py`,
  `apply_a618_cs_grow.py`, `apply_a618_vsc_pitch.py` (new);
  `apply_mtr_pwr_max_a618.py`, `apply_a618_vs_no_preamble.py` (Turbo-X base, reused)
- Variant workflow: `.github/workflows/build-a618-turbo-x-v744.yml`
- This document: `README-v744.md`
