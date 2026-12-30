"""FastAPI contract tests covering REST, dynamic flight checkpoints, specialists, and SSE."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app


def _make_client(tmp_path: Path) -> TestClient:
    app = create_app(data_dir=tmp_path / "runtime_data")
    return TestClient(app)


def test_health_proposals_skills_and_vault(tmp_path: Path) -> None:
    client = _make_client(tmp_path)

    health = client.get("/healthz")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    proposals = client.get("/api/v1/proposals")
    assert proposals.status_code == 200
    items = proposals.json()
    assert len(items) == 3
    assert items[0]["index_code"] == "01"
    assert items[0]["is_sample_slate"] is True

    skills = client.get("/api/v1/skills")
    assert skills.status_code == 200
    assert len(skills.json()) >= 5

    resolved = client.post(
        "/api/v1/skills/resolve",
        json={"intent": "审核 9:16 视觉构图并做审片质检", "segment_code": "VISUAL"},
    )
    assert resolved.status_code == 200
    assert 1 <= len(resolved.json()["selected_skills"]) <= 2

    vault = client.get("/api/v1/vault")
    assert vault.status_code == 200
    vdata = vault.json()
    assert len(vdata["voice_personas"]) >= 2
    assert len(vdata["style_dna_packs"]) >= 2
    assert len(vdata["ammo_lattice"]) >= 3


def test_memory_put_and_director_dynamic_checkpoint_flow(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    ep_id = "ep-sample-ledger-01"

    put_res = client.put(
        "/api/v1/memory/soul",
        json={"content": "# PILOT SOUL\n- 外贸老板口吻，讲真账。\n"},
    )
    assert put_res.status_code == 200
    assert "讲真账" in put_res.json()["content"]

    plan = client.get(f"/api/v1/director/plan/{ep_id}").json()
    assert plan["segments"][0]["status"] == "active"

    # Insert custom director segment dynamically
    inserted = client.post(
        "/api/v1/director/plan",
        json={
            "episode_id": ep_id,
            "action": "insert",
            "custom_title": "货代水单特写复核",
            "custom_objective": "核对 48 箱差额在 9:16 监视器中的可读性。",
        },
    )
    assert inserted.status_code == 200
    titles = [s["title"] for s in inserted.json()["segments"]]
    assert "货代水单特写复核" in titles

    # Confirm active segment -> advances next segment to active
    confirmed = client.post(
        "/api/v1/director/plan",
        json={"episode_id": ep_id, "action": "confirm", "user_note": "首镜台词已锁定"},
    )
    assert confirmed.status_code == 200
    segs = confirmed.json()["segments"]
    assert segs[0]["status"] == "confirmed"
    assert segs[1]["status"] == "active"

    # Skip the newly active custom segment
    skipped = client.post(
        "/api/v1/director/plan",
        json={"episode_id": ep_id, "action": "skip"},
    )
    assert skipped.status_code == 200
    assert skipped.json()["segments"][1]["status"] == "skipped"


def test_beat_revision_rollback_specialists_and_sse(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    ep_id = "ep-sample-ledger-01"

    revised = client.post(
        f"/api/v1/episodes/{ep_id}/beats/beat-01",
        json={
            "spoken_text": "上个月发出的一条高柜到港清点，账面居然凭空少了两板货。",
            "active_variant_id": "var-1b",
            "note": "Test variant switch + copy tighten",
        },
    )
    assert revised.status_code == 200
    body = revised.json()
    assert body["current_revision"]["rev_label"] == "REV 02"
    assert body["episode"]["beats"][0]["active_variant_id"] == "var-1b"

    revs = client.get(f"/api/v1/episodes/{ep_id}/revisions")
    assert revs.status_code == 200
    assert len(revs.json()) == 2

    critic = client.post(
        "/api/v1/specialists/RuthlessCritic/run",
        json={"episode_id": ep_id},
    )
    assert critic.status_code == 200
    assert critic.json()["status"] == "approved"

    artist = client.post(
        "/api/v1/specialists/VisualCodeArtist/run",
        json={"episode_id": ep_id, "beat_id": "beat-01"},
    )
    assert artist.status_code == 200
    assert artist.json()["payload"]["canvas_hex"] == "#0A0A09"

    rolled = client.post(
        f"/api/v1/episodes/{ep_id}/rollback",
        json={"target_rev": 1, "beat_id": "beat-01"},
    )
    assert rolled.status_code == 200
    assert rolled.json()["current_revision"]["rev_label"] == "REV 03"
    assert rolled.json()["episode"]["beats"][0]["active_variant_id"] == "var-1a"

    sse = client.get("/api/v1/events?once=true")
    assert sse.status_code == 200
    assert "text/event-stream" in sse.headers["content-type"]
    assert "event: studio_ready" in sse.text
