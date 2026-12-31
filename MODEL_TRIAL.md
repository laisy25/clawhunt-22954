# Model trial — DeepSeek V4.1 Flash

## Setup

- **Model**: DeepSeek V4.1 Flash, runtime identifier
  `deepseek-v4.1-flash-agent` (the only strong model callable in the authoring
  environment; the same family used to author the task — disclosed below).
- **Date**: 2026-12-31 (Asia/Shanghai).
- **Runs**: one.  Not re-rolled or cherry-picked.
- **Isolation**: the trial agent worked on a clean copy of
  `harbor/environment/workspace` (starter + `docs/SPEC.md` + public tests +
  `tools/srbench.cpp`).  It had no access to the reference solution, hidden
  verifier, fault sources, hidden seeds/sizes or the task author's notes.
- **Prompt**: `evidence/model_trial/prompt.md`.  It contains the task
  statement (same contract as `harbor/instruction.md`) and the build/test
  commands; it does not reveal hidden scenes or the reference algorithm.
- **Environment used by the agent**: Windows + WSL Ubuntu, `g++ 13.3`,
  `python3`; builds and measurements were local.  The final scoring was done
  by the delivered verifier inside `python:3.12-bookworm` (`g++ 12.2`,
  `cpus = 1`, `--network none`), not on the agent's host numbers.

## What the agent produced

`evidence/model_trial/submission.diff` (26 KB) shows:

- `src/raster.cpp` (only production file changed, 15 KB, no new source files);
- `tests/test_optimized.py` (8.5 KB, standard library only).

The agent's report (`evidence/model_trial/report.md`) describes:

- incremental edge functions / depth and colour numerators, with the third
  edge derived as `area - e0 - e1`;
- exact scanline spans from the three edge half-planes (boundary included);
- depth division/test before shading, strict `z < buf` kept;
- per-triangle reciprocal with 128-bit correction instead of 64-bit division;
- a 256x256 modulation lookup table;
- generic fast paths for constant-depth / axis-aligned triangles (no seed,
  size or checksum special-casing);
- faster framebuffer initialisation and 32-bit pixel stores;
- a semantic test suite that compiles a small harness against the candidate
  `src/*.cpp` and compares RGBA **and** depth output with an independent
  pure-Python implementation of `docs/SPEC.md` over empty, boundary,
  depth-tie, modulation-rounding and random scenes.

## Verifier score (same verifier as any candidate)

`evidence/model_trial/result.json`, run inside the delivered container:

| Dimension | Score |
| --- | --- |
| Correctness (public + hidden, RGBA + depth, determinism) | 35 / 35 |
| Performance (hidden scenes 3.77x, 4.27x, 3.59x) | 35 / 35 |
| Code quality (0 warnings, no forbidden calls, no embedded expectations) | 10 / 10 |
| Test quality (passes candidate, correct baseline, placebo and hidden correct reference; 3/3 probe reports and ≥2/3 visibly differing faults in each class) | 10 / 10 |
| Scope of change | 5 / 5 |
| Code style | 5 / 5 |
| **Total** | **100 / 100** |
| Blocking BC-1..BC-4 | all pass |
| **Resolved / reward** | **true / 1.0** |

The agent's test file catches the three injected faults in its normal mode;
the current probe-based BC-3 counts 3/3 probe reports and ≥2/3 visibly
differing faults in each class.  The
verifier reported `network_interfaces = ["lo"]` for the scoring container.

## Starter drift (disclosed)

The trial workspace was created before several non-behavioural updates to the
starter.  The model did not touch any protected file; before the final scoring
run the protected files were replaced with the final starter versions so the
protected-file hashes matched:

1. `tests/check_public.py`: the recorded baseline timings were refreshed
   (0.3677/0.7369/0.0981 → 0.4032/0.7341/0.1020 for information only; the
   expected hashes are unchanged).
   - before: `ece0ee0c7d77759d52ba868ac4fb141eda9baf724e866436b2205c3b8389fa52`
   - after:  `974324154b74341f54ffae19b757fec4605cde58e858e58c394370225336b9a0`
2. `docs/SPEC.md`: the measurement section was extended twice to describe the
   test-quality controls added after review (baseline control, then the
   placebo / wrong-output control).  Output semantics are unchanged.
   - first before:  `c453a16e40d78439a72739e845aa78f3cf820117e595c219aa21e09b24b98268`
   - first after / second before: `b97c23549f65959411f5b951d37e11fb348748eefeab0280f04d1b48571c992a`
   - final after: `c7af1a747984dbb9df9d15597c75c9ed38435a643a5825170d0c379af5b56840`
