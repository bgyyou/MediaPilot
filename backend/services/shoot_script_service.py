"""
拍摄脚本生成服务
"""
import logging
import uuid
from datetime import datetime
from typing import List, Optional, AsyncGenerator, Dict, Any

from backend.core.ai_service import ai_manager
from backend.models.domain.shoot_script import (
    ShootScriptRequest, ShootScriptResponse, Shot,
    PlatformType, ScriptStyle
)

logger = logging.getLogger(__name__)


class ShootScriptService:
    """拍摄脚本生成服务"""

    def __init__(self):
        pass  # 存储已迁移到 DB（ShootScriptTable），不再用进程内存 dict

    async def generate(self, request: ShootScriptRequest, db=None, user_id: int = None) -> ShootScriptResponse:
        """
        生成拍摄脚本（异步）

        Args:
            request: 生成请求

        Returns:
            生成的拍摄脚本
        """
        script_id = str(uuid.uuid4())

        # 获取平台配置
        platform_config = self._get_platform_config(request.platform, request.style, request.duration_seconds)

        # 构建AI提示词
        prompt = self._build_prompt(request, platform_config)

        # AI生成
        shots = []
        title = ""
        hooks = []
        call_to_action = ""
        tags = []

        if not ai_manager.is_available():
            from backend.config.settings import settings
            if not settings.USE_MOCK_AI:
                raise RuntimeError("AI 服务未配置或不可用，无法生成拍摄脚本")
            shots, title, hooks, call_to_action, tags = self._mock_generate(
                request, platform_config
            )
        else:
            from backend.services.prompt_lib import validate_generated_text
            ai_result = await ai_manager.generate(prompt, max_tokens=3000)
            parsed = self._parse_ai_result(ai_result, request.platform)

            # 自检回路：校验全部台词，违规则带清单重试一次
            all_dialogue = "\n".join(s.get("dialogue", "") for s in parsed.get("shots", []))
            violations = validate_generated_text(all_dialogue)
            if violations:
                logger.info(f"脚本初稿自检违规 {len(violations)} 项，带清单重试: {violations}")
                retry_prompt = (
                    prompt
                    + "\n\n【重要 — 你的上一稿台词有以下问题，必须全部修正】\n"
                    + "\n".join(f"- {v}" for v in violations)
                )
                ai_result = await ai_manager.generate(retry_prompt, max_tokens=3000)
                parsed = self._parse_ai_result(ai_result, request.platform)

            shots = parsed.get("shots", [])
            title = parsed.get("title", "")
            hooks = parsed.get("hooks", [])
            call_to_action = parsed.get("call_to_action", "")
            tags = parsed.get("tags", [])

        if not shots:
            raise RuntimeError("AI 返回的脚本为空，请稍后重试")

        # 计算总时长
        estimated_duration = self._calculate_duration(shots)

        # 存储结果
        result = ShootScriptResponse(
            id=script_id,
            topic=request.topic,
            platform=request.platform,
            style=request.style,
            persona=request.persona,
            shots=shots,
            title=title,
            hooks=hooks,
            call_to_action=call_to_action,
            tags=tags,
            estimated_duration=estimated_duration,
            created_at=datetime.utcnow()
        )
        if db is not None and user_id is not None:
            self._persist(result, db, user_id, hot_topic={
                "hot_topic_id": getattr(request, "hot_topic_id", None),
                "hot_topic_title": getattr(request, "hot_topic_title", None),
                "hot_topic_source": getattr(request, "hot_topic_source", None),
            })

        return result

    async def generate_stream(
        self,
        request: ShootScriptRequest,
        db=None,
        user_id: int = None,
    ) -> AsyncGenerator[Dict[str, Any], None]:
        """流式生成拍摄脚本（SSE 端点配套）。

        yield 事件对象：
          {"type": "content", "delta": "..."}    AI 输出片段（content）
          {"type": "reasoning", "delta": "..."}  AI 输出片段（reasoning）
          {"type": "meta", "meta": {"final": true, "parsed": {...}}}  结束事件，带解析结果
          {"type": "error", "delta": "..."}      错误
        """
        script_id = str(uuid.uuid4())
        platform_config = self._get_platform_config(request.platform, request.style, request.duration_seconds)
        prompt = self._build_prompt(request, platform_config)

        if not ai_manager.is_available():
            yield {"type": "error", "delta": "AI 服务未配置或不可用，无法生成拍摄脚本"}
            return

        accumulated_content = ""
        reasoning_seen = False
        try:
            async for event in ai_manager.generate_stream(
                prompt,
                max_tokens=3000,
                enable_reasoning=request.enable_reasoning,
            ):
                if event.get("type") == "content" and event.get("delta"):
                    accumulated_content += event["delta"]
                    yield event
                elif event.get("type") == "reasoning" and event.get("delta"):
                    reasoning_seen = True
                    yield event
                elif event.get("type") == "error":
                    yield event
                    return
                elif event.get("type") == "meta":
                    # meta 事件包含最终 parsed，yield 给前端 useReasoningStreamRequest 消费
                    yield event
        except Exception as e:
            logger.error(f"AI 流式生成失败: {e}")
            yield {"type": "error", "delta": f"AI 生成失败: {e}"}
            return

        # 解析累积内容（shots 整体性强，不流式拆开）
        parsed = self._parse_ai_result(accumulated_content, request.platform)
        shots_raw = parsed.get("shots", [])
        if not shots_raw:
            yield {"type": "error", "delta": "AI 返回的脚本为空，请稍后重试"}
            return

        # 转 Shot pydantic 模型
        shots = [Shot(**s) for s in shots_raw]
        title = parsed.get("title", "")
        hooks = parsed.get("hooks", [])
        call_to_action = parsed.get("call_to_action", "")
        tags = parsed.get("tags", [])
        estimated_duration = self._calculate_duration(shots)

        result = ShootScriptResponse(
            id=script_id,
            topic=request.topic,
            platform=request.platform,
            style=request.style,
            persona=request.persona,
            shots=shots,
            title=title,
            hooks=hooks,
            call_to_action=call_to_action,
            tags=tags,
            estimated_duration=estimated_duration,
            created_at=datetime.utcnow()
        )
        if db is not None and user_id is not None:
            self._persist(result, db, user_id, hot_topic={
                "hot_topic_id": getattr(request, "hot_topic_id", None),
                "hot_topic_title": getattr(request, "hot_topic_title", None),
                "hot_topic_source": getattr(request, "hot_topic_source", None),
            })

        logger.info(
            f"AI 流式脚本生成完成 platform={request.platform.value} "
            f"shots={len(shots)} reasoning_seen={reasoning_seen}"
        )

        yield {
            "type": "meta",
            "meta": {
                "final": True,
                "reasoning_supported": reasoning_seen,
                "parsed": result.model_dump(mode="json"),
            },
        }

    async def regenerate_shot(self, script_id: str, shot_number: int, db, user_id: int) -> ShootScriptResponse:
        """局部重生：只重写脚本的某一个镜头（保留其它镜头）。

        给 AI 前后镜头上下文，输出单个镜头并替换。更新 DB 后返回完整脚本。
        """
        from backend.repository.shoot_script_repo import ShootScriptRepository
        from backend.services.prompt_lib import format_persona, CAMERA_VOCAB
        repo = ShootScriptRepository(db)
        row = repo.get_owned(script_id, user_id)
        if not row:
            raise ValueError("脚本不存在")
        shots = [Shot(**s) for s in (row.shots or [])]
        target = next((s for s in shots if s.shot_number == shot_number), None)
        if not target:
            raise ValueError(f"镜头 {shot_number} 不存在")
        if not ai_manager.is_available():
            raise RuntimeError("AI 服务未配置或不可用，无法重生镜头")

        # 前后镜头上下文（保持叙事连贯）
        prev_shot = next((s for s in shots if s.shot_number == shot_number - 1), None)
        next_shot = next((s for s in shots if s.shot_number == shot_number + 1), None)
        ctx = []
        if prev_shot:
            ctx.append(f"上一镜头台词：{prev_shot.dialogue}")
        if next_shot:
            ctx.append(f"下一镜头台词：{next_shot.dialogue}")
        ctx_text = "\n".join(ctx) if ctx else "（这是唯一的镜头）"

        prompt = f"""你是{format_persona(row.persona or '分镜脚本师')}。
重写下面这条分镜脚本里的【镜头{shot_number}】，其余镜头保持不变，要求与上下文连贯。

【话题】{row.topic}
【上下文】
{ctx_text}
【原镜头{shot_number}】
画面：{target.visual_description}
台词：{target.dialogue}

{CAMERA_VOCAB}

【硬约束】
- 台词 ≤ 25 字，口语化，禁用"大家好""本文"等套话
- 禁止使用"#"符号

【输出格式】（只要这个镜头，别输出其它内容）
镜头{shot_number} [时长：{target.duration}]
画面：xxx
台词：xxx
场景建议：xxx
运镜建议：xxx
"""
        ai_result = await ai_manager.generate(prompt, max_tokens=800)
        new_shot = self._parse_single_shot(ai_result, shot_number, target)
        if not new_shot:
            raise RuntimeError("AI 返回的镜头无法解析，请重试")

        shots = [new_shot if s.shot_number == shot_number else s for s in shots]
        repo.update(row, shots=[s.model_dump() for s in shots],
                    estimated_duration=self._calculate_duration(shots))
        logger.info(f"镜头局部重生完成 script_id={script_id} shot={shot_number}")
        return self.get_script(script_id, db=db, user_id=user_id)

    def _parse_single_shot(self, text: str, shot_number: int, fallback: Shot) -> Optional[Shot]:
        """解析单镜头重生输出（行首前缀匹配，字段缺失时继承原镜头）"""
        fields = {}
        key_map = {"画面": "visual_description", "台词": "dialogue", "场景建议": "scene_suggestion", "运镜建议": "camera_movement"}
        for line in (text or "").split("\n"):
            line = line.strip().replace("#", "")
            for prefix, key in key_map.items():
                if line.startswith(f"{prefix}："):
                    fields[key] = line[len(prefix) + 1:].strip()
        if not fields.get("dialogue"):
            return None
        return Shot(
            shot_number=shot_number,
            duration=fallback.duration,
            visual_description=fields.get("visual_description", fallback.visual_description),
            dialogue=fields["dialogue"],
            scene_suggestion=fields.get("scene_suggestion", fallback.scene_suggestion or ""),
            camera_movement=fields.get("camera_movement", fallback.camera_movement or ""),
        )

    def _get_platform_config(self, platform: PlatformType, style: ScriptStyle, duration_seconds: Optional[int] = None) -> dict:
        """获取平台配置（支持自定义时长：60/120/180 秒）"""
        # 60s / 120s / 180s 配置（适用于抖音、小红书等竖屏短视频）
        duration_configs = {
            60:  {"target_duration": "60秒",  "shot_count": 5,  "shot_duration": "10-15秒"},
            120: {"target_duration": "120秒", "shot_count": 8,  "shot_duration": "12-18秒"},
            180: {"target_duration": "180秒", "shot_count": 10, "shot_duration": "15-20秒"},
        }

        configs = {
            PlatformType.DOUYIN: {
                "orientation": "竖屏",
                "target_duration": "60秒",
                "shot_count": 5,
                "shot_duration": "10-15秒",
                "style_prefix": "短平快"
            },
            PlatformType.XIAOHONGSHU: {
                "orientation": "竖屏",
                "target_duration": "3分钟",
                "shot_count": 8,
                "shot_duration": "20-25秒",
                "style_prefix": "详实"
            },
            PlatformType.BILIBILI: {
                "orientation": "横屏",
                "target_duration": "5-10分钟",
                "shot_count": 15,
                "shot_duration": "20-40秒",
                "style_prefix": "深度"
            }
        }
        cfg = dict(configs.get(platform, configs[PlatformType.DOUYIN]))

        # 抖音 / 小红书 支持自定义 60/120/180 秒
        if duration_seconds and platform in (PlatformType.DOUYIN, PlatformType.XIAOHONGSHU):
            dc = duration_configs.get(duration_seconds)
            if dc:
                cfg.update(dc)
        return cfg

    def _build_prompt(self, request: ShootScriptRequest, platform_config: dict) -> str:
        """构建AI生成提示词（v5 质量升级：平台 pacing + 运镜词表 + 风格展开 + few-shot）"""
        from backend.services.prompt_lib import (
            format_persona, PLATFORM_PACING, CAMERA_VOCAB, STYLE_EXPANSIONS,
            HOOK_FORMULAS, FEW_SHOT_SCRIPT,
        )
        style_desc = STYLE_EXPANSIONS.get(request.style.value, "")
        pacing = PLATFORM_PACING.get(request.platform.value, "")
        persona_text = format_persona(request.persona or "专业视频创作者")

        prompt = f"""你是一位分镜脚本师，正在为一条短视频写分镜头脚本。

【人设】
{persona_text}

【目标平台】{request.platform.value}
【平台特点】{platform_config['orientation']}、目标时长{platform_config['target_duration']}、{platform_config['style_prefix']}风格
{pacing}

【脚本风格】{style_desc}

【话题】{request.topic}

【台词口语化硬约束】
1. 每句台词 ≤ 25 字，像人对人说话
2. 开场禁用"大家好""今天我们来聊聊""接下来"
   ✅ 改用："老铁们""家人们""各位""说真的""讲真"
3. 段落过渡用口语词："说回来""讲到这儿""对了""说白了"
   ❌ 禁用书面连接词："然而""因此""综上所述""首先/其次/最后"
4. 禁用书面词："本文""论述""阐明""深刻"
5. 结尾强引导：抛问题 / 抖争议点 / 留悬念
   ❌ 禁用"记得点赞关注""下期更精彩"

{CAMERA_VOCAB}

【钩子要求】
{HOOK_FORMULAS}

【输出要求】
- 生成{platform_config['shot_count']}个左右的分镜头
- 每个镜头包含：编号、时长、画面描述、台词、场景建议、运镜建议
- 镜头时长总和 ≈ {platform_config['target_duration']}
- 禁止使用"#"符号
- 格式工整

{FEW_SHOT_SCRIPT}

【输出格式】
标题：xxx

钩子（2-3个备选）：
1. xxx
2. xxx

分镜头脚本：
镜头1 [时长：x:xx]
画面：xxx
台词：xxx
场景建议：xxx
运镜建议：xxx

镜头2 [时长：x:xx]
画面：xxx
台词：xxx
场景建议：xxx
运镜建议：xxx

...

行动号召：
xxx

标签：xxx, xxx
"""
        return prompt

    def _parse_ai_result(self, ai_result: str, platform: PlatformType) -> dict:
        """解析AI生成结果"""
        result = {
            "shots": [],
            "title": "",
            "hooks": [],
            "call_to_action": "",
            "tags": []
        }

        def _flush(shot):
            """补齐 Shot 必需字段后压入结果"""
            if not shot or not shot.get("dialogue"):
                return
            shot.setdefault("duration", "0:00-0:00")
            shot.setdefault("visual_description", "")
            result["shots"].append(shot)

        lines = ai_result.split("\n")
        current_section = None
        current_shot = None

        for line in lines:
            line = line.strip()
            if not line:
                continue

            # 移除#号
            line = line.replace("#", "").strip()

            if line.startswith("标题："):
                result["title"] = line.replace("标题：", "").strip()
            elif line.startswith("钩子"):
                # 进入钩子段，但当前行（可能是 "钩子（2-3个备选）："）本身不当 hook
                current_section = "hooks"
            elif line.startswith("分镜头脚本"):
                # 进入分镜头段，先保存上一镜头
                _flush(current_shot)
                current_shot = None
                current_section = "shots"
            elif line.startswith("行动号召"):
                # 收尾上一镜头
                _flush(current_shot)
                current_shot = None
                current_section = "cta"
                result["call_to_action"] = line.replace("行动号召：", "").strip()
            elif line.startswith("标签"):
                tags_line = line.replace("标签：", "").strip()
                # 兼容中英逗号
                seps = "，" if "，" in tags_line else ","
                result["tags"] = [t.strip() for t in tags_line.split(seps) if t.strip()]
            elif current_section == "hooks":
                hook = line
                if hook.startswith(("1.", "2.", "3.")):
                    hook = hook.split(".", 1)[1].strip()
                result["hooks"].append(hook)
            elif current_section == "shots":
                # 解析镜头
                if line.startswith("镜头"):
                    # 新镜头开始
                    _flush(current_shot)
                    # shot_number 只取"镜头"后到第一个非数字字符之间的数字
                    head = line[len("镜头"):]
                    num_str = ""
                    for c in head:
                        if c.isdigit():
                            num_str += c
                        else:
                            break
                    shot_num = int(num_str) if num_str else 1
                    current_shot = {"shot_number": shot_num}
                    # 兼容内联格式 "镜头1 [时长：0:00-0:08]"
                    if "[" in line and "时长" in line:
                        try:
                            inline = line.split("[", 1)[1].rstrip("]")
                            if "时长" in inline:
                                current_shot["duration"] = inline.split("时长：", 1)[-1].strip().rstrip("]")
                        except Exception:
                            pass
                elif line.startswith("时长："):
                    duration = line.split("时长：", 1)[1].strip()
                    if current_shot:
                        current_shot["duration"] = duration
                elif line.startswith("画面："):
                    desc = line.split("画面：", 1)[1].strip()
                    if current_shot:
                        current_shot["visual_description"] = desc
                elif line.startswith("台词："):
                    dialogue = line.split("台词：", 1)[1].strip()
                    if current_shot:
                        current_shot["dialogue"] = dialogue
                elif line.startswith("场景建议："):
                    scene = line.split("场景建议：", 1)[1].strip()
                    if current_shot:
                        current_shot["scene_suggestion"] = scene
                elif line.startswith("运镜建议："):
                    camera = line.split("运镜建议：", 1)[1].strip()
                    if current_shot:
                        current_shot["camera_movement"] = camera

        # 添加最后一个镜头
        _flush(current_shot)

        # 如果解析失败，使用mock数据
        if not result["shots"]:
            result["shots"] = []
            result["title"] = "拍摄脚本"

        return result

    def _mock_generate(self, request: ShootScriptRequest, platform_config: dict) -> tuple:
        """Mock生成（用于开发测试）"""
        # 根据平台生成不同的镜头
        if request.platform == PlatformType.DOUYIN:
            shots = [
                Shot(
                    shot_number=1,
                    duration="0:00-0:08",
                    visual_description="人物正面特写，表情兴奋",
                    dialogue="今天要聊个超级重要的东西！",
                    scene_suggestion="使用纯色背景或简洁场景",
                    camera_movement="轻微推进"
                ),
                Shot(
                    shot_number=2,
                    duration="0:08-0:18",
                    visual_description="人物中景，手势丰富",
                    dialogue="很多人都问我，这个问题到底怎么解决？",
                    scene_suggestion="保持良好光线",
                    camera_movement="固定镜头"
                ),
                Shot(
                    shot_number=3,
                    duration="0:18-0:30",
                    visual_description="人物近景，认真讲解",
                    dialogue="其实核心就三点，听完你就明白了。",
                    scene_suggestion="可以加一些字幕效果",
                    camera_movement="稳定拍摄"
                ),
                Shot(
                    shot_number=4,
                    duration="0:30-0:45",
                    visual_description="人物全身，示范动作",
                    dialogue="第一点，关注细节。第二点，持续练习。第三点，保持耐心。",
                    scene_suggestion="适当留白展示动作",
                    camera_movement="跟随人物动作"
                ),
                Shot(
                    shot_number=5,
                    duration="0:45-0:60",
                    visual_description="人物特写，微笑结尾",
                    dialogue="点个赞，下期分享更多干货！",
                    scene_suggestion="可以加点赞动画效果",
                    camera_movement="轻微后拉"
                )
            ]
            return (
                shots,
                f"60秒{request.topic}快速讲解",
                [f"关于{request.topic}的秘密是什么？",
                  f"{request.topic}，90%的人都不知道！"],
                "点赞关注，下期更精彩！",
                [request.topic, "干货分享", "短视频"]
            )

        elif request.platform == PlatformType.XIAOHONGSHU:
            shots = [
                Shot(
                    shot_number=1,
                    duration="0:00-0:20",
                    visual_description="场景全景，人物入场",
                    dialogue="大家好，今天来深度聊聊{request.topic}这个话题。",
                    scene_suggestion="温馨的居家或工作室环境",
                    camera_movement="缓慢摇镜"
                ),
                Shot(
                    shot_number=2,
                    duration="0:20-0:50",
                    visual_description="人物中景，表情自然",
                    dialogue="首先，我想问大家一个问题，你们平时是怎么应对的？",
                    scene_suggestion="可以准备一些道具",
                    camera_movement="固定镜头"
                ),
                Shot(
                    shot_number=3,
                    duration="0:50-1:20",
                    visual_description="人物近景，手势配合",
                    dialogue="其实{request.topic}的关键在于理解本质，而不是盲目跟风。",
                    scene_suggestion="适当添加文字说明",
                    camera_movement="轻微推拉"
                ),
                Shot(
                    shot_number=4,
                    duration="1:20-1:50",
                    visual_description="人物特写，认真讲解",
                    dialogue="我总结了三个实用方法，每个都很简单，但效果很好。",
                    scene_suggestion="突出重点内容",
                    camera_movement="稳定拍摄"
                ),
                Shot(
                    shot_number=5,
                    duration="1:50-2:20",
                    visual_description="场景细节，展示物品",
                    dialogue="方法一，建立正确的认知框架。方法二，培养持续的学习习惯。",
                    scene_suggestion="镜头对准关键物品",
                    camera_movement="跟随焦点"
                ),
                Shot(
                    shot_number=6,
                    duration="2:20-2:50",
                    visual_description="人物中景，继续讲解",
                    dialogue="方法三，找到适合自己的实践方式。这三个方法我都亲自验证过，确实有效。",
                    scene_suggestion="保持人物在画面中心",
                    camera_movement="平移镜头"
                ),
                Shot(
                    shot_number=7,
                    duration="2:50-3:10",
                    visual_description="人物近景，总结要点",
                    dialogue="总结一下，{request.topic}不是什么神秘的东西，只要方法对，谁都可以掌握。",
                    scene_suggestion="可以添加总结字幕",
                    camera_movement="固定镜头"
                ),
                Shot(
                    shot_number=8,
                    duration="3:10-3:30",
                    visual_description="人物特写，微笑结尾",
                    dialogue="如果觉得有用，收藏起来慢慢看，记得点赞关注哦！",
                    scene_suggestion="温馨的结尾氛围",
                    camera_movement="轻微后拉"
                )
            ]
            return (
                shots,
                f"3分钟深度解读{request.topic}",
                [f"关于{request.topic}的那些事",
                  f"{request.topic}，一篇讲明白"],
                "收藏关注，下次不迷路！",
                [request.topic, "干货分享", "小红书"]
            )

        else:  # BILIBILI
            shots = [
                Shot(
                    shot_number=1,
                    duration="0:00-0:45",
                    visual_description="片头，标题画面",
                    dialogue="大家好，今天我们来深度探讨{request.topic}这个话题。",
                    scene_suggestion="专业的片头设计",
                    camera_movement="淡入效果"
                ),
                Shot(
                    shot_number=2,
                    duration="0:45-1:30",
                    visual_description="人物中景，背景信息",
                    dialogue="在开始之前，我想先说明一下，这个话题涉及的几个核心概念，希望大家能耐心看完。",
                    scene_suggestion="整洁的桌面环境",
                    camera_movement="稳定固定"
                ),
                Shot(
                    shot_number=3,
                    duration="1:30-2:15",
                    visual_description="人物近景，讲解第一部分",
                    dialogue="第一部分，{request.topic}的基本原理和发展历程。这个部分很重要，它是理解后续内容的基础。",
                    scene_suggestion="可以添加关键词字幕",
                    camera_movement="轻微推进"
                ),
                Shot(
                    shot_number=4,
                    duration="2:15-3:00",
                    visual_description="PPT/图表展示",
                    dialogue="大家看这张图，可以看到{request.topic}的核心结构...",
                    scene_suggestion="清晰的图表展示",
                    camera_movement="固定镜头"
                ),
                Shot(
                    shot_number=5,
                    duration="3:00-3:45",
                    visual_description="人物中景，案例讲解",
                    dialogue="这里我举个具体的例子，帮助大家更好地理解。比如说...",
                    scene_suggestion="准备案例素材",
                    camera_movement="跟随讲解节奏"
                ),
                Shot(
                    shot_number=6,
                    duration="3:45-4:30",
                    visual_description="人物近景，深入分析",
                    dialogue="通过这个案例，我们可以看出几个关键点。第一点，...第二点，...第三点，...",
                    scene_suggestion="突出重点内容",
                    camera_movement="稳定拍摄"
                ),
                Shot(
                    shot_number=7,
                    duration="4:30-5:15",
                    visual_description="多画面分屏",
                    dialogue="这里我们把几个相关概念放在一起对比，大家可以更清楚地看到它们之间的区别。",
                    scene_suggestion="清晰的分屏效果",
                    camera_movement="平移过渡"
                ),
                Shot(
                    shot_number=8,
                    duration="5:15-6:00",
                    visual_description="人物中景，实践方法",
                    dialogue="接下来，我想分享几个实用的方法。这些方法我都亲自验证过，确实有效。",
                    scene_suggestion="准备演示素材",
                    camera_movement="跟随动作"
                ),
                Shot(
                    shot_number=9,
                    duration="6:00-6:45",
                    visual_description="操作演示特写",
                    dialogue="方法一，具体操作步骤是...",
                    scene_suggestion="特写展示操作",
                    camera_movement="稳定跟随"
                ),
                Shot(
                    shot_number=10,
                    duration="6:45-7:30",
                    visual_description="人物中景，继续讲解",
                    dialogue="方法二，这个方法的关键在于...",
                    scene_suggestion="保持画面稳定",
                    camera_movement="平移镜头"
                ),
                Shot(
                    shot_number=11,
                    duration="7:30-8:15",
                    visual_description="综合案例展示",
                    dialogue="掌握了这些方法后，我们可以看看实际应用的效果。比如在...场景下...",
                    scene_suggestion="准备案例视频",
                    camera_movement="画面切换"
                ),
                Shot(
                    shot_number=12,
                    duration="8:15-9:00",
                    visual_description="数据对比分析",
                    dialogue="从数据上看，使用这些方法后，效率提升了约40%，这个结果是很显著的。",
                    scene_suggestion="清晰的数据展示",
                    camera_movement="固定镜头"
                ),
                Shot(
                    shot_number=13,
                    duration="9:00-9:45",
                    visual_description="人物近景，总结要点",
                    dialogue="总结一下，{request.topic}的核心就是这三点：第一，...第二，...第三，...",
                    scene_suggestion="添加总结字幕",
                    camera_movement="稳定拍摄"
                ),
                Shot(
                    shot_number=14,
                    duration="9:45-10:15",
                    visual_description="人物中景，延伸讨论",
                    dialogue="除了这些基础内容，还有一些进阶技巧值得了解。比如...",
                    scene_suggestion="保持自然节奏",
                    camera_movement="轻微推进"
                ),
                Shot(
                    shot_number=15,
                    duration="10:15-10:30",
                    visual_description="人物特写，片尾",
                    dialogue="好了，今天的分享就到这里。如果觉得有用，记得三连支持，下期更精彩！",
                    scene_suggestion="专业的片尾设计",
                    camera_movement="淡出效果"
                )
            ]
            return (
                shots,
                f"5-10分钟{request.topic}深度分析",
                [f"关于{request.topic}的完整解析",
                  f"{request.topic}，从入门到精通"],
                "三连支持，关注获取更多干货！",
                [request.topic, "干货分享", "B站"]
            )

    def _calculate_duration(self, shots: List[Shot]) -> str:
        """按台词字数估算朗读时长（中文口播约 4.5 字/秒），不再按镜头数拍脑袋"""
        total_chars = sum(len(s.dialogue or "") for s in shots)
        if total_chars == 0:
            return "未知（无台词）"
        seconds = round(total_chars / 4.5)
        if seconds < 90:
            return f"约{seconds}秒"
        return f"约{seconds // 60}分{seconds % 60}秒"

    def _persist(self, result: ShootScriptResponse, db, user_id: int, hot_topic: dict = None):
        """把生成结果落库（替代旧内存 dict，重启不丢）"""
        from backend.repository.shoot_script_repo import ShootScriptRepository
        repo = ShootScriptRepository(db)
        repo.create(
            script_id=result.id,
            user_id=user_id,
            topic=result.topic,
            title=result.title,
            hooks=[h for h in (result.hooks or [])],
            shots=[s.model_dump() for s in (result.shots or [])],
            call_to_action=result.call_to_action,
            tags=result.tags,
            platform=result.platform.value if hasattr(result.platform, "value") else result.platform,
            style=result.style.value if hasattr(result.style, "value") else result.style,
            persona=result.persona,
            estimated_duration=result.estimated_duration,
            hot_topic_id=(hot_topic or {}).get("hot_topic_id"),
            hot_topic_title=(hot_topic or {}).get("hot_topic_title"),
            hot_topic_source=(hot_topic or {}).get("hot_topic_source"),
        )

    def get_script(self, script_id: str, db=None, user_id: int = None) -> Optional[ShootScriptResponse]:
        """获取脚本（DB 唯一数据源；传 user_id 时校验归属）"""
        if db is None:
            return None
        from backend.repository.shoot_script_repo import ShootScriptRepository
        repo = ShootScriptRepository(db)
        row = repo.get_owned(script_id, user_id) if user_id is not None else repo.get_by_script_id(script_id)
        if not row:
            return None
        from backend.models.domain.shoot_script import PlatformType, ScriptStyle
        return ShootScriptResponse(
            id=row.script_id,
            topic=row.topic,
            platform=PlatformType(row.platform),
            style=ScriptStyle(row.style),
            persona=row.persona,
            shots=[Shot(**s) for s in (row.shots or [])],
            title=row.title or "",
            hooks=row.hooks or [],
            call_to_action=row.call_to_action or "",
            tags=row.tags or [],
            estimated_duration=row.estimated_duration or "",
            created_at=row.created_at,
        )


# 全局实例
shoot_script_service = ShootScriptService()
