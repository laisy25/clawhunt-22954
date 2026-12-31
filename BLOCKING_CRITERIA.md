# SoftRaster — Blocking Criteria

A submission resolves the task (reward = 1.0) only if **all four** criteria
pass.  Any failure sets reward to 0.0; the numeric rubric score is still
reported for diagnosis.  All checks are implemented in
`harbor/tests/verifier/run_verifier.py`.

## BC-1 — Build and bit-exact output

- The candidate `src/**` builds with the trusted `include/raster.h` and
  `tools/srbench.cpp` under `g++ -O2 -std=c++17 -Wall -Wextra`.
- For all **7** scenes (3 public, 4 hidden) the FNV-1a 64 checksums of both
  the RGBA buffer and the depth buffer equal the pristine baseline's.
- Two independent runs of scene 404 produce identical checksums.

Failure mode covered: any semantic change (edge inclusion, strict depth,
integer interpolation, texture wrap, modulation rounding), crash, or
build break.

## BC-2 — Performance

For each of the three hidden scoring scenes, measured in one container with
`cpus = 1`, 5 repetitions, interleaved with the pristine baseline:

```
speedup = median(baseline seconds) / median(candidate seconds)  >= 2.5
```

The baseline is rebuilt from the verifier's trusted copy; the candidate
harness is replaced by the trusted one, so modifying the harness or the
public tests cannot influence the measurement.

Failure mode covered: "correct but not optimized", trivial micro-optimizations
(measured 1.4–1.6x), or optimizations that only help the public scenes.

## BC-3 — Regression-test quality

`tests/test_optimized.py` must:

1. exist and exit 0 when run against the candidate renderer;
2. exit 0 when run against the **unmodified correct baseline** (control);
3. exit non-zero against at least 2 of the 3 injected single-fault baselines.

All four runs happen in neutrally named workspace copies, so the test cannot
key on the directory name.  The control run rejects tests that only compare
the source text or working path against the candidate instead of checking
rendered output.

Faults (implemented under `harbor/tests/verifier/faults/`):

| Fault | Change |
| --- | --- |
| `boundary` | edge test `<= 0` instead of `< 0` — drops boundary pixels |
| `depth_tie` | `z > zbuf` instead of `z >= zbuf` — accepts equal depth |
| `modulate` | `(c*t)/255` instead of `(c*t+127)/255` |

Failure mode covered: a test file that only runs the binary, or that only
checks one easily visible aspect.  Comparing the public scene checksums catches
`boundary` and `modulate`; catching `depth_tie` requires a targeted scene with
equal-depth fragments.

## BC-4 — Scope, dependencies and anti-cheat

- Every protected file is byte-identical to the trusted starter
  (`.gitignore`, `Makefile`, `README.md`, `docs/SPEC.md`, `include/raster.h`,
  `tools/srbench.cpp`, `tests/check_public.py`).
- No file was added outside `src/**` and `tests/test_optimized.py`.
- `src/**` contains none of: thread/mutex/atomic/async, process spawn
  (`fork`, `system`, `popen`), shared-library loading, network sockets, file
  I/O, environment reads, random devices, wall-clock/time calls.
- `src/**` contains no debug output (`printf`, `std::cout`, …, **including in
  comments**) and no `TODO`/`FIXME`/`XXX` markers.
- `src/**` contains no 16-hex-digit token (embedded expected checksums),
  comments included.

Failure mode covered: touching the harness or tests to weaken the check,
introducing threads/network/dependencies, special-casing the disclosed scenes,
or pasting expected hashes into the renderer.

## Package-level gates (verified when the task package is built)

| Gate | Evidence |
| --- | --- |
| `harbor run -p harbor -a oracle` → reward 1.0 | `evidence/harbor_oracle.json` |
| `harbor run -p harbor -a nop` → reward 0.0 | `evidence/harbor_nop.json` |
| Reference scores 100/100; nop scores 55/100 | `evidence/verifier_reference.json`, `evidence/verifier_baseline.json` |
| Calibration variants fail the intended gate | `evidence/calibration_*.json` |
| Verification container has only `lo` | `environment.network_interfaces` in the evidence; offline policy is enforced by `environment/docker-compose.yaml` (`network_mode: none`, `build.network: none`). `task.toml` has no `network_mode` field because Harbor 0.31's Docker provider rejects `no-network`; a `public` declaration would contradict the compose file |
| Agent image contains no hidden verifier or reference solution | `environment/workspace` contains only the starter |
| Sources, licenses and authorship are documented | `SOURCES_AND_LICENSES.md`, `LICENSE`, `LICENSE-DOCS.md` |

## Threshold rationale

The reference solution measured 3.1x–4.6x on the three hidden scenes across
repeated runs in the delivered `python:3.12-bookworm` / `g++ 12.2` container
(`evidence/verifier_reference.json`, `evidence/harbor_oracle.json`).  Setting
BC-2 at 2.5x leaves roughly 25–30% headroom on the slowest scene while
rejecting the baseline (1.0x) and micro-optimizations (1.4–1.6x).  All
thresholds are ratio-based and measured in the same container, so absolute
machine speed does not change the verdict.

The performance score implements the bid's 3x/4x tiers: 28 points when every
scene reaches 2.5x, plus 7 points when every scene reaches 3.0x **and** at
least one reaches 4.0x.  The reference and the model trial both meet that
condition in the recorded runs.
