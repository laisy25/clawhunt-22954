# SoftRaster optimization report

## Deliverables

- Optimized renderer: `workspace/src/raster.cpp` (only source file changed).
- New semantic test: `workspace/tests/test_optimized.py`.
- Protected files were not modified (`Makefile`, `README.md`, `include/raster.h`,
  `tools/srbench.cpp`, `docs/SPEC.md`, `tests/check_public.py`, `.gitignore`,
  and `src/shader.{h,cpp}` are byte-identical to the baseline).

## What changed in `src/raster.cpp`

- **Incremental scanline arithmetic.** Edge functions, depth numerator and all
  colour/texture numerators are stepped with additions instead of recomputed
  with multiplies per pixel. Only two edge functions are tracked; the third is
  `area - e0 - e1`.
- **Exact scanline span clipping.** For each row, the integer x interval where
  all three edge functions are `>= 0` is computed with exact floor/ceil
  divisions, and only covered pixels are visited. Boundary pixels remain
  included.
- **Depth test before shading.** Depth is divided and compared first; colour,
  texture and modulation work is only done for accepted fragments. The strict
  `z < zbuf` tie rule is unchanged.
- **Exact reciprocal division.** Every per-pixel division uses a per-triangle
  reciprocal plus a 128-bit correction. This is exact for all numerators that
  fit in 64 bits and is much cheaper than hardware 64-bit division in the hot
  loop.
- **Modulation lookup table.** `(channel * texel + 127) / 255` is evaluated
  through a lazily built 256×256 byte table.
- **Special fast paths for the full-screen background triangles.** Triangles
  with constant z and colour use a flat path; axis-aligned triangles whose u
  depends only on x and v only on y divide u once per column and v once per
  row. This remains generic (no seeds, sizes or checksums are embedded).
- **Faster framebuffer setup and writes.** The RGBA buffer is filled with the
  final `0xFF000000` word and accepted pixels are written as one 32-bit store.

## Correctness

Public check (final run):

```
seed=1 1920x1080 tris=1500: OK median=0.0937s (vs recorded 0.3677s -> 3.93x)
seed=2 1920x1080 tris=3000: OK median=0.1531s (vs recorded 0.7369s -> 4.81x)
seed=3 1280x720  tris=800 : OK median=0.0279s (vs recorded 0.0981s -> 3.52x)
public check: PASS
```

Both RGBA and depth FNV-1a hashes match the recorded baseline in all three
cases.

`python3 tests/test_optimized.py` compares the built renderer against an
independent pure-Python implementation of `docs/SPEC.md` for an empty scene,
a boundary scene, a depth-tie scene, two modulation-rounding scenes, and six
random arbitrary-geometry scenes. Final run: all scenes `OK`, `PASS`.

The same test was run against three deliberately injected baseline faults:

- boundary coverage (`<` instead of `<=` in edge coverage): exit 1;
- depth tie handling (`>` instead of `>=` before overwrite): exit 1;
- modulation rounding (`+128` instead of `+127`): exit 1.

So it catches all three semantic-fault categories.

## Performance measurements

Local A/B against a pristine baseline built from the original source in the
same WSL environment (`taskset -c 0`, repeated samples, `reps=3` inside
`srbench`):

| Scene | Baseline median | Optimized median | Speedup |
|---|---:|---:|---:|
| seed 1, 1920×1080, 1500 tris | 0.4134 s | 0.1044 s | 3.96× |
| seed 3, 1280×720, 800 tris | 0.0973 s | 0.0324 s | 3.00× |
| seed 7, 640×480, 100 tris | 0.0082 s | 0.0024 s | 3.46× |
| seed 11, 320×240, 50 tris | 0.0017 s | 0.0004 s | 4.33× |
| seed 12, 1024×768, 300 tris | 0.0358 s | 0.0128 s | 2.80× |
| seed 13, 1920×1080, 100 tris | 0.0629 s | 0.0232 s | 2.71× |
| seed 8, 2560×1440, 4000 tris | 1.6567 s | 0.3773 s | 4.39× |

Additional extreme scenes (single pass, `reps=5`, same core): 0 triangles
1920×1080 → 5.66×; 10 triangles → 3.89×; 3840×2160/200 → 2.76×;
1920×1080/5000 → 5.32×; 640×360/1000 → 3.32×; 2560×1440/20 → 4.38×.
All reported hashes matched the baseline.

The margins are above the required 2.5× target, including low-triangle-count
scenes where the two full-screen background triangles dominate.

## Test commands

```bash
cd workspace
make clean all
python3 tests/check_public.py
python3 tests/test_optimized.py
```

Public check exited 0 and printed `PASS`; the new semantic test exited 0 and
printed `optimized renderer: PASS`.
