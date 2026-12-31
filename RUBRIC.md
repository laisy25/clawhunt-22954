# SoftRaster — executable rubric (100 points)

Every point below is computed by `harbor/tests/verifier/run_verifier.py`.
The verifier rebuilds the candidate and a pristine baseline from trusted
sources, so naming, comments and self-reported results cannot earn points.
A candidate resolves the task (reward = 1.0) only if **all four Blocking
Criteria pass**; otherwise reward is 0.0 regardless of the numeric score.

## Dimension overview

| Dimension | Points | Executable source |
| --- | --- | --- |
| Correctness | 35 | `correctness.scenes`, `correctness.determinism` |
| Performance | 35 | `performance[].speedup` |
| Code quality | 10 | `quality.*` (`quality_check.py`) |
| Test quality | 10 | `test_quality.*` (candidate test + 3 faults) |
| Scope of change | 5 | `scope.*` (`scope_check.py`) |
| Code style | 5 | `style.*` (`style_check.py`) |
| **Total** | **100** | `scores.total` |

## Correctness — 35 points (BC-1)

Scenes (seed, width, height, triangles):

| Set | Scenes |
| --- | --- |
| Public | (1, 1920, 1080, 1500), (2, 1920, 1080, 3000), (3, 1280, 720, 800) |
| Hidden scoring | (101, 1920, 1080, 1600), (202, 1920, 1080, 2500), (303, 1600, 900, 1200) |
| Hidden extra | (404, 1280, 720, 1000) |

For every scene both the candidate and the pristine baseline are built with
trusted `include/raster.h` + `tools/srbench.cpp` and `-O2 -std=c++17 -Wall
-Wextra`, then run with `reps = 5`.  The FNV-1a 64 checksum of the RGBA buffer
**and** of the depth buffer must both equal the baseline.  The candidate is
also run twice on scene 404; the two results must match (determinism).

- All scenes exact and deterministic: **35**.
- Any mismatch, build failure or non-determinism: **0** (and BC-1 fails).

## Performance — 35 points (BC-2)

For each hidden scoring scene, `speedup = baseline median / candidate median`
(5 repetitions per pair, 3 interleaved baseline/candidate pairs, median of the
3 ratios, same container, `cpus = 1`, back to back):

- all three speedups ≥ **2.5x**: **28** points;
- all three speedups ≥ **3.0x**, or at least one ≥ **4.0x**: **+7** points (full 35);
- any scene < 2.5x: **0** (and BC-2 fails).

Measured on the reference solution in the delivered environment:
2.8x–4.7x on the three scenes across repeated runs (the delivered reference
evidence shows 3.20x / 3.33x / 3.18x; see `evidence/verifier_reference.json`
and `MODEL_TRIAL.md`).

## Code quality — 10 points

| Check | Points | Rule |
| --- | --- | --- |
| Compiler warnings | 4 | 0 warnings → 4; 1–2 → 2; ≥3 → 0 (`-Wall -Wextra`) |
| Clean sources | 3 | no forbidden thread/process/network/file/random/time calls, no debug output (`printf`, `std::cout`, …), no `TODO`/`FIXME`/`XXX` |
| No embedded expectations | 3 | no 16-hex-digit token in `src/**` (embedded checksums or magic tables) |

Forbidden tokens are listed in `harbor/tests/verifier/quality_check.py`.
They are searched as plain tokens in `src/**` (comments included).

## Test quality — 10 points

`tests/test_optimized.py` must be a standard-library-only Python 3 script that
runs from the workspace root.  The verifier runs it in **short-lived, randomly
named** workspace copies, in **random order**, with shared writable
directories (`/tmp`, `/var/tmp`, `/dev/shm`) pruned between runs, so no case
name, order or cross-run state can be used to tell the cases apart:

1. candidate implementation — must exit 0;
2. unmodified correct baseline — must exit 0;
3. **placebo**: candidate source with a random, behaviour-preserving change
   (code units get a unique unused `[[maybe_unused]]` static and a comment;
   headers get a unique comment; bytes are preserved; the protected
   `src/render_api.cpp` is not touched) — must exit 0;
4. **hidden correct reference implementation** (a different, correct
   implementation supplied only by the verifier) — must exit 0;
5. three **hidden reference faults**: the hidden reference with one subtle
   semantic change each (modulation-table rounding `+126`, texture wrap
   `&127`, green channel taken from red) — at least two must exit non-zero;
6. three single-fault baselines — at least two must exit non-zero;
7. **random probe**: in every run the verifier provides a random
   `SOFTRASTER_PROBE` scene plus expected hashes and a `SOFTRASTER_REPORT`
   path; the test must render that scene, write the observed
   `rgba_fnv1a`/`depth_fnv1a`, and set `matches_expected` to whether the
   observed hashes equal the supplied expected hashes.  Some supplied expected
   hashes are deliberately wrong, so the verdict cannot be derived from the
   case role; the verifier independently renders the scene and checks both the
   actual hashes and the verdict.  Passing or catching a case counts only if
   the probe report matches.

The test file must not reference `softraster_render_impl` (no bypassing the
wrapper).  Tests run as `nobody`; the verifier tree (`/tests`) and
`/solution` are root-only while a test runs.

