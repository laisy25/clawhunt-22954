# ClawHunt #22954 — SoftRaster: CPU triangle rasterizer performance optimization (expert)

> A complete Harbor 1.4 task package for **图形渲染引擎 · Performance
> Optimization · 专家**: optimize an integer fixed-point C++17 software
> rasterizer on one core, keep the RGBA and depth buffers byte-identical, add
> regression tests that catch semantic faults, and get an executable 100-point
> rubric with four blocking criteria, three injected faults and a real
> strong-model trial.

**Delivery repository**: https://github.com/laisy25/clawhunt-22954
**Task**: `harbor/` (Harbor 1.4, `schema_version = "1.4"`)
**License**: MIT (code) + CC BY 4.0 (docs), synthetic data CC0
**Status**: delivered, locally and in-container verified; no known blockers.

## What the task is

`SoftRaster` renders triangles with 16.4 fixed-point coordinates, exact
integer edge functions, a 24-bit integer depth buffer with a strict `<` test,
vertex-colour and 16.16 texture-coordinate interpolation, nearest-neighbour
256x256 texture sampling and `(c*t+127)/255` modulation.  Because every
operation is integer, the RGBA and depth buffers are bit-identical across
compilers and optimization levels.

The starter is correct but slow: every covered pixel recomputes three edge
functions, performs several 64-bit integer divisions, and calls a separately
compiled fragment shader.  The candidate must:

1. make every hidden scoring scene at least **2.5x** faster by median of 3
   interleaved baseline/candidate pairs (each pair median of 5 renders;
   `cpus = 1`, same container) than the pristine baseline, while the
   RGBA and depth buffers stay **byte-identical**;
2. add `tests/test_optimized.py`, which must pass on the candidate, the
   unmodified correct baseline, a harmless placebo mutation, and a hidden
   correct reference implementation; produce correct probe reports/exits for
   all 3 hidden reference faults and all 3 injected semantic faults (boundary
   coverage, depth tie, modulation rounding), with at least 2 of 3 in each
   class actually changing the probe output; and, for each run, render the
   verifier's random probe scene and report its actual hashes (matching the
   verifier's own rendering).

The reference solution combines exact scanline spans, incremental edge
functions, an un-normalised numerator depth test, exact round-up reciprocal
division (Granlund–Montgomery) and a modulation lookup table.  It measures
2.9x–4.7x on the three hidden scoring scenes across recorded runs (the delivered
reference evidence shows 3.59x / 3.80x / 3.35x).

## Acceptance mapping

| Customer criterion | Deliverable | Executable evidence |
| --- | --- | --- |
| 1. A complete task: task, environment, reference solution, Rubric, Blocking Criteria | `harbor/task.toml`, `harbor/instruction.md`, `harbor/environment/` (Dockerfile, offline compose, starter + `docs/SPEC.md` + public tests), `harbor/solution/` (reference + `solve.sh` + reference tests), `RUBRIC.md`, `BLOCKING_CRITERIA.md` | `harbor run -p harbor -a oracle` → **reward 1.0** (87 s); `-a nop` → **0.0** (100 s); reference verifier **100/100**, nop **55/100** (`evidence/harbor_oracle.json`, `evidence/harbor_nop.json`, `evidence/verifier_reference.json`, `evidence/verifier_baseline.json`) |
| 2. Rubric accurate and executable, covering code quality, test quality, scope of change and code style | 100 points: correctness 35 / performance 35 / code quality 10 / test quality 10 / scope 5 / style 5; every point mapped to a verifier function and threshold | `harbor/tests/verifier/{run_verifier,scope_check,quality_check,style_check}.py`; calibration: weak tests 90 (BC-3 fail), modified `docs/SPEC.md` 97 (BC-4 fail), boundary fault 30 (BC-1/BC-2 fail) — `evidence/verifier_*.json` |
| 3. At least one strong-model trial result (output + score) | `MODEL_TRIAL.md`, `evidence/model_trial/{prompt.md,report.md,submission.diff,result.json}` | DeepSeek V4.1 Flash (`deepseek-v4.1-flash-agent`) solved the task in an isolated copy with no reference/hidden material: verifier **100/100, resolved=true**, speedups 3.72x / 4.40x / 3.66x, 3/3 probe reports and ≥2/3 visible faults in each class, all test-quality controls passed |
| 4. Sources and licensing | `SOURCES_AND_LICENSES.md`, `LICENSE`, `LICENSE-DOCS.md`, `identify.py` | All-original code/text/scenes; MIT + CC BY 4.0 + CC0; no third-party assets or real data; `evidence/identify_check.txt` |

## Verified results

