"""Tests for WorkBuddy 3-tier explicit Markdown memory and CAS Revision DAG."""

from __future__ import annotations

from pathlib import Path

from app.core.state_dag import EpisodeDAGStore
from app.memory.store import MemoryStore
from app.schemas import BeatUpdateRequest, MemoryTier


def test_three_tier_memory_initializes_edits_and_distills(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory")
    docs = store.read_all()
    assert [d.tier for d in docs] == [MemoryTier.SOUL, MemoryTier.TASTE, MemoryTier.FLIGHT_LOG]
    assert "PILOT SOUL" in docs[0].content
    assert "#0A0A09" in docs[1].content

    updated = store.write(MemoryTier.SOUL, "# PILOT SOUL\n- 只讲真实装柜对账，不说套话。\n")
    assert "只讲真实装柜对账" in updated.content

    distilled = store.distill(
        summary="确认首镜 4.2s 钩子与 0.4s 停顿。",
        taste_rule="数字对比特写保留 0.9s 静默压场。",
    )
    taste_doc = next(d for d in distilled if d.tier == MemoryTier.TASTE)
    log_doc = next(d for d in distilled if d.tier == MemoryTier.FLIGHT_LOG)
    assert "0.9s 静默压场" in taste_doc.content
    assert "确认首镜 4.2s 钩子" in log_doc.content


def test_cas_dag_single_beat_and_full_episode_rollback(tmp_path: Path) -> None:
    dag = EpisodeDAGStore(tmp_path / "cas", tmp_path / "episodes")
    ep_id = "ep-sample-ledger-01"

    head1, revs1 = dag.get_episode(ep_id)
    assert len(revs1) == 1
    assert revs1[0].rev_label == "REV 01"
    orig_beat1 = head1.beats[0].spoken_text
    orig_beat2 = head1.beats[1].spoken_text

    # REV 02: revise beat-01
    head2, rev2, _ = dag.update_beat(
        ep_id,
        "beat-01",
        BeatUpdateRequest(spoken_text="上个月发走的高柜到港拆箱，当场少了整整两板货。", note="Tighten hook"),
    )
    assert rev2.rev_label == "REV 02"
    assert rev2.parent_hash == revs1[0].blob_hash
    assert head2.beats[0].spoken_text.startswith("上个月发走的高柜到港拆箱")

    # REV 03: revise beat-02
    head3, rev3, _ = dag.update_beat(
        ep_id,
        "beat-02",
        BeatUpdateRequest(spoken_text="手写装箱单、货代水单、微信临时改数，三张纸各唱各的调。", note="Sharpen beat 2"),
    )
    assert rev3.rev_label == "REV 03"
    assert head3.beats[1].spoken_text.endswith("各唱各的调。")

    # REV 04: single-beat rollback ONLY beat-01 back to REV 01 while preserving beat-02 from REV 03
    head4, rev4, revs4 = dag.rollback(ep_id, target_rev=1, beat_id="beat-01")
    assert rev4.rev_label == "REV 04"
    assert len(revs4) == 4
    assert head4.beats[0].spoken_text == orig_beat1
    assert head4.beats[1].spoken_text == head3.beats[1].spoken_text

    # REV 05: full-episode rollback back to REV 01
    head5, rev5, revs5 = dag.rollback(ep_id, target_rev=1, beat_id=None)
    assert rev5.rev_label == "REV 05"
    assert len(revs5) == 5
    assert head5.beats[0].spoken_text == orig_beat1
    assert head5.beats[1].spoken_text == orig_beat2
