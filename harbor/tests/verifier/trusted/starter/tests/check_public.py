#!/usr/bin/env python3
"""Public self-check for SoftRaster.

Builds the renderer, runs three public scenes and compares the RGBA/depth
FNV-1a hashes with the baseline values.  The recorded baseline median times
come from the reference container (g++ 12, cpus=1) and are informational only;
the hidden verifier measures the baseline itself in the same container.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCENES = [
    (1, 1920, 1080, 1500, "f57675979bb52112", "fd470c1acb1b68ce", 0.4032),
    (2, 1920, 1080, 3000, "2fd3713e12328d7f", "0e9aafc490d9a60b", 0.7341),
    (3, 1280, 720, 800, "e600d8fa3e963521", "de3d2ffa500ecdbf", 0.1020),
]


def main() -> int:
    subprocess.run(["make", "-C", str(ROOT), "all"], check=True)
    binary = ROOT / "bin" / "srbench"
    ok = True
    for seed, w, h, tris, rgba, depth, base_sec in SCENES:
        proc = subprocess.run(
            [str(binary), str(seed), str(w), str(h), str(tris), "3"],
            capture_output=True, text=True, check=True,
        )
        data = json.loads(proc.stdout.strip().splitlines()[-1])
        good = data["rgba_fnv1a"] == rgba and data["depth_fnv1a"] == depth
        ok = ok and good
        speed = base_sec / data["median_sec"] if data["median_sec"] else 0.0
        print(
            f"seed={seed} {w}x{h} tris={tris}: "
            f"{'OK' if good else 'MISMATCH'} "
            f"median={data['median_sec']:.4f}s "
            f"(vs recorded baseline {base_sec:.4f}s -> {speed:.2f}x)"
        )
    print("public check:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
