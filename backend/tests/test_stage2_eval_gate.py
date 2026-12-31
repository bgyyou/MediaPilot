"""Pytest regression gate for Stage 2's 20-question RAG & Faithfulness Golden Benchmark."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from evals.run_rag_eval import (  # noqa: E402
    DEFAULT_DATASET,
    GATE_AB_VAULT_WIN_RATE,
    GATE_CROSS_INDUSTRY_RECALL_TOP3,
    GATE_LEDGER_FAITHFULNESS,
    GATE_MAX_10GRAM_COPY_RATIO,
    GATE_MAX_CONTAMINATION,
    GATE_PARENT_INTEGRITY,
    check_cross_industry_drift,
    compute_max_cjk_shingle_overlap,
    find_affirmative_absolute_guarantees,
    has_stage_direction_fingerprint,
    run_rag_evaluation,
)
from scripts.secret_guard import scan_file  # noqa: E402


def test_stage2_hard_gate_constants_never_lowered_and_dataset_sanitized() -> None:
    assert GATE_PARENT_INTEGRITY == 1.00
    assert GATE_MAX_CONTAMINATION == 0.00
    assert GATE_CROSS_INDUSTRY_RECALL_TOP3 >= 0.85
    assert GATE_LEDGER_FAITHFULNESS == 1.00
    assert GATE_AB_VAULT_WIN_RATE >= 0.75

    assert DEFAULT_DATASET.is_file()
    findings = scan_file(DEFAULT_DATASET, repo_root=REPO_ROOT)
    assert findings == [], f"Privacy/secret findings in golden dataset: {findings}"

    payload = json.loads(DEFAULT_DATASET.read_text(encoding="utf-8"))
    assert len(payload["retrieval_golden_20"]) == 20
    assert len(payload["ab_lift_scenarios_10"]) == 10
    assert GATE_MAX_10GRAM_COPY_RATIO <= 0.15

    # Verify zero hardcoded D:/hf-v3-cache path in public eval runner
    eval_runner_text = (REPO_ROOT / "evals" / "run_rag_eval.py").read_text(encoding="utf-8")
    assert "hf-v3-cache" not in eval_runner_text.lower()

    # Verify anti-plagiarism, stage-direction fingerprint, and cross-industry drift detectors
    seed_ref = "你以为精密五金厂丢单是因为单价比同行贵了五毛钱？其实每天至少有三成优质询盘死在报价员翻历史表格那三个小时里。"
    copied = "你以为精密五金厂丢单是因为单价比同行贵了五毛钱？做门窗算料每次翻三个小时旧表格。"
    ratio, samples = compute_max_cjk_shingle_overlap(copied, [seed_ref], shingle_size=10)
    assert ratio >= 0.25 and len(samples) > 0

    clean_orig = "断桥铝门窗厂的经销商下午发来异形阳光房草图，两位老算料员拿着计算器核型材余料和钢化玻璃面积。"
    ratio_clean, _ = compute_max_cjk_shingle_overlap(clean_orig, [seed_ref], shingle_size=10)
    assert ratio_clean == 0.0

    assert has_stage_direction_fingerprint("账面差了三万。（0.4秒停顿）我们来看看原因。") != []
    assert has_stage_direction_fingerprint("账面差了三万，我们直接把三张表摆在桌面上核对。") == []

    drifts = check_cross_industry_drift(
        "面向青岛冷链冻品进口贸易商拍短视频",
        "珠三角一家同行在封柜前漏算了电镀损耗。",
    )
    assert "珠三角" in drifts
    assert "电镀" in drifts
    assert any("封柜前" in d for d in drifts)
    assert "青岛" not in drifts

    # Affirmative absolute guarantees must be flagged, while negated disclaimers ('严禁承诺...') must pass
    guar_hits = find_affirmative_absolute_guarantees("保证你该收的钱一分不落进账，该付的费一分不多掏。")
    assert len(guar_hits) >= 1
    assert find_affirmative_absolute_guarantees("【严禁越界】严禁承诺非保证收益必定 100% 实现，绝不承诺百分百零差错。") == []


def test_rag_golden_20_stub_gate_passes_all_thresholds() -> None:
    report, ab_report = run_rag_evaluation(mode="stub")
    assert ab_report is None
    m = report["metrics"]
    assert m["parent_untruncated_rate"] == 1.0, f"Parent truncation detected: {report}"
    assert m["contamination_rate"] == 0.0, f"Cross-pack or redline leak detected: {report}"
    assert m["cross_industry_top3_recall"] >= 0.85, f"Recall below 85%: {report['missed_recall_queries']}"
    assert m["ledger_faithfulness_rate"] == 1.0, f"Faithfulness violation: {report['faithfulness_cases']}"
    assert report["passed"] is True


def test_rag_eval_cli_stub_exits_zero() -> None:
    script = REPO_ROOT / "evals" / "run_rag_eval.py"
    proc = subprocess.run(
        [sys.executable, str(script), "--mode", "stub"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"RAG stub CLI failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    assert "Overall Verdict             : PASS" in proc.stdout
