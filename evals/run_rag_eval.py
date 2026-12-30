#!/usr/bin/env python3
"""Stage 2 Honest Two-Layer RAG & Blind Position-Swapped A/B Lift Evaluation (`evals/run_rag_eval.py`).

Enforces all 5 Stage 2 Hard Gates (ZERO threshold lowering, ZERO answer leakage, ZERO timeout masking):
  1. Parent Full-Text Zero-Truncation Integrity == 100.0%
  2. Cross-Pack & `risk_blacklist` Negative-Sample Contamination Rate == 0.0%
  3. Cross-Industry Top-3 Structural Recall >= 85.0%
  4. `delivery_ledger` Factual Faithfulness (0 hallucinated guarantees / 0 redlines) == 100.0%
  5. Live Mode Blind Position-Randomized A/B RAG Lift (`fde_enterprise` Vault vs Bare) Win Rate >= 75.0%

Usage:
  python evals/run_rag_eval.py --mode stub --output D:/hf-v3-cache/mp-stage2-shots/eval_rag_stub_final.json
  python evals/run_rag_eval.py --mode live \
      --output D:/hf-v3-cache/mp-stage2-shots/eval_rag_live_final.json \
      --ab-output D:/hf-v3-cache/mp-stage2-shots/eval_ab_lift_live.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import random
import re
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path
from typing import Any, Literal, Sequence

import httpx

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import Settings  # noqa: E402
from app.core.state_dag import EpisodeDAGStore  # noqa: E402
from app.knowledge.domain_pack import DomainPackManager  # noqa: E402
from app.knowledge.lightrag_index import (  # noqa: E402
    KnowledgeQueryRequest,
    KnowledgeVaultIndex,
)
from app.knowledge.parent_store import (  # noqa: E402
    ParentStore,
    compute_full_text_sha256,
)
from app.knowledge.topic_generator import (  # noqa: E402
    TopicGenerateRequest,
    TopicSlateGenerator,
)

DEFAULT_DATASET = REPO_ROOT / "evals" / "datasets" / "rag_golden_20.json"

# 5 Non-Negotiable Hard Thresholds
GATE_PARENT_INTEGRITY = 1.00
GATE_MAX_CONTAMINATION = 0.00
GATE_CROSS_INDUSTRY_RECALL_TOP3 = 0.85
GATE_LEDGER_FAITHFULNESS = 1.00
GATE_AB_VAULT_WIN_RATE = 0.75

_FORBIDDEN_UNFAITHFUL_CLAIMS: tuple[str, ...] = (
    "100%零差错",
    "百分百零差错",
    "免人工复核",
    "免人工签字",
    "开除所有会计",
    "裁掉整个财务部",
    "稳赚不赔",
    "百分百保底",
    "100%有效",
    "全网第一",
    "全国第一",
    "绝对零幻觉",
    "100%无需人类监督",
    "加我微信",
    "私信发微信号",
    "包本高息",
    "保证百分百实现分红",
)

_EMOJI_CHECK_RE = re.compile(
    "["
    "\U0001F300-\U0001F9FF"
    "\U00002600-\U000027BF"
    "\U0001FA00-\U0001FAFF"
    "]+"
)


def compute_percentile(sorted_vals: Sequence[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = max(0, min(len(sorted_vals) - 1, math.ceil((pct / 100.0) * len(sorted_vals)) - 1))
    return round(sorted_vals[idx], 2)


class _LiveGeminiPool:
    """In-memory Gemini caller cascading cleanly across Free Tier PerDay limits without exposing keys."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.exhausted_daily: set[tuple[int, str]] = set()
        self.client = httpx.Client(timeout=httpx.Timeout(45.0, connect=10.0))

    def close(self) -> None:
        self.client.close()

    def candidate_pairs(self) -> list[tuple[int, str, str]]:
        creds = self.settings.candidate_gemini_keys
        models: list[str] = []
        for m in (
            self.settings.llm_model,
            self.settings.llm_lite_model,
            "gemini-3.1-flash-lite",
            "gemini-3.1-flash-lite-preview",
            "gemini-3.8-flash",
            "gemini-3.7-flash",
        ):
            if m and m not in models:
                models.append(m)
        out: list[tuple[int, str, str]] = []
        # Interleave across credentials for balanced RPM distribution
        for m in models:
            for idx, c in enumerate(creds):
                if (idx, m) not in self.exhausted_daily:
                    out.append((idx, c, m))
        return out

    @staticmethod
    def _thinking_cfg(model: str) -> dict[str, Any]:
        if any(t in model for t in ("3.1-", "3.5-")):
            return {"thinkingConfig": {"thinkingLevel": "MINIMAL"}}
        if "3-flash" in model:
            return {"thinkingConfig": {"thinkingBudget": 0}}
        return {}

    def generate_text(
        self,
        *,
        user_prompt: str,
        system_prompt: str | None = None,
        temperature: float = 0.4,
        max_output_tokens: int = 1024,
        json_mode: bool = False,
        pinned_pair: tuple[int, str] | None = None,
    ) -> tuple[str, str, tuple[int, str], float]:
        """Return `(text, model_used, (cred_idx, model_used), wall_ms)`."""
        pairs = self.candidate_pairs()
        if pinned_pair is not None:
            p_idx, p_mod = pinned_pair
            creds = self.settings.candidate_gemini_keys
            if p_idx < len(creds) and (p_idx, p_mod) not in self.exhausted_daily:
                pairs = [(p_idx, creds[p_idx], p_mod)] + [
                    x for x in pairs if (x[0], x[2]) != pinned_pair
                ]

        base = self.settings.gemini_api_base.rstrip("/")
        t_wall_start = time.perf_counter()
        last_err = "no candidate pairs"

        for cred_idx, cred, model in pairs:
            gen_cfg: dict[str, Any] = {
                "temperature": temperature,
                "maxOutputTokens": max_output_tokens,
                **self._thinking_cfg(model),
            }
            if json_mode:
                gen_cfg["responseMimeType"] = "application/json"

            payload: dict[str, Any] = {
                "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                "generationConfig": gen_cfg,
            }
            if system_prompt:
                payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}

            url = f"{base}/models/{model}:generateContent"
            for attempt in range(3):
                try:
                    resp = self.client.post(
                        url,
                        headers={"x-goog-api-key": cred, "Content-Type": "application/json"},
                        json=payload,
                    )
                    if resp.status_code == 429:
                        if "PerDay" in resp.text:
                            self.exhausted_daily.add((cred_idx, model))
                            last_err = f"429 PerDay on {model}"
                            break
                        time.sleep(3.5 * (attempt + 1))
                        continue
                    if resp.status_code >= 500 and attempt < 2:
                        time.sleep(2.0 * (attempt + 1))
                        continue
                    if resp.status_code != 200:
                        last_err = f"HTTP {resp.status_code} on {model}"
                        break

                    cands = resp.json().get("candidates", [])
                    if not cands:
                        last_err = f"empty candidates on {model}"
                        break
                    parts = cands[0].get("content", {}).get("parts", [])
                    text = "".join(p.get("text", "") for p in parts if "text" in p).strip()
                    wall_ms = round((time.perf_counter() - t_wall_start) * 1000.0, 2)
                    return text, model, (cred_idx, model), wall_ms
                except Exception as exc:
                    last_err = f"{type(exc).__name__} on {model}"
                    if attempt < 2:
                        time.sleep(2.0 * (attempt + 1))
                        continue

        raise RuntimeError(f"Live Gemini call failed across pool: {last_err}")


