#!/usr/bin/env python3
"""Formatting checks for the candidate's editable files (src/** and tests)."""
from __future__ import annotations

from pathlib import Path

SOURCE_SUFFIXES = {".cpp", ".cc", ".cxx", ".h", ".hpp", ".hh"}


def _candidate_files(submission: Path) -> list[Path]:
    files: list[Path] = []
    src = submission / "src"
    if src.is_dir():
        files.extend(
            p for p in sorted(src.rglob("*"))
            if p.is_file() and p.suffix in SOURCE_SUFFIXES and p.name != "render_api.cpp"
        )
    test = submission / "tests" / "test_optimized.py"
    if test.is_file():
        files.append(test)
    return files


def check(submission: Path) -> dict:
    files = _candidate_files(submission)
    categories: dict[str, list[str]] = {
        "tab": [],
        "trailing_whitespace": [],
        "no_final_newline": [],
        "line_over_120": [],
        "carriage_return": [],
    }
    for path in files:
        rel = path.relative_to(submission).as_posix()
        raw = path.read_bytes()
        if b"\r" in raw:
            categories["carriage_return"].append(rel)
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            categories["carriage_return"].append(rel)
            continue
        if "\t" in text:
            categories["tab"].append(rel)
        if not text.endswith("\n"):
            categories["no_final_newline"].append(rel)
        for n, line in enumerate(text.splitlines(), 1):
            if line != line.rstrip(" \t"):
                categories["trailing_whitespace"].append(f"{rel}:{n}")
            if len(line) > 120:
                categories["line_over_120"].append(f"{rel}:{n}")

    violated = [name for name, hits in categories.items() if hits]
    score = max(0, 5 - len(violated))
    return {
        "file_count": len(files),
        "violations": {k: v[:20] for k, v in categories.items() if v},
        "violated_categories": violated,
        "score": score,
    }
