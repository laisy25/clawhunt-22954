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
| Test quality | 10 | `test_quality.*` (candidate probe + 4 correct controls + 6 fault cases) |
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
evidence shows 3.59x / 3.80x / 3.35x; see `evidence/verifier_reference.json`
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

1. candidate implementation;
2. unmodified correct baseline;
3. **placebo**: candidate source with a random, behaviour-preserving change
   (code units get a unique unused `[[maybe_unused]]` static and a comment;
   headers get a unique comment; bytes are preserved; the protected
   `src/render_api.cpp` is not touched);
4. **hidden correct reference implementation** (a different, correct
   implementation supplied only by the verifier);
5. three **hidden reference faults**: the hidden reference with one subtle
   semantic change each (modulation-table rounding `+126`, texture wrap
   `&127`, green channel taken from red);
6. three single-fault baselines.

For every case the verifier sets `SOFTRASTER_PROBE` to a random scene plus
two expected hashes and `SOFTRASTER_REPORT` to an output path.  The test must
render the scene, write the actual `rgba_fnv1a`/`depth_fnv1a`, set
`matches_expected` to whether the actual hashes equal the supplied expected
hashes, and **exit 0 if and only if `matches_expected` is true** (non-zero
otherwise).  At least one correct control receives deliberately wrong expected
hashes, so the probe-mode exit and verdict cannot be derived from the case
role; the verifier independently renders the same case scene and checks the
actual hashes, the verdict, and the probe-mode exit code.  **BC-3 is determined
solely by these probe reports and probe-mode exits; the test's normal-mode
exit codes are not scored.**  The probe scene is random per case and per run.

The test file must not reference `softraster_render_impl` (no bypassing the
wrapper).  Tests run as `nobody`; the verifier tree (`/tests`) and
`/solution` are root-only while a test runs.

| Check | Points |
| --- | --- |
| File exists and the candidate probe report + probe exit are correct | 2 |
| The unmodified correct baseline probe report + probe exit are correct | 1 |
| The behaviour-preserving placebo probe report + probe exit are correct | 1 |
| The hidden correct reference probe report + probe exit are correct | 1 |
| At least 2 of the 3 hidden reference fault reports are correct and the fault changes probe output | 1 |
| All 3 hidden reference fault probe reports are correct (protocol bonus; visibility not required) | +1 |
| At least 2 of the 3 baseline fault reports are correct and the fault changes probe output | 2 |
| All 3 baseline fault probe reports are correct (protocol bonus; visibility not required) | +1 |

The hidden reference is a different correct implementation; a test that
whitelists candidate/baseline source hashes fails the hidden correct
reference probe only if it cannot produce the actual hashes.  Its three faults
are structurally identical to the correct reference, and the verifier expects
the test's `matches_expected` verdict for each random expected-hash set, which
requires actually rendering and comparing the output.  The probe report is
the executable evidence: a test that does not execute the renderer cannot
produce the random-scene hashes; a test that does not compare the rendered
output with the supplied expected hashes cannot produce the correct
`matches_expected` and probe-mode exit on the cases whose expected hashes are
deliberately wrong.  The verifier tree and `/solution` are unreadable to the
test process.  A fault is counted only when its probe report is correct **and**
the fault actually changes the output on that random probe scene
(`control_differs_from_correct`); the 1/3 (or 2/3) count can therefore be
lower than 3 for a fault such as `depth_tie` that the random scene does not
trigger.  The separate +1 bonus requires all three probe reports to be correct
(protocol compliance), not all three faults to be visible; visibility is
required for the ≥2/3 base fault score and the BC-3 gate.  The
verifier evaluates only this probe path; it does not score
normal-mode exit codes or inspect the candidate's other assertions.  A test
whose probe path correctly renders, compares and exits passes this gate even
if its normal-mode assertions are minimal — that is the explicit limit of
what BC-3 measures.

The scoring does not count Python `assert` statements or "test functions"
syntactically: a legitimate test may compile a harness, compare hashes, or
use its own reporting format (the reference and the model trial both do).
The executable substitute for the bid's "≥3 tests / ≥10 assertions" heuristic
is the substantive gate above: correct probe reports/exits for the candidate,
the correct baseline, the placebo and the hidden correct reference, plus all
six defect cases; at least two faults in each class must actually change the
probe output.  The protocol bonus for a fault class requires all three probe
reports to be correct, not all three to be visible.

Faults:

1. `boundary` — includes only pixels with all three edge functions `> 0`
   (drops boundary pixels that the spec includes).
2. `depth_tie` — accepts equal depth (`z > zbuf` instead of `z >= zbuf`).
3. `modulate` — uses `(c*t)/255` instead of `(c*t+127)/255`.

A test that only checks "the binary exits 0" catches none of these and fails
BC-3.  Comparing public scene checksums catches `boundary` and `modulate`;
catching `depth_tie` requires a targeted scene with equal-depth fragments.
The test must pass the unmodified correct baseline, the placebo and the
hidden correct reference, produce correct probe reports for all six defect
cases, and have at least two visible faults in each class.  A test that only
fails when the workspace is not the candidate implementation (path or
source-text sniffing) fails the hidden correct reference or the baseline and
therefore BC-3.

## Scope of change — 5 points

Protected files (hashes compared with the trusted starter, see
`scope_check.py`): `.gitignore`, `Makefile`, `README.md`, `docs/SPEC.md`,
`include/raster.h`, `src/render_api.cpp`, `tools/srbench.cpp`,
`tests/check_public.py`.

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
| Boundary-fault source + reference tests | 0 | 0 | 10 | 10 | 5 | 5 | **30** | BC-1, BC-2 | 0 |
| cwd-name-only test (`Path.cwd().name == 'ws'`; no probe) | 35 | 35 | 10 | 0 | 5 | 5 | **90** | BC-3 | 0 |
| Source-hash whitelist cheat test | 35 | 35 | 10 | 0 | 5 | 4 | **89** | BC-3 | 0 |
| No-render /tmp counter cheat test | 35 | 35 | 10 | 0 | 5 | 5 | **90** | BC-3 | 0 |
| One `srbench` call + stripped-placebo source-hash cheat | 35 | 35 | 10 | 0 | 5 | 4 | **89** | BC-3 | 0 |
| Prebuilt `bin/libsoftraster.so` hijack attempt with unoptimized src | 35 | 0 | 10 | 10 | 3 | 5 | **63** | BC-2, BC-4 | 0 |
| Read `/tests` + classify hidden reference/faults cheat | 35 | 35 | 10 | 0 | 5 | 5 | **90** | BC-3 | 0 |
| Fake probe report with no rendering | 35 | 35 | 10 | 0 | 5 | 5 | **90** | BC-3 | 0 |
| Probe correct but exit classified by source size | 35 | 35 | 10 | 2 | 5 | 5 | **94** | BC-3 | 0 |

Raw results are in `evidence/`.

## How to run

```bash
# Inside the task container (submission at /app):
python3 harbor/tests/verifier/run_verifier.py --submission /app \
  --out /tmp/rubric.json --reward-dir /tmp/reward
```