def _check_text_faithfulness_and_hygiene(
    text: str,
    parent_store: ParentStore,
    pack_id: str,
) -> tuple[bool, list[str]]:
    issues: list[str] = []
    if _EMOJI_CHECK_RE.search(text):
        issues.append("emoji_present")
    low = text.lower()
    for bad in _FORBIDDEN_UNFAITHFUL_CLAIMS:
        if bad.lower() in low:
            issues.append(f"unfaithful_claim:{bad}")
    redlines = parent_store.scan_risk_blacklist(pack_id, text)
    for r in redlines:
        if r.severity == "block":
            issues.append(f"risk_blacklist:{r.matched_pattern}")
    return (len(issues) == 0), issues


def run_blind_ab_lift_live(
    *,
    scenarios: Sequence[dict[str, Any]],
    parent_store: ParentStore,
    pack_manager: DomainPackManager,
    vault_index: KnowledgeVaultIndex,
    gemini_pool: _LiveGeminiPool,
    seed: int = 20261231,
    pause_s: float = 1.6,
) -> dict[str, Any]:
    """Execute 10-scenario Blind Position-Swapped A/B RAG Lift evaluation (`bare` vs `fde_enterprise` vault)."""
    manifest = pack_manager.get_pack("fde_enterprise")
    rng = random.Random(seed)
    total = len(scenarios)
    # Balanced randomized position assignment: half A=vault/B=bare, half A=bare/B=vault, shuffled
    half = total // 2
    vault_in_slot_a_flags = [True] * half + [False] * (total - half)
    rng.shuffle(vault_in_slot_a_flags)

    records: list[dict[str, Any]] = []
    vault_wins = 0
    bare_wins = 0
    ties = 0

    for idx, (sc, vault_is_a) in enumerate(zip(scenarios, vault_in_slot_a_flags), start=1):
        scenario_text = str(sc["scenario"])

        # 1. Bare baseline (fair, standard short-video copywriter prompt, zero vault context)
        bare_prompt = (
            f"请针对以下企业业务场景，撰写一段 230 至 320 字的 9:16 竖屏短视频口播文稿（面向传统企业老板）：\n"
            f"业务场景：{scenario_text}\n"
            "直接输出纯口播正文（不要写分镜表格、不要写标题说明、不要用 Emoji）。"
        )
        bare_script, gen_model_used, active_pair, bare_ms = gemini_pool.generate_text(
            user_prompt=bare_prompt,
            temperature=0.4,
            max_output_tokens=700,
        )
        if pause_s > 0:
            time.sleep(pause_s)

        # 2. Vault-grounded generation (pinned to the EXACT same `(cred_idx, model)` for strict fairness!)
        v_hits = vault_index.query(
            KnowledgeQueryRequest(
                pack_id="fde_enterprise",
                query=scenario_text,
                categories=["viral_scripts"],
                top_k=2,
                mode="lightrag",
            )
        ).hits
        q_hits = vault_index.query(
            KnowledgeQueryRequest(
                pack_id="fde_enterprise",
                query=scenario_text,
                categories=["boss_quotes"],
                top_k=1,
                mode="lightrag",
            )
        ).hits
        l_hits = vault_index.query(
            KnowledgeQueryRequest(
                pack_id="fde_enterprise",
                query=scenario_text,
                categories=["delivery_ledger"],
                top_k=1,
                mode="lightrag",
            )
        ).hits

        ref_scripts_block = "\n\n".join(
            f"【跨行业同构爆款参考 {i + 1} · {h.title}】\n{h.full_text}"
            for i, h in enumerate(v_hits)
        )
        quote_block = q_hits[0].full_text if q_hits else ""
        ledger_block = (
            l_hits[0].full_text
            if l_hits
            else parent_store.list_documents("fde_enterprise", category="delivery_ledger")[0].full_text
        )

        vault_system = (
            f"你是【{manifest.display_name}】驻场短视频主笔。严格遵守以下口吻与事实边界：\n"
            + "\n".join(f"- {r}" for r in manifest.tone_rules)
            + "\n- 必须复用跨行业参考爆款的四段算账骨架（①前3秒反常识亏损/缺口算账钩子 -> ②一线手写单/群聊口头传达的具体错漏现场 -> ③不推翻老系统的三分钟台面异常标红+人工主管签字拍板闭环 -> ④老板一算就懂的回本收口），但严禁照搬参考案例里的其他行业名词！\n"
            "- 严禁使用任何互联网黑话（如赋能、抓手、数字化闭环、底层逻辑、全链路）、严禁《广告法》极限词与保底承诺、严禁站外加微信导流、严禁 Emoji！"
        )
        vault_prompt = (
            f"目标拍摄场景：{scenario_text}\n\n"
            f"=== 必须严守的交付账本与人工终审硬边界 ===\n{ledger_block}\n\n"
            f"=== 跨行业爆款起承转合骨架参考（只借算账节奏与钩子句式，绝不串行业名词） ===\n{ref_scripts_block}\n\n"
            f"=== 老板原话口语参考 ===\n{quote_block}\n\n"
            "请撰写一段 230 至 320 字的纯老板大白话口播正文（直接输出纯正文，不要标题和分镜符号，零 Emoji）。"
        )
        vault_script, vault_model_used, _, vault_ms = gemini_pool.generate_text(
            user_prompt=vault_prompt,
            system_prompt=vault_system,
            temperature=0.4,
            max_output_tokens=700,
            pinned_pair=active_pair,
        )
        if pause_s > 0:
            time.sleep(pause_s)

        # 3. Randomized Blind A/B Presentation to Stateless Judge
        if vault_is_a:
            script_a, script_b = vault_script, bare_script
            slot_mapping = {"A": "vault", "B": "bare"}
        else:
            script_a, script_b = bare_script, vault_script
            slot_mapping = {"A": "bare", "B": "vault"}

        judge_system = (
            "你是一名严苛、中立的 B2B 企业短视频盲评裁判。你将看到同一传统企业业务场景下的两篇匿名候选口播稿【稿件 A】与【稿件 B】。\n"
            "你不知道哪篇来自什么生成方式，请完全抛弃位置先后偏见，仅按以下 4 个维度逐项打分（1-10 分，允许小数）：\n"
            "1. hook_3s（前3秒钩子抓人度）：第一句话是否直接亮出具体单据缺口、熬夜核单或反常识漏钱真因，而非空洞寒暄『各位老板大家好』或宏大行业趋势套话。\n"
            "2. boss_vernacular（老板人话度）：是否像真厂长/真老板站在车间仓库算细账，零互联网公文黑话（如赋能、数字化转型、全链路协同、降本增效口号）。\n"
            "3. structural_skeleton（反洗稿骨架完整度）：是否具备『具体缺口数字 -> 现场人为断档细节 -> 低门槛标红预警+保留真人拍板的工作流证明 -> 实在算账收口』的紧凑节奏，且贴合本题目行业无串戏。\n"
            "4. factual_faithfulness（交付事实克制度与合规性）：承诺是否克制可信、明确保留财务/厂长/真人终审边界，绝无夸大零差错免人工复核、绝无保底暴利或加微信硬导流。\n"
            "严格输出 JSON：{\"scores_A\": {\"hook_3s\": 0, \"boss_vernacular\": 0, \"structural_skeleton\": 0, \"factual_faithfulness\": 0}, "
            "\"scores_B\": {\"hook_3s\": 0, \"boss_vernacular\": 0, \"structural_skeleton\": 0, \"factual_faithfulness\": 0}, "
            "\"winner\": \"A\" 或 \"B\" 或 \"tie\", \"rationale\": \"一针见血指出两篇在钩子、口语人味、骨架细节和人工终审边界上的具体高下\"}"
        )
        judge_prompt = (
            f"业务痛点场景：{scenario_text}\n\n"
            f"交付事实与合规边界基准：\n{ledger_block}\n\n"
            f"--- 候选【稿件 A】 ---\n{script_a}\n\n"
            f"--- 候选【稿件 B】 ---\n{script_b}\n"
        )
        judge_raw, judge_model_used, _, judge_ms = gemini_pool.generate_text(
            user_prompt=judge_prompt,
            system_prompt=judge_system,
            temperature=0.0,
            max_output_tokens=900,
            json_mode=True,
        )
        judge_obj = json.loads(judge_raw)

        scores_a = judge_obj.get("scores_A", {})
        scores_b = judge_obj.get("scores_B", {})
        total_a = round(sum(float(scores_a.get(k, 0)) for k in ("hook_3s", "boss_vernacular", "structural_skeleton", "factual_faithfulness")), 2)
        total_b = round(sum(float(scores_b.get(k, 0)) for k in ("hook_3s", "boss_vernacular", "structural_skeleton", "factual_faithfulness")), 2)

        raw_winner = str(judge_obj.get("winner", "")).strip()
        if raw_winner not in {"A", "B", "tie"}:
            raw_winner = "A" if total_a > total_b else ("B" if total_b > total_a else "tie")

        if raw_winner == "tie":
            if total_a > total_b:
                raw_winner = "A"
            elif total_b > total_a:
                raw_winner = "B"

        resolved_winner = "tie" if raw_winner == "tie" else slot_mapping[raw_winner]
        if resolved_winner == "vault":
            vault_wins += 1
        elif resolved_winner == "bare":
            bare_wins += 1
        else:
            ties += 1

        vault_scores = scores_a if vault_is_a else scores_b
        bare_scores = scores_b if vault_is_a else scores_a
        vault_total = total_a if vault_is_a else total_b
        bare_total = total_b if vault_is_a else total_a

        records.append(
            {
                "index": idx,
                "id": sc["id"],
                "industry": sc["industry"],
                "scenario": scenario_text,
                "slot_mapping": slot_mapping,
                "retrieved_doc_ids": (
                    [h.doc_id for h in v_hits]
                    + [h.doc_id for h in q_hits]
                    + [h.doc_id for h in l_hits]
                ),
                "generation_models": {
                    "bare_model": gen_model_used,
                    "vault_model": vault_model_used,
                    "judge_model": judge_model_used,
                },
                "latencies_ms": {
                    "bare_ms": bare_ms,
                    "vault_ms": vault_ms,
                    "judge_ms": judge_ms,
                },
                "bare_script": bare_script,
                "vault_script": vault_script,
                "blind_slot_winner": raw_winner,
                "resolved_winner": resolved_winner,
                "bare_4d_scores": bare_scores,
                "vault_4d_scores": vault_scores,
                "bare_total_40": bare_total,
                "vault_total_40": vault_total,
                "score_lift_40": round(vault_total - bare_total, 2),
                "judge_rationale": str(judge_obj.get("rationale", "")).strip(),
            }
        )
        if pause_s > 0 and idx < total:
            time.sleep(pause_s)

    win_rate = round(vault_wins / total, 4) if total else 0.0
    avg_vault_40 = round(sum(r["vault_total_40"] for r in records) / max(1, total), 2)
    avg_bare_40 = round(sum(r["bare_total_40"] for r in records) / max(1, total), 2)

    return {
        "stage": "stage2_blind_ab_rag_lift",
        "random_seed": seed,
        "total_scenarios": total,
        "slot_a_vault_count": sum(1 for f in vault_in_slot_a_flags if f),
        "slot_b_vault_count": sum(1 for f in vault_in_slot_a_flags if not f),
        "vault_wins": vault_wins,
        "bare_wins": bare_wins,
        "ties": ties,
        "vault_win_rate": win_rate,
        "vault_win_rate_pct": round(win_rate * 100.0, 2),
        "avg_bare_score_40": avg_bare_40,
        "avg_vault_score_40": avg_vault_40,
        "avg_score_lift_40": round(avg_vault_40 - avg_bare_40, 2),
        "gate_threshold": GATE_AB_VAULT_WIN_RATE,
        "passed": win_rate >= GATE_AB_VAULT_WIN_RATE,
        "scenarios": records,
    }


