# Turbo-X v744 — changes for this variant

Target: bring `A618-Turbo-X` closer to Qualcomm's v744.12 rendering/bandwidth
efficiency while keeping Turnip's architecture, all existing Turbo-X optimizations,
and rendering correctness (correctness = the default behavior is always safe; every
experimental knob is opt-in).

## What makes up the variant
The v744 workflow (`build-a618-turbo-x-v744.yml`) builds on the exact Turbo-X base
(preserved, unchanged):
1. `apply_mtr_pwr_max_a618.py` — KGSL `PWR_MAX` (max GPU clock). *(Turbo-X base)*
2. `apply_a618_vs_no_preamble.py` — VS uniform math across all threads. *(Turbo-X base)*

and adds, which is the only thing v744 changes over Turbo-X:
3. `apply_gmem_prefer.py` — default autotune algorithm = `PREFER_GMEM`.
4. `apply_a618_storage_ubwc.py` — opt-in A6xx storage-image UBWC (`TU_A6XX_UBWC_STORAGE`,
   default OFF).

The plain `build-a618-turbo-x.yml` workflow is untouched; the two variants are isolated.

## Files modified in the Mesa tree (hardware-specific notes)

| File | Change | HW gate / scope | Default |
|------|--------|-----------------|---------|
| `src/freedreno/vulkan/tu_autotune.cc` (via `apply_gmem_prefer.py`) | default `DEFAULT = BANDWIDTH` → `PREFER_GMEM` | all gens; safe on A6xx — every real sysmem fallback maps in `tu_cmd_buffer.cc::use_sysmem_rendering()` and is preserved (can't-fit-gmem, empty render area, tess, XFB, prims-gen, too-many-tiles, `disable_gmem`) | **ON** (safe) |
| `src/freedreno/vulkan/tu_image.cc` (via `apply_a618_storage_ubwc.py`) | relax the pre-A7xx storage-image UBWC gate behind `tu_a6xx_ubwc_storage()` | only affects pre-A7xx (i.e. A6xx, incl. Adreno 618): `supports_uav_ubwc` is false only there, so the toggle cannot change A7xx+ | **OFF** (experimental; see risk) |

## How to A/B each new change
- GMEM preference: fixed at build time (default `prefer_gmem`). To test upstream
  behavior in the same build, set `TU_AUTOTUNE_ALGO=bandwidth` at runtime (Turnip honors
  the env var over the compiled default).
- Storage UBWC: `TU_A6XX_UBWC_STORAGE=1` enables, `0`/unset = upstream. Toggle at
  runtime in the same driver.

## Risks / what must be validated on-device (not done here — no GPU)
- **GMEM `PREFER_GMEM`**: no correctness risk (fallbacks intact); the only question is
  whether always-prefer mode regresses a pass that the bandwidth heuristic would have
  run faster in sysmem. Validate with the benchmark protocol.
- **Storage UBWC (the reason it defaults OFF)**: Mesa's own comment at the gate says
  pre-A7xx UBWC for storage is only valid for readonly/writeonly bindings; Freedreno
  cannot know the per-binding access or decompress on the fly, so a read+write UAV can
  **corrupt rendered images**. Flip it ON only after passing the UBWC correctness test
  in `INVESTIGATION-v744-vs-turbo-x-benchmark.md` §5.

## Verified vs expected / buildable-state status
- **Verified-by-construction**: both new scripts apply cleanly on the exact pinned tree
  `8e3d04e2` and are idempotent (re-running reports "already applied"); the existing
  Turbo-X scripts were re-confirmed on the same tree. This is a **clean, buildable patch
  set** in the repo's established `patches/*.py` style (fails loudly on rebase).
- **Not verified here**: full compilation (needs the Android NDK pipeline on CI) and
  on-device benchmarks. Before/after FPS / 1%-low / CPU / GPU-busy numbers are
  **expected, to be measured** per `INVESTIGATION-v744-vs-turbo-x-benchmark.md` — this
  document deliberately records **no** fabricated benchmark numbers.

## Explicitly investigated and not implemented (so the survey is complete)
- **Multi-pass binning**: does not exist for A6xx in this tree (single `BINNING_PASS`;
  `concurrent binning` is A7xx+). Not patchable; see `INVESTIGATION-v744-vs-turbo-x.md` §2.
- **Shader scheduler/ISA re-implementation**: would mean rewriting Mesa's `ir3`
  scheduler to imitate Qualcomm's — out of scope, high risk, no verified basis. Skipped.
- **`drirc`/option defaults beyond the above**: e.g. forcing `TU_AUTOTUNE_FLAGS` values
  without measurements would violate the "no blind flags" rule; left out.

## Deliverables map
- Analysis (verified vs assumed, blob source status): `INVESTIGATION-v744-vs-turbo-x.md`
- Before/after protocol (measured vs expected): `INVESTIGATION-v744-vs-turbo-x-benchmark.md`
- Patches: `apply_gmem_prefer.py` (existing, reused), `apply_a618_storage_ubwc.py` (new)
- Variant workflow: `.github/workflows/build-a618-turbo-x-v744.yml`
- This document: `README-v744.md`
