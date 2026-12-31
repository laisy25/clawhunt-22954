#!/usr/bin/env python3
"""Regenerate the three single-fault baselines from the trusted starter.

Run from the repository root:
    python3 scripts/make_faults.py
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERIFIER = ROOT / "harbor" / "tests" / "verifier"
STARTER_SRC = VERIFIER / "trusted" / "starter" / "src"


def put(name: str, raster_text: str, shader_text: str, shader_h: str) -> None:
    dest = VERIFIER / "faults" / name / "src"
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "raster.cpp").write_text(raster_text, encoding="utf-8")
    (dest / "shader.cpp").write_text(shader_text, encoding="utf-8")
    (dest / "shader.h").write_text(shader_h, encoding="utf-8")


def main() -> None:
    raster = (STARTER_SRC / "raster.cpp").read_text(encoding="utf-8")
    shader = (STARTER_SRC / "shader.cpp").read_text(encoding="utf-8")
    shader_h = (STARTER_SRC / "shader.h").read_text(encoding="utf-8")

    boundary = raster.replace(
        "if (e0 < 0 || e1 < 0 || e2 < 0) continue;",
        "if (e0 <= 0 || e1 <= 0 || e2 <= 0) continue;",
    )
    assert boundary != raster, "boundary fault patch did not apply"
    put("boundary", boundary, shader, shader_h)

    tie = raster.replace(
        "if (z >= zbuf[idx]) continue;",
        "if (z > zbuf[idx]) continue;",
    )
    assert tie != raster, "depth-tie fault patch did not apply"
    put("depth_tie", tie, shader, shader_h)

    modulate = shader
    for channel, texel in (("r", 0), ("g", 1), ("b", 2)):
        old = f"({channel} * tex[ti + {texel}] + 127) / 255"
        new = f"({channel} * tex[ti + {texel}]) / 255"
        assert old in modulate, f"modulate fault patch missing {old}"
        modulate = modulate.replace(old, new)
    put("modulate", raster, modulate, shader_h)
    print("wrote faults: boundary, depth_tie, modulate")


if __name__ == "__main__":
    main()
