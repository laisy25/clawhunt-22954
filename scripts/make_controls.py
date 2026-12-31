#!/usr/bin/env python3
"""Regenerate verifier-only control sources.

The negative-control renderer is the hidden reference implementation with a
deterministic output corruption.  A candidate regression test that really
checks rendered output must fail on it; a test that only inspects paths or
source text cannot use a fixed source whitelist (the placebo control changes
the candidate source harmlessly and must still pass).

Run from the repository root:  python3 scripts/make_controls.py
"""
from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERIFIER = ROOT / "harbor" / "tests" / "verifier"
STARTER_SRC = VERIFIER / "trusted" / "starter" / "src"
REFERENCE = ROOT / "harbor" / "solution" / "src" / "raster.cpp"

CORRUPT_WRAPPER = """

// Verifier-only negative control: correct reference output with a
// deterministic corruption of every RGBA and depth byte.
void softraster_render_impl(const Scene& scene, std::vector<uint8_t>& rgba,
                            std::vector<uint32_t>& zbuf) {
    reference_render_scene(scene, rgba, zbuf);
    for (size_t i = 0; i < rgba.size(); ++i) {
        rgba[i] = static_cast<uint8_t>(rgba[i] ^ 0xA5u);
    }
    for (size_t i = 0; i < zbuf.size(); ++i) {
        zbuf[i] ^= 1u;
    }
}
"""


def main() -> None:
    out = VERIFIER / "control" / "corrupt_reference" / "src"
    out.mkdir(parents=True, exist_ok=True)
    ref = REFERENCE.read_text(encoding="utf-8")
    needle = "void softraster_render_impl(const Scene& scene, std::vector<uint8_t>& rgba, std::vector<uint32_t>& zbuf) {"
    assert needle in ref, "reference entry point not found"
    ref = ref.replace(needle, "static void reference_render_scene(const Scene& scene, "
                              "std::vector<uint8_t>& rgba, std::vector<uint32_t>& zbuf) {", 1)
    (out / "raster.cpp").write_text(ref.rstrip("\n") + CORRUPT_WRAPPER, encoding="utf-8")
    for name in ("shader.cpp", "shader.h"):
        shutil.copy2(STARTER_SRC / name, out / name)
    print("wrote", out)


if __name__ == "__main__":
    main()
