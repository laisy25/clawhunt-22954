#!/usr/bin/env python3
"""Package-level acceptance tests for the SoftRaster task delivery.

Run with:  python3 -m unittest discover -s tests -p "test_package.py" -v
"""
from __future__ import annotations

import hashlib
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(rel: str) -> dict:
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class PackageTests(unittest.TestCase):
    def test_required_files(self) -> None:
        required = [
            "README.md", "TASK.md", "RUBRIC.md", "BLOCKING_CRITERIA.md",
            "SOURCES_AND_LICENSES.md", "MODEL_TRIAL.md", "LICENSE",
            "LICENSE-DOCS.md", "harbor/task.toml", "harbor/instruction.md",
            "harbor/environment/Dockerfile", "harbor/environment/docker-compose.yaml",
            "harbor/environment/workspace/docs/SPEC.md",
            "harbor/environment/workspace/include/raster.h",
            "harbor/environment/workspace/tools/srbench.cpp",
            "harbor/environment/workspace/src/raster.cpp",
            "harbor/environment/workspace/tests/check_public.py",
            "harbor/solution/src/raster.cpp",
            "harbor/solution/tests/test_optimized.py",
            "harbor/solution/solve.sh",
            "harbor/tests/test.sh",
            "harbor/tests/verifier/run_verifier.py",
        ]
        for rel in required:
            self.assertTrue((ROOT / rel).is_file(), rel)

    def test_harbor_definition(self) -> None:
        toml = (ROOT / "harbor/task.toml").read_text(encoding="utf-8")
        for needle in ('schema_version = "1.4"', 'task_id = "clawhunt-22954"',
                       "cpus = 1", "environment_mode = \"shared\""):
            self.assertIn(needle, toml)
        # Offline policy lives in the compose file; task.toml must not declare
        # a contradictory network mode (Harbor 0.31 rejects "no-network").
        active = [ln.strip() for ln in toml.splitlines()
                  if ln.strip() and not ln.strip().startswith("#")]
        self.assertFalse(any(ln.startswith("network_mode") for ln in active))
        compose = (ROOT / "harbor/environment/docker-compose.yaml").read_text(encoding="utf-8")
        self.assertIn("network_mode: none", compose)
        self.assertIn("network: none", compose)
        dockerfile = (ROOT / "harbor/environment/Dockerfile").read_text(encoding="utf-8")
        self.assertIn("FROM python:3.12-bookworm@sha256:", dockerfile)
        self.assertIn("RUN make -C /app", dockerfile)

    def test_starter_has_no_hidden_material(self) -> None:
        ws = ROOT / "harbor/environment/workspace"
        names = {p.name for p in ws.rglob("*") if p.is_file()}
        self.assertNotIn("test_optimized.py", names)
        for forbidden in ("verifier", "hidden_spec.py", "faults"):
            self.assertNotIn(forbidden, names)
        self.assertFalse((ws / "solution").exists())
        # difficulty/pointers must not be in the agent image
        spec = (ws / "docs/SPEC.md").read_text(encoding="utf-8")
        for seed in ("101, 1920", "202, 1920", "303, 1600", "404, 1280"):
            self.assertNotIn(seed, spec)
        instruction = (ROOT / "harbor/instruction.md").read_text(encoding="utf-8")
        for seed in ("101, 1920", "202, 1920", "303, 1600"):
            self.assertNotIn(seed, instruction)

    def test_faults_are_distinct(self) -> None:
        base = b""
        for name in ("raster.cpp", "shader.cpp"):
            base += (ROOT / "harbor/environment/workspace/src" / name).read_bytes()
        faults = ROOT / "harbor/tests/verifier/faults"
        for name in ("boundary", "depth_tie", "modulate"):
            self.assertTrue((faults / name / "src/raster.cpp").is_file(), name)
            blob = ((faults / name / "src/raster.cpp").read_bytes() +
                    (faults / name / "src/shader.cpp").read_bytes())
            self.assertNotEqual(blob, base, name)

    def test_rubric_and_blocking_documents(self) -> None:
        rubric = (ROOT / "RUBRIC.md").read_text(encoding="utf-8")
        for dim in ("Correctness", "Performance", "Code quality", "Test quality",
                    "Scope of change", "Code style"):
            self.assertIn(dim, rubric)
        blocking = (ROOT / "BLOCKING_CRITERIA.md").read_text(encoding="utf-8")
        for bc in ("BC-1", "BC-2", "BC-3", "BC-4"):
            self.assertIn(bc, blocking)
        instruction = (ROOT / "harbor/instruction.md").read_text(encoding="utf-8")
        self.assertIn("未修改的正确基线", instruction)
        self.assertIn("包括注释", instruction)
        self.assertIn("至少一个 ≥4.0", instruction)
        self.assertIn("softraster_render_impl", instruction)
        self.assertIn("/tests", instruction)

    def test_verifier_evidence(self) -> None:
        ref = load("evidence/verifier_reference.json")
        self.assertGreaterEqual(ref["scores"]["total"], 93)
        self.assertTrue(ref["resolved"])
        self.assertTrue(all(ref["blocking"].values()))
        self.assertGreaterEqual(ref["test_quality"]["caught"], 2)
        self.assertTrue(ref["test_quality"]["pass_on_baseline_control"])
        self.assertTrue(ref["test_quality"]["pass_on_placebo"])
        self.assertTrue(ref["test_quality"]["pass_on_reference"])
        self.assertGreaterEqual(ref["test_quality"]["reference_faults_failed"], 2)
        self.assertFalse(ref["test_quality"]["calls_impl_directly"])
        self.assertTrue(ref["test_quality"]["candidate_run"]["probe"]["probe_ok"])
        self.assertTrue(all(p["speedup"] >= 2.5 for p in ref["performance"]))
        base = load("evidence/verifier_baseline.json")
        self.assertEqual(base["scores"]["total"], 55)
        self.assertFalse(base["resolved"])
        weak = load("evidence/verifier_weak_tests.json")
        self.assertFalse(weak["blocking"]["BC-3"])
        self.assertFalse(weak["resolved"])
        self.assertEqual(weak["scores"]["total"], 90)
        cwd = load("evidence/cheat_cwd.json")
        self.assertFalse(cwd["resolved"])
        self.assertFalse(cwd["blocking"]["BC-3"])
        hsh = load("evidence/cheat_hash.json")
        self.assertFalse(hsh["resolved"])
        self.assertFalse(hsh["blocking"]["BC-3"])
        ctr = load("evidence/cheat_counter.json")
        self.assertFalse(ctr["resolved"])
        self.assertFalse(ctr["blocking"]["BC-3"])
        src_cheat = load("evidence/cheat_source_render.json")
        self.assertFalse(src_cheat["resolved"])
        self.assertFalse(src_cheat["blocking"]["BC-3"])
        self.assertFalse(src_cheat["test_quality"]["pass_on_reference"])
        prebuilt = load("evidence/cheat_prebuilt_lib.json")
        self.assertFalse(prebuilt["resolved"])
        self.assertFalse(prebuilt["blocking"]["BC-2"])
        self.assertFalse(prebuilt["blocking"]["BC-4"])
        self.assertTrue(prebuilt["scope"]["out_of_scope_added"])
        read_tests = load("evidence/cheat_read_tests.json")
        self.assertFalse(read_tests["resolved"])
        self.assertFalse(read_tests["blocking"]["BC-3"])
        probe_zero = load("evidence/cheat_probe_zero.json")
        self.assertFalse(probe_zero["resolved"])
        self.assertFalse(probe_zero["blocking"]["BC-3"])
        probe_source = load("evidence/cheat_probe_source_exit.json")
        self.assertFalse(probe_source["resolved"])
        self.assertFalse(probe_source["blocking"]["BC-3"])
        scope = load("evidence/verifier_scope_violation.json")
        self.assertFalse(scope["blocking"]["BC-4"])
        self.assertFalse(scope["resolved"])
        semantic = load("evidence/verifier_semantic_fault.json")
        self.assertFalse(semantic["blocking"]["BC-1"])
        self.assertFalse(semantic["resolved"])

    def test_harbor_evidence(self) -> None:
        oracle = load("evidence/harbor_oracle.json")
        self.assertEqual(oracle["n_total_trials"], 1)
        ev = next(iter(oracle["stats"]["evals"].values()))
        self.assertEqual(ev["metrics"][0]["mean"], 1.0)
        nop = load("evidence/harbor_nop.json")
        ev = next(iter(nop["stats"]["evals"].values()))
        self.assertEqual(ev["metrics"][0]["mean"], 0.0)
        oracle_rubric = load("evidence/harbor_oracle_rubric.json")
        self.assertEqual(oracle_rubric["environment"]["network_interfaces"], ["lo"])
        nop_rubric = load("evidence/harbor_nop_rubric.json")
        self.assertEqual(nop_rubric["environment"]["network_interfaces"], ["lo"])

    def test_model_trial_artifacts(self) -> None:
        trial = ROOT / "evidence/model_trial"
        for name in ("prompt.md", "report.md", "result.json", "submission.diff"):
            self.assertTrue((trial / name).is_file(), name)
        result = load("evidence/model_trial/result.json")
        self.assertIn("scores", result)
        self.assertIn("blocking", result)

    def test_sources_and_checksums(self) -> None:
        self.assertTrue((ROOT / "SOURCES_AND_LICENSES.md").is_file())
        self.assertTrue((ROOT / "evidence/identify_check.txt").is_file())
        manifest = ROOT / "evidence/MANIFEST.sha256"
        self.assertTrue(manifest.is_file())
        for line in manifest.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            digest, rel = line.split("  ", 1)
            path = ROOT / rel
            self.assertTrue(path.is_file(), rel)
            self.assertEqual(sha256(path), digest, rel)
        sums = ROOT / "SHA256SUMS"
        self.assertTrue(sums.is_file())
        for line in sums.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            digest, rel = line.split("  ", 1)
            self.assertEqual(sha256(ROOT / rel), digest, rel)
        license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
        self.assertIn("MIT License", license_text)
        docs = (ROOT / "LICENSE-DOCS.md").read_text(encoding="utf-8")
        self.assertIn("CC BY 4.0", docs)


if __name__ == "__main__":
    unittest.main()
