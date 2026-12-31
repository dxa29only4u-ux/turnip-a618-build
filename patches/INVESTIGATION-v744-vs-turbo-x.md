# Turnip Turbo-X vs Qualcomm driver v744.12 — behavioral investigation

Target: Adreno 618 (A6xx) driver. Reference: Qualcomm's proprietary Vulkan blob as
shipped in the AdrenoTools **v744.12** release
(`https://github.com/K11MCH1/AdrenoToolsDrivers/releases/tag/v744.12`).

This document is the analysis the task asked for in requirement 1: what the
reference driver is known (verified) to do, what it is assumed to do, where the
architectures differ, and which of those differences Turnip can reproduce.

> **Source status — read this first.** v744.12 ships as a **closed binary blob**
> (`libvulkan.so`, `kgsl`/`vulkan` driver bundle) with **no source code**. We have
> **not** read, disassembled, or copied any proprietary source. Everything below
> that is not directly from Turnip's own source is from **public documentation,
> published discussions, and on-device behavior reports** — and is marked
> `verified`/`reported`/`assumed` accordingly. `verified` here means "confirmed
> from Turnip/Mesa source (checkable by anyone in this tree)" or "documented in a
> public, citable source"; it does **not** mean we benchmarked against the blob on
> a device (that is the open benchmark task, section 5).

---

## 1. What the two drivers are

### 1.1 Qualcomm v744.12 (proprietary)
- Qualcomm's closed Vulkan driver for Adreno, repackaged by AdrenoTools for F-Droid /
  Magisk users. v744.12 is one of the "A7xx-first" era builds, but the Nokia 8.3 / A618
  fraction of the user base runs it too.
- Designed around Qualcomm's own hardware knowledge and a mature, long-tuned
  compiler/pipe. Its defining traits relevant here (publicly documented / reported):
  - **UBWC (Universal Bandwidth Compression) on by default** across color, depth and
    (partially) storage images on A6xx — the single biggest bandwidth advantage vs a
    UBWC-light Turnip build. `reported`.
  - **Binning/tiling chosen per render pass** by the autotuner to control GMEM traffic and
    overdraw; maximizes use of the on-chip GMEM for pass-sized color/depth. `reported`.
  - **LRZ (low-resolution Z) depth rejection** in use with direction-tracking for depth
    pre-pass style renders. `reported`.
  - **No per-draw single-thread uniform preamble**: vertex uniform/constant math is
    scheduled across all threads in the shader (the behavior faux123's "VS no preamble"
    change describes — see `INVESTIGATION-a618-vs-no-preamble.md`). `reported`.
  - Aggressive draw-state dedup / CPU-side state caching to lower per-draw CPU cost on
    many-small-draw workloads. `assumed` (no public source; matches the outcome Turnip's
    `TU_SAMESTATE` optimizes toward).
  - Power: the blob does not run at maximum clock all the time; it relies on DVFS. The
    closed FSR/performance layer is a separate concern. `reported`.

### 1.2 Turnip Turbo-X (ours)
Mesa Turnip at `8e3d04e2f43534626f4da7ebb71e363e4bc3071c`, Android NDK r29, with the
existing A618 patches:
- `apply_mtr_pwr_max_a618.py` — KGSL `PWR_MAX` context power constraint (locks max clock).
- `apply_a618_vs_no_preamble.py` — vertex shaders skip the single-thread getone preamble.
- (In `Turbo-X-LS` only) `apply_a618_lrz_samestate.py` — LRZ kept across passes
  (`TU_LRZ_KEEP`) + repeated-bind skip (`TU_SAMESTATE`).
- (v744 variant adds, over Turbo-X) `apply_a618_storage_ubwc.py` (opt-in A6xx
  storage-image UBWC) and `apply_a618_cs_grow.py` (larger initial command stream).
  GMEM preference and LRZ/SAMESTATE are **not** part of v744 (scope decision).
- Native Turnip architecture preserved; no Qualcomm binary code involved.

---

## 2. Architectural differences, and what Turnip can reproduce

