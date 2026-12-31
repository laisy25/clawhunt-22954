# SoftRaster — authoritative output specification

This document is the single source of truth for the rendered output and the
measurement contract. The baseline implementation, the reference solution, the
hidden verifier and every accepted candidate must agree with it exactly.

## 1. Data model

All values are integers; no floating point is used in rendering.

- A scene has `width`, `height`, a list of triangles and a 256x256 RGB
  texture (`256*256*3` bytes, row-major, row 0 first).
- A vertex has `x`, `y` (signed 32-bit, Q12.4 fixed point: pixel = value/16),
  `z` (unsigned 24-bit depth; **smaller is closer**), `u`, `v` (signed 32-bit,
  Q16.16 texture coordinates, 0 .. 256*65536-1), and 8-bit `r`, `g`, `b`.
- A triangle has three vertices `v0`, `v1`, `v2` in that order.
- The RGBA buffer is `width*height*4` bytes, byte order R,G,B,A. Alpha is 255
  for every pixel.
- The depth buffer is `width*height` unsigned 32-bit values, initialised to
  `0xFFFFFFFF` before rendering.

## 2. Setup and winding

For each triangle, in scene order:

```
area = edge(v0, v1, v2)
edge(a, b, p) = (b.x - a.x) * (p.y - a.y) - (b.y - a.y) * (p.x - a.x)   // 64-bit
```

- If `area == 0`, the triangle is skipped.
- If `area < 0`, swap `v1` and `v2` and negate `area`. All attribute sums are
  exact integers, so the swap does not change the interpolated values.

## 3. Coverage

A pixel `(x, y)` is sampled at its centre `(px, py) = (x*16 + 8, y*16 + 8)`.
With the triangle in positive winding (`area > 0`), the pixel is covered iff

```
e0 = edge(v1, v2, p) >= 0
e1 = edge(v2, v0, p) >= 0
e2 = edge(v0, v1, p) >= 0
```

Boundary pixels (`e == 0`) are **included**. No top-left rule is applied, so
shared edges may be covered by both triangles; the depth test decides the
visible one. Pixel order inside a triangle is irrelevant, except for
equal-depth ties (see §4). The bounding-box and iteration order are free as
long as every pixel satisfying the inequality above is visited.

## 4. Depth

```
zn = z0*e0 + z1*e1 + z2*e2            // exact, non-negative, fits in 64 bits
z  = zn / area                        // integer division, truncation toward zero
```

The fragment is accepted iff `z < zbuf[y*width + x]` (strictly smaller). On
acceptance `zbuf[y*width + x] = z`. Equal depth keeps the earlier fragment
(scene order; for two fragments of the same triangle the values are equal so
the visible colour is the same). The final depth buffer is compared
byte-for-byte as 32-bit values.

## 5. Attributes and shading

For an accepted fragment:

```
rn = r0*e0 + r1*e1 + r2*e2;  r = rn / area      // likewise g, b
un = u0*e0 + u1*e1 + u2*e2;  u = (un / area) >> 16   // integer >> 16
vn = v0*e0 + v1*e1 + v2*e2;  v = (vn / area) >> 16
```

All divisions are integer divisions with truncation toward zero; all
numerators are non-negative for covered pixels. `u` and `v` are then wrapped
modulo 256 (`& 255`), so the texture repeats.

Nearest-neighbour texel index, with `(u & 255)` selecting the column and
`(v & 255)` the row:

```
ti = ((v & 255) << 8 | (u & 255)) * 3
tr = tex[ti+0], tg = tex[ti+1], tb = tex[ti+2]
```

Modulation and final colour (integer division, truncation):

```
out_r = (r * tr + 127) / 255
out_g = (g * tg + 127) / 255
out_b = (b * tb + 127) / 255
alpha = 255
```

The three channels use the same formula `(channel * texel + 127) / 255`.

Processing order: triangles are visited in scene order; within a triangle a
pixel is visited at most once. Once the strict-depth rule is applied, the
final buffers depend only on the scene, not on the order of pixels or on
which accepted fragment won a tie with equal `z` and equal colour.

## 6. Determinism and environment

- The renderer must be deterministic: identical scene bytes produce identical
  RGBA and depth buffers on every run and on every compiler.
