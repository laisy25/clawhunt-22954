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
import grp
import json
import os
import pwd
import secrets
import shutil
import statistics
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
CONTROL_REFERENCE = HERE / "control" / "reference" / "src" / "raster.cpp"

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
        env: dict | None = None, **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd, cwd=str(cwd) if cwd else None, capture_output=True, text=True,
        timeout=timeout, env=env, **kwargs,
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
    env = dict(os.environ)
    for key in ("SOFTRaster_AUDIT_PATH", "SOFTRaster_AUDIT_NONCE"):
        env.pop(key, None)
    proc = run([str(binary), str(seed), str(w), str(h), str(tris), str(reps)],
               cwd=binary.parent, timeout=300, env=env)
    if proc.returncode != 0:
        raise RuntimeError(f"{binary.name} seed {seed} exited {proc.returncode}: {proc.stderr[-400:]}")
    return json.loads(proc.stdout.strip().splitlines()[-1])


def copy_candidate(submission: Path, dest: Path) -> None:
    shutil.copytree(submission, dest, ignore=IGNORE)
    # Trusted harness and wrapper always win for evaluation; scope_check
    # separately reports whether the candidate touched these protected files.
    (dest / "include").mkdir(exist_ok=True)
    shutil.copy2(STARTER / "include" / "raster.h", dest / "include" / "raster.h")
    (dest / "tools").mkdir(exist_ok=True)
    shutil.copy2(STARTER / "tools" / "srbench.cpp", dest / "tools" / "srbench.cpp")
    (dest / "src").mkdir(exist_ok=True)
    shutil.copy2(STARTER / "src" / "render_api.cpp", dest / "src" / "render_api.cpp")


def make_workspace(base: Path, dest: Path, fault: str | None) -> None:
    shutil.copytree(base, dest, ignore=IGNORE)
    if fault:
        for name in ("raster.cpp", "shader.cpp", "shader.h"):
            shutil.copy2(FAULTS / fault / "src" / name, dest / "src" / name)


def new_case_path(stage: Path) -> Path:
    """Unpredictable directory name with no role information."""
    return stage / ("case_" + secrets.token_hex(8))


def build_case(workspace: Path, stage: Path, label: str) -> tuple[bool, str, Path]:
    binary = stage / ("bin_" + secrets.token_hex(8))
    ok, err = build(workspace, binary, label)
    if not ok:
        return ok, err, binary
    (workspace / "bin").mkdir(exist_ok=True)
    shutil.copy2(binary, workspace / "bin" / "srbench")
    return True, err, binary


REFERENCE_FAULT_PATCHES = {
    "modulate_rounding": (
        "v[(c << 8) | t] = static_cast<uint8_t>((c * t + 127) / 255);",
        "v[(c << 8) | t] = static_cast<uint8_t>((c * t + 126) / 255);",
    ),
    "texture_wrap": (
        "((static_cast<size_t>(v & 255) << 8) |",
        "((static_cast<size_t>(v & 127) << 8) |",
    ),
    "green_from_red": (
        "const int g =\n                                g_const ? static_cast<int>(a.g)\n"
        "                                        : static_cast<int>(\n"
        "                                              dv(static_cast<uint64_t>(cgn)));",
        "const int g =\n                                g_const ? static_cast<int>(a.r)\n"
        "                                        : static_cast<int>(\n"
        "                                              dv(static_cast<uint64_t>(crn)));",
    ),
}


def make_reference_fault(name: str) -> str:
    text = CONTROL_REFERENCE.read_text(encoding="utf-8")
    old, new = REFERENCE_FAULT_PATCHES[name]
    if old not in text:
        raise RuntimeError(f"reference fault patch not applicable: {name}")
    if name == "texture_wrap":
        return text.replace(old, new)  # both wrap sites
    return text.replace(old, new, 1)


