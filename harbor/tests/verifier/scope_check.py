#!/usr/bin/env python3
"""Protected-file and out-of-scope change checks for SoftRaster."""
from __future__ import annotations

import hashlib
from pathlib import Path

IGNORED_DIRS = {".git", "bin", "__pycache__", ".pytest_cache"}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _walk(root: Path) -> dict[str, Path]:
    files: dict[str, Path] = {}
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        if any(part in IGNORED_DIRS for part in p.relative_to(root).parts):
            continue
        if p.suffix in {".pyc", ".pyo"}:
            continue
        files[p.relative_to(root).as_posix()] = p
    return files


def check(submission: Path, starter: Path) -> dict:
    """Compare the candidate tree with the trusted starter.

    Protected files are every starter file outside src/.  The only allowed new
    file is tests/test_optimized.py; new files under src/ are allowed.
    """
    starter_files = _walk(starter)
    protected = {
        rel: p for rel, p in starter_files.items()
        if (not rel.startswith("src/")) or rel == "src/render_api.cpp"
    }
    candidate_files = _walk(submission)

    changed = []
    missing = []
    for rel, trusted_path in protected.items():
        cand_path = submission / rel
        if not cand_path.is_file():
            missing.append(rel)
        elif _sha256(cand_path) != _sha256(trusted_path):
            changed.append(rel)

    out_of_scope = []
    for rel in candidate_files:
        if rel in protected:
            continue
        if rel.startswith("src/"):
            continue
        if rel == "tests/test_optimized.py":
            continue
        out_of_scope.append(rel)

    # bin/ is ignored for protected-file comparisons (build output), but only
    # the built srbench binary may be present; a candidate-supplied shared
    # library or other executable under bin/ is out of scope.
    bin_dir = submission / "bin"
    if bin_dir.is_dir():
        for p in sorted(bin_dir.rglob("*")):
            if p.is_file() and p.name != "srbench":
                out_of_scope.append(p.relative_to(submission).as_posix())

    return {
        "protected_changed": sorted(changed),
        "protected_missing": sorted(missing),
        "out_of_scope_added": sorted(out_of_scope),
        "protected_ok": not changed and not missing,
        "scope_ok": not changed and not missing and not out_of_scope,
    }