- Single-threaded execution only; the scoring container has `cpus = 1`.
- No external libraries, no network, no filesystem access from the renderer.
- `softraster_render_impl(const Scene&, std::vector<uint8_t>&, std::vector<uint32_t>&)`
  (declared in `include/raster.h`) is the implementation entry point the
  candidate must implement.  `render_scene()` in the same header is the
  trusted public wrapper provided by `src/render_api.cpp`; callers (the
  harness and tests) use `render_scene()`.  Its signature, the scene layout
  and the output semantics must not change.
- `src/render_api.cpp` is protected and may not be modified.  It calls
  `softraster_render_impl()` directly (no runtime library loading, no verifier
  state passed to the test process).  Tests must not call
  `softraster_render_impl()` directly.
- The candidate may add or modify files under `src/` (except
  `src/render_api.cpp`) and may add `tests/test_optimized.py`.  Every other
  file is protected.

## 7. Measurement contract

The verifier rebuilds the candidate renderer and a pristine baseline with its
own trusted copies of `include/raster.h` and `tools/srbench.cpp`.

- A scene is described by `(seed, width, height, triangles)`; the generator is
  deterministic and lives in `tools/srbench.cpp` (trusted). Hidden scenes use
  seeds, sizes and triangle counts that are not present in the workspace.
- For each scene the harness renders `reps = 5` times inside one process and
  reports the median render time (warm-up excluded by using the median).  For
  hidden scoring scenes the verifier runs three interleaved baseline/candidate
  pairs and takes the median of the three ratios, reducing host-noise swings.
- Speedup = median of the three baseline/candidate median-time ratios, measured
  in the same container, back to back, with `cpus = 1`.
- The correctness check compares FNV-1a 64 hashes of the RGBA buffer and of
  the depth buffer against the pristine baseline; both must match exactly.
- Required performance: at least **2.5x** on each hidden scoring scene.
- The verifier runs the candidate's `tests/test_optimized.py` in randomly
  named, short-lived workspace copies, in random order, with shared writable
  directories pruned between runs: against the candidate, the unmodified
  correct baseline, a behaviour-preserving placebo mutation of the candidate
  source, a hidden **correct reference implementation**, three single-fault
  variants of that hidden reference, and three single-fault baselines.  The
  test process runs as `nobody`; the verifier tree (`/tests`) and `/solution`
  are root-only while it runs.
- In every such run the verifier also sets `SOFTRASTER_PROBE` to a JSON file
  containing a random probe scene `{seed, width, height, triangles}`, two
  expected hashes `rgba_fnv1a`/`depth_fnv1a`, and `SOFTRASTER_REPORT` to a
  writable path.  The test must render that scene and write its observed
  `rgba_fnv1a`/`depth_fnv1a` plus `matches_expected` (whether both observed
  hashes equal the probe's expected hashes), and exit 0 if and only if
  `matches_expected` is true.  The expected hashes are not always correct: the
  verifier deliberately supplies wrong expected hashes in some correct cases,
  so the verdict and probe-mode exit cannot be guessed from the source role.
  The verifier independently runs the same scene and requires both the
  reported actual hashes, `matches_expected`, and the probe-mode exit status
  to match its own computation, so a test that does not execute the renderer
  and compare the output cannot pass.  The probe scene is random per run.
- BC-3 is decided by the probe reports and **probe-mode exit statuses**, not by
  normal-mode exit codes: the probe report and probe-mode exit must be correct
  for the candidate, the correct baseline, the placebo, the hidden correct
  reference, **all 3** hidden reference faults and **all 3** baseline faults;
  at least 2 of 3 in each fault class must also actually change the probe
  output (`control_differs_from_correct`).  A fault not triggered by the random
  probe scene is not counted as visible/captured.  The protocol bonus for a
  fault class requires all 3 probe reports to be correct, not all 3 to be
  visible.  Normal-mode exit codes are
  recorded for diagnostics only.  The
  hidden reference is a different implementation from the packaged solution,
  so source-identity shortcuts cannot both accept it and reject its faults; the
  test must compare rendered output or implement the specification.  The
  random probe makes render execution and one output comparison independently
  verifiable.  See the task instruction for the test-quality contract.