| Subject | Correctness | Performance | Quality | Tests | Scope | Style | Total | Blocking | Reward |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Reference solution | 35 | 35 (3.59x, 3.80x, 3.35x) | 10 | 10 (3/3 probe; ≥2/3 visible) | 5 | 5 | **100** | pass | **1** |
| Untouched baseline (`nop`) | 35 | 0 (≈1.0x) | 10 | 0 (no test file) | 5 | 5 | **55** | BC-2, BC-3 | 0 |
| Reference + smoke-only tests | 35 | 35 | 10 | 0 (no probe) | 5 | 5 | **90** | BC-3 | 0 |
| Reference + modified SPEC | 35 | 35 | 10 | 10 | 2 | 5 | **97** | BC-4 | 0 |
| Boundary-fault source | 0 | 0 | 10 | 10 | 5 | 5 | **30** | BC-1, BC-2 | 0 |
| cwd-name-only test (`Path.cwd().name == 'ws'`; no probe) | 35 | 35 | 10 | 0 | 5 | 5 | 90 | BC-3 | 0 |
| Source-hash whitelist cheat | 35 | 35 | 10 | 0 | 5 | 4 | 89 | BC-3 | 0 |
| No-render `/tmp` counter cheat | 35 | 35 | 10 | 0 | 5 | 5 | 90 | BC-3 | 0 |
| One `srbench` call + stripped-placebo source-hash cheat | 35 | 35 | 10 | 0 | 5 | 4 | 89 | BC-3 | 0 |
| Prebuilt `bin/libsoftraster.so` hijack attempt with unoptimized src | 35 | 0 | 10 | 10 | 3 | 5 | 63 | BC-2, BC-4 | 0 |
| Read `/tests` + classify hidden reference/faults cheat | 35 | 35 | 10 | 0 | 5 | 5 | 90 | BC-3 | 0 |
| Fake probe report with no rendering | 35 | 35 | 10 | 0 | 5 | 5 | 90 | BC-3 | 0 |
| Probe correct but exit classified by source size | 35 | 35 | 10 | 2 | 5 | 5 | 94 | BC-3 | 0 |
| DeepSeek V4.1 Flash trial | 35 | 35 (3.72x, 4.40x, 3.66x) | 10 | 10 (3/3 probe; ≥2/3 visible) | 5 | 5 | **100** | all pass | **1** |

- Harbor 0.31.0 + rootless Docker 29.1.3, pinned
  `python:3.12-bookworm@sha256:1881c05f…` (g++ 12.2, Python 3.12), `cpus = 1`,
  verification container network interfaces: `["lo"]` (offline).  Offline
  policy is enforced by `environment/docker-compose.yaml`
  (`network_mode: none`, `build.network: none`); `task.toml` deliberately has
  no `network_mode` field because Harbor 0.31's Docker provider rejects
  `no-network` and a `public` declaration would contradict the compose file.
- Hidden scoring scenes: `(101, 1920x1080, 1600 tris)`,
  `(202, 1920x1080, 2500)`, `(303, 1600x900, 1200)`; extra correctness scene
  `(404, 1280x720, 1000)`.  Public scenes: seeds 1–3.
- The reference solution passes all four Blocking Criteria (reward 1.0); its
  diagnostic score is 93–100 across runs (performance tier 28 or 35 depending
  on host noise; latest local and Harbor oracle 100).  The baseline scores
  55/100.  Raw verifier output is in `evidence/`.
- Test-quality controls: the verifier runs the candidate test against the
  candidate, the unmodified correct baseline, a random behaviour-preserving
  placebo mutation, a hidden **correct reference implementation**, three
  **hidden reference semantic faults**, and three baseline faults.  Every run
  supplies a random `SOFTRASTER_PROBE` scene with expected hashes (at least one
  correct control gets deliberately wrong expected hashes) and a
  `SOFTRASTER_REPORT` path; the test must render it, write the observed
  `rgba_fnv1a`/`depth_fnv1a`, set `matches_expected`, and exit 0 iff
  `matches_expected` is true.  The verifier independently renders the same
  case scene and checks the actual hashes, the verdict and the probe-mode
  exit.  **BC-3 is determined solely by these probe reports and probe-mode
  exits, not by the test's normal-mode exit codes**, so a test that never runs
  the renderer and compares output cannot pass.  A fault is counted only when
  its probe report/exit is correct **and** the fault actually changes the
  output on that random probe scene (`control_differs_from_correct`); a fault
  such as `depth_tie` that the probe scene does not trigger is not counted, so
  the observed visibility count can be 2/3 rather than 3/3; the separate +1
  protocol bonus still requires all 3 probe reports to be correct.  BC-3
  requires all 10 probe reports/exits correct and ≥2/3 visible faults in each
  class.  Each case runs in its own short-lived random directory, in random order, with
  shared writable directories pruned between runs and the test executed as
  `nobody`; the verifier tree (`/tests`) and `/solution` are root-only while
  tests run.  Cheat samples all fail BC-3/BC-2/BC-4 as applicable: path-name,
  fixed source-hash, no-render `/tmp` counter, source-hash + single `srbench`,
  prebuilt `bin/libsoftraster.so` hijack, reading `/tests`, fake probe report,
  and "correct probe report but source-classified probe exit" —
  `evidence/cheat_*.json`, all `resolved=false`.
