"""Stage 5 QA blocker regression tests: dynamic Beat 02 copy & night/day Wanx scene variety."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from app.config import Settings
from app.visual.ai_media import (
    GeminiImageStillEngine,
    build_a24_editorial_still_prompt,
    resolve_editorial_scene_template,
)
from app.visual.hyperframes_engine import (
    HyperFramesBeatSpec,
    build_hyperframes_composition_html,
)

_FORBIDDEN_NON_FOREIGN_COPY: tuple[str, ...] = (
    "装柜",
    "封柜",
    "发船",
    "42 分钟",
    "14×",
    "账平发船",
    "一柜不白跑",
)


def _ai_agent_beat_spec(template_id: str) -> HyperFramesBeatSpec:
    return HyperFramesBeatSpec(
        beat_id="beat-02",
        scene_index=2,
        duration_sec=5.8,
        headline="3 小时 vs 3 分钟",
        sub_caption="AI Agent 自动核对非标单",
        spoken_text="换成 AI Agent 自动解析扫描件，三小时的人工比对，压缩到三分钟自动闭环。",
        source_evidence="AI Agent 自动审单上线首周对比数据",
        template_id=template_id,  # type: ignore[arg-type]
    )


def test_beat02_bar_race_dynamic_copy_has_zero_foreign_trade_leak_and_60x() -> None:
    html_doc = build_hyperframes_composition_html(
        _ai_agent_beat_spec("bright_bar_race_vs_split"),
        has_local_backdrop=True,
    )
    for token in _FORBIDDEN_NON_FOREIGN_COPY:
        assert token not in html_doc, f"Non-foreign Beat 02 leaked hardcoded copy: {token}"
    assert "60×" in html_doc
    assert "60× 效率提升" in html_doc
    assert "过去 · 人工熬夜录单 3 小时" in html_doc
    assert "现在 · AI Agent 自动闭环 3 分钟" in html_doc


def test_beat02_kinetic_punch_three_step_copy_is_dynamic_and_foreign_free() -> None:
    html_doc = build_hyperframes_composition_html(
        _ai_agent_beat_spec("bright_roi_kinetic_punch"),
        has_local_backdrop=True,
    )
    for token in _FORBIDDEN_NON_FOREIGN_COPY:
        assert token not in html_doc, f"Non-foreign kinetic template leaked hardcoded copy: {token}"
    assert "STEP 01 · 智能解析" in html_doc
    assert "STEP 02 · 异常拦截" in html_doc
    assert "VERDICT · 效率结论" in html_doc
    assert "AI 自动拆解" in html_doc
    assert "60× 效率提升" in html_doc
    assert "60× 效率提升！" in html_doc


def test_foreign_trade_stage4_copy_still_renders_legacy_wording() -> None:
    foreign_spec = HyperFramesBeatSpec(
        beat_id="beat-01",
        scene_index=1,
        duration_sec=4.8,
        headline="少了整整两板货",
        sub_caption="装柜前预核对实录",
        spoken_text="上个月发走的一条高柜，仓库对账才发现少了整整两板货。",
        source_evidence="402 号装箱单记录",
        template_id="bright_bar_race_vs_split",
    )
    html_doc = build_hyperframes_composition_html(foreign_spec, has_local_backdrop=True)
    assert "42 分钟" in html_doc
    assert "14× 效率提升" in html_doc
    assert "装柜前自动对撞标红" in html_doc

    kinetic_doc = build_hyperframes_composition_html(
        replace(foreign_spec, template_id="bright_roi_kinetic_punch"),
        has_local_backdrop=True,
    )
    assert "STEP 01 · 装柜动作" in kinetic_doc
    assert "封柜之前，" in kinetic_doc
    assert "账平发船，" in kinetic_doc


def test_night_lighting_constraint_is_forced_into_still_prompt() -> None:
    prompt = build_a24_editorial_still_prompt(
        "现代明亮办公桌堆叠纸质采购单与打开的笔记本电脑，真实商业杂志摄影。",
        "开场实景 · 熬夜录单",
        is_bright=True,
        spoken_text="以前每天晚上，采购和财务熬夜手工录入非标采购单，光核对价格就耗掉整整三小时。",
    )
    low = prompt.lower()
    assert "night" in low
    assert "deep blue night sky" in low
    assert "warm local desk lamp" in low
    assert "no bright daylight" in low
    assert "no sunny window" in low
    assert "purchase order" in low
    assert "high-key bright sunlit" not in low
    assert "warm natural daylight" not in low

    key, _desc, is_night = resolve_editorial_scene_template(
        "现代明亮办公桌堆叠纸质采购单与打开的笔记本电脑，真实商业杂志摄影。",
        "开场实景 · 熬夜录单",
        spoken_text="以前每天晚上，采购和财务熬夜手工录入非标采购单，光核对价格就耗掉整整三小时。",
    )
    assert is_night is True
    assert key == "night_paper_order_desk"


def test_beat01_and_beat04_hit_distinct_scene_templates_and_profit_beats_ledger() -> None:
    beat01_args = (
        "现代明亮办公桌堆叠纸质采购单与打开的笔记本电脑，真实商业杂志摄影。",
        "开场实景 · 熬夜录单",
    )
    beat01_spoken = "以前每天晚上，采购和财务熬夜手工录入非标采购单，光核对价格就耗掉整整三小时。"
    beat04_args = (
        "明亮晨光极简老板办公室，温暖木桌与绿植，商业杂志收尾静帧。",
        "收口实景 · 省出利润",
    )
    beat04_spoken = "一月省出四十小时重复录单，少漏一笔异常差价，就是给公司稳稳多留一笔纯利润。"

    key01, desc01, night01 = resolve_editorial_scene_template(
        *beat01_args, spoken_text=beat01_spoken
    )
    key04, desc04, night04 = resolve_editorial_scene_template(
        *beat04_args, spoken_text=beat04_spoken
    )
    assert key01 != key04, f"Beat 01 / 04 hit the same scene template: {key01}"
    assert night01 is True
    assert night04 is False
    # Profit / boss keywords outrank 录单 / 单据 and route to the clean business review template
    assert key04 == "profit_review_dashboard"
    assert "dashboard" in desc04.lower()
    assert "zero paper stacks" in desc04.lower()
    assert "purchase order" not in desc04.lower()

    prompt01 = build_a24_editorial_still_prompt(
        *beat01_args, is_bright=True, spoken_text=beat01_spoken
    )
    prompt04 = build_a24_editorial_still_prompt(
        *beat04_args, is_bright=True, spoken_text=beat04_spoken
    )
    assert prompt01 != prompt04
    assert "founder studio office" in prompt04.lower()
    assert "high-key bright sunlit" in prompt04.lower()
    assert "no bright daylight" not in prompt04.lower()


def test_same_episode_scene_template_dedup_forces_different_scene() -> None:
    night_directive = "现代明亮办公桌堆叠纸质采购单与打开的笔记本电脑。"
    night_spoken = "每天晚上采购和财务熬夜手工录入非标采购单。"

    key_first, _d1, _n1 = resolve_editorial_scene_template(
        night_directive, "熬夜录单", spoken_text=night_spoken
    )
    assert key_first == "night_paper_order_desk"

    key_second, desc_second, night_second = resolve_editorial_scene_template(
        night_directive,
        "熬夜录单",
        spoken_text=night_spoken,
        exclude_scene_keys=[key_first],
    )
    assert key_second != key_first
    assert night_second is True
    assert "night" in desc_second.lower() or "night" in key_second

    # Night lighting constraint still applies to the deduped fallback template
    prompt_second = build_a24_editorial_still_prompt(
        night_directive,
        "熬夜录单",
        is_bright=True,
        spoken_text=night_spoken,
        exclude_scene_keys=[key_first],
    )
    assert "no bright daylight" in prompt_second.lower()
    assert "deep blue night sky" in prompt_second.lower()


def test_engine_fallback_outcome_records_scene_template_and_honors_excludes(tmp_path: Path) -> None:
    settings = replace(
        Settings(offline_mode=True, allow_live_network_llm=False),
        data_dir=tmp_path / "data",
        cache_dir_override=tmp_path / "cache",
    )
    engine = GeminiImageStillEngine(settings, scratch_dir=tmp_path / "scratch")

    out1 = engine.render_still_clip_to_mp4(
        tmp_path / "still1.mp4",
        visual_directive="现代明亮办公桌堆叠纸质采购单。",
        framing_label="熬夜录单",
        spoken_text="每天晚上熬夜手工录入非标采购单。",
        duration_sec=2.2,
        scene_index=1,
        mode="stub",
    )
    out2 = engine.render_still_clip_to_mp4(
        tmp_path / "still2.mp4",
        visual_directive="现代明亮办公桌堆叠纸质采购单。",
        framing_label="熬夜录单",
        spoken_text="每天晚上熬夜手工录入非标采购单。",
        duration_sec=2.2,
        scene_index=4,
        mode="stub",
        exclude_scene_keys=[out1.scene_template],
    )
    assert out1.scene_template == "night_paper_order_desk"
    assert out2.scene_template != out1.scene_template
