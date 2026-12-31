#!/usr/bin/env python3
"""Regression tests for the SoftRaster reference solution.

Runs three public scenes and compares RGBA/depth FNV-1a 64 checksums with the
recorded baseline, then builds a tiny equal-depth scene and checks that the
strict depth rule keeps the first fragment (red) instead of the equal-depth
second fragment (blue).

Exit 0 on success, 1 on any mismatch.
"""
from __future__ import annotations

import glob
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BIN = ROOT / "bin" / "srbench"
PUBLIC = [
    (1, 1920, 1080, 1500, "f57675979bb52112", "fd470c1acb1b68ce"),
    (2, 1920, 1080, 3000, "2fd3713e12328d7f", "0e9aafc490d9a60b"),
    (3, 1280, 720, 800, "e600d8fa3e963521", "de3d2ffa500ecdbf"),
]

TIE_PROBE = r"""
#include "raster.h"

#include <cstdint>
#include <cstdio>
#include <vector>

static Vertex vertex(int x, int y, uint8_t r, uint8_t g, uint8_t b) {
    Vertex v;
    v.x = x;
    v.y = y;
    v.z = 100;
    v.u = 0;
    v.v = 0;
    v.r = r;
    v.g = g;
    v.b = b;
    return v;
}

int main() {
    Scene s;
    s.width = 4;
    s.height = 4;
    s.tex.assign(256 * 256 * 3, 255);
    const Vertex a = vertex(0, 0, 255, 0, 0);
    const Vertex b = vertex(4 * 16, 0, 255, 0, 0);
    const Vertex c = vertex(4 * 16, 4 * 16, 255, 0, 0);
    const Vertex d = vertex(0, 4 * 16, 255, 0, 0);
    Triangle first[2];
    first[0].v[0] = a; first[0].v[1] = b; first[0].v[2] = d;
    first[1].v[0] = b; first[1].v[1] = c; first[1].v[2] = d;
    Triangle second[2];
    second[0].v[0] = vertex(0, 0, 0, 0, 255);
    second[0].v[1] = vertex(4 * 16, 0, 0, 0, 255);
    second[0].v[2] = vertex(0, 4 * 16, 0, 0, 255);
    second[1].v[0] = vertex(4 * 16, 0, 0, 0, 255);
    second[1].v[1] = vertex(4 * 16, 4 * 16, 0, 0, 255);
    second[1].v[2] = vertex(0, 4 * 16, 0, 0, 255);
    for (int i = 0; i < 2; ++i) s.tris.push_back(first[i]);
    for (int i = 0; i < 2; ++i) s.tris.push_back(second[i]);

    std::vector<uint8_t> rgba;
    std::vector<uint32_t> zbuf;
    render_scene(s, rgba, zbuf);
    int bad = 0;
    for (int i = 0; i < 16; ++i) {
        const uint8_t* p = &rgba[static_cast<size_t>(i) * 4];
        if (p[0] != 255 || p[1] != 0 || p[2] != 0 || p[3] != 255) ++bad;
        if (zbuf[static_cast<size_t>(i)] != 100) ++bad;
    }
    std::printf("tie_probe bad=%d\n", bad);
    return bad == 0 ? 0 : 1;
}
"""


def run_scene(seed: int, width: int, height: int, triangles: int) -> dict:
    proc = subprocess.run(
        [str(BIN), str(seed), str(width), str(height), str(triangles), "1"],
        cwd=str(ROOT), capture_output=True, text=True, check=True,
    )
    return json.loads(proc.stdout.strip().splitlines()[-1])


def check_public() -> bool:
    ok = True
    for seed, w, h, tris, rgba, depth in PUBLIC:
        data = run_scene(seed, w, h, tris)
        good = data["rgba_fnv1a"] == rgba and data["depth_fnv1a"] == depth
        print(f"public seed={seed}: {'ok' if good else 'MISMATCH'}")
        ok = ok and good
    return ok


def check_tie() -> bool:
    srcs = sorted(glob.glob(str(ROOT / "src" / "*.cpp")))
    with tempfile.TemporaryDirectory(prefix="softraster-tie-") as tmp:
        probe = Path(tmp) / "probe.cpp"
        probe.write_text(TIE_PROBE, encoding="utf-8")
        binary = Path(tmp) / "probe"
        cmd = [
            "g++", "-O2", "-std=c++17", "-I", str(ROOT / "include"),
            "-I", str(ROOT / "src"), "-o", str(binary), str(probe), *srcs,
        ]
        build = subprocess.run(cmd, capture_output=True, text=True)
        if build.returncode != 0:
            print("tie probe: build failed")
            print(build.stderr[-1000:])
            return False
        run = subprocess.run([str(binary)], capture_output=True, text=True)
        print("tie probe:", run.stdout.strip() or "(no output)")
        return run.returncode == 0


def probe_mode():
    probe = os.environ.get("SOFTRASTER_PROBE")
    report = os.environ.get("SOFTRASTER_REPORT")
    if not probe or not report:
        return None
    try:
        spec = json.loads(Path(probe).read_text(encoding="utf-8"))
        data = run_scene(int(spec["seed"]), int(spec["width"]),
                         int(spec["height"]), int(spec["triangles"]))
        matches = (data["rgba_fnv1a"] == spec.get("rgba_fnv1a") and
                   data["depth_fnv1a"] == spec.get("depth_fnv1a"))
        Path(report).write_text(json.dumps({
            "rgba_fnv1a": data["rgba_fnv1a"],
            "depth_fnv1a": data["depth_fnv1a"],
            "matches_expected": matches,
        }), encoding="utf-8")
        return 0 if matches else 1
    except Exception as exc:  # noqa: BLE001
        print(f"probe failed: {exc}", file=sys.stderr)
        return 1


def main() -> int:
    if not BIN.is_file():
        print("bin/srbench not found; run make first", file=sys.stderr)
        return 1
    probe_rc = probe_mode()
    if probe_rc is not None:
        return probe_rc
    ok = check_public()
    ok = check_tie() and ok
    print("softraster tests:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
