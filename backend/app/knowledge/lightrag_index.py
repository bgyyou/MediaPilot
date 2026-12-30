"""Two-Layer Knowledge Retrieval Engine: LightRAG + Pluggable MRL Embeddings + Zero-AVX SQLite FTS5 Fallback (`backend/app/knowledge/lightrag_index.py`).

Strictly enforces Helium H-03 empirical laws:
  1. Windows Single-Writer Async Queue: Serializes writes per `(working_dir, workspace)` with
     both `asyncio.Lock` and `threading.RLock` so concurrent tasks never hit file-lock races.
  2. Physical & Logical Dual Isolation: `workspace=f"{pack_id}__{category}"`. Never searches
     across different Domain Packs, and NEVER mixes `risk_blacklist` negative samples into
     positive creative retrieval unless `categories=["risk_blacklist"]` is explicitly queried.
  3. `enable_rerank=False` API Trap Guard: Passed strictly to `QueryParam(...)`, NEVER to
     `LightRAG.__init__(...)`.
  4. Default Multilingual Dense Vector: `gemini-embedding-2` (compatible with
     `gemini-embedding-001`, Alibaba Bailian `text-embedding-v4`, SiliconFlow `bge-m3`), with
     mandatory manual L2 normalization for MRL dimensions.
  5. Zero-AVX & Zero-Key Graceful Degradation: `lightrag` and `numpy` are 100% lazy-imported.
     Offline / CI / Xeon X5670 environments automatically fall back to pure-stdlib SQLite FTS5
     (with CJK bigram + structural isomorphism indexing).
  6. 100% Untruncated Parent Hydration: Every retrieval result (Top-K <= 3) is hydrated
     verbatim from `ParentStore` and boosted by Day-1 evolution `win_score`.
"""

from __future__ import annotations

import asyncio
from contextlib import closing
import hashlib
import importlib.util
import json
import math
import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Literal, Sequence

import httpx
from pydantic import BaseModel, Field

from app.config import Settings
from app.knowledge.parent_store import (
    KNOWLEDGE_CATEGORIES,
    KnowledgeCategory,
    ParentDocument,
    ParentStore,
    compute_full_text_sha256,
)

POSITIVE_CREATIVE_CATEGORIES: tuple[KnowledgeCategory, ...] = (
    "viral_scripts",
    "boss_quotes",
    "delivery_ledger",
    "visual_rhythm_dna",
)

_CJK_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")
_ASCII_WORD_RE = re.compile(r"[a-z0-9_]{2,}")

# Cross-industry structural isomorphism concept groups (enables deterministic FTS5 fallback
# to bridge structural analogies across industries when offline / without dense embeddings).
_STRUCTURAL_SYNONYM_CLUSTERS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "iso_schedule_collision",
        ("排产", "插单", "撞车", "停工", "换线", "等料", "档期", "工位", "延误", "产能调拨", "加急单", "急件"),
    ),
    (
        "iso_hidden_profit_leak",
        ("漏收", "对账", "差额", "杂费", "赊账", "忘催", "坏账", "糊涂账", "报损", "损耗", "抹零", "漏算", "白跑", "白干"),
    ),
    (
        "iso_version_ecn_foolproof",
        ("最终版", "旧版", "错版", "设变", "工艺卡", "纸样", "防呆", "唯一编号", "版号", "留底", "返工", "废品"),
    ),
    (
        "iso_quote_response_speed",
        ("报价", "核价", "询盘", "工时", "阶梯价", "翻表格", "慢三天", "锁单", "查库存", "一物一码", "丢单"),
    ),
    (
        "iso_human_in_loop_roi",
        ("真人", "人工终审", "签字", "拍板", "不裁员", "不替代", "唤醒", "回访", "复购", "回本", "算账", "三分钟"),
    ),
    (
        "iso_dirty_data_statemachine",
        ("脏数据", "异构", "状态机", "归一化", "演示", "生产环境", "弃用", "兜底", "冲突检测"),
    ),
    (
        "iso_eval_regression_gate",
        ("评测集", "黄金集", "回归", "退化", "护栏", "盲评", "门禁", "提示词", "打地鼠"),
    ),
    (
        "iso_kv_cache_context",
        ("前缀缓存", "隐式缓存", "冻结前缀", "尾部", "指针卸载", "上下文", "毛利", "输入成本", "kv-cache"),
    ),
    (
        "iso_focus_blast_radius",
        ("空白聊天框", "视觉焦点", "划词", "爆炸半径", "分叉", "静默直改", "撤销", "同步回退"),
    ),
)


