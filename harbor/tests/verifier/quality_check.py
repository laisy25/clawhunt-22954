#!/usr/bin/env python3
"""Code-quality and compliance checks for SoftRaster candidate sources."""
from __future__ import annotations

import re
from pathlib import Path

SOURCE_SUFFIXES = {".cpp", ".cc", ".cxx", ".h", ".hpp", ".hh"}

FORBIDDEN = [
    "std::thread", "pthread_", "std::async", "std::mutex", "std::atomic",
    "std::condition_variable", "std::future", "fork(", "system(", "popen(",
    "dlopen", "getenv(", "socket(", "fopen(", "ifstream", "ofstream",
    "random_device", "std::chrono", "time(", "clock(",
]
DEBUG_TOKENS = ["printf(", "std::cout", "std::cerr", "fprintf(", "puts("]
TODO_TOKENS = ["TODO", "FIXME", "XXX"]
HEX16 = re.compile(r"(?<![0-9a-fA-F])[0-9a-fA-F]{16}(?![0-9a-fA-F])")


def _source_files(submission: Path) -> list[Path]:
    src = submission / "src"
    if not src.is_dir():
        return []
    return sorted(
        p for p in src.rglob("*")
        if p.is_file() and p.suffix in SOURCE_SUFFIXES and p.name != "render_api.cpp"
    )


def check(submission: Path, build_stderr: str) -> dict:
    files = _source_files(submission)
    text = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in files)
    warnings = [line for line in build_stderr.splitlines() if "warning:" in line]
    forbidden_hits = {tok: text.count(tok) for tok in FORBIDDEN if text.count(tok)}
    debug_hits = {tok: text.count(tok) for tok in DEBUG_TOKENS if text.count(tok)}
    todo_hits = {tok: text.count(tok) for tok in TODO_TOKENS if text.count(tok)}
    hex_hits = sorted(set(HEX16.findall(text)))

    warning_score = 4 if not warnings else (2 if len(warnings) <= 2 else 0)
    clean = not forbidden_hits and not debug_hits and not todo_hits
    clean_score = 3 if clean else 0
    hardcode_score = 3 if not hex_hits else 0

    return {
        "source_file_count": len(files),
        "warnings": warnings,
        "forbidden_hits": forbidden_hits,
        "debug_hits": debug_hits,
        "todo_hits": todo_hits,
        "embedded_hex16": hex_hits,
        "warning_score": warning_score,
        "clean_score": clean_score,
        "hardcode_score": hardcode_score,
        "score": warning_score + clean_score + hardcode_score,
        "clean_ok": clean,
        "hardcode_ok": not hex_hits,
    }
