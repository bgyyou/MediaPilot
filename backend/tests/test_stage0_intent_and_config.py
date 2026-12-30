"""Stage 0 tests for PiRuntimeBridge, 3-tier /api/v1/intent loop, RevisionRecord tree fields, and out-of-repo ~/.mediapilot/.env config safety."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.schemas import RevisionRecord


def test_out_of_repo_env_precedence_and_zero_secret_leakage(tmp_path: Path) -> None:
    # Build synthetic keys dynamically so secret_guard.py stays 0 findings.
    synthetic_aq = "A" + "Q." + "Stage0TestKeyBodyAbCdEfGhIjKlMnOpQr1234"
    synthetic_sk = "sk" + "-" + "ProjectFallbackKey1234567890abcdef"
    override_aq = "A" + "Q." + "ProcessOverrideKey9876543210ZyXwVuTsRq"

    user_env = tmp_path / ".mediapilot" / ".env"
    user_env.parent.mkdir(parents=True)
    user_env.write_text(
        f"GEMINI_API_KEY={synthetic_aq}\nEMBEDDING_MODEL=gemini-embedding-2\n",
        encoding="utf-8",
    )

    proj_env = tmp_path / "project.env"
    proj_env.write_text(
        f"GEMINI_API_KEY=your_key_here\nLLM_API_KEY={synthetic_sk}\nLLM_MODEL=gemini-3-flash-preview\n",
        encoding="utf-8",
    )

    # 1. ~/.mediapilot/.env overrides project .env while inheriting project fallback keys
    settings = Settings.from_env(
        environ={},
        user_env_path=user_env,
        project_env_path=proj_env,
    )
    assert settings.llm_provider == "gemini"
    assert settings.llm_model == "gemini-3-flash-preview"
    assert settings.llm_lite_model == "gemini-3.5-flash-lite"
    assert settings.embedding_provider == "gemini"
    assert settings.embedding_model == "gemini-embedding-2"
    assert settings.embedding_dim == 3072
    assert settings.has_configured_key is True
    # Stage 0 never allows outbound live LLM HTTP calls
    assert settings.has_live_llm is False

    # 2. Explicit process environment overrides ~/.mediapilot/.env
    settings_override = Settings.from_env(
        environ={"GEMINI_API_KEY": override_aq},
        user_env_path=user_env,
        project_env_path=proj_env,
    )
    assert settings_override.gemini_api_key == override_aq

    # 3. Verify secret values NEVER appear in repr/str/public_summary/API endpoints
    for text_repr in (repr(settings), str(settings), str(settings.public_summary())):
        assert synthetic_aq not in text_repr
        assert synthetic_sk not in text_repr

    app = create_app(data_dir=tmp_path / "runtime_data", settings=settings)
    client = TestClient(app)

    for endpoint in ("/healthz", "/api/v1/runtime/status", "/api/v1/events?once=true"):
        res = client.get(endpoint)
        assert res.status_code == 200
        assert synthetic_aq not in res.text
        assert synthetic_sk not in res.text


def test_revision_record_tree_fields_and_legacy_compatibility(tmp_path: Path) -> None:
    # Legacy serialized JSON without rev_id / branch_id / parent_rev_id / pi_entry_id still loads
    legacy = RevisionRecord.model_validate(
        {
            "rev_number": 1,
            "rev_label": "REV 01",
            "blob_hash": "abcdef1234567890abcdef",
            "parent_hash": None,
            "summary": "Legacy init",
            "changed_beat_id": None,
        }
    )
    assert legacy.rev_id == "rev_0001_abcdef1234"
    assert legacy.branch_id == "main"
    assert legacy.parent_rev_id is None
    assert legacy.pi_entry_id is None

    client = TestClient(create_app(data_dir=tmp_path / "runtime_data"))
    ep_id = "ep-sample-ledger-01"
    initial = client.get(f"/api/v1/episodes/{ep_id}").json()["current_revision"]
    assert initial["rev_id"].startswith("rev_0001_")
    assert initial["branch_id"] == "main"
    assert initial["parent_rev_id"] is None
    assert initial["pi_entry_id"] is None

    updated = client.post(
        f"/api/v1/episodes/{ep_id}/beats/beat-02",
        json={"spoken_text": "工厂手写单、货代水单、聊天改数，三张纸从来没平过账。"},
    ).json()["current_revision"]
    assert updated["rev_id"].startswith("rev_0002_")
    assert updated["branch_id"] == "main"
    assert updated["parent_rev_id"] == initial["rev_id"]
    assert updated["pi_entry_id"] is None


def test_intent_tier1_selected_text_timecode_anchor_undo_and_distillation(tmp_path: Path) -> None:
    client = TestClient(create_app(data_dir=tmp_path / "runtime_data"))
    ep_id = "ep-sample-ledger-01"

    before = client.get(f"/api/v1/episodes/{ep_id}").json()
    orig_beat2 = before["episode"]["beats"][1]["spoken_text"]
    assert "三张纸从来没对上过" in orig_beat2

    # Playback at 6.4s (without focused_shot_id) must anchor onto beat-02 (4.2s..9.3s)
    res = client.post(
        "/api/v1/intent",
        json={
            "episode_id": ep_id,
            "utterance": "这句太书面，换老板大白话；以后别用书面公文腔",
            "focus": {
                "active_stage": "script",
                "focused_shot_id": None,
                "playback_sec": 6.4,
                "selected_text": "三张纸从来没对上过",
                "selected_range": [26, 35],
            },
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["execution_tier"] == "tier1_silent"
    assert body["resolved_target"]["beat_id"] == "beat-02"
    assert body["resolved_target"]["scope"] == "selected_text"
    assert body["undo_rev_number"] == 1
    assert body["new_rev_number"] == 2
    assert body["pi_entry_id"] == "entry_0001"
    assert body["next_cta"]["label"] == "去配音 →"
    assert body["next_cta"]["target_stage"] == "voice"

    new_beat2 = body["episode_detail"]["episode"]["beats"][1]["spoken_text"]
    assert new_beat2 != orig_beat2
    # Surrounding prefix of beat-02 remains intact
    assert new_beat2.startswith("不是货丢了，是工厂手写装箱单")

    # Preference rule was automatically distilled into TASTE_MEMORY.md
    taste = client.get("/api/v1/memory/taste").json()
    assert "以后别用书面公文腔" in taste["content"]

    # 1-click undo via rollback restores exact original beat-02 text
    undone = client.post(
        f"/api/v1/episodes/{ep_id}/rollback",
        json={"target_rev": body["undo_rev_number"], "beat_id": "beat-02"},
    )
    assert undone.status_code == 200
    assert undone.json()["episode"]["beats"][1]["spoken_text"] == orig_beat2


def test_intent_tier2_fork_options_do_not_mutate_until_chosen(tmp_path: Path) -> None:
    client = TestClient(create_app(data_dir=tmp_path / "runtime_data"))
    ep_id = "ep-sample-ledger-01"

    res = client.post(
        "/api/v1/intent",
        json={
            "episode_id": ep_id,
            "utterance": "给我三个不同的画面方案挑一个",
            "focus": {
                "active_stage": "visual",
                "focused_shot_id": "beat-02",
                "playback_sec": 5.0,
            },
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["execution_tier"] == "tier2_fork"
    assert 2 <= len(body["fork_options"]) <= 3
    assert body["fork_options"][0]["thumbnail_url"] == "/editorial/slate-01-warehouse.webp"
    assert body["next_cta"]["label"] == "看成片 →"
    assert body["next_cta"]["target_stage"] == "reel"

    # Episode revision count remains 1 (not mutated yet)
    revs = client.get(f"/api/v1/episodes/{ep_id}/revisions").json()
    assert len(revs) == 1


def test_intent_tier3_confirmation_loop_and_token_replay_protection(tmp_path: Path) -> None:
    client = TestClient(create_app(data_dir=tmp_path / "runtime_data"))
    ep_id = "ep-sample-ledger-01"

    res = client.post(
        "/api/v1/intent",
        json={
            "episode_id": ep_id,
            "utterance": "这里换成真录屏演示对账单",
            "focus": {
                "active_stage": "visual",
                "focused_shot_id": "beat-02",
                "playback_sec": 6.0,
            },
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["execution_tier"] == "tier3_confirm"
    spec = body["confirm_spec"]
    assert spec is not None
    assert spec["estimated_seconds"] > 0
    assert spec["affected_beats"] == ["beat-02"]
    token = spec["confirm_token"]

    # Still REV 01 before confirmation
    assert len(client.get(f"/api/v1/episodes/{ep_id}/revisions").json()) == 1

    # Wrong episode_id -> 400
    wrong_ep = client.post(
        "/api/v1/intent/confirm",
        json={"episode_id": "ep-sample-swatch-02", "confirm_token": token},
    )
    assert wrong_ep.status_code == 400

    # Valid confirmation -> commits REV 02 with computer_use_capture and pi_entry_id
    confirmed = client.post(
        "/api/v1/intent/confirm",
        json={"episode_id": ep_id, "confirm_token": token},
    )
    assert confirmed.status_code == 200
    cbody = confirmed.json()
    assert cbody["new_rev_number"] == 2
    assert cbody["pi_entry_id"] is not None
    beat2 = cbody["episode_detail"]["episode"]["beats"][1]
    assert beat2["source_kind"] == "computer_use_capture"

    # Reusing consumed token -> 404
    reused = client.post(
        "/api/v1/intent/confirm",
        json={"episode_id": ep_id, "confirm_token": token},
    )
    assert reused.status_code == 404