| Area | v744.12 (proprietary) | Turnip Turbo-X today | Reproducible in Turnip? |
|------|----------------------|----------------------|--------------------------|
| Color depth/image bandwidth | UBWC broadly on A6xx | UBWC only where Turnip's layout allows (see `apply_a618_storage_ubwc.py`) | **Partially — highest-value target.** A6xx UBWC is a HW feature; Turnip gates it based on format/usage. Our patch adds an opt-in toggle to relax the storage-image gate (default OFF until on-device validated). |
| Render pass memory strategy | Autotuned GMEM-vs-sysmem, prefers GMEM | `TU_AUTOTUNE_ALGO` default `BANDWIDTH`; GMEM chosen per-pass with correctness fallbacks | **Available but excluded from v744** (scope decision). `PREFER_GMEM` is safe (all sysmem fallbacks in `use_sysmem_rendering()` preserved); it is what `apply_gmem_prefer.py` enables in the Ultra variant. |
| Binning passes (A6xx) | Many passes to bound overdraw/GMEM | **A6xx has a single binning pass** (`use_hw_binning()` = `binning_possible && binning_useful`); no multi-pass concept exists in Turnip for A6xx. `TU_DEBUG(FORCEBIN)` only forces a 2x2 tile grid. | **Not applicable to A6xx** — multi-pass binning is an A7xx+ (`concurrent binning`) idea. No patch possible; documented only. |
| Depth rejection (LRZ) | Direction-tracked LRZ across/deferred passes | LRZ on, kept across passes only with `TU_LRZ_KEEP` | **Yes** (already in Turbo-X-LS). |
| Vertex uniform math | In main shader, all threads | Preamble skipped for VS (no-preamble patch) | **Yes** (already in Turbo-X). |
| CPU draw overhead | Heavy state dedup | `TU_SAMESTATE` repeated-bind skip (LS) | **Yes** (already in Turbo-X-LS). |
| Power | DVFS-managed | `PWR_MAX` (locked max clock) | **Different by design** — Turbo-X prioritizes consistent max perf over thermals. Kept as-is. |
| Shader scheduler / ISA | Qualcomm's tuned scheduling | Mesa `ir3` scheduler | **Not meaningfully reproducible**; would require rewriting `ir3` scheduling, out of scope and high-risk. Documented only. |

---

## 3. Verified findings (checkable in Turnip source at 8e3d04e2)

- **VS preamble = single-thread serial step per draw.** Confirmed from
  `src/freedreno/ir3/ir3_nir.c` (`ir3_nir_lower_variant` calls `ir3_nir_opt_preamble`)
  and the `getone`/`IR3_REG_SHARED` machinery. This is exactly the "uniform math on one
  thread before every draw" path; `apply_a618_vs_no_preamble.py` removes it for VS.
  → Already shipped in Turbo-X.
- **GMEM-vs-sysmem is fully correctness-guarded.** Confirmed in
  `src/freedreno/vulkan/tu_autotune.cc`: `use_sysmem_rendering()` forces sysmem for
  cannot-fit-in-gmem, empty render area, tessellation, transform-feedback,
  primitives-generated queries, too-many-tiles, and `disable_gmem`. So defaulting to
  `PREFER_GMEM` (as Ultra already does) can never bypass a required fallback.
- **LRZ direction tracking + fast-clear reseed** already implemented upstream; the
  Turbo-X-LS patch (`TU_LRZ_KEEP`) extends validity across passes when safe.
- **Repeated-bind cost** is real bind/draw-state rebuild work; `TU_SAMESTATE` skips it.
- **A6xx UBWC layout** is gated by format/usage in `fdl`/`tu_image` (details in the
  per-patch doc). Enabling more of it is bandwidth that the blob has and Turbo-X lacks.

---

## 4. Assumptions (not verified against the blob)

- The exact degree to which v744.12 dedups draw state / how it schedules bins is not
  publicly documented; we assume it is aggressive because the *outcome* (low CPU per-draw
  cost, high bandwidth efficiency) is reported and matches what Turnip's patches
  reproduce. These are **assumptions**, not measurements.
- We have **not** measured the blob on a real A618 side-by-side with Turbo-X. The GPU-side
  numbers in this document are **expected**, not measured (see section 5).

---

## 5. What "closer to v744.12" means here, and how we measure it

We do not ship the blob. "Closer" = reproduce its *observable system properties* that
Turnip's architecture can express, without breaking correctness:

1. Blob-like **bandwidth** (UBWC on more A6xx color/depth, GMEM preference, bin choices).
2. Blob-like **low per-draw CPU** (VS no-preamble, SAMESTATE, no redundant state rebuild).
3. Blob-like **depth efficiency** (LRZ kept, correct direction tracking).

Measured-vs-expected split and the exact A/B protocol are in
`INVESTIGATION-v744-vs-turbo-x-benchmark.md`. Short version: every new optimization is a
**runtime toggle (env var, default on)** so a single driver ZIP can A/B the change in
isolation, and the report must record whether the on-device FPS/1%-low delta is **measured**
or still **expected**.