def l2_normalize_vector_py(vec: Sequence[float]) -> list[float]:
    """Pure-Python L2 vector normalization (100% Xeon X5670 zero-AVX safe)."""
    norm_sq = sum(float(x) * float(x) for x in vec)
    if norm_sq <= 1e-24:
        return [0.0 for _ in vec]
    inv = 1.0 / math.sqrt(norm_sq)
    return [float(x) * inv for x in vec]


def cosine_similarity_py(vec_a: Sequence[float], vec_b: Sequence[float]) -> float:
    if len(vec_a) != len(vec_b) or not vec_a:
        return 0.0
    return float(sum(a * b for a, b in zip(vec_a, vec_b)))


def build_fts5_tokens(text: str, extra_tags: Sequence[str] = ()) -> str:
    """Build CJK char bigrams + ASCII words + structural isomorphism cluster tokens for SQLite FTS5."""
    low = text.lower()
    tokens: list[str] = []

    # 1. Contiguous CJK runs -> overlapping bigrams + trigrams for high-precision Chinese FTS5
    cjk_runs = re.findall(r"[\u4e00-\u9fff]{2,}", low)
    for run in cjk_runs:
        for i in range(len(run) - 1):
            tokens.append(run[i : i + 2])
        for i in range(len(run) - 2):
            tokens.append(run[i : i + 3])

    # 2. ASCII alphanumeric tokens
    tokens.extend(_ASCII_WORD_RE.findall(low))

    # 3. Explicit tags
    for tag in extra_tags:
        t_clean = re.sub(r"\W+", "", tag.lower())
        if len(t_clean) >= 2:
            tokens.append(t_clean)

    # 4. Cross-industry structural isomorphism concept markers
    combined = low + " " + " ".join(t.lower() for t in extra_tags)
    for cluster_id, triggers in _STRUCTURAL_SYNONYM_CLUSTERS:
        hits = sum(1 for trig in triggers if trig in combined)
        if hits >= 1:
            # Repeat proportional to structural density (capped at 3)
            tokens.extend([cluster_id] * min(3, hits))

    return " ".join(tokens)


def format_doc_for_semantic_index(doc: ParentDocument) -> str:
    """Compose rich structural header + 100% full text for graph/vector indexing."""
    sm = doc.structured_meta or {}
    header_parts = [f"标题：{doc.title}"]
    for key, label in (
        ("industry", "行业"),
        ("audience_role", "目标人群"),
        ("pain_point", "核心痛点"),
        ("hook_type", "钩子结构"),
        ("turn_logic", "情绪转折"),
        ("proof_method", "证明方式"),
        ("sku_name", "交付产品"),
        ("deliverable_scope", "能力边界"),
    ):
        val = sm.get(key)
        if val:
            header_parts.append(f"{label}：{val}")
    if doc.tags:
        header_parts.append(f"标签：{' / '.join(doc.tags)}")
    header = "\n".join(header_parts)
    return f"{header}\n正文：\n{doc.full_text}"


class KnowledgeQueryRequest(BaseModel):
    pack_id: str = Field(default="fde_enterprise", min_length=2, max_length=64)
    query: str = Field(..., min_length=1, max_length=600)
    categories: list[KnowledgeCategory] | None = None
    top_k: int = Field(default=3, ge=1, le=3)
    include_negative_redlines: bool = False
    mode: Literal["auto", "lightrag", "dense_mrl", "sqlite_fts5"] = "auto"


class HydratedKnowledgeHit(BaseModel):
    doc_id: str
    pack_id: str
    category: KnowledgeCategory
    title: str
    full_text: str
    char_count: int
    sha256: str
    untruncated_verified: bool = True
    raw_score: float
    win_score: float
    final_score: float
    retrieval_backend: str
    matched_graph_cues: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    structured_meta: dict[str, Any] = Field(default_factory=dict)


class KnowledgeQueryResponse(BaseModel):
    pack_id: str
    query: str
    searched_workspaces: list[str]
    backend_used: str
    embedding_model: str
    latency_ms: float
    top_k: int
    hits: list[HydratedKnowledgeHit]


