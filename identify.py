#!/usr/bin/env python3
"""Content-fingerprint and cross-delivery dedup check for the SoftRaster repo.

Usage:
    python3 identify.py --check /path/to/other/repo [more repos...]

Prints SHA-256 fingerprints of this repository's files and reports any
byte-identical files (excluding generic license text and tiny files) found in
the supplied reference repositories.  Intended to be run with local clones of
the two public team deliveries cited in SOURCES_AND_LICENSES.md.
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EXCLUDE_DIRS = {".git", "bin", "__pycache__", "harbor-jobs", "harbor-jobs-final", "evidence"}
EXCLUDE_FILES = {"SHA256SUMS", ".gitignore", ".gitattributes"}
MIN_BYTES = 200


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def files(root: Path) -> list[Path]:
    out = []
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(root)
        if any(part in EXCLUDE_DIRS for part in rel.parts):
            continue
        if p.name in EXCLUDE_FILES:
            continue
        if p.stat().st_size < MIN_BYTES:
            continue
        out.append(p)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", nargs="*", default=[])
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    mine = {sha256(p): p.relative_to(ROOT).as_posix() for p in files(ROOT)}
    lines = [f"repository: {ROOT.name}", f"files hashed: {len(mine)}"]
    identical: list[tuple[str, str, str]] = []
    for repo in args.check:
        ref = Path(repo).resolve()
        if not ref.is_dir():
            lines.append(f"reference not found: {ref}")
            continue
        ref_files = files(ref)
        matches = []
        for p in ref_files:
            h = sha256(p)
            if h in mine:
                matches.append((mine[h], p.relative_to(ref).as_posix()))
        lines.append(f"reference: {ref.name} files={len(ref_files)} identical={len(matches)}")
        for a, b in matches:
            identical.append((ref.name, a, b))
            lines.append(f"  identical: {a} == {b}")
    lines.append(f"substantive identical files: {len(identical)}")
    text = "\n".join(lines) + "\n"
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print(text, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