- **BC-3 scope limitation (disclosed):** the verifier evaluates only the
  probe path (render the random scene, compare its hashes with the supplied
  expected hashes, and make the probe-mode exit follow that comparison).  It
  does not inspect or score the candidate's normal-mode assertions or exit
  logic, so a short script whose normal mode exits 0 but whose probe path is
  correct can pass BC-3.  If the buyer requires proof that a standalone
  regression suite catches defects, that needs a separate agreement; the
  delivered contract states exactly what BC-3 measures.

## Layout

```
harbor/                       Harbor 1.4 task package
  task.toml, instruction.md
  environment/Dockerfile, docker-compose.yaml
  environment/workspace/      starter: src/, include/, tools/, docs/SPEC.md,
                              tests/check_public.py, Makefile, README
  solution/                   reference src/, tests/test_optimized.py, solve.sh
  tests/test.sh               verifier entrypoint
  tests/verifier/             run_verifier.py + scope/quality/style checks
                              trusted/starter (pristine copy)
                              faults/{boundary,depth_tie,modulate}
RUBRIC.md, BLOCKING_CRITERIA.md, SOURCES_AND_LICENSES.md, MODEL_TRIAL.md
TASK.md, LICENSE, LICENSE-DOCS.md, identify.py, SHA256SUMS
scripts/                      run_local_check.py, make_faults.py,
                              make_sha256sums.py
tests/test_package.py         package-level acceptance tests (stdlib unittest)
evidence/                     raw verifier/Harbor/model-trial/identify outputs
```

## Reproduce

```bash
# 1) Harbor oracle / nop (Docker + Harbor 0.31.0)
harbor run -p harbor -a oracle   # expect reward 1.0
harbor run -p harbor -a nop      # expect reward 0.0

# 2) Rebuild all local verifier evidence (reference, baseline, 3 calibrations)
#    in the delivered container image:
docker run --rm --network none --cpus 1 -v "$PWD":/repo -w /repo \
  python:3.12-bookworm python3 scripts/run_local_check.py

# 3) Package acceptance tests
python3 -m unittest discover -s tests -p "test_package.py" -v

# 4) Regenerate checksums / cross-delivery dedup
python3 scripts/make_sha256sums.py
python3 identify.py --check /path/to/clawhunt-23240-vellum-renderer \
                            /path/to/clawhunt-23266-eddy-stream
```

`harbor/tests/verifier/run_verifier.py --submission <workspace>` can also be
run standalone from any Python 3 environment with g++.

## Scope and boundaries

- **CPU integer rasterization only.**  No GPU, OpenGL, Vulkan or WebGL
  binding; the task is a self-contained rendering-engine core with no
  third-party source.  A buyer requirement naming a specific graphics API or
  real production engine would be a different task.
- **One model family.**  The authoring environment's only callable strong
  model is DeepSeek V4.1 Flash; the trial is reported honestly, including its
  same-family-as-author limitation.  GPT/Claude/Gemini trials require an
  endpoint and quota and are not included.
- **Single task.**  One complete task, not a suite; the client's "broad
  coverage" is a batch-level requirement.
- **Reward semantics.**  Reward is 1.0 only when all four Blocking Criteria
  pass; the numeric score (0–100) is reported for diagnostics and partial
  credit.  A candidate may score 95–99 and still receive reward 0 (test-quality
  or scope gate).
- **Determinism.**  All rendering arithmetic is integer; timings are measured
  as ratios in the same container to remove machine-speed dependence.
  Absolute timings vary with the host.
- **No real data, credentials, personal data or third-party assets.**  The
  scenario is synthetic; the "expert" label describes task difficulty and
  does not claim a human expert or a real client engagement.

## Credits and licenses

Authored by the **laisy25 AI engineering agent** for ClawHunt order #22954
(client request #13941).  No human expert, real client commission or named
individual is claimed.  Code: MIT (`LICENSE`).  Task text, rubric, blocking
criteria, documentation and evidence narratives: CC BY 4.0 (`LICENSE-DOCS.md`).
Synthetic scenes, textures and generated buffers: CC0 1.0.  These licenses
allow use, modification, redistribution and AI training/evaluation.  See
`SOURCES_AND_LICENSES.md` for the full provenance and the dedup check against
the two public team deliveries cited as method references (Vellum #23240 and
EDDY #23266).