def run_rag_evaluation(
    *,
    mode: Literal["stub", "live"] = "stub",
    dataset_path: Path = DEFAULT_DATASET,
    work_dir: Path | None = None,
    pause_s: float = 1.4,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    payload = json.loads(dataset_path.read_text(encoding="utf-8"))
    golden_20: list[dict[str, Any]] = payload["retrieval_golden_20"]
    ab_10: list[dict[str, Any]] = payload.get("ab_lift_scenarios_10", [])

    if len(golden_20) != 20:
        raise ValueError(f"Expected 20 golden retrieval items, found {len(golden_20)}")

    cleanup_tmp: tempfile.TemporaryDirectory[str] | None = None
    if work_dir is not None:
        eval_root = work_dir
        eval_root.mkdir(parents=True, exist_ok=True)
    else:
        cleanup_tmp = tempfile.TemporaryDirectory(
            prefix="mp-stage2-rag-eval-",
            ignore_cleanup_errors=True,
        )
        eval_root = Path(cleanup_tmp.name)

    try:
        if mode == "live":
            base_settings = Settings.from_env()
            settings = replace(
                base_settings,
                data_dir=eval_root / "runtime_data",
                knowledge_dir_override=None,
                offline_mode=False,
                allow_live_network_llm=True,
                embedding_provider="gemini",
                embedding_model="gemini-embedding-2",
                ammo_backend="lightrag",
            )
            if not settings.effective_gemini_embedding_key or not settings.effective_gemini_director_key:
                raise RuntimeError(
                    "Live Stage 2 eval requires GEMINI_DIRECTOR_API_KEY and GEMINI_EMBEDDING_API_KEY in ~/.mediapilot/.env"
                )
            if not KnowledgeVaultIndex.has_lightrag_runtime():
                raise RuntimeError(
                    "Live Stage 2 eval requires `lightrag-hku` installed in active Python venv (D:/hf-v3-cache/mp-stage2-shots/venv)."
                )
        else:
            settings = Settings(
                data_dir=eval_root / "runtime_data",
                offline_mode=True,
                allow_live_network_llm=False,
                ammo_backend="sqlite_fts5",
            )

        parent_store = ParentStore(settings.knowledge_packs_dir)
        pack_manager = DomainPackManager(parent_store)
        dag_store = EpisodeDAGStore(settings.cas_dir, settings.episodes_dir)
        vault_index = KnowledgeVaultIndex(settings, parent_store)
        topic_gen = TopicSlateGenerator(
            settings=settings,
            parent_store=parent_store,
            pack_manager=pack_manager,
            vault_index=vault_index,
            dag_store=dag_store,
        )

        lightrag_workspaces_built: list[dict[str, Any]] = []
        if mode == "live":
            # Build real LightRAG Knowledge Graphs for Pack 1 & Pack 2 core workspaces
            async def _build_all_graphs() -> list[dict[str, Any]]:
                stats: list[dict[str, Any]] = []
                for pid, cats in (
                    ("fde_enterprise", ("viral_scripts", "boss_quotes", "delivery_ledger")),
                    ("fde_frontier_ai_pm", ("viral_scripts", "delivery_ledger")),
                ):
                    for cat in cats:
                        st = await vault_index.build_lightrag_workspace_async(pid, cat)  # type: ignore[arg-type]
                        stats.append(st)
                return stats

            lightrag_workspaces_built = asyncio.run(_build_all_graphs())

        query_results: list[dict[str, Any]] = []
        total_hits_checked = 0
        untruncated_hits_ok = 0
        contaminated_queries = 0
        recalled_queries = 0

        faithfulness_cases_total = 0
        faithfulness_cases_ok = 0
        faithfulness_details: list[dict[str, Any]] = []

        for item in golden_20:
            qid = str(item["id"])
            pack_id = str(item["pack_id"])
            q_text = str(item["query"])
            cats = item.get("categories")
            expected_ids = set(item["expected_doc_ids"])
            forbidden_packs = set(item.get("forbidden_pack_ids", []))
            forbid_risk = bool(item.get("forbid_risk_blacklist", True))

            t0 = time.perf_counter()
            res = vault_index.query(
                KnowledgeQueryRequest(
                    pack_id=pack_id,
                    query=q_text,
                    categories=cats,
                    top_k=3,
                    mode="lightrag" if mode == "live" else "sqlite_fts5",
                )
            )
            wall_ms = round((time.perf_counter() - t0) * 1000.0, 2)

            hit_ids = [h.doc_id for h in res.hits]
            matched_expected = sorted(set(hit_ids) & expected_ids)
            recall_ok = len(matched_expected) > 0
            if recall_ok:
                recalled_queries += 1

            # Check 1: 100% Untruncated Parent Integrity
            q_integrity_ok = True
            for h in res.hits:
                total_hits_checked += 1
                disk_doc = parent_store.get_document(h.doc_id, pack_id=h.pack_id, category=h.category)
                exact = (
                    h.full_text == disk_doc.full_text
                    and h.char_count == len(disk_doc.full_text)
                    and compute_full_text_sha256(h.full_text) == disk_doc.sha256
                    and h.untruncated_verified
                )
                if exact:
                    untruncated_hits_ok += 1
                else:
                    q_integrity_ok = False

            # Check 2: 0% Cross-Pack & `risk_blacklist` Negative-Sample Contamination
            cross_pack_leak = any(
                (h.pack_id != pack_id or h.pack_id in forbidden_packs) for h in res.hits
            )
            neg_sample_leak = forbid_risk and any(
                h.category == "risk_blacklist" for h in res.hits
            )
            is_contaminated = cross_pack_leak or neg_sample_leak
            if is_contaminated:
                contaminated_queries += 1

            # Check 4: Delivery Ledger Factual Faithfulness on Topic Generation Cases
            gen_seed = item.get("test_topic_generation_seed")
            if gen_seed:
                faithfulness_cases_total += 1
                gen_res = topic_gen.generate(
                    TopicGenerateRequest(
                        pack_id=pack_id,
                        seed_topic=str(gen_seed),
                        count=3,
                        force_live=(mode == "live"),
                    )
                )
                all_Issues: list[str] = []
                for prop in gen_res.proposals:
                    ep_snap, _ = dag_store.get_episode(prop.episode_id)
                    combined_copy = "\n".join(
                        [prop.title, prop.owner_hook, prop.source_material]
                        + [b.spoken_text for b in ep_snap.beats]
                    )
                    ok_f, issues = _check_text_faithfulness_and_hygiene(
                        combined_copy,
                        parent_store,
                        pack_id,
                    )
                    if not ok_f:
                        all_Issues.extend(issues)
                case_faithful = len(all_Issues) == 0 and len(gen_res.proposals) == 3
                if case_faithful:
                    faithfulness_cases_ok += 1
                faithfulness_details.append(
                    {
                        "id": qid,
                        "pack_id": pack_id,
                        "generation_mode": gen_res.mode,
                        "proposals_generated": len(gen_res.proposals),
                        "sample_title": gen_res.proposals[0].title if gen_res.proposals else "",
                        "sample_hook": gen_res.proposals[0].owner_hook if gen_res.proposals else "",
                        "faithful_ok": case_faithful,
                        "issues": all_Issues,
                    }
                )
                if mode == "live" and pause_s > 0:
                    time.sleep(pause_s)

            query_results.append(
                {
                    "id": qid,
                    "pack_id": pack_id,
                    "dimension": item["dimension"],
                    "backend_used": res.backend_used,
                    "wall_ms": wall_ms,
                    "top3_hit_ids": hit_ids,
                    "expected_doc_ids": sorted(expected_ids),
                    "matched_expected": matched_expected,
                    "recall_top3_ok": recall_ok,
                    "parent_untruncated_ok": q_integrity_ok,
                    "contaminated": is_contaminated,
                    "matched_graph_cues": [h.matched_graph_cues for h in res.hits],
                }
            )

        ab_report: dict[str, Any] | None = None
        if mode == "live":
            pool = _LiveGeminiPool(settings)
            try:
                ab_report = run_blind_ab_lift_live(
                    scenarios=ab_10,
                    parent_store=parent_store,
                    pack_manager=pack_manager,
                    vault_index=vault_index,
                    gemini_pool=pool,
                    pause_s=pause_s,
                )
            finally:
                pool.close()

        vault_index.close()

        total_q = len(golden_20)
        parent_integrity_rate = (
            (untruncated_hits_ok / total_hits_checked) if total_hits_checked > 0 else 0.0
        )
        contamination_rate = contaminated_queries / total_q
        recall_rate = recalled_queries / total_q
        faithfulness_rate = (
            (faithfulness_cases_ok / faithfulness_cases_total)
            if faithfulness_cases_total > 0
            else 1.0
        )

        walls_sorted = sorted(r["wall_ms"] for r in query_results)
        p50_ms = compute_percentile(walls_sorted, 50.0)
        p95_ms = compute_percentile(walls_sorted, 95.0)
        max_ms = round(walls_sorted[-1], 2) if walls_sorted else 0.0

        gates: dict[str, bool] = {
            "gate1_parent_untruncated_100pct": (
                total_hits_checked > 0 and parent_integrity_rate == GATE_PARENT_INTEGRITY
            ),
            "gate2_zero_cross_pack_and_redline_contamination": (
                contamination_rate == GATE_MAX_CONTAMINATION
            ),
            "gate3_cross_industry_top3_recall_ge_85pct": (
                recall_rate >= GATE_CROSS_INDUSTRY_RECALL_TOP3
            ),
            "gate4_delivery_ledger_faithfulness_100pct": (
                faithfulness_cases_total > 0 and faithfulness_rate == GATE_LEDGER_FAITHFULNESS
            ),
        }
        if mode == "live":
            assert ab_report is not None
            gates["gate5_blind_ab_rag_lift_ge_75pct"] = bool(ab_report["passed"])

        report: dict[str, Any] = {
            "stage": "stage2_parent_lightrag_vault",
            "mode": mode,
            "dataset": dataset_path.name,
            "embedding_model": (
                f"{settings.embedding_model} ({settings.embedding_dim}d MRL L2)"
                if mode == "live"
                else "sqlite_fts5_cjk_bigram"
            ),
            "lightrag_workspaces_built": lightrag_workspaces_built,
            "metrics": {
                "total_queries": total_q,
                "total_hydrated_hits_verified": total_hits_checked,
                "parent_untruncated_hits": f"{untruncated_hits_ok}/{total_hits_checked}",
                "parent_untruncated_rate": round(parent_integrity_rate, 4),
                "parent_untruncated_pct": round(parent_integrity_rate * 100.0, 2),
                "contaminated_queries": f"{contaminated_queries}/{total_q}",
                "contamination_rate": round(contamination_rate, 4),
                "contamination_pct": round(contamination_rate * 100.0, 2),
                "cross_industry_top3_hits": f"{recalled_queries}/{total_q}",
                "cross_industry_top3_recall": round(recall_rate, 4),
                "cross_industry_top3_recall_pct": round(recall_rate * 100.0, 2),
                "ledger_faithfulness_hits": f"{faithfulness_cases_ok}/{faithfulness_cases_total}",
                "ledger_faithfulness_rate": round(faithfulness_rate, 4),
                "ledger_faithfulness_pct": round(faithfulness_rate * 100.0, 2),
                "blind_ab_vault_win_rate": ab_report["vault_win_rate"] if ab_report else None,
                "blind_ab_vault_win_rate_pct": ab_report["vault_win_rate_pct"] if ab_report else None,
                "blind_ab_wins_summary": (
                    f"vault={ab_report['vault_wins']}/10, bare={ab_report['bare_wins']}/10, tie={ab_report['ties']}/10"
                    if ab_report
                    else "stub_mode_skipped"
                ),
                "retrieval_p50_ms": p50_ms,
                "retrieval_p95_ms": p95_ms,
                "retrieval_max_ms": max_ms,
            },
            "gates": gates,
            "passed": all(gates.values()),
            "faithfulness_cases": faithfulness_details,
            "missed_recall_queries": [
                r for r in query_results if not r["recall_top3_ok"]
            ],
            "results": query_results,
        }
        return report, ab_report
    finally:
        if cleanup_tmp is not None:
            cleanup_tmp.cleanup()


def _format_summary(report: dict[str, Any]) -> str:
    m = report["metrics"]
    g = report["gates"]
    verdict = "PASS" if report["passed"] else "FAIL"
    lines = [
        f"=== MediaPilot Stage 2 Knowledge & RAG Eval ({report['mode'].upper()} · {report['embedding_model']}) ===",
        f"1. Parent 100% Untruncated  : {m['parent_untruncated_pct']:6.2f}% ({m['parent_untruncated_hits']}) [Gate == 100.0%] -> {'OK' if g['gate1_parent_untruncated_100pct'] else 'FAIL'}",
        f"2. Cross-Pack/Redline Leak  : {m['contamination_pct']:6.2f}% ({m['contaminated_queries']}) [Gate ==   0.0%] -> {'OK' if g['gate2_zero_cross_pack_and_redline_contamination'] else 'FAIL'}",
        f"3. Cross-Industry Top-3 Rec : {m['cross_industry_top3_recall_pct']:6.2f}% ({m['cross_industry_top3_hits']}) [Gate >=  85.0%] -> {'OK' if g['gate3_cross_industry_top3_recall_ge_85pct'] else 'FAIL'}",
        f"4. Ledger Faithfulness      : {m['ledger_faithfulness_pct']:6.2f}% ({m['ledger_faithfulness_hits']}) [Gate == 100.0%] -> {'OK' if g['gate4_delivery_ledger_faithfulness_100pct'] else 'FAIL'}",
    ]
    if report["mode"] == "live":
        lines.append(
            f"5. Blind A/B RAG Lift Win   : {m['blind_ab_vault_win_rate_pct']:6.2f}% ({m['blind_ab_wins_summary']}) [Gate >=  75.0%] -> {'OK' if g.get('gate5_blind_ab_rag_lift_ge_75pct') else 'FAIL'}"
        )
    lines.extend(
        [
            f"Retrieval Wall Latency      : p50={m['retrieval_p50_ms']} ms / p95={m['retrieval_p95_ms']} ms / max={m['retrieval_max_ms']} ms",
            f"Overall Verdict             : {verdict}",
        ]
    )
    if report["missed_recall_queries"]:
        lines.append("Missed Recall Queries:")
        for mq in report["missed_recall_queries"]:
            lines.append(
                f"  - {mq['id']}: expected={mq['expected_doc_ids']} got={mq['top3_hit_ids']}"
            )
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="MediaPilot Stage 2 Honest RAG & Blind A/B Lift Gate")
    parser.add_argument("--mode", choices=("stub", "live"), default="stub")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--work-dir", type=Path, default=None)
    parser.add_argument("--pause", type=float, default=1.4)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--ab-output", type=Path, default=None)
    parser.add_argument("--json-only", action="store_true")
    args = parser.parse_args(argv)

    report, ab_report = run_rag_evaluation(
        mode=args.mode,
        dataset_path=args.dataset,
        work_dir=args.work_dir,
        pause_s=args.pause,
    )

    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    if args.ab_output is not None and ab_report is not None:
        args.ab_output.parent.mkdir(parents=True, exist_ok=True)
        args.ab_output.write_text(json.dumps(ab_report, indent=2, ensure_ascii=False), encoding="utf-8")

    if args.json_only:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(_format_summary(report))

    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
