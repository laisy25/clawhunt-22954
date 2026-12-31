#!/usr/bin/env python3
"""Regenerate SHA256SUMS (repo files) and evidence/MANIFEST.sha256."""
from __future__ import annotations

import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXCLUDE_DIRS = {".git", "bin", "__pycache__", "harbor-jobs", "harbor-jobs-final"}
EXCLUDE_NAMES = {"SHA256SUMS"}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def walk(root: Path) -> list[Path]:
    out = []
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(root)
        if any(part in EXCLUDE_DIRS for part in rel.parts):
            continue
        if p.name in EXCLUDE_NAMES:
            continue
        out.append(p)
    return out


def main() -> None:
    repo_lines = []
    for p in walk(ROOT):
        rel = p.relative_to(ROOT).as_posix()
        if rel.startswith("evidence/"):
            continue
        repo_lines.append(f"{sha256(p)}  {rel}")
    (ROOT / "SHA256SUMS").write_text("\n".join(repo_lines) + "\n", encoding="utf-8")

    evidence = ROOT / "evidence"
    if evidence.is_dir():
        ev_lines = []
        for p in sorted(evidence.rglob("*")):
            if not p.is_file() or p.name == "MANIFEST.sha256":
                continue
            ev_lines.append(f"{sha256(p)}  {p.relative_to(ROOT).as_posix()}")
        (evidence / "MANIFEST.sha256").write_text("\n".join(ev_lines) + "\n", encoding="utf-8")
    print("SHA256SUMS:", len(repo_lines), "entries")


if __name__ == "__main__":
    main()
