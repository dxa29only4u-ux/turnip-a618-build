# Turbo-X vs v744.12 — A/B validation & benchmark protocol

Goal: prove each new Turbo-X optimization improves or preserves real-world perf on the
target Adreno 618 without graphical corruption, instability, or regressions — **separating
measured results from expected gains**. Every new optimization in this series is a runtime
toggle (env var, **default ON**), so one driver can A/B it.

## 0. Golden rules (from the task)
- Identical conditions for baseline vs patched (same device, same Mesa commit, same
  game/scene, same session temperature, same driver contained OS, back-to-back).
- Never benchmark synthetic-only. Real workloads below are the acceptance bar.
- Report corruption/hang symptoms explicitly; a perf win with artifacts is a failure.
- Never run PWR_MAX comparisons with the GPU thermally throttling differently between
  runs (warm-up the device to steady state first).

## 1. Baseline
- Baseline = `Turnip-...-A618-Turbo.zip` (Mesa 8e3d04e2, PWR_MAX + VS no-preamble),
  **same** as the new build except the optimization under test.
- Patched = the Turbo-X workflow (`build-a618-turbo-x.yml`) with the new patch script
  added to `EXTRA_SCRIPT`.
- A/B one optimization at a time; use the env toggle to disable it inside the same build
  for a true same-binary A/B where possible.

## 2. Instruments
| Metric | Tool |
|--------|------|
| FPS, frame time, 1%/0.1% lows | Perfetto (GPU + surfaceflinger traces) and the app's own frame counter; gfxrecon/capture if the title supports it |
| CPU overhead (per-draw driver cost) | Perfetto `gpu`/`gfx` slices, `dumpsys gfxinfo`/SurfaceFlinger, `tu` submit timestamps |
| GPU utilization / clock | `/sys/class/kgsl/kgsl-3d0/` (`gpuclk`, `gpubusy`, `gpu_utilization`), Perfetto GPU freq counters |
| GCU/BW | `gpubusy` read/write split and DroppedPercent if exposed; UBWC effect via bus counters |

Record: avg FPS, P1 lows, P99, frame-time histogram, CPU per-frame time, GPU busy %, and
clock frequency for each run.

## 3. Real-workload suite (Adreno 618, A6xx)
Ranked by priority for the task (native games, emulators, DXVK/VKD3D):
1. **Vulkan-based emulator**: Yuzu/Skyline-class (A6xx-capable) title or a standalone
   Vulkan Vulkan-Samples `dynamic_uniform_buffers` (many small draws — VS no-preamble /
   SAMESTATE stress).
2. **DXVK**: a light-to-mid D3D11 game under a working DXVK-on-Vulkan setup on A618.
3. **VKD3D**: a D3D12 workload if the device can run it (timeline-heavy — CPU submit path).
4. **Native Android Vulkan game/port**: a title with complex shaders and heavy effects.
5. **Depth-heavy**: a scene with a depth pre-pass / large depth buffer — LRZ/GMEM target.

For each: **preferred ~60–120s fixed scene** (dlopens are fine; avoid menu/idle) and run the
baseline and patched **interleaved 3×, alternating order** to cancel thermal drift.

## 4. Interpretation & acceptance
- Keep a change if: no new corruption/hang/crash **and** no ≥ ~1% regression in P1 or avg
  on the suite; a clear win on ≥1 real workload is ideal.
- Report as **measured** only numbers actually recorded on device. Anything projected from
  reasoning is labeled **expected** and must not appear in the "results" table as fact.
- Table template (one per optimization):

| Metric | Baseline | Patched | Delta | Status (measured/expected) |
|--------|----------|---------|-------|----------------------------|
| Avg FPS | | | | |
| P1 low | | | | |
| P99 | | | | |
| CPU/frame | | | | |
| GPU busy % | | | | |
| Corruption/hangs | none | | | |

## 5. Correctness regression checks
Beyond the benchmark suite, run each new driver through:
- A quick **validation smoke**: a closed render loop (e.g. a title's intro/menus) in a loop
  for 10 min, watching for device resets (`dmesg` "resume from GPU fault", KGSL errors in
  logcat).
- A **UBWC correctness test** for any UBWC change: render a color/depth-rich scene and
  compare visually frame-by-frame vs baseline (screenshot diff) — UBWC metadata errors show
  as corruption when the layout or the u_blitter path disagrees.

## 6. Reproducible record
Commit the raw data next to the patch: `patches/BENCH-<opt>-<date>.csv` with device, Mesa
commit, driver hash, temperatures, and per-run rows. Do not overwrite historical rows.
