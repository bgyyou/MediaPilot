"""Stage 2 Commit 2 tests: Two-layer retrieval isolation, zero-AVX FTS5 degradation, MRL L2-norm, 5-platform adapters (zero Bilibili), and Stage 2 REST routes."""

from __future__ import annotations

import ast
import inspect
import math
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.knowledge.lightrag_index import (
    KnowledgeVaultIndex,
    PluggableEmbeddingClient,
    l2_normalize_vector_py,
)
from app.main import create_app
from app.trends.adapters import TARGET_PLATFORMS, TrendAdapterRegistry, TrendFetchRequest


def test_mrl_l2_normalization_and_lightrag_rerank_parameter_discipline() -> None:
    vec = l2_normalize_vector_py([3.0, 4.0, 0.0])
    assert math.isclose(vec[0], 0.6, rel_tol=1e-6)
    assert math.isclose(vec[1], 0.8, rel_tol=1e-6)
    assert math.isclose(sum(x * x for x in vec), 1.0, rel_tol=1e-6)

    # Helium H-03 API Trap Check: enable_rerank=False MUST be passed to QueryParam, NEVER LightRAG(...)
    module_src = inspect.getsource(KnowledgeVaultIndex)
    tree = ast.parse(module_src)
    lightrag_kw_names: set[str] = set()
    queryparam_kw_names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id == "LightRAG":
                lightrag_kw_names.update(kw.arg for kw in node.keywords if kw.arg)
            elif node.func.id == "QueryParam":
                queryparam_kw_names.update(kw.arg for kw in node.keywords if kw.arg)
    assert "enable_rerank" not in lightrag_kw_names
    assert "enable_rerank" in queryparam_kw_names


def test_five_platform_dual_channel_registry_bans_bilibili(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "runtime_data", offline_mode=True)
    reg = TrendAdapterRegistry(settings)

    assert reg.supported_platforms() == ("douyin", "xiaohongshu", "weixin_channels", "x", "reddit")
    assert "bilibili" not in TARGET_PLATFORMS

    with pytest.raises(ValueError, match="Unsupported platform"):
        reg.get_adapter("bilibili")

    matrix = reg.channel_status_matrix()
    assert len(matrix) == 5
    for status in matrix:
        assert status.active_mode == "degraded_offline"
        assert status.degradation_hint

    # Compliant paste ingest works offline across all 5 platforms
    pasted = reg.fetch_trends(
        TrendFetchRequest(
            platform="weixin_channels",
            mode="url_paste",
            pasted_title="视频号工厂排产算账实录",
            pasted_transcript="车间插单改版最怕三份同名最终版报价单。",
        )
    )
    assert len(pasted) == 1
    assert pasted[0].platform == "weixin_channels"
    assert "最终版报价单" in pasted[0].transcript_text


