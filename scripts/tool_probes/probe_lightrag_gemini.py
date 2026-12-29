#!/usr/bin/env python3
"""H-03: Untruncated Parent Store + LightRAG + real Gemini Embedding recall probe.

Run with the isolated venv Python (e.g. D:/hf-v3-cache/mp-helium-r2/venv/Scripts/python.exe).
Reads GEMINI_EMBEDDING_API_KEY and GEMINI_DIRECTOR_API_KEY in memory from ~/.mediapilot/.env.
Never prints, logs, or stores any credential value.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import numpy as np

API_BASE = "https://generativelanguage.googleapis.com/v1beta"
LLM_MODEL = "gemini-3.5-flash-lite"

# 5 complete Chinese FDE boss-facing viral scripts (350-500 chars each) across 5 industries.
VIRAL_SCRIPTS: list[dict[str, str]] = [
    {
        "doc_id": "viral_001_hardware_quote",
        "industry": "五金制造",
        "title": "非标报价慢3天？五金厂老板一算账惊呆了",
        "text": (
            "你以为五金厂丢单是因为单价贵了五毛？其实每天有三成询盘，死在报价员翻Excel那三个小时里。"
            "东莞一家做CNC精密零件的老厂，以前老师傅看CAD图纸算电镀损耗、刀具折旧、表面处理费，一天最多报十二单。"
            "客户下午问价，你隔天上午才回，对面早签完合同了。更要命的是新人算错毛利率，一单干完倒贴运费。"
            "我们帮他们接了一套AI报价员，把过去三年两万条工时单和材料阶梯价灌进规则库。"
            "现在老板在微信群丢张图纸，三十秒吐出高、中、低三档报价，把电镀损耗和排产档期一起算死。"
            "别再喊降本增效了，算账就看一件事：少漏两单加急件，第一周就把系统钱挣回来。"
        ),
    },
    {
        "doc_id": "viral_002_medical_clinic",
        "industry": "医美诊所",
        "title": "医美诊所复购率跌破20%，病根在前台微信",
        "text": (
            "医美老板砸十万投流买来的客资，为什么超过一半连第二次面诊都没来？"
            "不是医生技术不行，是你前台每天晚上八点以后没人回消息，客户冷掉只需要二十分钟。"
            "一家开了八年的轻医美诊所，三个咨询师每天盯六台工作机，重复回答术后红肿、防晒间隔和项目禁忌，"
            "真正准备复购的高净值老客，反而因为跟进表漏记被搁置了三个月。"
            "我们没替他们换掉咨询师，只是在合规知识库里挂了一个AI回访助手，自动标记术后第3天、第7天、第30天的唤醒节点，"
            "把标准话术和老客历史项目卡直接推给真人拍板发送。"
            "老板一算账：每个月只要多挽回四个流失老客，营收直接多出八万，客服加班费还省了一半。"
        ),
    },
    {
        "doc_id": "viral_003_crossborder_logistics",
        "industry": "跨境物流",
        "title": "货代装柜对账熬到凌晨？错一笔赔掉整票利润",
        "text": (
            "做跨境海运的老板最怕什么？不是船期延误，是月底财务拿着十几份PDF提单和装箱单逐行对账。"
            "深圳一家专线货代，每周发四十个柜子，报关行、拖车队、尾程海外仓各发一套表格，字段名还全不一样。"
            "光一个体积重和材积泡比填错，一票货少收两千美金，半年累计漏收费用能买辆新车。"
            "我们直接搭了装柜对账AI Agent，让单证员把杂乱发票、微信截图和Excel账单一股脑拖进来，"
            "系统自动抽取柜号、毛重、报关费、港杂费，标红所有差异超过五十块的异常项。"
            "以前两个人核两天，现在二十分钟出复核报告。记住，老板不怕花钱买工具，怕的是利润莫名其妙漏在表格里。"
        ),
    },
    {
        "doc_id": "viral_004_wholesale_stall",
        "industry": "批发档口",
        "title": "档口老板每天算欠款头疼？熟客赊账漏收太狠了",
        "text": (
            "在广州十三行和义乌做批发的老板，年底盘点为什么总是账面赚了五十万，兜里只剩十万？"
            "一半压在尾货库存，另一半压在散落于几十个微信聊天框里的熟客赊账和口头调货单。"
            "档口早市忙得像打仗，打包小哥吼一句发十件黑色L码，老板顺手记在纸片上，回头忙忘了就成坏账。"
            "我们把语音转账单工具接进档口日常，老板对着手机说一句老王拿走米白针织衫三十件、欠款四千二，"
            "系统立刻生成电子对账单，同步扣减库存，每周五自动把逾期超过十五天的欠款清单推到老板手机。"
            "别跟档口老板讲什么数字化转型，你就问他一句话：去年有没有三万块钱因为忘催账打了水漂？"
        ),
    },
    {
        "doc_id": "viral_005_apparel_sampling",
        "industry": "服装打样",
        "title": "服装厂打样排产总撞车？老板改一次版亏三天",
        "text": (
            "服装加工厂老板最肉疼的不是面辅料涨价，是版房老师傅排产撞车，旺季一改版整条车缝线停工等料。"
            "杭州一家年产值三千万的女装供应链，同时服务十二个电商品牌，每个品牌每周都要插单改领口、换拉链。"
            "生产主管全靠白板和嗓子调度，哪款急单先裁片、哪个车位空出来、哪批辅料还没到货，根本看不清。"
            "我们做了排产插单预警AI助手，把面辅料采购单、版房进度和缝制工位拍进同一套数据看板，"
            "一旦某款改版影响交付，提前四十八小时预警老板优先调拨产能，顺便算出每小时插单成本。"
            "制造业老板不缺苦力，缺的是排产前能把损耗算明白的透明账本。"
        ),
    },
]

CROSS_INDUSTRY_QUERIES = [
    {
        "id": "q1_mfg_scheduling",
        "query": "制造业老板排产痛点怎么写前3秒算账钩子？请跨行业引用案例。",
        "expected_doc_ids": {"viral_001_hardware_quote", "viral_005_apparel_sampling"},
    },
    {
        "id": "q2_hidden_leakage",
        "query": "哪些老板看起来生意不错，但利润偷偷漏在人工表格、漏收费用或忘催账里？",
        "expected_doc_ids": {"viral_003_crossborder_logistics", "viral_004_wholesale_stall"},
    },
    {
        "id": "q3_ai_workflow_roi",
        "query": "怎么不替代老师傅或咨询师，只用 AI 助手盯规则和唤醒节点就能第一周算清回本账？",
        "expected_doc_ids": {"viral_001_hardware_quote", "viral_002_medical_clinic"},
    },
]


def load_env_var(name: str) -> str:
    val = os.environ.get(name, "").strip()
    if val:
        return val
    env_path = Path.home() / ".mediapilot" / ".env"
    if env_path.is_file():
        for raw in env_path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                if k.strip() == name:
                    return v.strip().strip('"').strip("'")
    raise RuntimeError(f"Missing {name}")


def post_json(url: str, api_key: str, payload: dict[str, Any], timeout: int = 60, retries: int = 3) -> dict[str, Any]:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    last_err: Exception | None = None
    for attempt in range(retries):
        req = urllib.request.Request(
            url,
            data=data,
            headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", errors="replace").replace(api_key, "[REDACTED]")
            if e.code in (429, 500, 502, 503, 504) and attempt + 1 < retries:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise RuntimeError(f"HTTP {e.code}: {raw[:260]}") from e
        except Exception as e:
            last_err = e
            if attempt + 1 < retries:
                time.sleep(1.5 * (attempt + 1))
                continue
    raise RuntimeError(f"Request failed: {last_err}")


def make_gemini_llm_func(api_key: str):
    async def llm_model_func(
        prompt: str,
        system_prompt: str | None = None,
        history_messages: list[dict[str, str]] | None = None,
        **kwargs: Any,
    ) -> str:
        contents: list[dict[str, Any]] = []
        for msg in history_messages or []:
            role = "model" if msg.get("role") == "assistant" else "user"
            contents.append({"role": role, "parts": [{"text": str(msg.get("content", ""))}]})
        contents.append({"role": "user", "parts": [{"text": prompt}]})
        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {"temperature": 0.1, "maxOutputTokens": 2048},
        }
        if system_prompt:
            payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}

        def _call() -> str:
            body = post_json(f"{API_BASE}/models/{LLM_MODEL}:generateContent", api_key, payload, timeout=60)
            cands = body.get("candidates", [])
            if not cands:
                return ""
            parts = cands[0].get("content", {}).get("parts", [])
            return "".join(p.get("text", "") for p in parts if "text" in p)

        return await asyncio.to_thread(_call)

    return llm_model_func


def make_gemini_embed_func(api_key: str, model: str, dim: int, latencies_ms: list[float]):
    async def embed_func(texts: list[str]) -> np.ndarray:
        def _call() -> np.ndarray:
            t0 = time.perf_counter()
            # Use batchEmbedContents for efficiency
            requests_body = [
                {
                    "model": f"models/{model}",
                    "content": {"parts": [{"text": t}]},
                    "outputDimensionality": dim,
                }
                for t in texts
            ]
            # Chunk batches <= 50
            vectors: list[list[float]] = []
            for start in range(0, len(requests_body), 50):
                chunk = requests_body[start : start + 50]
                body = post_json(
                    f"{API_BASE}/models/{model}:batchEmbedContents",
                    api_key,
                    {"requests": chunk},
                    timeout=60,
                )
                for emb in body.get("embeddings", []):
                    vectors.append(emb["values"])
            latencies_ms.append(round((time.perf_counter() - t0) * 1000, 1))
            arr = np.asarray(vectors, dtype=np.float32)
            # L2-normalize MRL truncated dimensions (critical for cosine similarity when dim < 3072)
            norms = np.linalg.norm(arr, axis=1, keepdims=True)
            norms = np.where(norms == 0, 1.0, norms)
            return arr / norms

        return await asyncio.to_thread(_call)

    return embed_func


def cosine_direct_probe(api_key: str, model: str, dim: int) -> dict[str, Any]:
    """Direct dense embedding latency & top-2 recall baseline (no graph)."""
    lat_ms: list[float] = []
    texts = [f"{d['title']}\n{d['text']}" for d in VIRAL_SCRIPTS]
    doc_reqs = [
        {"model": f"models/{model}", "content": {"parts": [{"text": t}]}, "outputDimensionality": dim}
        for t in texts
    ]
    t0 = time.perf_counter()
    doc_resp = post_json(f"{API_BASE}/models/{model}:batchEmbedContents", api_key, {"requests": doc_reqs})
    doc_ms = round((time.perf_counter() - t0) * 1000, 1)
    doc_mat = np.asarray([e["values"] for e in doc_resp["embeddings"]], dtype=np.float32)
    doc_mat /= np.clip(np.linalg.norm(doc_mat, axis=1, keepdims=True), 1e-12, None)

    q_results = []
    hits_total = 0
    for q in CROSS_INDUSTRY_QUERIES:
        tq = time.perf_counter()
        q_resp = post_json(
            f"{API_BASE}/models/{model}:embedContent",
            api_key,
            {"content": {"parts": [{"text": q["query"]}]}, "outputDimensionality": dim},
        )
        qms = round((time.perf_counter() - tq) * 1000, 1)
        lat_ms.append(qms)
        qv = np.asarray(q_resp["embedding"]["values"], dtype=np.float32)
        qv /= max(float(np.linalg.norm(qv)), 1e-12)
        scores = doc_mat @ qv
        order = np.argsort(-scores)
        top2 = [VIRAL_SCRIPTS[int(i)]["doc_id"] for i in order[:2]]
        matched = sorted(set(top2) & q["expected_doc_ids"])
        # Consider query recalled if at least 1 expected doc is in top2 (also track full expected overlap)
        top3 = [VIRAL_SCRIPTS[int(i)]["doc_id"] for i in order[:3]]
        overlap_top3 = sorted(set(top3) & q["expected_doc_ids"])
        if overlap_top3:
            hits_total += 1
        q_results.append(
            {
                "id": q["id"],
                "query_ms": qms,
                "top3": [{"doc_id": VIRAL_SCRIPTS[int(i)]["doc_id"], "score": round(float(scores[int(i)]), 4)} for i in order[:3]],
                "expected_in_top2": len(matched),
                "expected_in_top3": len(overlap_top3),
                "expected_total": len(q["expected_doc_ids"]),
            }
        )
    return {
        "model": model,
        "dim": dim,
        "batch_5_docs_ms": doc_ms,
        "avg_query_embed_ms": round(sum(lat_ms) / len(lat_ms), 1),
        "queries_with_hit_top3": f"{hits_total}/{len(CROSS_INDUSTRY_QUERIES)}",
        "total_expected_recalled_top3": sum(r["expected_in_top3"] for r in q_results),
        "total_expected_possible": sum(r["expected_total"] for r in q_results),
        "details": q_results,
    }


async def run_lightrag_suite(embed_model: str, embed_dim: int, embed_key: str, llm_key: str, work_root: Path) -> dict[str, Any]:
    from lightrag import LightRAG, QueryParam
    from lightrag.utils import EmbeddingFunc

    if work_root.exists():
        shutil.rmtree(work_root)
    work_root.mkdir(parents=True, exist_ok=True)

    # Physical Parent Store (100% untruncated)
    parent_dir = work_root / "parent_store" / "viral_script"
    parent_dir.mkdir(parents=True, exist_ok=True)
    parent_store: dict[str, dict[str, Any]] = {}
    for doc in VIRAL_SCRIPTS:
        record = {**doc, "ammo_type": "viral_script"}
        parent_store[doc["doc_id"]] = record
        (parent_dir / f"{doc['doc_id']}.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    embed_latencies: list[float] = []
    embed_fn = make_gemini_embed_func(embed_key, embed_model, embed_dim, embed_latencies)

    rag = LightRAG(
        working_dir=str(work_root / "lightrag"),
        workspace="viral_script",
        llm_model_func=make_gemini_llm_func(llm_key),
        embedding_func=EmbeddingFunc(
            embedding_dim=embed_dim,
            max_token_size=2048,
            func=embed_fn,
        ),
        chunk_token_size=1200,
        enable_llm_cache=False,
        llm_model_max_async=2,
        embedding_func_max_async=2,
    )
    await rag.initialize_storages()

    # Ingest all 5 docs with explicit IDs
    t_ingest = time.perf_counter()
    await rag.ainsert(
        input=[f"{d['title']}\n{d['text']}" for d in VIRAL_SCRIPTS],
        ids=[d["doc_id"] for d in VIRAL_SCRIPTS],
    )
    ingest_ms = round((time.perf_counter() - t_ingest) * 1000, 1)

    # Verify Parent Store hydration integrity inside LightRAG kv_store_full_docs.json
    full_docs_path = work_root / "lightrag" / "viral_script" / "kv_store_full_docs.json"
    hydration_checks = []
    if full_docs_path.is_file():
        kv_docs = json.loads(full_docs_path.read_text(encoding="utf-8"))
        for doc in VIRAL_SCRIPTS:
            expected_text = f"{doc['title']}\n{doc['text']}"
            stored = kv_docs.get(doc["doc_id"], {}).get("content", "")
            hydration_checks.append(
                {
                    "doc_id": doc["doc_id"],
                    "expected_chars": len(expected_text),
                    "stored_chars": len(stored),
                    "exact_match": stored == expected_text,
                }
            )

    # Inspect graph size
    graph_path = work_root / "lightrag" / "viral_script" / "graph_chunk_entity_relation.graphml"
    node_count = 0
    edge_count = 0
    if graph_path.is_file():
        import networkx as nx
        g = nx.read_graphml(graph_path)
        node_count = g.number_of_nodes()
        edge_count = g.number_of_edges()

    # Run 3 cross-industry hybrid queries with only_need_context=True
    query_reports = []
    recalled_queries = 0
    for q in CROSS_INDUSTRY_QUERIES:
        tq = time.perf_counter()
        ctx = await rag.aquery(
            q["query"],
            param=QueryParam(mode="hybrid", only_need_context=True, top_k=5, chunk_top_k=5, enable_rerank=False),
        )
        qms = round((time.perf_counter() - tq) * 1000, 1)
        ctx_str = str(ctx or "")
        # Match retrieved docs by doc title/distinctive phrase inside returned context chunks
        matched_docs = []
        for doc in VIRAL_SCRIPTS:
            probe_snippet = doc["text"][:16]
            if doc["doc_id"] in ctx_str or doc["title"] in ctx_str or probe_snippet in ctx_str:
                matched_docs.append(doc["doc_id"])
        expected_hits = sorted(set(matched_docs) & q["expected_doc_ids"])
        if expected_hits:
            recalled_queries += 1
        # Hydrate matched doc_ids from untruncated Parent Store
        hydrated_ok = all(
            (parent_dir / f"{did}.json").is_file()
            and json.loads((parent_dir / f"{did}.json").read_text(encoding="utf-8"))["text"] == parent_store[did]["text"]
            for did in matched_docs
        )
        query_reports.append(
            {
                "id": q["id"],
                "latency_ms": qms,
                "context_chars": len(ctx_str),
                "matched_docs": matched_docs,
                "expected_docs": sorted(q["expected_doc_ids"]),
                "expected_hits": expected_hits,
                "query_hit": len(expected_hits) > 0,
                "all_expected_hit": len(expected_hits) == len(q["expected_doc_ids"]),
                "parent_hydrated_100pct": hydrated_ok,
            }
        )

    await rag.finalize_storages()

    return {
        "embed_model": embed_model,
        "embed_dim": embed_dim,
        "llm_model": LLM_MODEL,
        "ingest_total_ms": ingest_ms,
        "ingest_per_doc_ms": round(ingest_ms / len(VIRAL_SCRIPTS), 1),
        "graph_nodes": node_count,
        "graph_edges": edge_count,
        "embed_calls": len(embed_latencies),
        "embed_avg_call_ms": round(sum(embed_latencies) / len(embed_latencies), 1) if embed_latencies else 0.0,
        "kv_hydration_exact_all": all(c["exact_match"] for c in hydration_checks) if hydration_checks else False,
        "kv_hydration_checks": hydration_checks,
        "cross_industry_recall_queries": f"{recalled_queries}/{len(CROSS_INDUSTRY_QUERIES)}",
        "full_pair_recall_queries": f"{sum(1 for r in query_reports if r['all_expected_hit'])}/{len(CROSS_INDUSTRY_QUERIES)}",
        "avg_context_retrieval_ms": round(sum(r["latency_ms"] for r in query_reports) / len(query_reports), 1),
        "queries": query_reports,
    }


def main() -> int:
    embed_key = load_env_var("GEMINI_EMBEDDING_API_KEY")
    llm_key = load_env_var("GEMINI_DIRECTOR_API_KEY")
    cache_root = Path("D:/hf-v3-cache/mp-helium-r2")
    cache_root.mkdir(parents=True, exist_ok=True)

    report: dict[str, Any] = {"direct_embedding_compare": [], "lightrag_runs": []}

    # 1. Compare gemini-embedding-001 (3072 & MRL 1536) vs gemini-embedding-2 (3072 & MRL 1536)
    for model, dim in [
        ("gemini-embedding-001", 3072),
        ("gemini-embedding-001", 1536),
        ("gemini-embedding-2", 3072),
        ("gemini-embedding-2", 1536),
    ]:
        report["direct_embedding_compare"].append(cosine_direct_probe(embed_key, model, dim))

    # 2. Full LightRAG end-to-end with gemini-embedding-001 (1536 MRL) and gemini-embedding-2 (3072)
    for model, dim, slug in [
        ("gemini-embedding-001", 1536, "emb001_1536"),
        ("gemini-embedding-2", 3072, "emb2_3072"),
    ]:
        run_res = asyncio.run(run_lightrag_suite(model, dim, embed_key, llm_key, cache_root / f"rag_{slug}"))
        report["lightrag_runs"].append(run_res)

    out_path = cache_root / "h03_lightrag_gemini.json"
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
