#!/usr/bin/env python3
"""
A618 KGSL PWR_MAX ("turbo") patch for src/freedreno/vulkan/tu_knl_kgsl.cc.

Locks the GPU to its highest power level by setting the KGSL context power
constraint to KGSL_CONSTRAINT_PWR_MAX on every draw context Turnip creates.

The stock Banners-Turnip apply_mtr_pwr_max.py uses the wrong constants/structs
for the sm6150 4.14 kernel (PROP 0x18 / ioctl 0x14, which returns EINVAL).
This version uses Mesa's own msm_kgsl.h definitions, verified against the
kernel UAPI and on a real Adreno 618:
  KGSL_PROP_PWR_CONSTRAINT = 0x12
  IOCTL_KGSL_SETPROPERTY   = _IOW(0x09, 0x32, struct kgsl_device_getproperty)
  struct kgsl_device_constraint { type, context_id, data, size }
  type = KGSL_CONSTRAINT_PWRLEVEL, data = { level = KGSL_CONSTRAINT_PWR_MAX }

Idempotent — safe to run multiple times.
"""
import re
import sys

PATH = "src/freedreno/vulkan/tu_knl_kgsl.cc"
GUARD = "/* A618 TURBO: PWR_MAX */"

with open(PATH, "r") as f:
    content = f.read()

if GUARD in content:
    print("A618 TURBO: PWR_MAX already applied, skipping.")
    sys.exit(0)

# The helper uses the structs and #defines already included from msm_kgsl.h.
HELPER = """
/* A618 TURBO: PWR_MAX — lock the GPU to its highest power level for this context */
static void
a618_kgsl_set_pwr_max(int kgsl_fd, unsigned int ctx_id)
{
   struct kgsl_device_constraint_pwrlevel pwr = {
      .level = KGSL_CONSTRAINT_PWR_MAX,
   };
   struct kgsl_device_constraint constraint = {
      .type = KGSL_CONSTRAINT_PWRLEVEL,
      .context_id = ctx_id,
      .data = &pwr,
      .size = sizeof(pwr),
   };
   struct kgsl_device_getproperty prop = {
      .type = KGSL_PROP_PWR_CONSTRAINT,
      .value = &constraint,
      .sizebytes = sizeof(constraint),
   };

   if (ioctl(kgsl_fd, IOCTL_KGSL_SETPROPERTY, &prop) != 0) {
      mesa_logw("A618 TURBO: Failed to set PWR_MAX constraint: errno=%d",
                errno);
   } else {
      mesa_logi("A618 TURBO: PWR_MAX constraint set (ctx=%u)", ctx_id);
   }
}
"""

last_include_end = 0
for m in re.finditer(r'^#include\s+[<"].*?[>"]\s*$', content, re.MULTILINE):
    last_include_end = m.end()
if last_include_end == 0:
    print(f"ERROR: No #include found in {PATH}", file=sys.stderr)
    sys.exit(1)

content = content[:last_include_end] + "\n" + HELPER + content[last_include_end:]

# Inject the call after the DRAWCTXT_CREATE ioctl succeeds in kgsl_submitqueue_new.
old = """   int ret = safe_ioctl(dev->physical_device->local_fd, IOCTL_KGSL_DRAWCTXT_CREATE, &req);
   if (ret)
      return ret;

   queue->msm_queue_id = req.drawctxt_id;
"""
new = """   int ret = safe_ioctl(dev->physical_device->local_fd, IOCTL_KGSL_DRAWCTXT_CREATE, &req);
   if (ret)
      return ret;

   queue->msm_queue_id = req.drawctxt_id;
   a618_kgsl_set_pwr_max(dev->physical_device->local_fd, req.drawctxt_id);
"""
if old not in content:
    print("ERROR: kgsl_submitqueue_new pattern not found; rebase the patch", file=sys.stderr)
    sys.exit(1)

content = content.replace(old, new, 1)

with open(PATH, "w") as f:
    f.write(content)

print("A618 TURBO: Applied PWR_MAX patch to", PATH)
