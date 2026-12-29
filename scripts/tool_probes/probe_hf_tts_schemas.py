#!/usr/bin/env python3
"""Read-only probe for public HuggingFace ZeroGPU TTS Spaces & API schemas.

Does NOT bypass logins, gated repos, or CAPTCHAs. Records runtime stage,
hardware tier, card license, and Gradio named endpoint signatures.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

SPACES = [
    "IndexTeam/IndexTTS-2.5-Demo",
    "IndexTeam/IndexTTS-2-Demo",
    "FunAudioLLM/Fun-CosyVoice3-0.5B",
    "FunAudioLLM/CosyVoice2-0.5B",
    "akhaliq/VoxCPM-0.5B",
    "OpenBMB/VoxCPM-Demo",
    "ResembleAI/Chatterbox",
    "fishaudio/fish-speech-1",
    "SWivid/F5-TTS",
]


def main() -> int:
    results = []
    for space in SPACES:
        t0 = time.perf_counter()
        try:
            req = urllib.request.Request(
                f"https://huggingface.co/api/spaces/{space}",
                headers={"User-Agent": "MediaPilotToolProbe/0.1"},
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            rt = data.get("runtime") or {}
            hw = rt.get("hardware") or {}
            results.append(
                {
                    "space": space,
                    "http": resp.status,
                    "ms": round((time.perf_counter() - t0) * 1000, 1),
                    "stage": rt.get("stage"),
                    "hardware": hw.get("current") or hw.get("requested"),
                    "likes": data.get("likes"),
                    "card_license": (data.get("cardData") or {}).get("license"),
                }
            )
        except urllib.error.HTTPError as exc:
            results.append(
                {
                    "space": space,
                    "http": exc.code,
                    "ms": round((time.perf_counter() - t0) * 1000, 1),
                    "error": exc.reason,
                }
            )
        except Exception as exc:
            results.append({"space": space, "error": repr(exc)})

    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
