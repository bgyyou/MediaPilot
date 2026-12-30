#!/usr/bin/env python3
"""H-02: Empirical Gemini KV-Cache probe (implicit vs explicit cachedContents).

Reads GEMINI_DIRECTOR_API_KEY in memory from ~/.mediapilot/.env (or env var).
Never prints, logs, or stores any credential value.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

API_BASE = "https://generativelanguage.googleapis.com/v1beta"
MODELS = ("gemini-3-flash-preview", "gemini-3.5-flash-lite")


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
    raise RuntimeError(f"Missing {var_name} in environment or ~/.mediapilot/.env")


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
        raw = e.read().decode("utf-8", errors="replace")
        ms = round((time.perf_counter() - t0) * 1000, 1)
        safe = raw.replace(api_key, "[REDACTED]")
        try:
            parsed = json.loads(safe)
        except Exception:
            parsed = {"raw_error": safe[:400]}
        return e.code, parsed, ms
    except Exception as e:
        ms = round((time.perf_counter() - t0) * 1000, 1)
        return -1, {"error": f"{type(e).__name__}: {str(e).replace(api_key, '[REDACTED]')}"}, ms


def build_pilot_soul_prefix(target_tier: str) -> str:
    """Deterministic frozen PILOT_SOUL + tool rules prefix (~2.2K or ~6.5K tokens)."""
    base_block = (
        "【MediaPilot Director Soul — Frozen Prefix v2.0】\n"
        "你是 MediaPilot 的首席短视频总导演（Director），服务 B2B / FDE 垂直行业老板IP。"
        "你必须严格遵守以下铁律：\n"
        "1. 美学纪律：A24 极简档案美学，黑曜石 #0A0A09、档案象牙 #F4F1EA、REC 朱砂红 #D9381E 占比小于2%，禁止霓虹渐变和 emoji。\n"
        "2. 爆款结构：前3秒必须用反常识或算账钩子击中老板真实痛点，禁止堆砌参数、禁止空泛行业鸡汤。\n"
        "3. 事实边界：绝不编造虚构数据、客户证言或 ROI 承诺，严格遵守《广告法》与平台合规红线（禁用全国第一、100%有效、加我微信、稳赚不赔）。\n"
        "4. 改稿爆炸半径：区分 LOCAL_MICRO（单镜微调，免确认）、SHOT_REBUILD（重做单镜素材/代码，需确认）、EPISODE_REWRITE（重写整片主线，需确认）。\n"
        "5. 弹药库检索纪律：检索 viral_script、boss_quote、sku_ledger、redline_negative、visual_dna 时必须物理隔离 workspace，并且返回 Parent 100% 未截断全文。\n"
        "6. 声音与响度纪律：每镜口播必须保留自然停顿和中英专名读音准确（AI Agent, ROI, HyperFrames, SaaS），成片统一经过压缩限幅 + 2-pass loudnorm 至 -14.0 +/- 0.5 LUFS。\n"
        "7. 画面与字幕安全区：9:16 1080x1920 30fps，字幕严格落在 x∈[80,940], y∈[140,1540] 安全区内。\n"
        "8. 输出契约：当用户给出简短反馈时，先结合 active_stage、focused_shot_id、playback_sec、selected_text 定位目标镜头，再给出简洁可执行导演意见（不超过60字）。\n"
    )
    repeats = 6 if target_tier == "2k" else 22
    sections = []
    for i in range(1, repeats + 1):
        sections.append(f"## 导演手册附录 #{i:02d}\n{base_block}")
        sections.append(
            f"附录 #{i:02d} 案例约束：当处理行业 #{i:02d}（涵盖精密五金、医疗美容、跨境海运、服装打样、批发档口、餐饮连锁、汽配模具）"
            "的老板口播脚本时，务必从订单损耗、人工对账差错、报价响应时长、复购流失率四个经营账本切入，用具体动作替代抽象形容词。\n"
        )
    return "\n".join(sections)


STATIC_TOOLS = [
    {
        "functionDeclarations": [
            {
                "name": "load_specialist_skill",
                "description": "Lazy-load a domain specialist Skill markdown payload into the tail of the conversation without mutating the frozen prefix.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "skill_name": {"type": "STRING", "description": "Specialist skill identifier."},
                        "stage": {"type": "STRING", "description": "Active production stage."},
                    },
                    "required": ["skill_name"],
                },
            },
            {
                "name": "query_ammo_parent",
                "description": "Query isolated LightRAG workspace and return untruncated parent documents.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "workspace": {"type": "STRING"},
                        "query": {"type": "STRING"},
                        "top_k": {"type": "INTEGER"},
                    },
                    "required": ["workspace", "query"],
                },
            },
            {
                "name": "patch_shot_capsule",
                "description": "Update a single shot capsule respecting blast_radius rules.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "shot_id": {"type": "STRING"},
                        "blast_radius": {"type": "STRING"},
                        "spoken_text": {"type": "STRING"},
                    },
                    "required": ["shot_id", "blast_radius"],
                },
            },
        ]
    }
]

EXPERT_SKILL_PAYLOAD = (
    "[SKILL LOADED: viral_hook_calculator v1.0]\n"
    "钩子公式：『你以为亏在X，其实每个月多花在Y』。\n"
    "算账三要素：(1) 老板每天重复动作耗时; (2) 返工/漏单平均金额; (3) AI Agent 替代后的首周回本口径。\n"
    "禁止：空喊降本增效、禁止绝对化用语、禁止超过28个字的第一句。"
)


def run_implicit_multiturn(model: str, api_key: str, tier: str) -> dict[str, Any]:
    prefix = build_pilot_soul_prefix(tier)
    system_instruction = {"parts": [{"text": prefix}]}
    history: list[dict[str, Any]] = []

    turns_prompts = [
        "第1轮：我们做一条面向五金厂老板的短视频，痛点是非标报价太慢。请只用一句话给出钩子方向。",
        "第2轮：需要加载钩子专家 Skill 吗？请简短回答并准备接收工具结果。",
        # Tail injection as functionCall + functionResponse (without touching system_instruction or tools!)
        "第3轮：基于刚加载的 Skill，改写 shot_01 前3秒算账钩子（不超过28字）。",
        "第4轮：如果我要把 shot_02 换成真人录屏演示 AI Agent 报价，爆炸半径属于哪一档？一句话回答。",
        "第5轮：检查前面那句钩子有没有违反广告法或平台红线，输出 PASS 或 FAIL 及原因（一句话）。",
    ]

    records: list[dict[str, Any]] = []
    for idx, user_text in enumerate(turns_prompts, start=1):
        if idx == 3:
            # Append simulated tool call + tool result at the tail (preserving frozen prefix)
            history.append(
                {
                    "role": "model",
                    "parts": [
                        {
                            "functionCall": {
                                "name": "load_specialist_skill",
                                "args": {"skill_name": "viral_hook_calculator", "stage": "script"},
                            }
                        }
                    ],
                }
            )
            history.append(
                {
                    "role": "user",
                    "parts": [
                        {
                            "functionResponse": {
                                "name": "load_specialist_skill",
                                "response": {"content": EXPERT_SKILL_PAYLOAD},
                            }
                        }
                    ],
                }
            )

        history.append({"role": "user", "parts": [{"text": user_text}]})
        payload: dict[str, Any] = {
            "systemInstruction": system_instruction,
            "tools": STATIC_TOOLS,
            "contents": history,
            "generationConfig": {"temperature": 0.2, "maxOutputTokens": 256},
        }
        # Avoid runaway thoughts consuming output budget on flash-preview
        if "3-flash-preview" in model:
            payload["generationConfig"]["thinkingConfig"] = {"thinkingBudget": 0}

        status, body, ms = api_request("POST", f"/models/{model}:generateContent", api_key, payload, timeout=60)
        usage = body.get("usageMetadata", {}) if isinstance(body, dict) else {}
        reply_text = ""
        if status == 200:
            cands = body.get("candidates", [])
            if cands:
                parts = cands[0].get("content", {}).get("parts", [])
                reply_text = " ".join(p.get("text", "") for p in parts if "text" in p).strip()
            history.append({"role": "model", "parts": [{"text": reply_text or "收到。"}]})
        else:
            err_msg = body.get("error", {}).get("message", str(body)) if isinstance(body, dict) else str(body)
            records.append({"turn": idx, "http": status, "ms": ms, "error": err_msg[:200]})
            break

        prompt_tok = usage.get("promptTokenCount", 0)
        cached_tok = usage.get("cachedContentTokenCount", 0)
        hit_ratio = round((cached_tok / prompt_tok) * 100, 1) if prompt_tok else 0.0
        records.append(
            {
                "turn": idx,
                "http": status,
                "ms": ms,
                "promptTokenCount": prompt_tok,
                "cachedContentTokenCount": cached_tok,
                "cacheHitPct": hit_ratio,
                "candidatesTokenCount": usage.get("candidatesTokenCount", 0),
                "thoughtsTokenCount": usage.get("thoughtsTokenCount", 0),
                "reply_preview": reply_text[:90],
            }
        )
        time.sleep(0.5)

    return {
        "mode": "implicit",
        "model": model,
        "prefix_tier": tier,
        "prefix_chars": len(prefix),
        "turns": records,
    }


def run_explicit_cache_probe(model: str, api_key: str, tier: str) -> dict[str, Any]:
    prefix = build_pilot_soul_prefix(tier)
    create_payload = {
        "model": f"models/{model}",
        "displayName": f"mp-helium-r2-{tier}",
        "systemInstruction": {"parts": [{"text": prefix}]},
        "tools": STATIC_TOOLS,
        "ttl": "300s",
    }
    status, body, create_ms = api_request("POST", "/cachedContents", api_key, create_payload, timeout=45)
    if status != 200:
        err_msg = body.get("error", {}).get("message", str(body)) if isinstance(body, dict) else str(body)
        return {
            "mode": "explicit",
            "model": model,
            "prefix_tier": tier,
            "prefix_chars": len(prefix),
            "create_http": status,
            "create_ms": create_ms,
            "create_error": err_msg[:300],
        }

    cache_name = body.get("name", "")
    cache_usage = body.get("usageMetadata", {})
    query_records: list[dict[str, Any]] = []
    try:
        for turn in range(1, 3):
            q_payload: dict[str, Any] = {
                "cachedContent": cache_name,
                "contents": [
                    {
                        "role": "user",
                        "parts": [
                            {
                                "text": f"显式缓存测试第{turn}轮：请用一句话概括五金厂非标报价的痛点钩子。"
                            }
                        ],
                    }
                ],
                "generationConfig": {"temperature": 0.2, "maxOutputTokens": 128},
            }
            if "3-flash-preview" in model:
                q_payload["generationConfig"]["thinkingConfig"] = {"thinkingBudget": 0}
            qs, qb, qms = api_request("POST", f"/models/{model}:generateContent", api_key, q_payload, timeout=45)
            qu = qb.get("usageMetadata", {}) if isinstance(qb, dict) else {}
            pt = qu.get("promptTokenCount", 0)
            ct = qu.get("cachedContentTokenCount", 0)
            query_records.append(
                {
                    "turn": turn,
                    "http": qs,
                    "ms": qms,
                    "promptTokenCount": pt,
                    "cachedContentTokenCount": ct,
                    "cacheHitPct": round((ct / pt) * 100, 1) if pt else 0.0,
                }
            )
    finally:
        del_status, _, _ = api_request("DELETE", f"/{cache_name}", api_key, timeout=20)

    return {
        "mode": "explicit",
        "model": model,
        "prefix_tier": tier,
        "prefix_chars": len(prefix),
        "create_http": status,
        "create_ms": create_ms,
        "totalTokenCount": cache_usage.get("totalTokenCount", 0),
        "queries": query_records,
        "delete_http": del_status,
    }


def main() -> int:
    api_key = load_api_key("GEMINI_DIRECTOR_API_KEY")
    results: dict[str, Any] = {"implicit": [], "explicit": []}

    for model in MODELS:
        for tier in ("2k", "6k"):
            results["implicit"].append(run_implicit_multiturn(model, api_key, tier))
            results["explicit"].append(run_explicit_cache_probe(model, api_key, tier))

    out_path = Path("D:/hf-v3-cache/mp-helium-r2/h02_kv_cache.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
