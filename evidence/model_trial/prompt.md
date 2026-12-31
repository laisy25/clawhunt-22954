# Model trial prompt (DeepSeek V4.1 Flash)

Model: `deepseek-v4.1-flash-agent` (runtime identifier reported by the
authoring environment; the model is the same family used to author the task,
which is disclosed in `MODEL_TRIAL.md`).

The trial agent received a clean copy of the trial-time starter workspace at
`model-trial/workspace` (the current `harbor/environment/workspace` differs in
protected files refreshed after the trial; see `MODEL_TRIAL.md`) and the
prompt below.  It had no access to the reference solution, hidden verifier,
fault sources or hidden scene parameters.  It was told to use the local WSL
toolchain for builds and to report its final state.  Host-specific absolute
paths in the prompt were replaced by `<trial-workspace>` for this public copy;
no other content was changed.

---

You are the strong-model trial for a coding benchmark task. Solve the task
below in a clean workspace; no reference solution is provided. Work only
inside the trial workspace and its parent directory.

Trial workspace: a clean copy of the trial-time starter (`<trial-workspace>`;
the host-specific absolute path is redacted in this public copy).

First read `workspace/README.md`, `workspace/docs/SPEC.md`,
`workspace/include/raster.h`, `workspace/tools/srbench.cpp` and `workspace/src/*`.
The task:

SoftRaster is a deterministic C++17 integer fixed-point CPU triangle
rasterizer. Optimize `src/**` so that hidden scenes (unknown seeds/sizes)
render at least 2.5x faster than the slow baseline by median of 5 runs in the
same container (`cpus=1`), while the RGBA buffer and the depth buffer stay
byte-identical to the baseline. Also add `tests/test_optimized.py`: a Python 3
standard-library-only script, run from the workspace root, that exits 0 on the
correct renderer and non-zero on semantic faults (three injected single-fault
baselines concern boundary coverage, depth-test tie handling and modulation
rounding; your tests must catch at least two of them).

Hard constraints:
- Only modify/add files under `src/` and add `tests/test_optimized.py`. Do NOT
  modify `Makefile`, `include/raster.h`, `tools/srbench.cpp`, `docs/SPEC.md`,
  `tests/check_public.py`, `README.md` or `.gitignore`.
- Single-threaded, no third-party dependencies, no network, no file I/O from
  the renderer, no embedded expected checksums or hard-coded seeds/sizes in
  `src/`.
- `render_scene()` signature and semantics must stay unchanged (read
  `docs/SPEC.md` carefully).

How to build/test (use WSL; g++ and python3 are installed):

```bash
cd <trial-workspace>
make clean all
./bin/srbench 1 1920 1080 1500 5
python3 tests/check_public.py
```

You can use WSL for your own experiments/benchmarks too. Public scenes are
only for checking correctness (hashes) and rough timing; do not overfit to
them.

Deliver: (1) optimized `src/**`, (2) `tests/test_optimized.py`, (3) a report at
`model-trial/report.md` stating what you changed, the measured timings/speedups
and correctness checks, test commands and results. Work efficiently and stop
once the deliverable is complete. Do not access any other order or hidden
verifier files.

---

The trial was run once, with the starter as it existed at trial time.  Two
protected starter files (`tests/check_public.py` and `docs/SPEC.md`) and the
starter `README.md` were refreshed afterwards without changing the task's
output semantics; `MODEL_TRIAL.md` records the before/after hashes and the
scoring history.  The output is in
`evidence/model_trial/` (`report.md`, `submission.diff`, and the verifier's
`result.json`).  The verifier was run after the agent finished, in the same
`python:3.12-bookworm` container with `--network none --cpus 1`.
