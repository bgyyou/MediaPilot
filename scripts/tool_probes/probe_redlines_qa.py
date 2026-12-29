#!/usr/bin/env python3
"""Reproducible probe for CN ad-law / platform redline scanning & FFmpeg QA.

Requires: pyahocorasick (optional for redline benchmark), ffmpeg on PATH.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import time
from pathlib import Path

SAMPLE_REDLINES = {
    "全国第一": ("AD_LAW_ABSOLUTE", "HIGH"),
    "全网最低": ("AD_LAW_ABSOLUTE", "HIGH"),
    "100%有效": ("AD_LAW_GUARANTEE", "HIGH"),
    "稳赚不赔": ("AD_LAW_FINANCE", "HIGH"),
    "加我微信": ("PLATFORM_REDIRECT", "HIGH"),
    "薇信": ("PLATFORM_REDIRECT", "HIGH"),
}


def benchmark_ahocorasick(dict_size: int = 500, iters: int = 1000) -> dict:
    try:
        import ahocorasick  # type: ignore[import-not-found]
    except ImportError:
        return {"skipped": True, "reason": "pyahocorasick not installed"}

    t0 = time.perf_counter()
    automaton = ahocorasick.Automaton()
    for term, meta in SAMPLE_REDLINES.items():
        automaton.add_word(term, (term, meta[0], meta[1]))
    for idx in range(max(0, dict_size - len(SAMPLE_REDLINES))):
        kw = f"synthetic_term_{idx:04d}"
        automaton.add_word(kw, (kw, "SYNTHETIC", "LOW"))
    automaton.make_automaton()
    build_ms = round((time.perf_counter() - t0) * 1000, 3)

    sample = (
        "老板们，这套系统号称全网最低、全国第一，加我微信就能稳赚不赔，100%有效。"
        * 20
    )
    t1 = time.perf_counter()
    last_hits: list[tuple[str, str, str]] = []
    for _ in range(iters):
        last_hits = [(val[0], val[1], val[2]) for _, val in automaton.iter(sample)]
    avg_us = round(((time.perf_counter() - t1) * 1_000_000) / max(iters, 1), 1)

    return {
        "dict_size": len(automaton),
        "build_ms": build_ms,
        "sample_chars": len(sample),
        "avg_scan_us": avg_us,
        "unique_hits": sorted(set(last_hits)),
        "total_hits": len(last_hits),
    }


def probe_media_qa(media_path: Path) -> dict:
    t0 = time.perf_counter()
    lufs = subprocess.run(
        ["ffmpeg", "-nostats", "-i", str(media_path), "-af", "ebur128=peak=true", "-f", "null", "-"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )
    lufs_ms = round((time.perf_counter() - t0) * 1000, 1)
    lufs_lines = [
        line.strip()
        for line in lufs.stderr.splitlines()
        if ("I:" in line or "LRA:" in line or "Peak:" in line)
    ][-4:]

    t1 = time.perf_counter()
    vf = subprocess.run(
        [
            "ffmpeg",
            "-i",
            str(media_path),
            "-vf",
            "blackdetect=d=0.5:pix_th=0.05,freezedetect=n=0.003:d=1.0",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )
    vf_ms = round((time.perf_counter() - t1) * 1000, 1)
    return {
        "ebur128_ms": lufs_ms,
        "ebur128_summary": lufs_lines,
        "defect_scan_ms": vf_ms,
        "blackdetect_hits": [l.strip() for l in vf.stderr.splitlines() if "black_start" in l],
        "freezedetect_hits": [l.strip() for l in vf.stderr.splitlines() if "freeze_start" in l],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Probe redline scanner and FFmpeg QA gates")
    parser.add_argument("--media", type=Path, help="Optional audio/video file for FFmpeg QA")
    args = parser.parse_args()

    out = {"ahocorasick": benchmark_ahocorasick()}
    if args.media and args.media.is_file():
        out["ffmpeg_qa"] = probe_media_qa(args.media)
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
