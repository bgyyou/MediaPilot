"""prompt_lib 单测 + 两处 _build_prompt 质量注入契约"""
import pytest

from backend.services.prompt_lib import (
    format_persona, word_target_for, validate_generated_text,
    DURATION_WORD_TARGETS, HOOK_FORMULAS, FEW_SHOT_COPYWRITING, FEW_SHOT_SCRIPT,
    PLATFORM_PACING, CAMERA_VOCAB,
)
from backend.services.copywriting_service import CopywritingService
from backend.services.shoot_script_service import ShootScriptService
from backend.models.domain.persona import CopywritingGenerateRequest
from backend.models.domain.shoot_script import ShootScriptRequest, PlatformType, ScriptStyle


class TestFormatPersona:
    def test_free_text_passthrough(self):
        assert format_persona("大厂AI产品经理") == "大厂AI产品经理"

    def test_json_expands_dimensions(self):
        p = format_persona('{"语气": "犀利", "受众": "新手爸妈", "口头禅": "说真的"}')
        assert "语气：犀利" in p
        assert "受众：新手爸妈" in p
        assert "口头禅：说真的" in p

    def test_empty_fallback(self):
        assert format_persona("") == "专业短视频创作者"

    def test_invalid_json_passthrough(self):
        assert format_persona("{不是json") == "{不是json"


class TestWordTarget:
    def test_exact_durations(self):
        assert word_target_for(30) == 130
        assert word_target_for(60) == 260
        assert word_target_for(90) == 400

    def test_unknown_duration_nearest(self):
        assert word_target_for(45) == 130  # 最近档 30s


class TestValidateGeneratedText:
    def test_clean_text_passes(self):
        assert validate_generated_text("说真的，这个方法真的有用。你试试就知道。") == []

    def test_hash_detected(self):
        v = validate_generated_text("这个话题 #干货 很好")
        assert any("#" in x for x in v)

    def test_banned_phrases_detected(self):
        v = validate_generated_text("本文将介绍三个方法。综上所述，就是这样。")
        assert any("本文" in x for x in v)
        assert any("综上所述" in x for x in v)

    def test_long_sentence_detected(self):
        v = validate_generated_text("这" * 50 + "。短句。")
        assert any("40 字" in x for x in v)

    def test_word_target_deviation(self):
        v = validate_generated_text("短文本。", target_words=260)
        assert any("偏离目标" in x for x in v)

    def test_empty_text(self):
        assert "正文为空" in validate_generated_text("")


class TestCopywritingPromptQuality:
    def _req(self, **kw):
        base = dict(mode="from_zero", topic="AI写作", persona="干货博主")
        base.update(kw)
        return CopywritingGenerateRequest(**base)

    def test_prompt_injects_few_shot_and_hooks(self):
        svc = CopywritingService()
        prompt = svc._build_prompt(self._req())
        assert "黄金示例" in prompt
        assert "提问式" in prompt and "数字冲击" in prompt

    def test_prompt_injects_word_target_by_duration(self):
        svc = CopywritingService()
        p30 = svc._build_prompt(self._req(duration=30))
        p90 = svc._build_prompt(self._req(duration=90))
        assert "130 字" in p30
        assert "400 字" in p90

    def test_prompt_expands_structured_persona(self):
        svc = CopywritingService()
        prompt = svc._build_prompt(self._req(persona='{"语气": "犀利"}'))
        assert "语气：犀利" in prompt


class TestShootScriptPromptQuality:
    def _req(self, platform=PlatformType.DOUYIN):
        return ShootScriptRequest(
            topic="AI写作", platform=platform,
            style=ScriptStyle.ENERGETIC, persona="干货博主",
        )

    def test_prompt_injects_pacing_and_camera(self):
        svc = ShootScriptService()
        cfg = svc._get_platform_config(PlatformType.DOUYIN, ScriptStyle.ENERGETIC, None)
        prompt = svc._build_prompt(self._req(), cfg)
        assert "前 3 秒" in prompt  # 抖音 pacing
        assert "特写" in prompt and "运镜" in prompt  # 词表
        assert "黄金示例" in prompt

    def test_bilibili_pacing_differs(self):
        svc = ShootScriptService()
        cfg = svc._get_platform_config(PlatformType.BILIBILI, ScriptStyle.PROFESSIONAL, None)
        prompt = svc._build_prompt(self._req(PlatformType.BILIBILI), cfg)
        assert "进度条预期" in prompt  # B站 pacing
