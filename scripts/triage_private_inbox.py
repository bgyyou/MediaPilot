#!/usr/bin/env python3
"""Out-of-repo private viral inbox triage & optional 20-doc LightRAG live verification CLI (`scripts/triage_private_inbox.py`).

Security & Privacy Invariant:
  - Reads private metadata from `~/.mediapilot/ammo_inbox/fde_viral_all_meta.json` (or `--inbox`).
  - Persists triaged Domain Packs strictly outside the git repository under
    `~/.mediapilot/domain_packs/` (or `--packs-dir`).
  - Emits ONLY PII-redacted aggregate statistics & structural abstractions to `--summary-out`
    (zero author handles, zero raw URLs, zero raw Douyin IDs, zero host username paths).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import sys
import time
from dataclasses import replace
from pathlib import Path
from typing import Any, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import Settings  # noqa: E402
from app.knowledge.domain_pack import DomainPackManager  # noqa: E402
from app.knowledge.lightrag_index import (  # noqa: E402
    KnowledgeQueryRequest,
    KnowledgeVaultIndex,
)
from app.knowledge.parent_store import (  # noqa: E402
    ParentIngestRequest,
    ParentStore,
    compute_full_text_sha256,
)
from app.knowledge.triage import (  # noqa: E402
    ViralBatchTriageEngine,
    build_sanitized_triage_summary,
)


def run_private_triage_and_probe(
    *,
    inbox_path: Path,
    packs_dir: Path,
    probe_lightrag_20: bool = False,
    probe_work_dir: Path | None = None,
) -> dict[str, Any]:
    if not inbox_path.is_file():
        raise FileNotFoundError(f"Private inbox file not found: {inbox_path.name}")

    raw_data = json.loads(inbox_path.read_text(encoding="utf-8"))
    items: list[dict[str, Any]] = (
        raw_data if isinstance(raw_data, list) else list(raw_data.values())
    )

    # Fresh clean rebuild of private out-of-repo domain_packs directory
    if packs_dir.exists():
        shutil.rmtree(packs_dir)
    packs_dir.mkdir(parents=True, exist_ok=True)

    parent_store = ParentStore(packs_dir)
    pack_manager = DomainPackManager(parent_store, auto_seed=True)
    triage_engine = ViralBatchTriageEngine(parent_store, pack_manager)

    t0 = time.perf_counter()
    report = triage_engine.triage_batch(
        items,
        persist=True,
        write_filtered_noise_dir=packs_dir / "filtered_noise",
    )
    triage_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    sanitized = build_sanitized_triage_summary(
        report,
        parent_store,
        sample_limit_per_pack=5,
    )
    sanitized["triage_elapsed_ms"] = triage_ms

    if probe_lightrag_20:
        base_settings = Settings.from_env()
        work_root = probe_work_dir or (packs_dir / "_lightrag_probe_20")
        if work_root.exists():
            shutil.rmtree(work_root)
        work_root.mkdir(parents=True, exist_ok=True)

        # Build an isolated 20-doc store containing strictly the top 20 longest triaged
        # real `fde_enterprise` transcripts for a clean empirical LightRAG cross-industry test.
        triaged_ent = sorted(
            [
                d
                for d in parent_store.list_documents("fde_enterprise", category="viral_scripts")
                if d.doc_id.startswith("kb_triage_")
            ],
            key=lambda x: (-len(x.full_text), x.doc_id),
        )[:20]

        probe_store = ParentStore(work_root / "packs")
        _ = DomainPackManager(probe_store, auto_seed=False)
        for doc in triaged_ent:
            probe_store.put_document(
                ParentIngestRequest(
                    pack_id="fde_enterprise",
                    category="viral_scripts",
                    doc_id=doc.doc_id,
                    title=doc.title,
                    full_text=doc.full_text,
                    tags=doc.tags,
                    structured_meta=doc.structured_meta,
                    outlier_multiplier=doc.outlier_multiplier,
                )
            )

        live_settings = replace(
            base_settings,
            data_dir=work_root / "runtime_data",
            knowledge_dir_override=work_root,
            offline_mode=False,
            allow_live_network_llm=True,
            embedding_provider="gemini",
            embedding_model="gemini-embedding-2",
            ammo_backend="lightrag",
        )
        probe_index = KnowledgeVaultIndex(
            live_settings,
            probe_store,
            index_root=work_root / "indices",
        )
        try:
            t_build = time.perf_counter()
            graph_stats = asyncio.run(
                probe_index.build_lightrag_workspace_async(
                    "fde_enterprise",
                    "viral_scripts",
                    max_docs=20,
                )
            )
            build_ms = round((time.perf_counter() - t_build) * 1000.0, 1)

            cross_query = "传统制造业与中小工厂老板业务流程数据没理清、跨系统手工搬数据怎么切入定制交付算回本账？"
            q_res = probe_index.query(
                KnowledgeQueryRequest(
                    pack_id="fde_enterprise",
                    query=cross_query,
                    categories=["viral_scripts"],
                    top_k=3,
                    mode="lightrag",
                )
            )
            sanitized["lightrag_top20_probe"] = {
                "sample_size": len(triaged_ent),
                "workspace": graph_stats["workspace"],
                "graph_nodes": graph_stats["graph_nodes"],
                "graph_edges": graph_stats["graph_edges"],
                "index_build_ms": build_ms,
                "query": cross_query,
                "backend_used": q_res.backend_used,
                "embedding_model": q_res.embedding_model,
                "query_latency_ms": q_res.latency_ms,
                "top3_sanitized_hits": [
                    {
                        "doc_hash_prefix": h.sha256[:12],
                        "char_count": h.char_count,
                        "untruncated_verified": (
                            h.untruncated_verified
                            and compute_full_text_sha256(h.full_text) == h.sha256
                        ),
                        "final_score": h.final_score,
                        "matched_graph_cues": h.matched_graph_cues,
                        "industry_archetype": str(
                            h.structured_meta.get("industry") or "企业落地场景"
                        )[:40],
                        "tags": h.tags[:4],
                    }
                    for h in q_res.hits
                ],
            }
        finally:
            probe_index.close()

    return sanitized


def main(argv: Sequence[str] | None = None) -> int:
    default_home_mp = Path.home() / ".mediapilot"
    parser = argparse.ArgumentParser(description="Clean & triage private viral inbox outside Git")
    parser.add_argument(
        "--inbox",
        type=Path,
        default=default_home_mp / "ammo_inbox" / "fde_viral_all_meta.json",
    )
    parser.add_argument(
        "--packs-dir",
        type=Path,
        default=default_home_mp / "domain_packs",
    )
    parser.add_argument("--probe-lightrag-20", action="store_true")
    parser.add_argument("--probe-work-dir", type=Path, default=None)
    parser.add_argument("--summary-out", type=Path, default=None)
    args = parser.parse_args(argv)

    summary = run_private_triage_and_probe(
        inbox_path=args.inbox,
        packs_dir=args.packs_dir,
        probe_lightrag_20=args.probe_lightrag_20,
        probe_work_dir=args.probe_work_dir,
    )

    if args.summary_out is not None:
        args.summary_out.parent.mkdir(parents=True, exist_ok=True)
        args.summary_out.write_text(
            json.dumps(summary, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
