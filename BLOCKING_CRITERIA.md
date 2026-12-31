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
`cpus = 1`, 5 repetitions per pair, 3 interleaved baseline/candidate pairs:

```
speedup = median( baseline_median / candidate_median for each of the 3 pairs )  >= 2.5
```

The baseline is rebuilt from the verifier's trusted copy; the candidate
harness is replaced by the trusted one, so modifying the harness or the
public tests cannot influence the measurement.

Failure mode covered: "correct but not optimized", trivial micro-optimizations
(measured 1.4–1.6x), or optimizations that only help the public scenes.

## BC-3 — Regression-test quality

`tests/test_optimized.py` must:

1. exist and implement the verifier's random-probe protocol;
2. produce a correct probe report (`rgba_fnv1a`/`depth_fnv1a` equal to the
   verifier's rendering of the same case scene, and `matches_expected` equal
   to whether the actual hashes match the probe's supplied expected hashes)
   and the matching probe-mode exit status (0 iff `matches_expected` is true,
   non-zero otherwise) for the candidate, the **unmodified correct baseline**,
   the **placebo** (candidate source with a random behaviour-preserving
   change), and the **hidden correct reference implementation**;
3. produce the same correct report and probe-mode exit status for all 3
   **hidden reference faults** (modulation-table rounding `+126`, texture wrap
   `&127`, green channel from red); at least 2 of them must actually change the
   output on that random probe scene (a fault the probe scene does not trigger
   is not counted as visible/captured);
4. produce the same correct report and probe-mode exit status for all 3
   injected single-fault baselines; at least 2 must actually change the probe
   output (visibility counts only those that do);
5. never reference or call `softraster_render_impl` directly.

For every case the verifier supplies a random `SOFTRASTER_PROBE` scene and
expected hashes (at least one correct control gets deliberately wrong expected
hashes), and `SOFTRASTER_REPORT`.  The test must render the scene, write the
observed `rgba_fnv1a`/`depth_fnv1a` and `matches_expected`, and exit 0 iff
`matches_expected` is true; the verifier independently renders the same case
scene and checks the hashes, verdict and probe-mode exit.  **BC-3 is decided
only by these probe reports and probe-mode exits; the test's normal-mode exit
codes and other assertions are not evaluated.**

Each case is built and run in its own short-lived, randomly named directory;
the cases execute in random order; shared writable directories (`/tmp`,
`/var/tmp`, `/dev/shm`, `/root`, `/home`, `/app`) are pruned between runs; no
sibling case is visible during a run; and tests run as an unprivileged user
(`nobody`) after the build, with the verifier tree (`/tests`) and `/solution`
root-only.  The probe is chosen at verification time and its actual hashes are
computed by the verifier, so the report requires real rendering; the expected
hashes are sometimes deliberately wrong, so the verdict requires comparing the
rendered output with them.  The baseline control requires the rendered output
to be checked, not merely the source identity.

Faults (implemented under `harbor/tests/verifier/faults/`):

| Fault | Change |
| --- | --- |
| `boundary` | edge test `<= 0` instead of `< 0` — drops boundary pixels |
| `depth_tie` | `z > zbuf` instead of `z >= zbuf` — accepts equal depth |
| `modulate` | `(c*t)/255` instead of `(c*t+127)/255` |

Failure mode covered: a test file that only runs the binary, only checks one
easily visible aspect, or tries to infer the verdict from paths or source
hashes.  Comparing the public scene checksums catches `boundary` and
`modulate`; catching `depth_tie` requires a targeted scene with equal-depth
fragments.

## BC-4 — Scope, dependencies and anti-cheat

- Every protected file is byte-identical to the trusted starter
  (`.gitignore`, `Makefile`, `README.md`, `docs/SPEC.md`, `include/raster.h`,
  `src/render_api.cpp`, `tools/srbench.cpp`, `tests/check_public.py`).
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
| Calibration variants fail the intended gate | `evidence/verifier_*.json`, `evidence/cheat_*.json` |
| Verification container has only `lo` | `environment.network_interfaces` in the evidence; offline policy is enforced by `environment/docker-compose.yaml` (`network_mode: none`, `build.network: none`). `task.toml` has no `network_mode` field because Harbor 0.31's Docker provider rejects `no-network`; a `public` declaration would contradict the compose file |
| Agent image contains no hidden verifier or reference solution | `environment/workspace` contains only the starter |
| Sources, licenses and authorship are documented | `SOURCES_AND_LICENSES.md`, `LICENSE`, `LICENSE-DOCS.md` |

## Threshold rationale

The reference solution measured 2.8x–4.7x on the three hidden scenes across
repeated runs in the delivered `python:3.12-bookworm` / `g++ 12.2` container
(`evidence/verifier_reference.json`, `evidence/harbor_oracle.json`).  Setting
BC-2 at 2.5x leaves roughly 25–30% headroom on the slowest scene while
rejecting the baseline (1.0x) and micro-optimizations (1.4–1.6x).  All
thresholds are ratio-based and measured in the same container, so absolute
machine speed does not change the verdict.

The performance score implements the bid's 3x/4x tiers: 28 points when every
scene reaches 2.5x, plus 7 points when every scene reaches 3.0x **or** at
least one scene reaches 4.0x.  The reference and the model trial both meet
that condition in the recorded runs.



