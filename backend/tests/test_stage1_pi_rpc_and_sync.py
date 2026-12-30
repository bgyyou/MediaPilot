"""Stage 1 tests for PiRpcRuntimeBridge, SessionManager <-> CAS 1:1 sync, 4-layer intent routing, undo distillation, and KV-cache prefix invariance."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.runtime.pi_rpc_bridge import PiRpcRuntimeBridge, locate_pi_cli_bundle


def _make_stage1_settings(tmp_path: Path, *, mode: str = "pi_rpc") -> Settings:
    return Settings(
        data_dir=tmp_path / "runtime_data",
        runtime_bridge_mode=mode,  # type: ignore[arg-type]
        offline_mode=False,
        allow_live_network_llm=False,
    )


def test_pi_rpc_full_episode_rollback_zero_memory_tear(tmp_path: Path) -> None:
    has_pi = locate_pi_cli_bundle() is not None
    settings = _make_stage1_settings(tmp_path, mode="pi_rpc" if has_pi else "stub")
    app = create_app(data_dir=settings.data_dir, settings=settings)

    with TestClient(app) as client:
        ep_id = "ep-sample-ledger-01"
        rev1_detail = client.get(f"/api/v1/episodes/{ep_id}").json()
        orig_beat2 = rev1_detail["episode"]["beats"][1]["spoken_text"]
        assert "三张纸从来没对上过" in orig_beat2

        # Modify beat-02 twice: REV 01 -> REV 02 -> REV 03
        r2 = client.post(
            f"/api/v1/episodes/{ep_id}/beats/beat-02",
            json={"spoken_text": "第二版修改：工厂单子跟货代水单差了四十八箱。"},
        )
        assert r2.status_code == 200
        assert r2.json()["current_revision"]["rev_label"] == "REV 02"

        r3 = client.post(
            f"/api/v1/episodes/{ep_id}/beats/beat-02",
            json={"spoken_text": "第三版修改：微信群临时改过的尾数没人填进总表。"},
        )
        assert r3.status_code == 200
        rev3 = r3.json()["current_revision"]
        assert rev3["rev_label"] == "REV 03"
        if has_pi:
            assert rev3["pi_entry_id"] is not None

        tree_before = client.get(f"/api/v1/episodes/{ep_id}/tree").json()
        assert tree_before["synced"] is True
        assert len(tree_before["nodes"]) == 3

        # Full-episode rollback back to REV 01 (must synchronously rewind CAS + Pi SessionManager branch)
        rb = client.post(
            f"/api/v1/episodes/{ep_id}/rollback",
            json={"target_rev": 1, "beat_id": None},
        )
        assert rb.status_code == 200
        rb_body = rb.json()
        assert rb_body["current_revision"]["rev_label"] == "REV 04"
        assert rb_body["episode"]["beats"][1]["spoken_text"] == orig_beat2

        # Immediately ask Pilot Bar "现在第 2 镜写的是什么" -> must match REV 01 100% (zero memory tear)
        ask = client.post(
            "/api/v1/intent",
            json={
                "episode_id": ep_id,
                "utterance": "现在第 2 镜写的是什么",
                "focus": {"active_stage": "script", "focused_shot_id": "beat-01", "playback_sec": 0.0},
            },
        )
        assert ask.status_code == 200
        ask_body = ask.json()
        assert orig_beat2 in ask_body["summary"]
        assert "第二版修改" not in ask_body["summary"]
        assert "第三版修改" not in ask_body["summary"]
        # Read-only inspection question must NOT advance revision count
        assert ask_body["new_rev_number"] == 4


def test_pi_rpc_single_beat_rollback_observation_and_crash_recovery(tmp_path: Path) -> None:
    has_pi = locate_pi_cli_bundle() is not None
    settings = _make_stage1_settings(tmp_path, mode="pi_rpc" if has_pi else "stub")
    app = create_app(data_dir=settings.data_dir, settings=settings)

    with TestClient(app) as client:
        ep_id = "ep-sample-ledger-01"
        orig = client.get(f"/api/v1/episodes/{ep_id}").json()["episode"]["beats"]
        orig_b1 = orig[0]["spoken_text"]

        client.post(
            f"/api/v1/episodes/{ep_id}/beats/beat-01",
            json={"spoken_text": "临时改掉第一镜：货柜到港清点差了两板。"},
        )
        client.post(
            f"/api/v1/episodes/{ep_id}/beats/beat-02",
            json={"spoken_text": "保留第二镜新台词：三单凑一块从来没平过账。"},
        )

        # Single-beat rollback on beat-01 preserves beat-02 and appends <beat_rollback> observation
        rb_beat = client.post(
            f"/api/v1/episodes/{ep_id}/rollback",
            json={"target_rev": 1, "beat_id": "beat-01"},
        )
        assert rb_beat.status_code == 200
        beats_after = rb_beat.json()["episode"]["beats"]
        assert beats_after[0]["spoken_text"] == orig_b1
        assert "保留第二镜新台词" in beats_after[1]["spoken_text"]

        if has_pi:
            session_jsonl = settings.sessions_dir / f"{ep_id}.jsonl"
            assert session_jsonl.is_file()
            raw_jsonl = session_jsonl.read_text(encoding="utf-8")
            assert "<beat_rollback" in raw_jsonl

            # Simulate unexpected Node child crash -> heartbeat must auto-restart and recover
            bridge = app.state.studio.pi_bridge
            assert isinstance(bridge, PiRpcRuntimeBridge)
            bridge.kill_process_for_recovery_test()

            hb = client.get("/api/v1/runtime/heartbeat")
            assert hb.status_code == 200
            hb_body = hb.json()
            assert hb_body["ok"] is True
            assert hb_body["restart_count"] >= 1


def test_fork_branch_undo_distillation_and_kv_cache_invariance(tmp_path: Path) -> None:
    has_pi = locate_pi_cli_bundle() is not None
    settings = _make_stage1_settings(tmp_path, mode="pi_rpc" if has_pi else "stub")
    app = create_app(data_dir=settings.data_dir, settings=settings)

    with TestClient(app) as client:
        ep_id = "ep-sample-ledger-01"

        # 1. Capture initial frozen prefix SHA-256
        rt0 = client.get("/api/v1/runtime/status").json()
        kv0 = rt0["kv_cache"]
        initial_hash = kv0["frozen_prefix_sha256"]
        assert len(initial_hash) == 64
        assert kv0["frozen_prefix_tokens_est"] >= 4096
        assert kv0["prefix_frozen_across_turns"] is True

        # 2. Load 3 specialist skills at tail + edit PILOT_SOUL.md mid-session -> prefix SHA-256 MUST stay identical
        for sk_id in ("owner_plain_speech", "cinema_pacing_cadence", "a24_visual_slate"):
            load_res = client.post(f"/api/v1/skills/{sk_id}/load")
            assert load_res.status_code == 200
            assert load_res.json()["frozen_prefix_sha256"] == initial_hash

        client.put(
            "/api/v1/memory/soul",
            json={"content": "# PILOT SOUL\n- 中途微调人设只走尾部 soul_delta，绝不破坏当前会话前缀缓存。\n"},
        )

        rt1 = client.get("/api/v1/runtime/status").json()
        kv1 = rt1["kv_cache"]
        assert kv1["frozen_prefix_sha256"] == initial_hash
        assert kv1["prefix_frozen_across_turns"] is True
        assert kv1["soul_delta_count"] == 1
        assert set(kv1["loaded_tail_skills"]) >= {
            "owner_plain_speech",
            "cinema_pacing_cadence",
            "a24_visual_slate",
        }

        # 3. Fork a branch and verify tree structure
        fork_res = client.post(
            f"/api/v1/episodes/{ep_id}/fork",
            json={"branch_id": "fork-hook-b", "from_rev": 1},
        )
        assert fork_res.status_code == 200
        assert fork_res.json()["current_revision"]["branch_id"] == "fork-hook-b"
        tree = client.get(f"/api/v1/episodes/{ep_id}/tree").json()
        assert "fork-hook-b" in tree["branches"]
        assert tree["active_branch"] == "fork-hook-b"

        # 4. Perform an edit then invoke POST /api/v1/intent/undo with correction feedback
        edit_res = client.post(
            "/api/v1/intent",
            json={
                "episode_id": ep_id,
                "utterance": "把这句改短一半",
                "focus": {"active_stage": "script", "focused_shot_id": None, "playback_sec": 5.0},
            },
        )
        assert edit_res.status_code == 200
        undo_target = edit_res.json()["undo_rev_number"]

        undo_res = client.post(
            "/api/v1/intent/undo",
            json={
                "episode_id": ep_id,
                "target_rev": undo_target,
                "beat_id": "beat-02",
                "correction_note": "以后别用反问句开头",
            },
        )
        assert undo_res.status_code == 200
        ubody = undo_res.json()
        assert ubody["rolled_back"] is True
        assert ubody["distilled_rule"] is not None
        assert "以后别用反问句开头" in ubody["distilled_rule"]

        taste_md = client.get("/api/v1/memory/taste").json()["content"]
        flight_md = client.get("/api/v1/memory/flight_log").json()["content"]
        assert "以后别用反问句开头" in taste_md
        assert "[20" in taste_md  # dated rule [YYYY-MM-DD]
        assert "以后别用反问句开头" in flight_md


def test_anti_overreach_negation_meta_word_and_cross_beat_selection(tmp_path: Path) -> None:
    settings = _make_stage1_settings(tmp_path, mode="stub")
    app = create_app(data_dir=settings.data_dir, settings=settings)

    with TestClient(app) as client:
        ep_id = "ep-sample-ledger-01"

        # 1. Negated episode keyword ("别动整片，只把这句改短一点") at 00:05 -> Tier 1 beat-02, NOT Tier 3 episode!
        r_neg = client.post(
            "/api/v1/intent",
            json={
                "episode_id": ep_id,
                "utterance": "别动整片，只把这句改短一点",
                "focus": {"active_stage": "script", "focused_shot_id": None, "playback_sec": 5.0},
            },
        ).json()
        assert r_neg["execution_tier"] == "tier1_silent"
        assert r_neg["resolved_target"]["beat_id"] == "beat-02"
        assert r_neg["resolved_target"]["scope"] == "beat"

        # 2. Meta-quoted word edit ("把台词里的水单两个字改成提单") -> Tier 1 text edit
        r_meta = client.post(
            "/api/v1/intent",
            json={
                "episode_id": ep_id,
                "utterance": "不用录屏，只把台词里的水单两个字改成提单",
                "focus": {"active_stage": "script", "focused_shot_id": "beat-02", "playback_sec": 5.2},
            },
        ).json()
        assert r_meta["execution_tier"] == "tier1_silent"
        assert r_meta["resolved_target"]["beat_id"] == "beat-02"

        # 3. Cross-beat selection across beat-03 tail and beat-04 head -> Tier 1 selected_text, zero overreach
        ep_beats = client.get(f"/api/v1/episodes/{ep_id}").json()["episode"]["beats"]
        cross_span = ep_beats[2]["spoken_text"][-10:] + "\n" + ep_beats[3]["spoken_text"][:12]
        r_cross = client.post(
            "/api/v1/intent",
            json={
                "episode_id": ep_id,
                "utterance": "把选中的跨镜衔接句改得更干脆",
                "focus": {
                    "active_stage": "script",
                    "focused_shot_id": "beat-03",
                    "playback_sec": 12.0,
                    "selected_text": cross_span,
                },
            },
        ).json()
        assert r_cross["execution_tier"] == "tier1_silent"
        assert r_cross["resolved_target"]["beat_id"] == "beat-03"
        assert r_cross["resolved_target"]["scope"] == "selected_text"
