#!/usr/bin/env python3
"""H-04b: Empirical Gemini native TTS (gemini-3.8-flash-tts / lite) & ASR (gemini-3.5-transcribe / transcribe-1) probe.

Reads GEMINI_DIRECTOR_API_KEY in memory from ~/.mediapilot/.env.
Never prints, logs, or stores any credential value.
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path
from typing import Any

API_BASE = "https://generativelanguage.googleapis.com/v1beta"

# 40-60 char conversational boss script with pauses & CN/EN code-switching
TEST_SCRIPT = (
    "老板们，说句大实话……以前装柜对账熬到凌晨，"
    "现在用 AI Agent 配上 HyperFrames，三天就把 ROI 算得明明白白。"
)

TTS_PROMPT = (
    "请用沉稳、口语化、像懂行老朋友聊账本的语气朗读下面这段话，"
    "在省略号处自然停顿约半秒，中英文专名发音清晰自然：\n"
    f"{TEST_SCRIPT}"
)


def load_api_key(var_name: str = "GEMINI_DIRECTOR_API_KEY") -> str:
    val = os.environ.get(var_name, "").strip()
    if val:
        return val
    env_path = Path.home() / ".mediapilot" / ".env"
    if env_path.is_file():
        for raw in env_path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                if k.strip() == var_name:
                    return v.strip().strip('"').strip("'")
    raise RuntimeError(f"Missing {var_name}")


def api_request(
    method: str,
    path: str,
    api_key: str,
    payload: dict[str, Any] | None = None,
    timeout: int = 60,
) -> tuple[int, dict[str, Any], float]:
    url = f"{API_BASE}{path}"
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
        method=method,
    )
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            ms = round((time.perf_counter() - t0) * 1000, 1)
            return resp.status, (json.loads(raw) if raw.strip() else {}), ms
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace").replace(api_key, "[REDACTED]")
        ms = round((time.perf_counter() - t0) * 1000, 1)
        try:
            parsed = json.loads(raw)
        except Exception:
            parsed = {"raw_error": raw[:400]}
        return e.code, parsed, ms
    except Exception as e:
        ms = round((time.perf_counter() - t0) * 1000, 1)
        return -1, {"error": f"{type(e).__name__}: {str(e).replace(api_key, '[REDACTED]')}"}, ms


def save_audio_as_wav(raw_bytes: bytes, mime_type: str, wav_path: Path) -> dict[str, Any]:
    """Handle either raw PCM (audio/L16;rate=24000) or container audio (wav/mp3)."""
    info: dict[str, Any] = {"mime_type": mime_type, "raw_bytes": len(raw_bytes)}
    if "L16" in mime_type.upper() or "PCM" in mime_type.upper():
        rate = 24000
        for part in mime_type.split(";"):
            part = part.strip()
            if part.lower().startswith("rate="):
                try:
                    rate = int(part.split("=", 1)[1])
                except ValueError:
                    pass
        with wave.open(str(wav_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(rate)
            wf.writeframes(raw_bytes)
        info["wrapped_pcm_rate_hz"] = rate
        info["duration_s"] = round(len(raw_bytes) / (rate * 2), 2)
    else:
        ext = ".mp3" if "mpeg" in mime_type or "mp3" in mime_type else ".wav"
        tmp = wav_path.with_suffix(ext)
        tmp.write_bytes(raw_bytes)
        if ext != ".wav":
            subprocess.run(
                ["ffmpeg", "-y", "-i", str(tmp), "-ar", "24000", "-ac", "1", str(wav_path)],
                capture_output=True,
                check=True,
                timeout=30,
            )
            tmp.unlink(missing_ok=True)
        # Measure duration via ffprobe
        pr = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=sample_rate,channels", "-of", "json", str(wav_path)],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if pr.returncode == 0:
            info["ffprobe"] = json.loads(pr.stdout)
    return info


def measure_ebur128(wav_path: Path) -> dict[str, Any]:
    res = subprocess.run(
        ["ffmpeg", "-nostats", "-i", str(wav_path), "-af", "ebur128=peak=true", "-f", "null", "-"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )
    lines = [
        l.strip()
        for l in res.stderr.splitlines()
        if any(tok in l for tok in ("I:", "LRA:", "Peak:"))
    ][-6:]
    return {"summary_lines": lines}


def probe_tts(model: str, api_key: str, out_wav: Path, voice_name: str = "Kore") -> dict[str, Any]:
    payload = {
        "contents": [{"parts": [{"text": TTS_PROMPT}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {
                    "prebuiltVoiceConfig": {"voiceName": voice_name}
                }
            },
        },
    }
    status, body, ms = api_request("POST", f"/models/{model}:generateContent", api_key, payload, timeout=60)
    if status != 200:
        err_msg = body.get("error", {}).get("message", str(body)) if isinstance(body, dict) else str(body)
        return {"model": model, "http": status, "ms": ms, "error": err_msg[:350]}

    cands = body.get("candidates", [])
    inline_data = None
    for c in cands:
        for p in c.get("content", {}).get("parts", []):
            if "inlineData" in p:
                inline_data = p["inlineData"]
                break
    if not inline_data:
        return {"model": model, "http": status, "ms": ms, "error": "No inlineData audio in response", "keys": list(body.keys())}

    mime = inline_data.get("mimeType", "")
    audio_bytes = base64.b64decode(inline_data.get("data", ""))
    file_info = save_audio_as_wav(audio_bytes, mime, out_wav)
    ebur = measure_ebur128(out_wav)
    return {
        "model": model,
        "voice_name": voice_name,
        "http": status,
        "latency_ms": ms,
        "usageMetadata": body.get("usageMetadata", {}),
        "audio_info": file_info,
        "ebur128": ebur,
        "wav_path": str(out_wav),
    }


def probe_voices_endpoint(api_key: str) -> dict[str, Any]:
    status, body, ms = api_request("GET", "/voices", api_key, timeout=20)
    if status == 200:
        voices = body.get("voices", [])
        return {"http": status, "ms": ms, "count": len(voices), "sample_keys": list(voices[0].keys()) if voices else [], "top_keys": list(body.keys())}
    err_msg = body.get("error", {}).get("message", str(body)) if isinstance(body, dict) else str(body)
    return {"http": status, "ms": ms, "error": err_msg[:260]}


def probe_transcribe(model: str, api_key: str, wav_path: Path) -> dict[str, Any]:
    b64_audio = base64.b64encode(wav_path.read_bytes()).decode("ascii")
    payload = {
        "contents": [
            {
                "parts": [
                    {
                        "text": "请逐字精准转写这段中文与英文混排的音频，保留标点符号和英文专有名词大小写，不要额外解释。"
                    },
                    {"inlineData": {"mimeType": "audio/wav", "data": b64_audio}},
                ]
            }
        ],
        "generationConfig": {"temperature": 0.0},
    }
    status, body, ms = api_request("POST", f"/models/{model}:generateContent", api_key, payload, timeout=60)
    if status != 200:
        err_msg = body.get("error", {}).get("message", str(body)) if isinstance(body, dict) else str(body)
        return {"model": model, "http": status, "ms": ms, "error": err_msg[:350]}
    text = ""
    cands = body.get("candidates", [])
    if cands:
        parts = cands[0].get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts if "text" in p).strip()
    expected_terms = ["AI Agent", "HyperFrames", "ROI", "装柜对账"]
    term_hits = {t: (t in text) for t in expected_terms}
    return {
        "model": model,
        "http": status,
        "latency_ms": ms,
        "transcript": text,
        "proper_noun_hits": term_hits,
        "proper_noun_score": f"{sum(term_hits.values())}/{len(expected_terms)}",
        "has_cn_punctuation": any(p in text for p in ("，", "。", "、", "…")),
        "usageMetadata": body.get("usageMetadata", {}),
    }


def main() -> int:
    api_key = load_api_key("GEMINI_DIRECTOR_API_KEY")
    cache_root = Path("D:/hf-v3-cache/mp-helium-r2")
    cache_root.mkdir(parents=True, exist_ok=True)

    report: dict[str, Any] = {
        "script_ground_truth": TEST_SCRIPT,
        "voices_endpoint": probe_voices_endpoint(api_key),
        "tts": [],
        "transcribe": [],
    }

    primary_wav: Path | None = None
    for tts_model in ("gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"):
        wav_path = cache_root / f"{tts_model}.wav"
        res = probe_tts(tts_model, api_key, wav_path, voice_name="Kore")
        report["tts"].append(res)
        if res.get("http") == 200 and primary_wav is None:
            primary_wav = wav_path

    if primary_wav and primary_wav.is_file():
        for asr_model in ("gemini-3.5-transcribe", "gemini-transcribe-1"):
            report["transcribe"].append(probe_transcribe(asr_model, api_key, primary_wav))

    out_path = cache_root / "h04b_gemini_audio.json"
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