class PluggableEmbeddingClient:
    """Supports `gemini-embedding-2` (default), `gemini-embedding-001`, Bailian `text-embedding-v4`, and SiliconFlow `bge-m3` with mandatory MRL L2 normalization."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._client: httpx.Client | None = None

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    def _http(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(timeout=httpx.Timeout(30.0, connect=8.0))
        return self._client

    @property
    def is_configured(self) -> bool:
        if self.settings.offline_mode or not self.settings.allow_live_network_llm:
            return False
        prov = self.settings.embedding_provider.lower()
        if prov == "sqlite_fts5":
            return False
        if prov == "gemini":
            return bool(self.settings.effective_gemini_embedding_key)
        if prov == "bailian":
            return bool(self.settings.bailian_api_key)
        if prov == "siliconflow":
            return bool(self.settings.siliconflow_api_key)
        return False

    def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed a batch of texts and apply mandatory L2 normalization (critical for MRL dims)."""
        if not texts:
            return []
        prov = self.settings.embedding_provider.lower()
        dim = self.settings.embedding_dim
        model = self.settings.embedding_model

        if prov == "gemini":
            key = self.settings.effective_gemini_embedding_key
            if not key:
                raise RuntimeError("Missing GEMINI_EMBEDDING_API_KEY")
            base = self.settings.gemini_api_base.rstrip("/")
            url = f"{base}/models/{model}:batchEmbedContents"
            all_vecs: list[list[float]] = []
            for start in range(0, len(texts), 40):
                batch = texts[start : start + 40]
                req_items = [
                    {
                        "model": f"models/{model}",
                        "content": {"parts": [{"text": t}]},
                        "outputDimensionality": dim,
                    }
                    for t in batch
                ]
                body = self._post_with_retry(
                    url,
                    headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                    payload={"requests": req_items},
                )
                for emb in body.get("embeddings", []):
                    all_vecs.append(l2_normalize_vector_py(emb.get("values", [])))
            return all_vecs

        if prov in {"bailian", "siliconflow"}:
            if prov == "bailian":
                key = self.settings.bailian_api_key
                url = "https://dashscope.aliyuncs.com/compatible-mode/v1/embeddings"
                eff_model = model if "embedding" in model else "text-embedding-v4"
            else:
                key = self.settings.siliconflow_api_key
                url = "https://api.siliconflow.cn/v1/embeddings"
                eff_model = model if "bge" in model.lower() else "BAAI/bge-m3"
            if not key:
                raise RuntimeError(f"Missing API key for embedding provider '{prov}'")
            payload: dict[str, Any] = {"model": eff_model, "input": list(texts)}
            if prov == "bailian" and dim in {512, 768, 1024, 1536, 2048}:
                payload["dimensions"] = dim
            body = self._post_with_retry(
                url,
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                payload=payload,
            )
            items = sorted(body.get("data", []), key=lambda x: int(x.get("index", 0)))
            return [l2_normalize_vector_py(it.get("embedding", [])) for it in items]

        raise RuntimeError(f"Unsupported embedding provider: {prov}")

    def _post_with_retry(
        self,
        url: str,
        *,
        headers: dict[str, str],
        payload: dict[str, Any],
        retries: int = 3,
    ) -> dict[str, Any]:
        client = self._http()
        last_status = -1
        for attempt in range(retries):
            try:
                resp = client.post(url, headers=headers, json=payload)
                last_status = resp.status_code
                if resp.status_code == 200:
                    return resp.json()
                if resp.status_code in {429, 500, 502, 503, 504} and attempt + 1 < retries:
                    time.sleep(1.8 * (attempt + 1))
                    continue
                raise RuntimeError(f"Embedding HTTP {resp.status_code}")
            except Exception as exc:
                if attempt + 1 < retries:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                raise RuntimeError(f"Embedding request failed (HTTP {last_status}): {type(exc).__name__}") from exc
        raise RuntimeError("Embedding request exhausted retries")