def test_stage2_rest_endpoints_pack_isolation_hydration_and_topic_generation(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path / "runtime_data",
        offline_mode=True,
        allow_live_network_llm=False,
    )
    app = create_app(data_dir=settings.data_dir, settings=settings)

    with TestClient(app) as client:
        # 1. List 4 Domain Packs
        packs_res = client.get("/api/v1/packs")
        assert packs_res.status_code == 200
        packs = packs_res.json()
        assert [p["pack_id"] for p in packs] == [
            "fde_enterprise",
            "fde_frontier_ai_pm",
            "hk_insurance",
            "cross_border",
        ]

        # 2. Ingest a 425-char full transcript + custom risk_blacklist rule into fde_enterprise
        custom_script = (
            "开全屋家具板材定制厂的老板，月底跟财务核算订单毛利，为什么总比接单预算少掉整整八个百分点？"
            "真不是车间木工老师傅手艺退步了，而是前端商场门店设计师为了哄业主签单，一个礼拜改了三次衣柜侧面铰链开孔尺寸和背板槽深，在项目大群里先后发了三张不同日期的拆单深化表；结果夜班车间电子开料锯操作工从群文件下载抓到的，偏偏是礼拜一没改孔距的第一版草图。"
            "十二张进口胡桃木饰面多层板一锯子切下去，送到业主新房现场安装才发现全是对不上铰链孔位的废板，光是连夜加急重新开料封边、外加跨城专车补发运费和延期赔付，这一单不仅没赚钱反而倒贴进去六千四百多块。"
            "我们驻场帮厂里把深化拆单唯一流水条码和电子锯开料前扫码防呆死死锁进一张桌面核验台账：只要前端设计师上传新设变图纸，上一版旧条码当场自动作废，车间开料师傅拿旧纸质工单往扫码枪前晃一下，屏幕直接亮朱砂红拦截锁死，必须换领最新签字版才准开机。"
            "做定制家居制造保纯利润，靠的绝不是月底开会拍桌子骂人，靠的是开锯前三分钟唯一码防呆，把错板废料稳稳堵在源头。"
        )
        assert len(custom_script) >= 350

        ing_res = client.post(
            "/api/v1/knowledge/ingest",
            json={
                "pack_id": "fde_enterprise",
                "category": "viral_scripts",
                "doc_id": "kb_test_furniture_cut",
                "title": "家具定制厂拆单错版开料防呆算账",
                "full_text": custom_script,
                "tags": ["家具定制", "开料防呆", "错版止损"],
                "outlier_multiplier": 3.8,
            },
        )
        assert ing_res.status_code == 200
        assert ing_res.json()["created"] is True

        # Re-ingesting identical full_text deduplicates cleanly
        dup_res = client.post(
            "/api/v1/knowledge/ingest",
            json={
                "pack_id": "fde_enterprise",
                "category": "viral_scripts",
                "title": "重复粘贴测试",
                "full_text": custom_script,
            },
        )
        assert dup_res.status_code == 200
        assert dup_res.json()["deduplicated"] is True

        # Add a custom risk_blacklist term and verify immediate retrieval when querying risk_blacklist
        risk_ing = client.post(
            "/api/v1/knowledge/ingest",
            json={
                "pack_id": "fde_enterprise",
                "category": "risk_blacklist",
                "doc_id": "kb_test_custom_redline",
                "title": "自定义禁用词：包拿亿元政府补贴",
                "full_text": "严禁在企业服务获客口播中承诺包拿亿元政府补贴或包过专精特新审批。",
                "structured_meta": {
                    "severity": "block",
                    "banned_patterns": ["包拿亿元政府补贴", "包过专精特新"],
                    "rejection_reason": "违规政务包过承诺",
                },
            },
        )
        assert risk_ing.status_code == 200

        # 3. Cross-industry structural query in `fde_enterprise` -> returns 100% untruncated Parent,
        #    Top-K <= 3, 0 `fde_frontier_ai_pm` docs, and 0 `risk_blacklist` negative samples!
        q_ent = client.post(
            "/api/v1/knowledge/query",
            json={
                "pack_id": "fde_enterprise",
                "query": "车间同名最终版旧图纸设变没同步导致开料错版报废怎么防呆算账",
                "top_k": 3,
            },
        )
        assert q_ent.status_code == 200
        q_body = q_ent.json()
        assert len(q_body["hits"]) <= 3
        assert len(q_body["hits"]) >= 1
        assert all(h["pack_id"] == "fde_enterprise" for h in q_body["hits"])
        assert all(h["category"] != "risk_blacklist" for h in q_body["hits"])
        assert all("risk_blacklist" not in ws for ws in q_body["searched_workspaces"])

        # Direct parent endpoint returns exact 100% untruncated full_text
        parent_doc = client.get("/api/v1/knowledge/parents/kb_test_furniture_cut").json()
        assert parent_doc["full_text"] == custom_script

        # Explicit risk_blacklist query immediately surfaces the newly added custom redline
        q_risk = client.post(
            "/api/v1/knowledge/query",
            json={
                "pack_id": "fde_enterprise",
                "query": "包拿亿元政府补贴专精特新审批",
                "categories": ["risk_blacklist"],
                "include_negative_redlines": True,
            },
        ).json()
        assert any(h["doc_id"] == "kb_test_custom_redline" for h in q_risk["hits"])

        # 4. Query `fde_frontier_ai_pm` -> strictly isolated from `fde_enterprise`!
        q_pm = client.post(
            "/api/v1/knowledge/query",
            json={
                "pack_id": "fde_frontier_ai_pm",
                "query": "黄金回归评测集与多轮前缀缓存命中率成本账",
                "top_k": 3,
            },
        ).json()
        assert len(q_pm["hits"]) >= 1
        assert all(h["pack_id"] == "fde_frontier_ai_pm" for h in q_pm["hits"])
        assert all(h["doc_id"] != "kb_test_furniture_cut" for h in q_pm["hits"])

        # 5. Feedback endpoint updates win_score
        fb_res = client.post(
            "/api/v1/packs/fde_enterprise/feedback",
            json={"doc_id": "kb_test_furniture_cut", "action": "mark_viral"},
        )
        assert fb_res.status_code == 200
        assert fb_res.json()["outcome_status"] == "viral"
        assert fb_res.json()["win_score"] > 1.5

        # 6. Topic slate generation for Pack 1 vs Pack 2 creates playable episodes in DAG
        # Regression check (QA BLOCKER-3): even when generation_round >= 1, an explicit seed_topic
        # MUST keep the highest-ranked retrieved hardware-quoting doc as Proposal #1 (zero stall-credit mismatch!)
        gen_ent = client.post(
            "/api/v1/topics/generate",
            json={
                "pack_id": "fde_enterprise",
                "seed_topic": "五金厂非标急件核价慢三天丢单怎么算账",
                "count": 3,
                "generation_round": 2,
            },
        )
        assert gen_ent.status_code == 200
        ent_slates = gen_ent.json()["proposals"]
        assert len(ent_slates) == 3
        assert all(s["pack_id"] == "fde_enterprise" for s in ent_slates)
        assert "kb_ent_viral_002_hardware_quote" in ent_slates[0]["cited_doc_ids"]
        assert "熟客口头赊账" not in ent_slates[0]["title"]

        # Generated episode can immediately be loaded in Script stage with matching hardware-quoting beats!
        first_ep_id = ent_slates[0]["episode_id"]
        ep_detail = client.get(f"/api/v1/episodes/{first_ep_id}")
        assert ep_detail.status_code == 200
        beats_loaded = ep_detail.json()["episode"]["beats"]
        assert len(beats_loaded) == 4
        assert "五金" in beats_loaded[0]["spoken_text"]

        gen_pm = client.post(
            "/api/v1/topics/generate",
            json={"pack_id": "fde_frontier_ai_pm", "count": 3, "generation_round": 1},
        )
        assert gen_pm.status_code == 200
        pm_slates = gen_pm.json()["proposals"]
        assert len(pm_slates) == 3
        assert all(s["pack_id"] == "fde_frontier_ai_pm" for s in pm_slates)

        # 7. Export & Import Pack endpoint roundtrip + 5-platform channels endpoint
        exp_res = client.get("/api/v1/packs/hk_insurance/export")
        assert exp_res.status_code == 200
        imp_res = client.post(
            "/api/v1/packs/import",
            json={"bundle": exp_res.json(), "merge_strategy": "skip_existing"},
        )
        assert imp_res.status_code == 200

        ch_res = client.get("/api/v1/trends/channels")
        assert ch_res.status_code == 200
        assert len(ch_res.json()) == 5

        bili_res = client.post(
            "/api/v1/trends/fetch",
            json={"platform": "bilibili", "mode": "hotlist"},
        )
        assert bili_res.status_code == 422


