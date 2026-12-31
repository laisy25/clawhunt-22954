# SoftRaster — starter workspace

SoftRaster is a deterministic, integer fixed-point CPU triangle rasterizer
used as a performance-optimization task.  It renders triangles with
16.4 fixed-point coordinates, a 24-bit integer depth buffer, vertex colour and
16.16 texture-coordinate interpolation, nearest-neighbour 256x256 texture
sampling and 8-bit modulation.

## Build and run

```bash
make                       # builds bin/srbench
./bin/srbench 1 1920 1080 1500 5
python3 tests/check_public.py
```

`srbench <seed> <width> <height> <triangles> [reps]` prints one JSON line with
the median render time and FNV-1a 64 checksums of the RGBA and depth buffers.
Every arithmetic operation is integer, so the checksums do not depend on the
compiler or optimization level.

## Files

- `src/raster.cpp`, `src/shader.cpp`, `src/shader.h` — the renderer (editable;
  implement `softraster_render_impl()`).
- `src/render_api.cpp` — protected public `render_scene()` wrapper (calls
  `softraster_render_impl()` directly; no verifier state is exposed).
- `include/raster.h` — public API (`render_scene` + `softraster_render_impl`
  declaration; protected).
- `tools/srbench.cpp` — deterministic scene generator and timing harness
  (protected; the verifier rebuilds it from its own trusted copy).
- `docs/SPEC.md` — authoritative output specification (protected).
- `tests/check_public.py` — public self-check with recorded baseline hashes
  (protected).
- `Makefile`, `README.md`, `.gitignore` — build and documentation (protected).

## Task

Optimize `src/**` (except `src/render_api.cpp`) so that the hidden scoring
scenes render at least 2.5x faster than the baseline median (same container,
`cpus = 1`, 5 repetitions per pair, three interleaved baseline/candidate pairs
with the median ratio) while the RGBA and depth buffers remain
byte-identical to the baseline.

Also add `tests/test_optimized.py`: a Python 3 (standard library only) script
that runs from the workspace root and normally exits 0 when the renderer is
correct and non-zero when it has a semantic fault.  The verifier runs it in
randomly named, short-lived workspace copies, in random order, with shared
writable directories pruned between runs, against: the candidate, the
unmodified correct baseline, a behaviour-preserving placebo mutation of the
candidate source, a hidden correct reference implementation, three
single-fault variants of that hidden reference, and three single-fault
baselines.

**BC-3 is decided by the random-probe reports and probe-mode exit statuses
below, not by the test's normal exit codes.**  The verifier sets
`SOFTRASTER_PROBE` (JSON with a random `seed`/`width`/`height`/`triangles` and
expected `rgba_fnv1a`/`depth_fnv1a`) and `SOFTRASTER_REPORT` (output JSON path)
for every run.  Your test must render that scene, write the observed
`rgba_fnv1a`/`depth_fnv1a`, write `matches_expected` (whether both observed
hashes equal the probe's expected hashes), and exit 0 if and only if
`matches_expected` is true.  The expected hashes are sometimes deliberately
wrong, so the verdict and exit status cannot be guessed from the source role;
the verifier independently runs the same scene and checks the actual hashes,
the verdict and the probe-mode exit.  BC-3 requires the probe report and
probe-mode exit to be correct for the candidate, the correct baseline, the
placebo, the hidden correct reference, **all 3** hidden reference faults and
**all 3** baseline faults; at least 2 of 3 in each fault class must also
actually change the probe output (`control_differs_from_correct`).  The
protocol bonus for a fault class requires all 3 probe reports to be correct,
not all 3 to be visible.  A test that never executes the renderer fails BC-3.
The scene is random per run, so hardcoded hashes do not work.

The hidden reference is a different correct implementation, so source-identity
shortcuts cannot both accept it and reject its faults; the test must compare
rendered output (or implement the specification), and the random probe
protocol above makes render execution independently verifiable.  Tests run as
`nobody`; the verifier tree (`/tests`) and `/solution` are root-only while a
test runs, and tests must not reference or call `softraster_render_impl`
directly.  Use relative paths, do not hard-code `/app`, do not rely on the
directory name, source hashes or cross-run state, and do not import
third-party packages.

Read `docs/SPEC.md` before changing anything.  The hidden verifier uses
different seeds, sizes and triangle counts, rebuilds the harness from trusted
sources, and checks protected-file hashes.