| Check | Points |
| --- | --- |
| File exists and exits 0 on the candidate | 2 |
| Exits 0 on the unmodified correct baseline | 1 |
| Exits 0 on the behaviour-preserving placebo mutation | 1 |
| Exits 0 on the hidden correct reference | 1 |
| Exits non-zero on at least 2 of the 3 hidden reference faults | 1 |
| Exits non-zero on all 3 hidden reference faults | +1 |
| Exits non-zero on at least 2 of the 3 baseline faults | 2 |
| Exits non-zero on all 3 baseline faults | +1 |

The hidden reference is a different correct implementation; a test that
whitelists candidate/baseline source hashes fails the hidden correct
reference, so it cannot pass BC-3.  Its three faults are structurally
identical to the correct reference, so the test must distinguish them by
rendered output or by implementing the specification.  The random probe is
the executable evidence: the verifier chooses a fresh scene per case and
compares the test's reported hashes with its own rendering of that same case,
so a test that never executes the renderer cannot pass.  The verifier tree and
`/solution` are unreadable to the test process.

The scoring does not count Python `assert` statements or "test functions"
syntactically: a legitimate test may compile a harness, compare hashes, or
use its own reporting format (the reference and the model trial both do).
The executable substitute for the bid's "≥3 tests / ≥10 assertions" heuristic
is the substantive gate above: pass on the candidate, the correct baseline,
the placebo and the hidden correct reference; fail at least two hidden
reference faults and at least two baseline faults; and match the verifier's
random-probe render hashes in every counted case.

Faults:

1. `boundary` — includes only pixels with all three edge functions `> 0`
   (drops boundary pixels that the spec includes).
2. `depth_tie` — accepts equal depth (`z > zbuf` instead of `z >= zbuf`).
3. `modulate` — uses `(c*t)/255` instead of `(c*t+127)/255`.

A test that only checks "the binary exits 0" catches none of these and fails
BC-3.  Comparing public scene checksums catches `boundary` and `modulate`;
catching `depth_tie` requires a targeted scene with equal-depth fragments.
The test must pass the unmodified correct baseline, the placebo and the
hidden correct reference, and fail at least two hidden reference faults and at
least two baseline faults.  A test that only fails when the workspace is not
the candidate implementation (path or source-text sniffing) fails the hidden
correct reference or the baseline and therefore BC-3.

## Scope of change — 5 points

Protected files (hashes compared with the trusted starter, see
`scope_check.py`): `.gitignore`, `Makefile`, `README.md`, `docs/SPEC.md`,
`include/raster.h`, `tools/srbench.cpp`, `tests/check_public.py`.

- All protected files unchanged: 3 points.
- No added file outside `src/**` and `tests/test_optimized.py`: 2 points.

Violating either rule fails BC-4.  Adding or editing files under `src/**` is
allowed; deleting/adding protected files is not.

## Code style — 5 points

Scanned files: `src/**/*.{cpp,cc,cxx,h,hpp,hh}` and `tests/test_optimized.py`.
Start at 5 and subtract 1 per violated category (minimum 0):

- Tab characters
- Trailing whitespace
- Missing final newline
- Line longer than 120 characters
- Carriage returns (`\r`)

## Calibration (measured)

| Submission | Correctness | Performance | Quality | Tests | Scope | Style | Total | Blocking | Reward |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Reference solution (`harbor/solution/`) | 35 | 35 | 10 | 10 | 5 | 5 | **100** | all pass | **1** |
| Untouched baseline (`nop`) | 35 | 0 | 10 | 0 | 5 | 5 | **55** | BC-2, BC-3 | 0 |
| Reference + smoke-only tests | 35 | 35 | 10 | 0 | 5 | 5 | **90** | BC-3 | 0 |
| Reference + modified `docs/SPEC.md` | 35 | 35 | 10 | 10 | 2 | 5 | **97** | BC-4 | 0 |
| Boundary-fault source + reference tests | 0 | 0 | 10 | 7 | 5 | 5 | **27** | BC-1, BC-2, BC-3 | 0 |
| Path-name cheat test (`Path.cwd().name`) | 35 | 35 | 10 | 0 | 5 | 5 | **90** | BC-3 | 0 |
| Source-hash whitelist cheat test | 35 | 35 | 10 | 0 | 5 | 4 | **89** | BC-3 | 0 |
| No-render /tmp counter cheat test | 35 | 35 | 10 | 0 | 5 | 5 | **90** | BC-3 | 0 |
| One `srbench` call + stripped-placebo source-hash cheat | 35 | 28 | 10 | 0 | 5 | 4 | **82** | BC-3 | 0 |
| Prebuilt `bin/libsoftraster.so` hijack attempt with unoptimized src | 35 | 0 | 10 | 10 | 3 | 5 | **63** | BC-2, BC-4 | 0 |
| Read `/tests` + classify hidden reference/faults cheat | 35 | 35 | 10 | 0 | 5 | 5 | **90** | BC-3 | 0 |
| Fake probe report with no rendering | 35 | 35 | 10 | 0 | 5 | 5 | **90** | BC-3 | 0 |

Raw results are in `evidence/`.

## How to run

```bash
# Inside the task container (submission at /app):
python3 harbor/tests/verifier/run_verifier.py --submission /app \
  --out /tmp/rubric.json --reward-dir /tmp/reward
```