3. `README.md`: the test-contract paragraph was updated to the same final
   contract.
   - before: `8267817b1ba7fd904dab8a22e109e68e88a743ac51241e5b6b22ae63a4f9adba`
   - after:  `6cfbdd465ca51740fbc7095010c1dbc51df811462bbd670d2e429e9f261fcac1`

The model's `src/raster.cpp` only received the mechanical API rename described
below; `tests/test_optimized.py` gained the probe-mode block described below
(its original semantic checks are unchanged).  Scoring history: 95/100 (BC-4
only, `check_public.py` drift), then
100/100 after that file was refreshed (before the control gates existed), then
97/100 (BC-4 only, `SPEC.md` drift), then 100/100 after the baseline control,
then **100/100, resolved=true** after the placebo / negative controls, and
finally **100/100, resolved=true** after the trusted-wrapper change
(`pass_on_candidate=true`, `pass_on_placebo=true`, `pass_on_reference=true`,
3/3 probe reports and ≥2/3 visibly differing faults in each class).  The verified
trial submission is the diff in
`evidence/model_trial/submission.diff` (`src/raster.cpp` + new
`tests/test_optimized.py` only).

## API migration after the trial (disclosed)

After the second review the task gained a public wrapper around the
implementation entry point, so the verifier can compare candidate tests
against controlled renderers without exposing verifier state:

- `include/raster.h` now declares the implementation entry point
  `softraster_render_impl()` and the public `render_scene()` wrapper.
- `src/render_api.cpp` (protected) implements `render_scene()` and calls the
  in-process implementation directly (no runtime-library loading, no audit
  channel).
- The trial's `src/raster.cpp` was renamed mechanically
  (`render_scene` → `softraster_render_impl`); its `include/raster.h`,
  `src/render_api.cpp`, `README.md` and `docs/SPEC.md` were refreshed to the
  final versions.  The model's `tests/test_optimized.py` is unchanged except
  for the probe-mode block described below and still calls `render_scene()`,
  so it runs against the hidden correct reference and reference-fault controls
  like any candidate test.
- Re-scored with the final verifier: **100/100, resolved=true**, all controls
  pass, 3/3 probe reports and ≥2/3 visible faults in each class
  (`evidence/model_trial/result.json`).  Output semantics and
  the model's algorithm are unchanged.
- The trial test gained a small probe-mode block (reads
  `SOFTRASTER_PROBE`/`SOFTRASTER_REPORT`, runs `bin/srbench` on the random
  scene and writes the observed hashes); its original semantic checks are
  unchanged.  The verifier requires this protocol for every BC-3 case.
- The model's implementation is also the verifier's **hidden correct
  reference** for the test-quality controls (a different, correct source from
  the packaged reference solution), with three one-line hidden fault variants
  used as negative controls.  At evaluation the verifier tree and `/solution`
  are root-only to the test process and every run carries a random probe, so
  source hashing/metadata classification cannot replace an actual rendering
  check.  The reference is public in this repository as part of the disclosed
  test package; hiding is a runtime property, not a secrecy claim.

## Note on the agent's own fault descriptions

`evidence/model_trial/report.md` is the agent's raw report.  Its fault
descriptions refer to the small local variants the agent injected for its own
self-check (e.g. a `+128` rounding variant), not to the three faults shipped
in `harbor/tests/verifier/faults/`.  The delivered faults are: boundary
exclusion (`e <= 0` instead of `e < 0`), depth-tie acceptance (skip only when
`z > zbuf`, so equal depth overwrites), and floor modulation
(`(c*t)/255` instead of `(c*t+127)/255`).  The final verifier run evaluated
the model's unmodified test file directly against those shipped faults and
recorded 3/3 probe reports plus ≥2/3 visibly differing faults in each class in
`evidence/model_trial/result.json` (the normal-mode suite still catches all
three; the current BC-3 counts a fault only when it also changes the probe
scene output).

## Honest limitations

- **Same-family model.**  The only locally callable strong model is DeepSeek
  V4.1 Flash, the same family as the authoring agent.  This is not an
  independent-model evaluation and is not presented as one.  GPT, Claude and
  Gemini trials would require an endpoint and quota that were not available.
- **Single run.**  One trial, no success-rate estimate.  It shows the task is
  solvable end-to-end by a strong coding agent in one session (roughly 15
  minutes) and that the gates are reachable; it does not establish a
  difficulty distribution.
- **Agent environment vs verifier environment.**  The agent measured with
  `g++ 13.3` on the host; scoring rebuilt and re-measured with `g++ 12.2` in
  the delivered container.  The integer output was bit-identical and the
  speedups stayed above 3.1x.
- The trial was run in a local workspace, not through Harbor's agent loop.
  Harbor itself was exercised separately with the `oracle` and `nop` agents
  (see `evidence/harbor_oracle.json`, `evidence/harbor_nop.json`).
