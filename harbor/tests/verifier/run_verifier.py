#!/usr/bin/env python3
"""Verifier for the SoftRaster task (Harbor 1.4, shared mode).

Rebuilds the candidate renderer and a pristine baseline with trusted harness
sources, checks byte-identical RGBA/depth output and the speedup target on
hidden scenes, runs the candidate's regression tests against the reference and
three single-fault baselines, and applies the scope/quality/style checks.

Writes reward.txt (1 or 0) and a detailed rubric.json.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import quality_check  # noqa: E402
import scope_check  # noqa: E402
import style_check  # noqa: E402

TRUSTED = HERE / "trusted"
STARTER = TRUSTED / "starter"
FAULTS = HERE / "faults"

PUBLIC_SCENES = [(1, 1920, 1080, 1500), (2, 1920, 1080, 3000), (3, 1280, 720, 800)]
PERF_SCENES = [(101, 1920, 1080, 1600), (202, 1920, 1080, 2500), (303, 1600, 900, 1200)]
EXTRA_SCENES = [(404, 1280, 720, 1000)]
REPS = 5
TARGET_SPEEDUP = 2.5
EXTRA_SPEEDUP = 3.0
BIG_SPEEDUP = 4.0
FAULT_NAMES = ["boundary", "depth_tie", "modulate"]
SOURCE_SUFFIXES = {".cpp", ".cc", ".cxx"}
IGNORE = shutil.ignore_patterns(".git", "bin", "__pycache__", "*.pyc")


def run(cmd: list[str], cwd: Path | None = None, timeout: int = 300,
        env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd, cwd=str(cwd) if cwd else None, capture_output=True, text=True,
        timeout=timeout, env=env,
    )


def sources(root: Path) -> list[str]:
    src = root / "src"
    return sorted(str(p) for p in src.rglob("*") if p.is_file() and p.suffix in SOURCE_SUFFIXES)


def build(src_root: Path, binary: Path, label: str) -> tuple[bool, str]:
    cmd = [
        "g++", "-O2", "-std=c++17", "-Wall", "-Wextra",
        "-I", str(STARTER / "include"), "-I", str(src_root / "src"),
        "-o", str(binary), *sources(src_root), str(STARTER / "tools" / "srbench.cpp"),
    ]
    try:
        proc = run(cmd, timeout=300)
    except subprocess.TimeoutExpired:
        return False, f"{label}: build timed out"
    if proc.returncode != 0:
        return False, f"{label}: build failed\n{proc.stdout[-1500:]}\n{proc.stderr[-1500:]}"
    return True, proc.stderr


def run_scene(binary: Path, seed: int, w: int, h: int, tris: int, reps: int) -> dict:
    proc = run([str(binary), str(seed), str(w), str(h), str(tris), str(reps)], timeout=300)
    if proc.returncode != 0:
        raise RuntimeError(f"{binary.name} seed {seed} exited {proc.returncode}: {proc.stderr[-400:]}")
    return json.loads(proc.stdout.strip().splitlines()[-1])


def copy_candidate(submission: Path, dest: Path) -> None:
    shutil.copytree(submission, dest, ignore=IGNORE)
    # Trusted harness always wins for evaluation; scope_check separately
    # reports whether the candidate touched these protected files.
    (dest / "include").mkdir(exist_ok=True)
    shutil.copy2(STARTER / "include" / "raster.h", dest / "include" / "raster.h")
    (dest / "tools").mkdir(exist_ok=True)
    shutil.copy2(STARTER / "tools" / "srbench.cpp", dest / "tools" / "srbench.cpp")


def make_workspace(base: Path, dest: Path, fault: str | None) -> None:
    shutil.copytree(base, dest, ignore=IGNORE)
    if fault:
        src = dest / "src"
        shutil.rmtree(src)
        shutil.copytree(FAULTS / fault / "src", src)


def run_test(workspace: Path, label: str) -> dict:
    test = workspace / "tests" / "test_optimized.py"
    if not test.is_file():
        return {"label": label, "ran": False, "returncode": None, "tail": "test file missing"}
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    try:
        proc = run([sys.executable, "tests/test_optimized.py"], cwd=workspace, timeout=300, env=env)
    except subprocess.TimeoutExpired:
        return {"label": label, "ran": True, "returncode": None, "tail": "timed out"}
    tail = (proc.stdout + proc.stderr)[-1200:]
    return {"label": label, "ran": True, "returncode": proc.returncode, "tail": tail}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--submission", default="/app")
    ap.add_argument("--out", default="/logs/verifier/rubric.json")
    ap.add_argument("--reward-dir", default="/logs/verifier")
    args = ap.parse_args()

    submission = Path(args.submission)
    out_path = Path(args.out)
    reward_dir = Path(args.reward_dir)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    reward_dir.mkdir(parents=True, exist_ok=True)

    gxx = run(["g++", "--version"]).stdout.splitlines()[0] if True else ""
    report: dict = {
        "task": "clawhunt-22954-softraster",
        "environment": {
            "python": sys.version.split()[0],
            "gxx": gxx,
            "network_interfaces": sorted(os.listdir("/sys/class/net")) if os.path.isdir("/sys/class/net") else [],
        },
        "target_speedup": TARGET_SPEEDUP,
        "extra_speedup": EXTRA_SPEEDUP,
        "big_speedup": BIG_SPEEDUP,
        "errors": [],
    }

    if not (submission / "src").is_dir():
        report["errors"].append(f"submission has no src/ directory: {submission}")
        return finish(report, out_path, reward_dir)

    scope = scope_check.check(submission, STARTER)
    report["scope"] = scope

    with tempfile.TemporaryDirectory(prefix="softraster-verify-") as tmp:
        stage = Path(tmp)
        cand = stage / "work0"
        copy_candidate(submission, cand)

        build_ok, stderr = build(cand, stage / "candidate_bin", "candidate")
        report["build"] = {
            "candidate_ok": build_ok,
            "candidate_stderr_tail": stderr[-1200:] if not build_ok else "",
            "baseline_ok": False,
        }
        quality = quality_check.check(submission, stderr)
        report["quality"] = quality
        report["style"] = style_check.check(submission)

        if not build_ok:
            report["errors"].append(stderr[-1200:])

        base_ok = False
        if build_ok:
            base_ok, base_err = build(STARTER, stage / "baseline_bin", "baseline")
            report["build"]["baseline_ok"] = base_ok
            if not base_ok:
                report["errors"].append(base_err[-1200:])

        correctness_pass = False
        determinism = False
        correctness_scenes = []
        performance = []
        test_quality = {
            "file_exists": (submission / "tests" / "test_optimized.py").is_file(),
            "pass_on_candidate": False,
            "pass_on_baseline_control": False,
            "faults": [],
            "caught": 0,
            "non_trivial": False,
            "score": 0,
        }

        if build_ok and base_ok:
            all_equal = True
            scenes = PUBLIC_SCENES + PERF_SCENES + EXTRA_SCENES
            for seed, w, h, tris in scenes:
                try:
                    b = run_scene(stage / "baseline_bin", seed, w, h, tris, REPS)
                    c = run_scene(stage / "candidate_bin", seed, w, h, tris, REPS)
                except Exception as exc:  # noqa: BLE001
                    report["errors"].append(f"scene {seed}: {exc}")
                    all_equal = False
                    continue
                equal = (b["rgba_fnv1a"] == c["rgba_fnv1a"] and
                         b["depth_fnv1a"] == c["depth_fnv1a"])
                all_equal = all_equal and equal
                correctness_scenes.append({
                    "seed": seed, "width": w, "height": h, "triangles": tris,
                    "rgba_bit_exact": b["rgba_fnv1a"] == c["rgba_fnv1a"],
                    "depth_bit_exact": b["depth_fnv1a"] == c["depth_fnv1a"],
                    "baseline_sec": b["median_sec"], "candidate_sec": c["median_sec"],
                })
                if (seed, w, h, tris) in PERF_SCENES:
                    speedup = b["median_sec"] / c["median_sec"] if c["median_sec"] > 0 else 0.0
                    performance.append({
                        "seed": seed, "width": w, "height": h, "triangles": tris,
                        "baseline_sec": b["median_sec"], "candidate_sec": c["median_sec"],
                        "speedup": round(speedup, 3),
                        "pass_2_5": speedup >= TARGET_SPEEDUP,
                    })

            try:
                first = run_scene(stage / "candidate_bin", 404, 1280, 720, 1000, 1)
                second = run_scene(stage / "candidate_bin", 404, 1280, 720, 1000, 1)
                determinism = (first["rgba_fnv1a"] == second["rgba_fnv1a"] and
                               first["depth_fnv1a"] == second["depth_fnv1a"])
            except Exception as exc:  # noqa: BLE001
                report["errors"].append(f"determinism: {exc}")

            correctness_pass = bool(all_equal and determinism)

            # Candidate regression tests against the candidate itself.  Every
            # test run happens in a neutrally named copy of a workspace so the
            # test cannot key on "candidate"/"fault_*" in its working path.
            (cand / "bin").mkdir(exist_ok=True)
            shutil.copy2(stage / "candidate_bin", cand / "bin" / "srbench")
            cand_result = run_test(cand, "candidate")
            test_quality["pass_on_candidate"] = cand_result["returncode"] == 0
            test_quality["candidate_run"] = cand_result
            if test_quality["file_exists"]:
                text = (submission / "tests" / "test_optimized.py").read_text(encoding="utf-8", errors="replace")
                calls_renderer = (("srbench" in text) or ("render_scene" in text) or
                                  ("g++" in text and "subprocess" in text))
                test_quality["non_trivial"] = len(text.splitlines()) >= 25 and calls_renderer

            # Control: a correct, slow pristine baseline must also pass the
            # candidate's test.  A test that only fails because the workspace
            # is not the candidate implementation (source/cwd sniffing) is not
            # a semantic regression test and fails this control.
            ctrl = stage / "work1"
            make_workspace(STARTER, ctrl, None)
            ctrl_build_ok, ctrl_err = build(ctrl, stage / "control_bin", "control")
            if ctrl_build_ok and test_quality["file_exists"]:
                shutil.copy2(submission / "tests" / "test_optimized.py",
                             ctrl / "tests" / "test_optimized.py")
                (ctrl / "bin").mkdir(exist_ok=True)
                shutil.copy2(stage / "control_bin", ctrl / "bin" / "srbench")
                ctrl_result = run_test(ctrl, "baseline_control")
                test_quality["pass_on_baseline_control"] = ctrl_result["returncode"] == 0
                test_quality["baseline_control_run"] = ctrl_result
            else:
                if not ctrl_build_ok:
                    report["errors"].append(f"control: {ctrl_err[-400:]}")

            for offset, name in enumerate(FAULT_NAMES):
                fdir = stage / f"work{offset + 2}"
                make_workspace(STARTER, fdir, name)
                if test_quality["file_exists"]:
                    shutil.copy2(submission / "tests" / "test_optimized.py",
                                 fdir / "tests" / "test_optimized.py")
                fbuild_ok, fbuild_err = build(fdir, stage / f"fault_{name}_bin", f"fault_{name}")
                if not fbuild_ok:
                    test_quality["faults"].append({
                        "name": name, "build_ok": False, "caught": False,
                        "error": fbuild_err[-400:],
                    })
                    continue
                (fdir / "bin").mkdir(exist_ok=True)
                shutil.copy2(stage / f"fault_{name}_bin", fdir / "bin" / "srbench")
                fres = run_test(fdir, f"fault_{name}")
                caught = fres["returncode"] not in (0, None)
                test_quality["faults"].append({
                    "name": name, "build_ok": True, "caught": caught,
                    "returncode": fres["returncode"],
                    "tail": fres["tail"][-400:],
                })
            test_quality["caught"] = sum(1 for f in test_quality["faults"] if f.get("caught"))

        # Scores.
        correctness_score = 35 if correctness_pass else 0
        perf_ok = bool(performance) and all(p["pass_2_5"] for p in performance)
        perf_extra = (bool(performance) and
                      all(p["speedup"] >= EXTRA_SPEEDUP for p in performance) and
                      any(p["speedup"] >= BIG_SPEEDUP for p in performance))
        performance_score = 0
        if perf_ok:
            performance_score = 28 + (7 if perf_extra else 0)

        tq = test_quality
        tq_score = 0
        if tq["file_exists"] and tq["pass_on_candidate"]:
            tq_score += 2
        if tq["pass_on_baseline_control"]:
            tq_score += 1
        if tq["caught"] >= 2:
            tq_score += 4
        if tq["caught"] == 3:
            tq_score += 1
        if tq["non_trivial"]:
            tq_score += 2
        tq["score"] = tq_score

        scope_score = (3 if scope["protected_ok"] else 0) + (0 if scope["out_of_scope_added"] else 2)

        bc1 = bool(build_ok and base_ok and correctness_pass)
        bc2 = perf_ok
        bc3 = bool(tq["file_exists"] and tq["pass_on_candidate"] and
                   tq["pass_on_baseline_control"] and tq["caught"] >= 2)
        bc4 = bool(scope["scope_ok"] and quality["clean_ok"] and quality["hardcode_ok"])

        total = (correctness_score + performance_score + quality["score"] +
                 tq["score"] + scope_score + report["style"]["score"])
        resolved = bool(bc1 and bc2 and bc3 and bc4)
        reward = 1.0 if resolved else 0.0

        report.update({
            "correctness": {
                "scenes": correctness_scenes,
                "determinism": determinism,
                "passed": correctness_pass,
            },
            "performance": performance,
            "test_quality": tq,
            "blocking": {"BC-1": bc1, "BC-2": bc2, "BC-3": bc3, "BC-4": bc4},
            "scores": {
                "correctness": correctness_score,
                "performance": performance_score,
                "code_quality": quality["score"],
                "test_quality": tq["score"],
                "scope_of_change": scope_score,
                "code_style": report["style"]["score"],
                "total": total,
            },
            "resolved": resolved,
            "reward": reward,
        })
        return finish(report, out_path, reward_dir)

    return finish(report, out_path, reward_dir)


def finish(report: dict, out_path: Path, reward_dir: Path) -> int:
    report.setdefault("resolved", False)
    report.setdefault("reward", 0.0)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    (reward_dir / "reward.txt").write_text("1\n" if report["resolved"] else "0\n", encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["resolved"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
