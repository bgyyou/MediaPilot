"""Stage 5 Commit 2 tests: DashScope Wanx priority, semantic prompting, offline stub zero-network & caption card."""

from __future__ import annotations

import io
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
from PIL import Image

from app.config import Settings
from app.visual.ai_media import (
    GeminiImageStillEngine,
    _render_caption_clause_png,
    build_a24_editorial_still_prompt,
)
from app.visual.factory import probe_mp4_stream_metrics
from app.visual.hyperframes_engine import build_karaoke_caption_schedule


def _make_tiny_png_bytes(width: int = 720, height: int = 1280, rgb: tuple[int, int, int] = (242, 232, 214)) -> bytes:
    im = Image.new("RGB", (width, height), rgb)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def test_semantic_prompt_adapts_to_spoken_scene() -> None:
    p_po = build_a24_editorial_still_prompt(
        "单据办公桌面",
        spoken_text="每天熬夜手工录采购单，三小时才录完一摞。",
        is_bright=True,
    )
    assert "purchase order" in p_po.lower()
    assert "zero text" in p_po.lower()

    p_factory = build_a24_editorial_still_prompt(
        "车间产线",
        spoken_text="工厂车间工人每天拿平板核对打样批次。",
        is_bright=True,
    )
    assert "factory" in p_factory.lower() or "manufacturing" in p_factory.lower()

    p_owner = build_a24_editorial_still_prompt(
        "老板算账收口",
        spoken_text="一月省出四十小时，老板算清真实利润。",
        is_bright=True,
    )
    assert "founder studio office" in p_owner.lower()


def test_stub_mode_makes_zero_outbound_calls_and_renders_caption_card(tmp_path: Path, monkeypatch: Any) -> None:
    def _forbid_network(*_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("Stub mode must NEVER construct httpx.Client or call external network")

    monkeypatch.setattr(httpx, "Client", _forbid_network)

    settings = replace(
        Settings(offline_mode=True, allow_live_network_llm=False),
        data_dir=tmp_path / "data",
        cache_dir_override=tmp_path / "cache",
    )
    engine = GeminiImageStillEngine(settings, scratch_dir=tmp_path / "scratch")
    out_mp4 = tmp_path / "stub_still.mp4"

    outcome = engine.render_still_clip_to_mp4(
        out_mp4,
        visual_directive="亮色现代办公室单据桌面",
        spoken_text="每天熬夜录采购单三小时，现在三分钟标红全部异常。",
        duration_sec=2.6,
        scene_index=1,
        theme_id="editorial_bright_magazine",
        mode="stub",
    )
    assert outcome.provider == "offline_editorial_plate"
    assert outcome.fallback_used is True
    assert outcome.used_live_genai is False
    assert out_mp4.is_file()

    metrics = probe_mp4_stream_metrics(out_mp4, inspect_black_and_motion=True)
    assert metrics.width == 1080
    assert metrics.height == 1920
    assert abs(metrics.fps - 30.0) <= 0.5
    assert metrics.codec_name == "h264"
    assert metrics.pix_fmt == "yuv420p"
    assert metrics.black_frame_segments == 0
    assert metrics.mean_luma >= 145.0


def test_live_mode_prioritizes_dashscope_wanx_and_records_honest_telemetry(tmp_path: Path, monkeypatch: Any) -> None:
    png_bytes = _make_tiny_png_bytes()
    called_urls: list[str] = []

    class _FakeResp:
        def __init__(self, status_code: int, json_body: dict[str, Any] | None = None, content: bytes = b"", headers: dict[str, str] | None = None):
            self.status_code = status_code
            self._json = json_body or {}
            self.content = content
            self.headers = headers or {"content-type": "application/json"}

        def json(self) -> dict[str, Any]:
            return self._json

    class _FakeClient:
        def __init__(self, **_kwargs: Any) -> None:
            pass

        def __enter__(self) -> "_FakeClient":
            return self

        def __exit__(self, *_args: Any) -> None:
            pass

        def post(self, url: str, **_kwargs: Any) -> _FakeResp:
            called_urls.append(url)
            assert "dashscope.aliyuncs.com" in url
            return _FakeResp(200, {"output": {"task_id": "fake-task-001"}})

        def get(self, url: str, **_kwargs: Any) -> _FakeResp:
            called_urls.append(url)
            if "/tasks/" in url:
                return _FakeResp(
                    200,
                    {
                        "output": {
                            "task_status": "SUCCEEDED",
                            "results": [{"url": "https://img.example.test/wanx_out.png"}],
                        }
                    },
                )
            return _FakeResp(200, content=png_bytes, headers={"content-type": "image/png"})

    monkeypatch.setattr(httpx, "Client", _FakeClient)
    monkeypatch.setattr("app.visual.ai_media.time.sleep", lambda _s: None)
    monkeypatch.setenv("DASHSCOPE_API_KEY", "sk-test-fake-only-not-real")

    settings = replace(
        Settings(offline_mode=False, allow_live_network_llm=True, bailian_api_key="sk-test-fake-only-not-real"),
        data_dir=tmp_path / "data",
        cache_dir_override=tmp_path / "cache",
    )
    engine = GeminiImageStillEngine(settings, scratch_dir=tmp_path / "scratch")
    out_mp4 = tmp_path / "wanx_still.mp4"

    outcome = engine.render_still_clip_to_mp4(
        out_mp4,
        visual_directive="工厂工人与AI工作台",
        spoken_text="AI Agent 三分钟核对非标采购单。",
        duration_sec=2.4,
        scene_index=1,
        mode="live",
    )
    assert outcome.provider == "dashscope_wanx"
    assert outcome.model == "wanx2.1-t2i-turbo"
    assert outcome.fallback_used is False
    assert outcome.used_live_genai is True
    assert outcome.raw_still_bytes == png_bytes
    assert "wanx2.1-t2i-turbo" in outcome.prompt_summary
    assert any("image-synthesis" in u for u in called_urls)
    assert not any("generativelanguage.googleapis.com" in u for u in called_urls)


def test_caption_clause_png_highlights_only_1_to_2_keywords(tmp_path: Path) -> None:
    sched = build_karaoke_caption_schedule(
        "每天熬夜录采购单三小时，现在三分钟标红全部异常。",
        duration_sec=4.0,
    )
    assert len(sched) >= 1
    first = sched[0]
    em_count = sum(1 for seg in first["segments"] if seg.get("em"))
    assert 1 <= em_count <= 2, f"Expected 1-2 focus words, got {em_count}: {first}"

    png_path = tmp_path / "cap_test.png"
    _render_caption_clause_png(first["segments"], png_path, is_bright=True)
    assert png_path.is_file()
    with Image.open(png_path) as im:
        assert im.size == (1080, 1920)
        assert im.mode == "RGBA"
        # Bottom card safe region should have opaque pixels
        alpha_extrema = im.crop((100, 1320, 980, 1660)).getchannel("A").getextrema()
        assert alpha_extrema[1] >= 200