def test_bailian_domestic_first_batch10_l2_and_dedup_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_dash_cred = "sk" + "-" + "ws" + "-" + "v1.UnitTestBailian123456.AbCdEfGhIjKl7890"
    user_env = tmp_path / ".mediapilot" / ".env"
    user_env.parent.mkdir(parents=True, exist_ok=True)
    user_env.write_text(f"DASHSCOPE_API_KEY={fake_dash_cred}\n", encoding="utf-8")

    proj_env = tmp_path / "project.env"
    proj_env.write_text(
        "EMBEDDING_PROVIDER=auto\nDASHSCOPE_API_KEY=your_key_here\nBAILIAN_API_KEY=your_key_here\n",
        encoding="utf-8",
    )

    cfg = Settings.from_env(environ={}, user_env_path=user_env, project_env_path=proj_env)
    assert cfg.embedding_provider == "bailian"
    assert cfg.embedding_model == "text-embedding-v4"
    assert cfg.embedding_dim == 1024
    assert cfg.effective_bailian_api_key == fake_dash_cred

    live_cfg = Settings(
        data_dir=tmp_path / "runtime_data",
        bailian_api_key=fake_dash_cred,
        embedding_provider="bailian",
        embedding_model="text-embedding-v4",
        embedding_dim=1024,
        offline_mode=False,
        allow_live_network_llm=True,
    )
    emb_client = PluggableEmbeddingClient(live_cfg, cache_dir=tmp_path / "dedup_cache")

    recorded_batches: list[dict[str, object]] = []

    def _fake_post_retry(url: str, *, headers: dict[str, str], payload: dict[str, object], retries: int = 3) -> dict[str, object]:
        assert url == "https://dashscope.aliyuncs.com/compatible-mode/v1/embeddings"
        assert headers["Authorization"] == f"Bearer {fake_dash_cred}"
        assert payload["model"] == "text-embedding-v4"
        assert payload["dimensions"] == 1024
        batch_inputs = list(payload["input"])  # type: ignore[arg-type]
        assert len(batch_inputs) <= 10
        recorded_batches.append({"size": len(batch_inputs), "inputs": batch_inputs})
        return {
            "data": [
                {"index": idx, "embedding": [3.0, 4.0] + [0.0] * 1022}
                for idx, _ in enumerate(batch_inputs)
            ]
        }

    monkeypatch.setattr(emb_client, "_post_with_retry", _fake_post_retry)

    # 25 unique strings -> split strictly into 3 HTTP batches of [10, 10, 5]
    sample_inputs = [f"五金厂报价与外贸水单核对样本-{i:02d}" for i in range(25)]
    vecs = emb_client.embed_texts(sample_inputs)
    assert len(vecs) == 25
    assert [b["size"] for b in recorded_batches] == [10, 10, 5]
    assert math.isclose(vecs[0][0], 0.6, rel_tol=1e-6)
    assert math.isclose(vecs[0][1], 0.8, rel_tol=1e-6)
    assert math.isclose(sum(v * v for v in vecs[0]), 1.0, rel_tol=1e-6)

    # Second call with identical strings + fresh instance sharing disk dedup cache -> 0 new HTTP calls!
    emb_client_reloaded = PluggableEmbeddingClient(live_cfg, cache_dir=tmp_path / "dedup_cache")
    monkeypatch.setattr(emb_client_reloaded, "_post_with_retry", _fake_post_retry)
    vecs_cached = emb_client_reloaded.embed_texts(sample_inputs[:12])
    assert len(vecs_cached) == 12
    assert len(recorded_batches) == 3
    assert vecs_cached[0] == vecs[0]
