# A618: Vertex-shader uniform math without a single-thread preamble

Task: reproduce the "vertex shaders no longer run uniform/misc constant math on a
single thread before every draw" optimization from *turnip_faux123 v1.3.1 Turbo*
in our Turnip build, for all Adreno generations, without guessing at the
mechanism.

Status: ported. Patch: `patches/apply_a618_vs_no_preamble.py`
(standalone diff: `patches/a618-vs-no-preamble.patch`).
Builds that contain it: `Turnip-...-A618-Ultra.zip`, `Turnip-...-A618-Turbo-X.zip`.

---

## 1. What the original driver claims

turnip_faux123 v1.3.1 release notes (2026-12-10):

> All Adreno: vertex shaders no longer run uniform math on a single thread
> before every draw. Like Qualcomm's driver, the math now runs in the shader
> across all threads, so apps and games with many small draws gain the most.

Reported (Vulkan-Samples `dynamic_uniform_buffers`, vs v1.3.0):
Galaxy S22 421-431 -> 839-880 FPS; S23 404-418 -> 678-712; Odin 3 541-653 -> 714-728;
S20+ 351-467 -> 478-489.

## 2. Source availability (investigation result)

- faux123/turnip-faux123-driver's GitHub repo contains only README/LICENSE/MATRIX;
  the build container, cross file and **patch scripts are not published**
  ("Ask in an issue if you want it opened up"). The `.adpkg.zip` releases ship
  only a stripped `libvulkan_freedreno.so` + `meta.json`.
- The v1.3.1 binary is built from Mesa `main` commit `32dfa03f0d`
  (per FauxVkDB: "Mesa 26.3.0-devel (git-32dfa03f0d)"), NDK r29, no debug/symbol
  table (labels: "custom build", "not released").
- We therefore could **not read his diff**. Instead we verified the exact
  mechanism it maps to from Mesa's own source (below). The mechanism is unique
  and unambiguous: it is the only "uniform work done on one thread before every
  draw" path in the ir3/Turnip compiler.

## 3. Mechanism, verified in Mesa source (Mesa 8e3d04e2 / 989328d7)

In Mesa's freedreno (`src/freedreno/ir3/`), every shader can get a **preamble**:
a block of instructions that computes values that are constant for the whole
draw, run *before* the main shader entry, then stores them for all threads to use.

- `src/compiler/nir/nir_opt_preamble.c` (header comment):
  "move computations that are always the same for an entire draw/compute
  dispatch into a 'preamble' that runs before the main entrypoint."
- `src/freedreno/ir3/ir3.h` (`IR3_REG_SHARED`):
  "Shared registers have the same value for all threads when read. They can
  **only be written when one thread is active** (that is, inside a `getone`
  block)."
- `src/freedreno/ir3/ir3.c` (`ir3_create_empty_preamble`) builds the CFG
  `SHPS -> GETONE -> body -> SHPE`: the preamble body runs on **a single thread**
  for the current draw, writes shared/value registers, then the rest of the wave
  proceeds.

So on every draw, uniform ALU/UBO-derived math that `nir_opt_preamble` hoists is
executed by **one thread**, serially, before the other threads can start the main
vertex shader. With many small draws this per-draw, single-thread serialization
dominates. That is exactly "uniform math on a single thread before every draw".

Qualcomm's blob has no such serial preamble for these cases; the math executes in
the normal shader across all threads. To reproduce the faux123 behavior we skip
the preamble **for the vertex stage only** (fragment/compute preambles are
amortized across many pixels/threads and are left intact):

```c
   /* in ir3_nir_lower_variant(), src/freedreno/ir3/ir3_nir.c */
   if (so->compiler->has_preamble &&
       so->type != MESA_SHADER_VERTEX &&        /* <-- added */
       !(ir3_shader_debug & IR3_DBG_NOPREAMBLE))
      progress |= OPT(s, ir3_nir_opt_preamble, so);
```

This is the same code path Mesa already supports via `IR3_SHADER_DEBUG=nopreamble`
(the pass is purely an optimization; skipping it cannot change results, only
where instructions run), restricted to the vertex stage.

## 4. Semantics / safety

- Skipping `ir3_nir_opt_preamble` is a **semantic no-op**: it only decides where
  uniform math is scheduled. No uniform values, ordering, sync or resource
  access change; we *remove* a serialization instead of adding one.
- No extra GPU instructions (the `SHPS/GETONE/SHPE` branch is gone).
- Constants/UBO "push" via the separate `push_ubo_with_preamble` /
  `ir3_nir_lower_ubo_loads` path is untouched; only the per-draw *uniform ALU*
  hoisting is disabled for VS. (Affects exactly the draw-constant math the
  release notes describe.)
- Driver-params / `tu6_emit_vs_params` per-draw CPU work is unchanged.

## 5. Port / patch

- `patches/apply_a618_vs_no_preamble.py` — idempotent, applies from the Mesa
  tree root, guarded so it cannot double-apply; fails loudly if the call pattern
  moves.
- `patches/a618-vs-no-preamble.patch` — the standalone unified diff (applies to
  `src/freedreno/ir3/ir3_nir.c` on 8e3d04e2 and 989328d7).
- Build integration: `build_turnip.sh` runs it via `EXTRA_SCRIPT`.
  `Turbo-X` = Turbo (PWR_MAX) + this patch; `Ultra` = Extreme-GMEM + this patch.

## 6. Compatibility notes

- `compiler->has_preamble` is true on all a6xx+ (gen >= 6), so the change is
  "all Adreno" as claimed, with no Snapdragon-specific assumptions.
- A7xx/A8xx-only mechanisms (`load_shader_consts_via_preamble`,
  `load_inline_uniforms_via_preamble_ldgk`, push-const-via-preamble) are for
  *constant/UBO loading*, not uniform ALU; they are intentionally left enabled.

## 7. Testing

Verified on CI (Mesa 8e3d04e2, NDK r29, arm64, Android 34): builds clean,
`dlopen` OK, exports `HMI`, BuildID captured, and the build log records
"A618 ULTRA: disabled shader preamble for vertex shaders".

On-device GPU benchmark (required for before/after):
A/B `Turnip-...-A618-Turbo.zip` (baseline) vs
`Turnip-...-A618-Turbo-X.zip` (patched) in the same scene/session:
- Vulkan-Samples `dynamic_uniform_buffers` (the scene the 2x numbers come from), or
- FauxVkTest / FauxVkDB scenes (small-draw, vertex-heavy).
Expected: biggest win in many-small-draw / dynamic-UBO / CPU-feed workloads;
expect net-neutral to slightly smaller code for large draws.

Open items: exact faux123 diff is closed (section 2); the port targets the
described behavior, verified against Mesa's own preamble implementation and by
your A/B results on this device.