PLACEBO_CODE_SUFFIXES = {".cpp", ".cc", ".cxx"}
PLACEBO_HEADER_SUFFIXES = {".h", ".hpp", ".hh", ".hxx"}


def transform_placebo(workspace: Path) -> None:
    """Apply a harmless, random source change to every candidate source/header.

    Code translation units get a unique unused static declaration + comment;
    headers get a unique comment.  Bytes are preserved (no UTF-8 assumption).
    render_api.cpp is trusted and is left untouched.  This defeats tests that
    whitelist fixed source hashes while a test that checks rendered output
    still passes.
    """
    token = secrets.token_hex(4)
    src = workspace / "src"
    for path in sorted(src.rglob("*")):
        if not path.is_file() or path.name == "render_api.cpp":
            continue
        if path.suffix in PLACEBO_CODE_SUFFIXES:
            header = (f"// harmless verifier placebo {token}\n"
                      f"[[maybe_unused]] static const int sr_placebo_{token} = 0;\n").encode("ascii")
        elif path.suffix in PLACEBO_HEADER_SUFFIXES:
            header = f"// harmless verifier placebo {token}\n".encode("ascii")
        else:
            continue
        path.write_bytes(header + path.read_bytes())


def _hide_verifier_tree() -> None:
    """Make the verifier/control/solution trees root-only.

    Harbor uploads the whole tests/ tree to /tests in the shared container.  A
    candidate test executed as nobody must not be able to read run_verifier.py,
    the hidden reference, the fault sources or the control scripts.  The
    verifier itself runs as root and keeps access.
    """
    anchors = {HERE, Path("/tests"), Path("/solution")}
    p = HERE
    while p != p.parent:
        anchors.add(p)
        p = p.parent
    skip = {
        Path("/"), Path("/tmp"), Path("/var"), Path("/home"), Path("/root"),
        Path("/app"), Path("/dev"), Path("/proc"), Path("/sys"), Path("/etc"),
        Path("/usr"), Path("/bin"), Path("/sbin"), Path("/lib"), Path("/lib64"),
        Path("/opt"), Path("/mnt"), Path("/srv"), Path("/run"),
    }
    for anchor in anchors:
        if anchor in skip or not anchor.exists():
            continue
        try:
            for dirpath, dirnames, filenames in os.walk(anchor):
                try:
                    os.chmod(dirpath, 0o700)
                except OSError:
                    pass
                for name in filenames:
                    try:
                        os.chmod(os.path.join(dirpath, name), 0o600)
                    except OSError:
                        pass
        except OSError:
            pass


def _sandbox_ids() -> tuple[int, int] | None:
    if os.geteuid() != 0:
        return None
    try:
        uid = pwd.getpwnam("nobody").pw_uid
    except KeyError:
        return None
    try:
        gid = grp.getgrnam("nogroup").gr_gid
    except KeyError:
        gid = pwd.getpwnam("nobody").pw_gid
    return uid, gid


def _chown_tree(root: Path, uid: int, gid: int) -> None:
    os.chown(root, uid, gid)
    for dirpath, dirnames, filenames in os.walk(root):
        for name in dirnames + filenames:
            try:
                os.chown(os.path.join(dirpath, name), uid, gid)
            except OSError:
                pass


