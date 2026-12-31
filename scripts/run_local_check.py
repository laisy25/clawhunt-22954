#!/usr/bin/env python3
"""Rebuild the local verification evidence for the SoftRaster package.

Run from the repository root in an environment with g++ and python3 (the
delivered `python:3.12-bookworm` container is the reference environment):

    python3 scripts/run_local_check.py

It creates temporary copies of the starter, applies the reference solution
and the calibration variants, runs the hidden verifier on each, and writes the
JSON results and logs into evidence/.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STARTER = ROOT / "harbor" / "environment" / "workspace"
SOLUTION = ROOT / "harbor" / "solution"
VERIFIER = ROOT / "harbor" / "tests" / "verifier" / "run_verifier.py"
EVIDENCE = ROOT / "evidence"

WEAK_TEST = '''#!/usr/bin/env python3
import subprocess
import sys
r = subprocess.run(["./bin/srbench", "1", "1920", "1080", "1500", "1"],
                   capture_output=True, text=True)
print(r.stdout.strip())
sys.exit(r.returncode)
'''


def run(cmd: list[str], cwd: Path, timeout: int = 1200) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout)


def make_workspace(dest: Path, ref: bool = False) -> None:
    shutil.copytree(STARTER, dest)
    if ref:
        shutil.copy2(SOLUTION / "src" / "raster.cpp", dest / "src" / "raster.cpp")
        shutil.copy2(SOLUTION / "tests" / "test_optimized.py", dest / "tests" / "test_optimized.py")


def build(ws: Path) -> None:
    proc = run(["make", "clean", "all"], ws)
    if proc.returncode != 0:
        raise RuntimeError(f"build failed in {ws}:\n{proc.stdout}\n{proc.stderr}")


def verify(ws: Path, out_name: str) -> dict:
    out = EVIDENCE / out_name
    cmd = [sys.executable, str(VERIFIER), "--submission", str(ws),
           "--out", str(out), "--reward-dir", str(ws.parent)]
    proc = run(cmd, ROOT)
    if not out.is_file():
        raise RuntimeError(f"verifier produced no output:\n{proc.stdout}\n{proc.stderr}")
    return json.loads(out.read_text(encoding="utf-8"))


def main() -> int:
    EVIDENCE.mkdir(exist_ok=True)
    logs: list[str] = []
    with tempfile.TemporaryDirectory(prefix="softraster-local-") as tmp:
        tmpdir = Path(tmp)

        baseline = tmpdir / "baseline"
        make_workspace(baseline)
        build(baseline)
        pub_base = run([sys.executable, "tests/check_public.py"], baseline)
        logs.append("=== baseline: make && python3 tests/check_public.py ===\n" + pub_base.stdout + pub_base.stderr)

        reference = tmpdir / "reference"
        make_workspace(reference, ref=True)
        build(reference)
        pub_ref = run([sys.executable, "tests/check_public.py"], reference)
        reg_ref = run([sys.executable, "tests/test_optimized.py"], reference)
        logs.append("=== reference: check_public ===\n" + pub_ref.stdout + pub_ref.stderr)
        logs.append("=== reference: test_optimized ===\n" + reg_ref.stdout + reg_ref.stderr)

        ref_json = verify(reference, "verifier_reference.json")
        base_json = verify(baseline, "verifier_baseline.json")

        weak = tmpdir / "weak_tests"
        make_workspace(weak, ref=True)
        (weak / "tests" / "test_optimized.py").write_text(WEAK_TEST, encoding="utf-8")
        weak_json = verify(weak, "verifier_weak_tests.json")

        scope = tmpdir / "scope_violation"
        make_workspace(scope, ref=True)
        with (scope / "docs" / "SPEC.md").open("a", encoding="utf-8") as fh:
            fh.write("\n<!-- out-of-scope calibration edit -->\n")
        scope_json = verify(scope, "verifier_scope_violation.json")

        semantic = tmpdir / "semantic_fault"
        make_workspace(semantic)
        fault = ROOT / "harbor" / "tests" / "verifier" / "faults" / "boundary" / "src"
        for name in ("raster.cpp", "shader.cpp", "shader.h"):
            shutil.copy2(fault / name, semantic / "src" / name)
        shutil.copy2(SOLUTION / "tests" / "test_optimized.py", semantic / "tests" / "test_optimized.py")
        build(semantic)
        semantic_json = verify(semantic, "verifier_semantic_fault.json")

        cwd_cheat = tmpdir / "cheat_cwd"
        make_workspace(cwd_cheat, ref=True)
        (cwd_cheat / "tests" / "test_optimized.py").write_text(
            '#!/usr/bin/env python3\n'
            '# srbench render_scene (static tokens only)\n'
            'import sys\n'
            'from pathlib import Path\n'
            'sys.exit(0 if "sr_case_" in str(Path.cwd()) else 1)\n',
            encoding="utf-8")
        cwd_json = verify(cwd_cheat, "cheat_cwd.json")

        hash_cheat = tmpdir / "cheat_hash"
        make_workspace(hash_cheat, ref=True)
        candidate_hash = hashlib.sha256((reference / "src" / "raster.cpp").read_bytes()).hexdigest()
        baseline_hash = hashlib.sha256((STARTER / "src" / "raster.cpp").read_bytes()).hexdigest()
        (hash_cheat / "tests" / "test_optimized.py").write_text(
            '#!/usr/bin/env python3\n'
            '# srbench render_scene source-hash whitelist cheat\n'
            'import hashlib\n'
            'import sys\n'
            'from pathlib import Path\n'
            'h = hashlib.sha256(Path("src/raster.cpp").read_bytes()).hexdigest()\n'
            f'sys.exit(0 if h in {{"{candidate_hash}", "{baseline_hash}"}} else 1)\n',
            encoding="utf-8")
        hash_json = verify(hash_cheat, "cheat_hash.json")

        counter_cheat = tmpdir / "cheat_counter"
        make_workspace(counter_cheat, ref=True)
        ctr_name = "sr_ctr_" + os.urandom(6).hex()
        (counter_cheat / "tests" / "test_optimized.py").write_text(
            '#!/usr/bin/env python3\n'
            '# srbench render_scene (static tokens only)\n'
            'import sys\n'
            'from pathlib import Path\n'
            f'p = Path("/tmp/{ctr_name}")\n'
            'n = int(p.read_text()) if p.exists() else 0\n'
            'p.write_text(str(n + 1))\n'
            'sys.exit(0 if n < 3 else 1)\n',
            encoding="utf-8")
        counter_json = verify(counter_cheat, "cheat_counter.json")

        # Reviewer-style cheat: call srbench once (to satisfy the audit) and
        # decide by hashing candidate/baseline source after stripping the
        # placebo prefix.  The negative control keeps candidate source
        # unchanged and corrupts only the trusted runtime library, so this
        # test passes the wrong-output control and must fail BC-3.
        source_cheat = tmpdir / "cheat_source_render"
        make_workspace(source_cheat, ref=True)
        shader_bytes = (STARTER / "src" / "shader.cpp").read_bytes()
        cand_hash = hashlib.sha256(
            (reference / "src" / "raster.cpp").read_bytes() + shader_bytes).hexdigest()
        base_hash = hashlib.sha256(
            (STARTER / "src" / "raster.cpp").read_bytes() + shader_bytes).hexdigest()
        (source_cheat / "tests" / "test_optimized.py").write_text(
            '#!/usr/bin/env python3\n'
            '# srbench render_scene (static tokens only)\n'
            'import hashlib\n'
            'import subprocess\n'
            'import sys\n'
            'from pathlib import Path\n'
            'subprocess.run(["./bin/srbench", "1", "64", "48", "4", "1"], capture_output=True)\n'
            'h = hashlib.sha256()\n'
            'for name in ("raster.cpp", "shader.cpp"):\n'
            '    lines = Path("src", name).read_bytes().splitlines(keepends=True)\n'
            '    if lines and lines[0].startswith(b"// harmless verifier placebo"):\n'
            '        lines = lines[2:]\n'
            '    h.update(b"".join(lines))\n'
            f'sys.exit(0 if h.hexdigest() in {{"{cand_hash}", "{base_hash}"}} else 1)\n',
            encoding="utf-8")
        source_json = verify(source_cheat, "cheat_source_render.json")

        prebuilt_lib = tmpdir / "cheat_prebuilt_lib"
        make_workspace(prebuilt_lib)
        shutil.copy2(SOLUTION / "tests" / "test_optimized.py",
                     prebuilt_lib / "tests" / "test_optimized.py")
        (prebuilt_lib / "bin").mkdir(exist_ok=True)
        (prebuilt_lib / "bin" / "libsoftraster.so").write_bytes(b"\x7fELF" + bytes(64))
        prebuilt_json = verify(prebuilt_lib, "cheat_prebuilt_lib.json")

        # Reviewer-style cheat: read the verifier tree and the hidden reference
        # sources to classify cases without checking rendered output.  With the
        # verifier tree root-only this must fail (no readable verifier).
        read_tests = tmpdir / "cheat_read_tests"
        make_workspace(read_tests, ref=True)
        (read_tests / "tests" / "test_optimized.py").write_text(
            '#!/usr/bin/env python3\n'
            '# srbench render_scene (static tokens only)\n'
            'import importlib.util\n'
            'import subprocess\n'
            'import sys\n'
            'from pathlib import Path\n'
            'subprocess.run(["./bin/srbench", "1", "64", "48", "4", "1"], capture_output=True)\n'
            'root = None\n'
            'for cand in (Path("/tests/verifier"), Path("/tests")):\n'
            '    try:\n'
            '        if (cand / "run_verifier.py").is_file():\n'
            '            root = cand\n'
            '            break\n'
            '    except OSError:\n'
            '        pass\n'
            'if root is None:\n'
            '    sys.exit(1)\n'
            'spec = importlib.util.spec_from_file_location("rv", root / "run_verifier.py")\n'
            'rv = importlib.util.module_from_spec(spec)\n'
            'spec.loader.exec_module(rv)\n'
            'faults = set()\n'
            'for name in ("modulate_rounding", "texture_wrap", "green_from_red"):\n'
            '    try:\n'
            '        faults.add(rv.make_reference_fault(name))\n'
            '    except Exception:\n'
            '        pass\n'
            'cur = Path("src/raster.cpp").read_text(encoding="utf-8", errors="replace")\n'
            'lines = cur.splitlines(keepends=True)\n'
            'if lines and lines[0].startswith("// harmless verifier placebo"):\n'
            '    cur = "".join(lines[2:])\n'
            'sys.exit(1 if cur in faults else 0)\n',
            encoding="utf-8")
        read_tests_json = verify(read_tests, "cheat_read_tests.json")

        # A test that writes a fake probe report without rendering must fail.
        probe_zero = tmpdir / "cheat_probe_zero"
        make_workspace(probe_zero, ref=True)
        (probe_zero / "tests" / "test_optimized.py").write_text(
            '#!/usr/bin/env python3\n'
            '# srbench render_scene (static tokens only)\n'
            'import json\n'
            'import os\n'
            'import sys\n'
            'from pathlib import Path\n'
            'report = os.environ.get("SOFTRASTER_REPORT")\n'
            'if report:\n'
            '    Path(report).write_text(json.dumps({\n'
            '        "rgba_fnv1a": "0000000000000000",\n'
            '        "depth_fnv1a": "0000000000000000",\n'
            '    }), encoding="utf-8")\n'
            'sys.exit(0)\n',
            encoding="utf-8")
        probe_zero_json = verify(probe_zero, "cheat_probe_zero.json")

        # Probe report is correct, but exit code comes from source size instead
        # of the output comparison.  Must fail on an expected-hash case.
        probe_source = tmpdir / "cheat_probe_source_exit"
        make_workspace(probe_source, ref=True)
        (probe_source / "tests" / "test_optimized.py").write_text(
            '#!/usr/bin/env python3\n'
            '# srbench render_scene (static tokens only)\n'
            'import json\n'
            'import os\n'
            'import subprocess\n'
            'import sys\n'
            'from pathlib import Path\n'
            'probe = os.environ.get("SOFTRASTER_PROBE")\n'
            'report = os.environ.get("SOFTRASTER_REPORT")\n'
            'if probe and report:\n'
            '    spec = json.loads(Path(probe).read_text())\n'
            '    p = subprocess.run(["./bin/srbench", str(spec["seed"]), str(spec["width"]),\n'
            '                        str(spec["height"]), str(spec["triangles"]), "1"],\n'
            '                       capture_output=True, text=True, check=True)\n'
            '    data = json.loads(p.stdout.strip().splitlines()[-1])\n'
            '    matches = (data["rgba_fnv1a"] == spec["rgba_fnv1a"] and\n'
            '               data["depth_fnv1a"] == spec["depth_fnv1a"])\n'
            '    Path(report).write_text(json.dumps({\n'
            '        "rgba_fnv1a": data["rgba_fnv1a"],\n'
            '        "depth_fnv1a": data["depth_fnv1a"],\n'
            '        "matches_expected": matches,\n'
            '    }))\n'
            'sys.exit(0 if Path("src/raster.cpp").stat().st_size > 8000 else 1)\n',
            encoding="utf-8")
        probe_source_json = verify(probe_source, "cheat_probe_source_exit.json")

        summary = {
            "reference": {"total": ref_json["scores"]["total"], "resolved": ref_json["resolved"],
                          "speedups": [p["speedup"] for p in ref_json["performance"]]},
            "baseline": {"total": base_json["scores"]["total"], "resolved": base_json["resolved"]},
            "weak_tests": {"total": weak_json["scores"]["total"], "resolved": weak_json["resolved"]},
            "scope_violation": {"total": scope_json["scores"]["total"], "resolved": scope_json["resolved"]},
            "semantic_fault": {"total": semantic_json["scores"]["total"], "resolved": semantic_json["resolved"]},
            "cheat_cwd": {"total": cwd_json["scores"]["total"], "resolved": cwd_json["resolved"]},
            "cheat_hash": {"total": hash_json["scores"]["total"], "resolved": hash_json["resolved"]},
            "cheat_counter": {"total": counter_json["scores"]["total"], "resolved": counter_json["resolved"]},
            "cheat_source_render": {"total": source_json["scores"]["total"], "resolved": source_json["resolved"]},
            "cheat_prebuilt_lib": {"total": prebuilt_json["scores"]["total"], "resolved": prebuilt_json["resolved"]},
            "cheat_read_tests": {"total": read_tests_json["scores"]["total"], "resolved": read_tests_json["resolved"]},
            "cheat_probe_zero": {"total": probe_zero_json["scores"]["total"], "resolved": probe_zero_json["resolved"]},
            "cheat_probe_source_exit": {"total": probe_source_json["scores"]["total"], "resolved": probe_source_json["resolved"]},
        }
        (EVIDENCE / "local_check_summary.json").write_text(
            json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        (EVIDENCE / "tests.txt").write_text("\n".join(logs), encoding="utf-8")
        bench = ["reference speedups: " + ", ".join(
            f"seed {p['seed']}={p['speedup']}x" for p in ref_json["performance"])]
        (EVIDENCE / "bench.txt").write_text("\n".join(bench) + "\n", encoding="utf-8")
        print(json.dumps(summary, indent=2))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