class SQLiteFTS5KnowledgeIndex:
    """Zero-AVX, zero-key pure-stdlib SQLite FTS5 + structural isomorphism index."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._lock, closing(self._connect()) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS kb_meta (
                    workspace TEXT NOT NULL,
                    doc_id TEXT NOT NULL,
                    pack_id TEXT NOT NULL,
                    category TEXT NOT NULL,
                    sha256 TEXT NOT NULL,
                    PRIMARY KEY (workspace, doc_id)
                )
                """
            )
            conn.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS kb_fts USING fts5(
                    workspace UNINDEXED,
                    doc_id UNINDEXED,
                    pack_id UNINDEXED,
                    category UNINDEXED,
                    fts_tokens
                )
                """
            )
            conn.commit()

    def index_document(self, doc: ParentDocument) -> None:
        workspace = f"{doc.pack_id}__{doc.category}"
        indexed_text = format_doc_for_semantic_index(doc)
        tokens = build_fts5_tokens(indexed_text, extra_tags=doc.tags)
        with self._lock, closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT sha256 FROM kb_meta WHERE workspace = ? AND doc_id = ?",
                (workspace, doc.doc_id),
            ).fetchone()
            if row and row["sha256"] == doc.sha256:
                return
            conn.execute(
                "DELETE FROM kb_fts WHERE workspace = ? AND doc_id = ?",
                (workspace, doc.doc_id),
            )
            conn.execute(
                "INSERT OR REPLACE INTO kb_meta (workspace, doc_id, pack_id, category, sha256) VALUES (?, ?, ?, ?, ?)",
                (workspace, doc.doc_id, doc.pack_id, doc.category, doc.sha256),
            )
            conn.execute(
                "INSERT INTO kb_fts (workspace, doc_id, pack_id, category, fts_tokens) VALUES (?, ?, ?, ?, ?)",
                (workspace, doc.doc_id, doc.pack_id, doc.category, tokens),
            )
            conn.commit()

    def sync_pack_category(self, docs: Sequence[ParentDocument]) -> None:
        for doc in docs:
            self.index_document(doc)

    def search_workspace(
        self,
        *,
        pack_id: str,
        category: KnowledgeCategory,
        query: str,
        limit: int = 5,
    ) -> list[tuple[str, float, list[str]]]:
        workspace = f"{pack_id}__{category}"
        q_tokens_str = build_fts5_tokens(query)
        raw_terms = list(dict.fromkeys(t for t in q_tokens_str.split() if len(t) >= 2))
        if not raw_terms:
            return []

        # Extract matched structural isomorphism clusters for transparent cues
        cues = [t for t in raw_terms if t.startswith("iso_")]
        fts_expr = " OR ".join(f'"{t}"' for t in raw_terms[:48])

        with self._lock, closing(self._connect()) as conn:
            rows = conn.execute(
                """
                SELECT doc_id, -bm25(kb_fts) AS bm25_score
                FROM kb_fts
                WHERE kb_fts MATCH ? AND workspace = ? AND pack_id = ? AND category = ?
                ORDER BY bm25(kb_fts) ASC
                LIMIT ?
                """,
                (fts_expr, workspace, pack_id, category, limit),
            ).fetchall()

        results: list[tuple[str, float, list[str]]] = []
        if not rows:
            return results
        max_bm25 = max(float(r["bm25_score"]) for r in rows) or 1.0
        for r in rows:
            norm_score = round(min(1.0, max(0.05, float(r["bm25_score"]) / max(1.0, max_bm25))), 4)
            results.append((str(r["doc_id"]), norm_score, cues))
        return results


class KnowledgeVaultIndex:
    """Unified Two-Layer Knowledge Index orchestrating LightRAG, MRL Dense Cache, and SQLite FTS5."""

    def __init__(
        self,
        settings: Settings,
        parent_store: ParentStore,
        *,
        index_root: Path | None = None,
    ) -> None:
        self.settings = settings
        self.parent_store = parent_store
        self.index_root = index_root or (settings.knowledge_dir / "indices")
        self.index_root.mkdir(parents=True, exist_ok=True)

        self.fts5 = SQLiteFTS5KnowledgeIndex(self.index_root / "knowledge_fts5.sqlite3")
        self.embedder = PluggableEmbeddingClient(settings)

        # Windows Single-Writer Async & Thread Locks keyed by workspace `f"{pack_id}__{category}"`
        self._thread_guard = threading.RLock()
        self._workspace_thread_locks: dict[str, threading.RLock] = {}
        self._workspace_async_locks: dict[tuple[int, str], asyncio.Lock] = {}
        self._daily_exhausted_llm_pairs: set[tuple[int, str]] = set()
        self._llm_rr_counter: int = 0

    def close(self) -> None:
        self.embedder.close()

    @staticmethod
    def workspace_name(pack_id: str, category: KnowledgeCategory) -> str:
        return f"{pack_id}__{category}"

    @staticmethod
    def has_lightrag_runtime() -> bool:
        """Check whether `lightrag` and `numpy` are available without importing them eagerly."""
        if os.environ.get("MEDIAPILOT_SIMULATE_NO_AVX", "").strip() == "1":
            return False
        return (
            importlib.util.find_spec("lightrag") is not None
            and importlib.util.find_spec("numpy") is not None
        )

    def _get_thread_lock(self, workspace: str) -> threading.RLock:
        with self._thread_guard:
            if workspace not in self._workspace_thread_locks:
                self._workspace_thread_locks[workspace] = threading.RLock()
            return self._workspace_thread_locks[workspace]

    def _get_async_lock(self, workspace: str) -> asyncio.Lock:
        loop_id = id(asyncio.get_running_loop())
        key = (loop_id, workspace)
        with self._thread_guard:
            if key not in self._workspace_async_locks:
                self._workspace_async_locks[key] = asyncio.Lock()
            return self._workspace_async_locks[key]

    def _dense_cache_path(self, workspace: str) -> Path:
        model_slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", self.settings.embedding_model)
        dim = self.settings.embedding_dim
        return self.index_root / "dense_mrl" / f"{workspace}__{model_slug}_{dim}d.json"

    def _ensure_dense_vectors(
        self,
        pack_id: str,
        category: KnowledgeCategory,
        docs: Sequence[ParentDocument],
    ) -> dict[str, list[float]]:
        """Maintain L2-normalized MRL dense vectors strictly isolated to `f"{pack_id}__{category}"`."""
        workspace = self.workspace_name(pack_id, category)
        t_lock = self._get_thread_lock(workspace)
        cache_file = self._dense_cache_path(workspace)
        cache_file.parent.mkdir(parents=True, exist_ok=True)

        with t_lock:
            cached: dict[str, dict[str, Any]] = {}
            if cache_file.is_file():
                try:
                    cached = json.loads(cache_file.read_text(encoding="utf-8"))
                except Exception:
                    cached = {}

            missing_docs = [
                d
                for d in docs
                if d.doc_id not in cached or cached[d.doc_id].get("sha256") != d.sha256
            ]
            if missing_docs:
                texts = [format_doc_for_semantic_index(d) for d in missing_docs]
                vecs = self.embedder.embed_texts(texts)
                for doc, vec in zip(missing_docs, vecs):
                    cached[doc.doc_id] = {
                        "sha256": doc.sha256,
                        "pack_id": doc.pack_id,
                        "category": doc.category,
                        "vector": vec,
                    }
                cache_file.write_text(
                    json.dumps(cached, ensure_ascii=False),
                    encoding="utf-8",
                )

            valid_ids = {d.doc_id for d in docs}
            return {
                did: list(entry["vector"])
                for did, entry in cached.items()
                if did in valid_ids and isinstance(entry.get("vector"), list)
            }

    def _make_lightrag_gemini_llm_func(self) -> Any:
        creds = self.settings.candidate_gemini_keys
        base = self.settings.gemini_api_base.rstrip("/")
        candidate_models: list[str] = []
        for m in (
            self.settings.llm_lite_model,
            "gemini-3.1-flash-lite",
            "gemini-3.1-flash-lite-preview",
            self.settings.llm_model,
            "gemini-3.8-flash",
            "gemini-3.7-flash",
        ):
            if m and m not in candidate_models:
                candidate_models.append(m)

        async def _llm_func(
            prompt: str,
            system_prompt: str | None = None,
            history_messages: list[dict[str, str]] | None = None,
            **_kwargs: Any,
        ) -> str:
            contents: list[dict[str, Any]] = []
            for msg in history_messages or []:
                role = "model" if msg.get("role") == "assistant" else "user"
                contents.append({"role": role, "parts": [{"text": str(msg.get("content", ""))}]})
            contents.append({"role": "user", "parts": [{"text": prompt}]})
            base_payload: dict[str, Any] = {
                "contents": contents,
                "generationConfig": {"temperature": 0.1, "maxOutputTokens": 2048},
            }
            if system_prompt:
                base_payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}

            def _sync_call() -> str:
                with self._thread_guard:
                    self._llm_rr_counter += 1
                    start_key_offset = self._llm_rr_counter

                pairs: list[tuple[int, str, str]] = []
                num_creds = len(creds)
                for m in candidate_models:
                    for offset in range(num_creds):
                        c_idx = (start_key_offset + offset) % num_creds
                        if (c_idx, m) not in self._daily_exhausted_llm_pairs:
                            pairs.append((c_idx, creds[c_idx], m))

                last_code = -1
                with httpx.Client(timeout=45.0) as client:
                    for c_idx, cred, mod in pairs:
                        url = f"{base}/models/{mod}:generateContent"
                        for attempt in range(3):
                            resp = client.post(
                                url,
                                headers={"x-goog-api-key": cred, "Content-Type": "application/json"},
                                json=base_payload,
                            )
                            last_code = resp.status_code
                            if resp.status_code == 200:
                                cands = resp.json().get("candidates", [])
                                if not cands:
                                    return ""
                                parts = cands[0].get("content", {}).get("parts", [])
                                return "".join(p.get("text", "") for p in parts if "text" in p)
                            if resp.status_code == 429:
                                if "PerDay" in resp.text:
                                    self._daily_exhausted_llm_pairs.add((c_idx, mod))
                                    break
                                if attempt < 2:
                                    time.sleep(3.2 * (attempt + 1))
                                    continue
                                break
                            if resp.status_code in {500, 502, 503, 504}:
                                if attempt < 2:
                                    time.sleep(1.8 * (attempt + 1))
                                    continue
                                break
                            break
                raise RuntimeError(f"LightRAG LLM HTTP {last_code}")

            return await asyncio.to_thread(_sync_call)

        return _llm_func

    def _make_lightrag_embed_func(self) -> Any:
        # Lazy-import numpy strictly inside function for Xeon X5670 zero-AVX safety!
        import numpy as np
        from lightrag.utils import EmbeddingFunc

        dim = self.settings.embedding_dim

        async def _embed_fn(texts: list[str]) -> Any:
            def _sync_embed() -> Any:
                normed_lists = self.embedder.embed_texts(texts)
                arr = np.asarray(normed_lists, dtype=np.float32)
                norms = np.linalg.norm(arr, axis=1, keepdims=True)
                norms = np.where(norms == 0, 1.0, norms)
                return arr / norms

            return await asyncio.to_thread(_sync_embed)

        return EmbeddingFunc(
            embedding_dim=dim,
            max_token_size=2048,
            func=_embed_fn,
        )

    async def build_lightrag_workspace_async(
        self,
        pack_id: str,
        category: KnowledgeCategory,
        *,
        max_docs: int | None = None,
    ) -> dict[str, Any]:
        """Build/update real LightRAG Knowledge Graph for `workspace=f'{pack_id}__{category}'`.

        Strictly follows Helium H-03:
          - Single-writer `asyncio.Lock` per workspace
          - Never passes `enable_rerank` to `LightRAG(...)`
          - Stores full Parent IDs so graph context maps 1:1 back to `ParentStore`
        """
        from lightrag import LightRAG

        workspace = self.workspace_name(pack_id, category)
        async_lock = self._get_async_lock(workspace)
        thread_lock = self._get_thread_lock(workspace)

        docs = self.parent_store.list_documents(pack_id, category=category)
        if max_docs is not None:
            docs = docs[:max_docs]
        if not docs:
            return {"workspace": workspace, "ingested": 0, "graph_nodes": 0, "graph_edges": 0}

        work_dir = self.index_root / "lightrag"
        work_dir.mkdir(parents=True, exist_ok=True)
        full_docs_kv = work_dir / workspace / "kv_store_full_docs.json"

        async with async_lock:
            with thread_lock:
                existing_ids: set[str] = set()
                if full_docs_kv.is_file():
                    try:
                        existing_ids = set(json.loads(full_docs_kv.read_text(encoding="utf-8")).keys())
                    except Exception:
                        existing_ids = set()

                to_insert = [d for d in docs if d.doc_id not in existing_ids]
                if to_insert:
                    # Helium H-03 rule: NEVER pass enable_rerank to LightRAG.__init__()!
                    rag = LightRAG(
                        working_dir=str(work_dir),
                        workspace=workspace,
                        llm_model_func=self._make_lightrag_gemini_llm_func(),
                        embedding_func=self._make_lightrag_embed_func(),
                        chunk_token_size=1200,
                        enable_llm_cache=False,
                        llm_model_max_async=2,
                        embedding_func_max_async=2,
                    )
                    await rag.initialize_storages()
                    try:
                        await rag.ainsert(
                            input=[format_doc_for_semantic_index(d) for d in to_insert],
                            ids=[d.doc_id for d in to_insert],
                        )
                    finally:
                        await rag.finalize_storages()

                graph_path = work_dir / workspace / "graph_chunk_entity_relation.graphml"
                nodes = 0
                edges = 0
                if graph_path.is_file():
                    import networkx as nx

                    g = nx.read_graphml(graph_path)
                    nodes = g.number_of_nodes()
                    edges = g.number_of_edges()

                return {
                    "workspace": workspace,
                    "ingested": len(to_insert),
                    "total_indexed": len(existing_ids) + len(to_insert),
                    "graph_nodes": nodes,
                    "graph_edges": edges,
                }

    async def _query_lightrag_workspace_async(
        self,
        pack_id: str,
        category: KnowledgeCategory,
        query: str,
        docs: Sequence[ParentDocument],
    ) -> dict[str, list[str]]:
        """Query an initialized LightRAG workspace using `QueryParam(..., enable_rerank=False)`."""
        from lightrag import LightRAG, QueryParam

        workspace = self.workspace_name(pack_id, category)
        work_dir = self.index_root / "lightrag"
        graph_path = work_dir / workspace / "graph_chunk_entity_relation.graphml"
        if not graph_path.is_file():
            return {}

        async_lock = self._get_async_lock(workspace)
        async with async_lock:
            rag = LightRAG(
                working_dir=str(work_dir),
                workspace=workspace,
                llm_model_func=self._make_lightrag_gemini_llm_func(),
                embedding_func=self._make_lightrag_embed_func(),
                chunk_token_size=1200,
                enable_llm_cache=False,
                llm_model_max_async=2,
                embedding_func_max_async=2,
            )
            await rag.initialize_storages()
            try:
                # Helium H-03 iron law: pass enable_rerank=False ONLY to QueryParam!
                ctx = await rag.aquery(
                    query,
                    param=QueryParam(
                        mode="hybrid",
                        only_need_context=True,
                        top_k=5,
                        chunk_top_k=5,
                        enable_rerank=False,
                    ),
                )
            finally:
                await rag.finalize_storages()

        ctx_str = str(ctx or "")
        matched_cues: dict[str, list[str]] = {}
        for d in docs:
            probe = d.full_text[:18]
            if d.doc_id in ctx_str or d.title in ctx_str or (probe and probe in ctx_str):
                matched_cues[d.doc_id] = [f"lightrag_graph:{workspace}"]
        return matched_cues

    def _run_coro_sync(self, coro: Any) -> Any:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(coro)
        # If already inside a running event loop (e.g. async FastAPI test), run in isolated worker thread
        box: dict[str, Any] = {}

        def _runner() -> None:
            try:
                box["result"] = asyncio.run(coro)
            except Exception as exc:
                box["error"] = exc

        t = threading.Thread(target=_runner, daemon=True)
        t.start()
        t.join(timeout=120.0)
        if "error" in box:
            raise box["error"]
        return box.get("result")

    def resolve_target_categories(
        self,
        categories: Sequence[KnowledgeCategory] | None,
        *,
        include_negative_redlines: bool = False,
    ) -> list[KnowledgeCategory]:
        """Guarantee `risk_blacklist` negative samples are NEVER mixed into positive retrieval."""
        if categories:
            valid = [c for c in categories if c in KNOWLEDGE_CATEGORIES]
            if not include_negative_redlines and valid != ["risk_blacklist"]:
                valid = [c for c in valid if c != "risk_blacklist"]
            return valid or list(POSITIVE_CREATIVE_CATEGORIES)
        return list(POSITIVE_CREATIVE_CATEGORIES)

    def sync_pack(self, pack_id: str) -> None:
        docs = self.parent_store.list_documents(pack_id)
        self.fts5.sync_pack_category(docs)

    def query(self, req: KnowledgeQueryRequest) -> KnowledgeQueryResponse:
        """Execute isolated two-layer search and hydrate Top-K (<= 3) 100% untruncated Parents."""
        t0 = time.perf_counter()
        top_k = min(3, max(1, req.top_k))
        target_cats = self.resolve_target_categories(
            req.categories,
            include_negative_redlines=req.include_negative_redlines,
        )
        searched_workspaces = [self.workspace_name(req.pack_id, c) for c in target_cats]

        # Decide active retrieval tier
        requested_mode = req.mode
        if requested_mode == "auto":
            cfg_backend = self.settings.ammo_backend
            if cfg_backend == "sqlite_fts5" or not self.embedder.is_configured:
                active_mode = "sqlite_fts5"
            elif cfg_backend == "lightrag" and self.has_lightrag_runtime():
                active_mode = "lightrag"
            elif self.has_lightrag_runtime():
                active_mode = "lightrag"
            else:
                active_mode = "dense_mrl"
        else:
            active_mode = requested_mode

        if active_mode in {"lightrag", "dense_mrl"} and not self.embedder.is_configured:
            active_mode = "sqlite_fts5"
        if active_mode == "lightrag" and not self.has_lightrag_runtime():
            active_mode = "dense_mrl" if self.embedder.is_configured else "sqlite_fts5"

        candidates: list[HydratedKnowledgeHit] = []
        backend_used = active_mode

        # Precompute query embedding once across target workspaces when dense/LightRAG is active
        q_vec: list[float] | None = None
        if active_mode in {"lightrag", "dense_mrl"}:
            try:
                q_vec = self.embedder.embed_texts([req.query])[0]
            except Exception:
                active_mode = "sqlite_fts5"
                backend_used = "sqlite_fts5_degraded"
                q_vec = None

        for cat in target_cats:
            docs = self.parent_store.list_documents(req.pack_id, category=cat)
            if not docs:
                continue
            self.fts5.sync_pack_category(docs)

            fts_hits = dict(
                (did, (sc, cues))
                for did, sc, cues in self.fts5.search_workspace(
                    pack_id=req.pack_id,
                    category=cat,
                    query=req.query,
                    limit=8,
                )
            )

            if active_mode in {"lightrag", "dense_mrl"} and q_vec is not None:
                try:
                    vec_map = self._ensure_dense_vectors(req.pack_id, cat, docs)
                except Exception:
                    vec_map = {}

                graph_cues_map: dict[str, list[str]] = {}
                if active_mode == "lightrag":
                    ws = self.workspace_name(req.pack_id, cat)
                    graph_file = (
                        self.index_root
                        / "lightrag"
                        / ws
                        / "graph_chunk_entity_relation.graphml"
                    )
                    if graph_file.is_file() and self.settings.effective_gemini_director_key:
                        try:
                            graph_cues_map = self._run_coro_sync(
                                self._query_lightrag_workspace_async(
                                    req.pack_id,
                                    cat,
                                    req.query,
                                    docs,
                                )
                            )
                        except Exception:
                            graph_cues_map = {}

                if vec_map:
                    backend_used = (
                        "lightrag_hybrid_mrl"
                        if graph_cues_map
                        else ("lightrag_dense_mrl" if active_mode == "lightrag" else "dense_mrl")
                    )
                    for doc in docs:
                        d_vec = vec_map.get(doc.doc_id)
                        if not d_vec:
                            continue
                        cos_sim = cosine_similarity_py(q_vec, d_vec)
                        fts_bonus = 0.04 * fts_hits[doc.doc_id][0] if doc.doc_id in fts_hits else 0.0
                        graph_bonus = 0.08 if doc.doc_id in graph_cues_map else 0.0
                        raw_score = round(max(0.0, cos_sim + fts_bonus + graph_bonus), 4)
                        cues = list(graph_cues_map.get(doc.doc_id, []))
                        if doc.doc_id in fts_hits:
                            cues.extend(fts_hits[doc.doc_id][1])
                        candidates.append(
                            self._hydrate_hit(
                                pack_id=req.pack_id,
                                category=cat,
                                doc_id=doc.doc_id,
                                raw_score=raw_score,
                                backend_label=backend_used,
                                cues=cues,
                            )
                        )
                    continue

            # Pure-stdlib SQLite FTS5 + structural isomorphism retrieval
            backend_used = "sqlite_fts5"
            for doc_id, (fts_score, cues) in fts_hits.items():
                candidates.append(
                    self._hydrate_hit(
                        pack_id=req.pack_id,
                        category=cat,
                        doc_id=doc_id,
                        raw_score=fts_score,
                        backend_label="sqlite_fts5",
                        cues=cues,
                    )
                )

        # Sort by win_score-adjusted final_score and enforce strict Top-K <= 3
        candidates.sort(key=lambda h: (-h.final_score, -h.raw_score, h.doc_id))
        top_hits = candidates[:top_k]
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        return KnowledgeQueryResponse(
            pack_id=req.pack_id,
            query=req.query,
            searched_workspaces=searched_workspaces,
            backend_used=backend_used,
            embedding_model=(
                "sqlite_fts5_cjk_bigram"
                if backend_used.startswith("sqlite_fts5")
                else f"{self.settings.embedding_model} ({self.settings.embedding_dim}d MRL L2)"
            ),
            latency_ms=elapsed_ms,
            top_k=top_k,
            hits=top_hits,
        )

    def _hydrate_hit(
        self,
        *,
        pack_id: str,
        category: KnowledgeCategory,
        doc_id: str,
        raw_score: float,
        backend_label: str,
        cues: list[str],
    ) -> HydratedKnowledgeHit:
        """Hydrate 100% untruncated Parent full text from `ParentStore` and apply `win_score` boost."""
        parent = self.parent_store.get_document(doc_id, pack_id=pack_id, category=category)
        exact_ok = compute_full_text_sha256(parent.full_text) == parent.sha256
        # Gentle evolution ranking multiplier: higher `win_score` nudges proven high-converting references up
        evolution_mult = 1.0 + 0.05 * max(-0.8, min(4.0, parent.win_score - 1.0))
        final_score = round(raw_score * evolution_mult, 4)
        return HydratedKnowledgeHit(
            doc_id=parent.doc_id,
            pack_id=parent.pack_id,
            category=parent.category,
            title=parent.title,
            full_text=parent.full_text,
            char_count=len(parent.full_text),
            sha256=parent.sha256,
            untruncated_verified=exact_ok,
            raw_score=raw_score,
            win_score=parent.win_score,
            final_score=final_score,
            retrieval_backend=backend_label,
            matched_graph_cues=list(dict.fromkeys(cues)),
            tags=list(parent.tags),
            structured_meta=dict(parent.structured_meta),
        )


import os  # noqa: E402