def run_test(workspace: Path, label: str, probe: Path, report: Path) -> dict:
    test = workspace / "tests" / "test_optimized.py"
    if not test.is_file():
        return {"label": label, "ran": False, "returncode": None,
                "tail": "test file missing"}
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["SOFTRASTER_PROBE"] = str(probe)
    env["SOFTRASTER_REPORT"] = str(report)
    try:
        if report.exists():
            report.unlink()
    except OSError:
        pass
    ids = _sandbox_ids()
    run_kwargs: dict = {}
    if ids is not None:
        uid, gid = ids
        try:
            os.chmod(workspace.parent, 0o755)
            _chown_tree(workspace, uid, gid)
            sandbox = workspace.parent / "sandbox"
            sandbox.mkdir(exist_ok=True)
            os.chown(sandbox, uid, gid)
            os.chmod(sandbox, 0o700)
            env["HOME"] = str(sandbox)
            env["TMPDIR"] = str(sandbox)
            run_kwargs = {"user": uid, "group": gid}
        except OSError:
            run_kwargs = {}
    try:
        proc = run([sys.executable, "tests/test_optimized.py"], cwd=workspace,
                   timeout=300, env=env, **run_kwargs)
    except subprocess.TimeoutExpired:
        return {"label": label, "ran": True, "returncode": None,
                "tail": "timed out"}
    tail = (proc.stdout + proc.stderr)[-1200:]
    return {"label": label, "ran": True, "returncode": proc.returncode, "tail": tail}


def snapshot_dirs() -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    roots = ["/tmp", "/var/tmp", "/dev/shm", "/root", "/home", "/app",
             os.environ.get("HOME", "/root")]
    for root in dict.fromkeys(roots):
        try:
            out[root] = set(os.listdir(root))
        except OSError:
            out[root] = set()
    return out


def prune_shared_state(before: dict[str, set[str]]) -> None:
    """Remove files/dirs created in shared writable dirs between runs.

    Keeps the verifier's own pre-existing temp dirs (e.g. the main stage) and
    removes anything a test may have used to carry state across runs.
    """
    for root, allowed in before.items():
        try:
            entries = os.listdir(root)
        except OSError:
            continue
        for name in entries:
            if name in allowed:
                continue
            path = os.path.join(root, name)
            try:
                if os.path.isdir(path) and not os.path.islink(path):
                    shutil.rmtree(path)
                else:
                    os.remove(path)
            except OSError:
                pass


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
        cand = new_case_path(stage)
        copy_candidate(submission, cand)

        candidate_bin = stage / ("bin_" + secrets.token_hex(8))
        build_ok, stderr = build(cand, candidate_bin, "candidate")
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
        baseline_bin = stage / ("bin_" + secrets.token_hex(8))
        if build_ok:
            base_ok, base_err = build(STARTER, baseline_bin, "baseline")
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
            "pass_on_placebo": False,
            "pass_on_reference": False,
            "reference_faults": [],
            "reference_faults_failed": 0,
            "reference_faults_probe_ok": 0,
            "calls_impl_directly": False,
            "faults": [],
            "caught": 0,
            "faults_probe_ok": 0,
            "non_trivial": False,
            "score": 0,
        }

        if build_ok and base_ok:
            all_equal = True
            scenes = PUBLIC_SCENES + PERF_SCENES + EXTRA_SCENES
            for seed, w, h, tris in scenes:
                try:
                    b = run_scene(baseline_bin, seed, w, h, tris, REPS)
                    c = run_scene(candidate_bin, seed, w, h, tris, REPS)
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
                    ratios = [speedup]
                    for _ in range(2):
                        try:
                            b2 = run_scene(baseline_bin, seed, w, h, tris, REPS)
                            c2 = run_scene(candidate_bin, seed, w, h, tris, REPS)
                            if c2["median_sec"] > 0:
                                ratios.append(b2["median_sec"] / c2["median_sec"])
                        except Exception as exc:  # noqa: BLE001
                            report["errors"].append(f"perf scene {seed}: {exc}")
                            ratios.append(0.0)
                    speedup = statistics.median(ratios)
                    performance.append({
                        "seed": seed, "width": w, "height": h, "triangles": tris,
                        "baseline_sec": b["median_sec"], "candidate_sec": c["median_sec"],
                        "speedup": round(speedup, 3),
                        "round_speedups": [round(x, 3) for x in ratios],
                        "pass_2_5": speedup >= TARGET_SPEEDUP,
                    })

            try:
                first = run_scene(candidate_bin, 404, 1280, 720, 1000, 1)
                second = run_scene(candidate_bin, 404, 1280, 720, 1000, 1)
                determinism = (first["rgba_fnv1a"] == second["rgba_fnv1a"] and
                               first["depth_fnv1a"] == second["depth_fnv1a"])
            except Exception as exc:  # noqa: BLE001
                report["errors"].append(f"determinism: {exc}")

            correctness_pass = bool(all_equal and determinism)

            # Candidate regression tests.  Each case is built and run in its own
            # short-lived random directory (no sibling cases are visible), the
            # cases run in random order, shared writable dirs are pruned
            # between runs, the verifier/control trees are made root-only, and
            # the test process runs as nobody.
            if test_quality["file_exists"]:
                text = (submission / "tests" / "test_optimized.py").read_text(encoding="utf-8", errors="replace")
                calls_renderer = (("srbench" in text) or ("render_scene" in text) or
                                  ("g++" in text and "subprocess" in text))
                test_quality["non_trivial"] = len(text.splitlines()) >= 25 and calls_renderer
                test_quality["calls_impl_directly"] = "softraster_render_impl" in text
            else:
                test_quality["calls_impl_directly"] = False

            fake_probe_label = secrets.choice(
                ["candidate", "baseline_control", "placebo", "reference_control"])
            test_quality["probe_fake_case"] = fake_probe_label

            def run_case(kind: str, label: str, fault: str | None = None,
                         reference_fault: str | None = None) -> dict:
                with tempfile.TemporaryDirectory(prefix="sr_case_") as case_tmp:
                    root = Path(case_tmp)
                    ws = root / "ws"
                    if kind == "candidate":
                        copy_candidate(submission, ws)
                    elif kind == "baseline":
                        make_workspace(STARTER, ws, None)
                        if test_quality["file_exists"]:
                            shutil.copy2(submission / "tests" / "test_optimized.py",
                                         ws / "tests" / "test_optimized.py")
                    elif kind == "placebo":
                        copy_candidate(submission, ws)
                        transform_placebo(ws)
                    elif kind == "reference":
                        make_workspace(STARTER, ws, None)
                        shutil.copy2(CONTROL_REFERENCE, ws / "src" / "raster.cpp")
                        if test_quality["file_exists"]:
                            shutil.copy2(submission / "tests" / "test_optimized.py",
                                         ws / "tests" / "test_optimized.py")
                    elif kind == "reference_fault":
                        make_workspace(STARTER, ws, None)
                        (ws / "src" / "raster.cpp").write_text(
                            make_reference_fault(reference_fault or ""), encoding="utf-8")
                        if test_quality["file_exists"]:
                            shutil.copy2(submission / "tests" / "test_optimized.py",
                                         ws / "tests" / "test_optimized.py")
                    elif kind == "fault":
                        make_workspace(STARTER, ws, fault)
                        if test_quality["file_exists"]:
                            shutil.copy2(submission / "tests" / "test_optimized.py",
                                         ws / "tests" / "test_optimized.py")
                    ok, err, _ = build_case(ws, root, label)
                    if not ok:
                        return {"label": label, "build_ok": False, "ran": False,
                                "returncode": None, "tail": err[-400:]}
                    seed = 700000 + secrets.randbelow(200000)
                    pw, ph, ptris = 96, 64, 12
                    probe = ws / "probe.json"
                    report = ws / "report.json"
                    try:
                        actual = run_scene(ws / "bin" / "srbench", seed, pw, ph, ptris, 1)
                        correct = run_scene(baseline_bin, seed, pw, ph, ptris, 1)
                    except Exception as exc:  # noqa: BLE001
                        return {"label": label, "build_ok": False, "ran": False,
                                "returncode": None, "tail": f"probe render failed: {exc}"}
                    expected = {
                        "rgba_fnv1a": correct["rgba_fnv1a"],
                        "depth_fnv1a": correct["depth_fnv1a"],
                    }
                    if (kind in ("candidate", "baseline", "placebo", "reference") and
                            label == fake_probe_label):
                        for _ in range(100):
                            candidate_expected = {
                                "rgba_fnv1a": secrets.token_hex(8),
                                "depth_fnv1a": secrets.token_hex(8),
                            }
                            if (candidate_expected["rgba_fnv1a"] != actual["rgba_fnv1a"] or
                                    candidate_expected["depth_fnv1a"] != actual["depth_fnv1a"]):
                                expected = candidate_expected
                                break
                    probe.write_text(json.dumps({
                        "seed": seed, "width": pw, "height": ph, "triangles": ptris,
                        "rgba_fnv1a": expected["rgba_fnv1a"],
                        "depth_fnv1a": expected["depth_fnv1a"],
                    }), encoding="utf-8")
                    res = run_test(ws, label, probe, report)
                    res["build_ok"] = True
                    reported = None
                    try:
                        reported = json.loads(report.read_text(encoding="utf-8"))
                    except (OSError, ValueError):
                        reported = None
                    expected_matches_actual = bool(
                        actual["rgba_fnv1a"] == expected["rgba_fnv1a"] and
                        actual["depth_fnv1a"] == expected["depth_fnv1a"])
                    exit_matches_verdict = bool(
                        res.get("returncode") is not None and
                        (res["returncode"] == 0) == expected_matches_actual)
                    probe_ok = bool(
                        isinstance(reported, dict) and
                        reported.get("rgba_fnv1a") == actual["rgba_fnv1a"] and
                        reported.get("depth_fnv1a") == actual["depth_fnv1a"] and
                        bool(reported.get("matches_expected")) == expected_matches_actual and
                        exit_matches_verdict)
                    res["probe"] = {
                        "seed": seed, "width": pw, "height": ph, "triangles": ptris,
                        "actual_rgba": actual["rgba_fnv1a"],
                        "actual_depth": actual["depth_fnv1a"],
                        "expected_rgba": expected["rgba_fnv1a"],
                        "expected_depth": expected["depth_fnv1a"],
                        "expected_matches_actual": expected_matches_actual,
                        "reported": reported,
                        "probe_ok": probe_ok,
                        "expected_correct_rgba": correct["rgba_fnv1a"],
                        "expected_correct_depth": correct["depth_fnv1a"],
                        "control_differs_from_correct": bool(
                            actual["rgba_fnv1a"] != correct["rgba_fnv1a"] or
                            actual["depth_fnv1a"] != correct["depth_fnv1a"]),
                    }
                    return res

            before = snapshot_dirs()
            _hide_verifier_tree()
            jobs = [
                ("candidate", "candidate", None, None),
                ("baseline", "baseline_control", None, None),
                ("placebo", "placebo", None, None),
                ("reference", "reference_control", None, None),
                ("reference_fault", "reference_fault_modulate", None, "modulate_rounding"),
                ("reference_fault", "reference_fault_wrap", None, "texture_wrap"),
                ("reference_fault", "reference_fault_green", None, "green_from_red"),
            ]
            jobs += [("fault", f"fault_{n}", n, None) for n in FAULT_NAMES]
            secrets.SystemRandom().shuffle(jobs)
            test_quality["execution_order"] = [label for _, label, _, _ in jobs]
            results: dict[str, dict] = {}
            for kind, label, fault, ref_fault in jobs:
                results[label] = run_case(kind, label, fault, ref_fault)
                prune_shared_state(before)

            def probe_ok(res: dict) -> bool:
                return bool(res.get("probe", {}).get("probe_ok"))

            # BC-3 is decided by the verifier-checked random-probe report, not
            # by the candidate test's normal-mode exit code.  The probe report
            # must contain the actual hashes of the case renderer and the
            # correct matches_expected verdict (expected hashes are sometimes
            # deliberately wrong); the probe-mode exit must follow that
            # verdict.  Normal-mode exit codes are recorded for diagnostics
            # only.  A fault counts only when the probe was reported correctly
            # and the fault actually changed the output on the probe scene.
            cand_result = results["candidate"]
            test_quality["candidate_run"] = cand_result
            test_quality["pass_on_candidate"] = probe_ok(cand_result)

            ctrl_result = results["baseline_control"]
            test_quality["baseline_control_run"] = ctrl_result
            test_quality["pass_on_baseline_control"] = probe_ok(ctrl_result)

            placebo_result = results["placebo"]
            test_quality["placebo_run"] = placebo_result
            test_quality["pass_on_placebo"] = probe_ok(placebo_result)

            reference_result = results["reference_control"]
            test_quality["reference_control_run"] = reference_result
            test_quality["pass_on_reference"] = probe_ok(reference_result)

            def fault_visible(res: dict) -> bool:
                return bool(res.get("probe", {}).get("control_differs_from_correct"))

            for label in ("reference_fault_modulate", "reference_fault_wrap", "reference_fault_green"):
                fres = results[label]
                failed = bool(fres.get("build_ok") and probe_ok(fres) and fault_visible(fres))
                test_quality["reference_faults"].append({
                    "name": label,
                    "build_ok": bool(fres.get("build_ok")),
                    "failed_as_expected": failed,
                    "probe_ok": probe_ok(fres),
                    "control_differs_from_correct": fault_visible(fres),
                    "returncode": fres["returncode"],
                    "tail": fres["tail"][-400:],
                })
            test_quality["reference_faults_failed"] = sum(
                1 for f in test_quality["reference_faults"] if f.get("failed_as_expected"))
            test_quality["reference_faults_probe_ok"] = sum(
                1 for f in test_quality["reference_faults"] if f.get("probe_ok"))

            for name in FAULT_NAMES:
                fres = results[f"fault_{name}"]
                caught = bool(fres.get("build_ok") and probe_ok(fres) and fault_visible(fres))
                test_quality["faults"].append({
                    "name": name, "build_ok": bool(fres.get("build_ok")),
                    "caught": caught, "probe_ok": probe_ok(fres),
                    "control_differs_from_correct": fault_visible(fres),
                    "returncode": fres["returncode"],
                    "tail": fres["tail"][-400:],
                })
            test_quality["caught"] = sum(1 for f in test_quality["faults"] if f.get("caught"))
            test_quality["faults_probe_ok"] = sum(
                1 for f in test_quality["faults"] if f.get("probe_ok"))

        # Scores.
        correctness_score = 35 if correctness_pass else 0
        perf_ok = bool(performance) and all(p["pass_2_5"] for p in performance)
        perf_extra = bool(performance) and (
            all(p["speedup"] >= EXTRA_SPEEDUP for p in performance) or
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
        if tq["pass_on_placebo"]:
            tq_score += 1
        if tq["pass_on_reference"]:
            tq_score += 1
        if tq["reference_faults_failed"] >= 2:
            tq_score += 1
        if tq["reference_faults_probe_ok"] == 3:
            tq_score += 1
        if tq["caught"] >= 2:
            tq_score += 2
        if tq["faults_probe_ok"] == 3:
            tq_score += 1
        tq["score"] = tq_score

        scope_score = (3 if scope["protected_ok"] else 0) + (0 if scope["out_of_scope_added"] else 2)

        bc1 = bool(build_ok and base_ok and correctness_pass)
        bc2 = perf_ok
        bc3 = bool(tq["file_exists"] and tq["pass_on_candidate"] and
                   tq["pass_on_baseline_control"] and tq["pass_on_placebo"] and
                   tq["pass_on_reference"] and tq["reference_faults_failed"] >= 2 and
                   tq["caught"] >= 2 and tq["reference_faults_probe_ok"] == 3 and
                   tq["faults_probe_ok"] == 3 and not tq.get("calls_impl_directly"))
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
