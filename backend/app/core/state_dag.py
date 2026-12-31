"""Content-Addressed Storage (CAS) pool & immutable Revision DAG for Episodes."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from uuid import uuid4

from app.schemas import (
    Beat,
    BeatCreateRequest,
    BeatsReorderRequest,
    BeatUpdateRequest,
    BeatVariant,
    BgmPresetId,
    EpisodeProposal,
    EpisodeSnapshot,
    EpisodeTreeResponse,
    PauseCue,
    RevisionRecord,
    RevisionTreeNode,
    VideoThemeId,
    VoicePacePreset,
    utc_now_iso,
)


class CASPool:
    """SHA-256 content-addressed immutable JSON blob pool."""

    def __init__(self, cas_dir: Path) -> None:
        self.cas_dir = cas_dir
        self.cas_dir.mkdir(parents=True, exist_ok=True)

    def put_json(self, payload: dict[str, object]) -> str:
        canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        blob_path = self.cas_dir / f"{digest}.json"
        if not blob_path.exists():
            blob_path.write_text(canonical, encoding="utf-8")
        return digest

    def get_json(self, digest: str) -> dict[str, object]:
        blob_path = self.cas_dir / f"{digest}.json"
        if not blob_path.exists():
            raise KeyError(f"CAS blob not found: {digest}")
        raw = blob_path.read_text(encoding="utf-8")
        verified = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        if verified != digest:
            raise ValueError(f"CAS integrity mismatch for blob {digest}")
        return json.loads(raw)


def _format_timecode(total_seconds: float, fps: int = 30) -> str:
    whole = int(total_seconds)
    mins = whole // 60
    secs = whole % 60
    frames = int(round((total_seconds - whole) * fps)) % fps
    return f"{mins:02d}:{secs:02d}:{frames:02d}"


def _recompute_timecodes(beats: list[Beat], fps: int = 30) -> list[Beat]:
    cursor = 0.0
    updated: list[Beat] = []
    for idx, beat in enumerate(beats, start=1):
        updated.append(
            beat.model_copy(
                update={
                    "scene_index": idx,
                    "timecode": _format_timecode(cursor, fps=fps),
                }
            )
        )
        cursor += beat.duration_sec
    return updated


def _make_rev_id(rev_number: int, blob_hash: str) -> str:
    return f"rev_{rev_number:04d}_{blob_hash[:10]}"


def _seed_sample_episodes() -> tuple[list[EpisodeSnapshot], dict[str, dict[str, str]]]:
    """Build sanitized open-source Sample Slates with zero private data and zero main-stage jargon."""
    ep1_beats = _recompute_timecodes(
        [
            Beat(
                beat_id="beat-01",
                scene_index=1,
                timecode="00:00:00",
                duration_sec=4.2,
                spoken_text="上个月发走的一条高柜，货都到港了，仓库对账才发现少了整整两板货。",
                pause_cues=[PauseCue(kind="PAUSE", seconds=0.22, position="after")],
                visual_directive="暖黑全幅字幕入场，右上角叠出两行装箱单号差异线，极细朱砂红标记漏箱。",
                framing_label="开场静帧 · 账单缺口",
                lufs_target=-14.0,
                active_variant_id="var-1a",
                source_kind="ai_image_still",
                voice_mood="平实算账",
                variants=[
                    BeatVariant(
                        variant_id="var-1a",
                        label="方案 A · 暗房账单裁切",
                        composition="1px 象牙白账单网格 + 右侧朱砂红缺口标记",
                        camera_note="静止定焦 50mm · 无推拉",
                        headline_overlay="少了两板货",
                        sub_caption="402 号装箱单 vs 码头出库回执",
                        visual_motif="ledger_diff",
                    ),
                    BeatVariant(
                        variant_id="var-1b",
                        label="方案 B · 极简纯衬线片头",
                        composition="大留白高对比衬线字居中偏左，底部时间码",
                        camera_note="胶片淡入 0.3s · 零缩放",
                        headline_overlay="货已到港，账还没平",
                        sub_caption="第一镜 · 开场真实痛点",
                        visual_motif="quiet_slate",
                    ),
                ],
                source_evidence="402 号装箱单与码头出库回执核对记录",
            ),
            Beat(
                beat_id="beat-02",
                scene_index=2,
                timecode="00:04:06",
                duration_sec=5.1,
                spoken_text="不是货丢了，是工厂手写装箱单、货代水单、微信里改过的尾数，三张纸从来没对上过。",
                pause_cues=[
                    PauseCue(kind="PAUSE", seconds=0.18, position="inline"),
                    PauseCue(kind="SILENCE", seconds=0.26, position="after"),
                ],
                visual_directive="三栏极细发丝分割对比：工厂手写单 / 货代水单 / 聊天改数记录，停顿处画面归于静默。",
                framing_label="三单对照 · 差额特写",
                lufs_target=-14.0,
                active_variant_id="var-2a",
                source_kind="hyperframes_motion",
                voice_mood="略带无奈",
                variants=[
                    BeatVariant(
                        variant_id="var-2a",
                        label="方案 A · 三单并行压暗对比",
                        composition="左中右三张脱敏单据并排，仅高亮相差 48 箱一行",
                        camera_note="水平轻移 12px · 呼吸停顿定格",
                        headline_overlay="三张纸，三个数",
                        sub_caption="工厂 620 箱 / 货代 572 箱 / 尾数 +48",
                        visual_motif="split_invoice",
                    ),
                    BeatVariant(
                        variant_id="var-2b",
                        label="方案 B · 印章微距特写",
                        composition="暗房斜光扫过手写改数区域，四角准星锁住差额",
                        camera_note="85mm 微距定格 0.9s",
                        headline_overlay="48 箱去哪了",
                        sub_caption="静默九百毫秒 · 差额特写",
                        visual_motif="macro_stamp",
                    ),
                ],
                source_evidence="三方单据箱数冲突核对清单",
            ),
            Beat(
                beat_id="beat-03",
                scene_index=3,
                timecode="00:09:09",
                duration_sec=4.6,
                spoken_text="以前每到月底，会计和跟单熬到半夜一点，拿荧光笔一行一行划，划漏一行就白干半个月。",
                pause_cues=[PauseCue(kind="PAUSE", seconds=0.22, position="after")],
                visual_directive="低饱和暗调回执清单缓慢向上走纸，底部压入真实核对时刻凌晨一点十四分。",
                framing_label="深夜核单 · 走纸纪实",
                lufs_target=-14.0,
                active_variant_id="var-3a",
                source_kind="hyperframes_motion",
                voice_mood="冷静复盘",
                variants=[
                    BeatVariant(
                        variant_id="var-3a",
                        label="方案 A · 深夜核单纸带",
                        composition="等宽字体清单逐行扫过，异常行由朱砂红细线标出",
                        camera_note="匀速竖移 · 胶片暗调",
                        headline_overlay="划漏一行，白干半月",
                        sub_caption="人工逐行核单 · 01:14",
                        visual_motif="receipt_proof",
                    ),
                    BeatVariant(
                        variant_id="var-3b",
                        label="方案 B · 留白独白卡片",
                        composition="大面积暖黑留白 + 右下角单行等宽注释",
                        camera_note="静帧克制切换",
                        headline_overlay="半夜一点的荧光笔",
                        sub_caption="月底对账实录",
                        visual_motif="quiet_slate",
                    ),
                ],
                source_evidence="批发仓库月结核单耗时抽样记录",
            ),
            Beat(
                beat_id="beat-04",
                scene_index=4,
                timecode="00:13:27",
                duration_sec=5.0,
                spoken_text="后来我们把装柜前的单子拍成一张清单，谁改过数量、差了几箱、差在哪张单，三分钟全摆在台面上。",
                pause_cues=[PauseCue(kind="SILENCE", seconds=0.26, position="after")],
                visual_directive="真实桌面核对流程极简演示框：三栏数字齐平归零，差异项一目了然。",
                framing_label="真机实操 · 差异归零",
                lufs_target=-14.0,
                active_variant_id="var-4a",
                source_kind="computer_use_capture",
                voice_mood="平实算账",
                variants=[
                    BeatVariant(
                        variant_id="var-4a",
                        label="方案 A · 台面差异归零",
                        composition="上下分割账本：上方杂乱原始行，下方齐平核对表",
                        camera_note="定焦切入 · 0.9s 静默收口",
                        headline_overlay="三分钟，全摆台面",
                        sub_caption="差额归零 · 准许封柜",
                        visual_motif="ledger_diff",
                    ),
                    BeatVariant(
                        variant_id="var-4b",
                        label="方案 B · 货柜封签定格",
                        composition="极细封签编号与核验时刻，干净利落",
                        camera_note="硬切定格",
                        headline_overlay="封柜前，先平账",
                        sub_caption="装柜前核验通过",
                        visual_motif="macro_stamp",
                    ),
                ],
                source_evidence="装柜前 3 分钟预核对流程记录",
            ),
            Beat(
                beat_id="beat-05",
                scene_index=5,
                timecode="00:18:27",
                duration_sec=4.0,
                spoken_text="做外贸做批发，利润本来就薄，少算清一笔杂费，这一柜就算白跑。",
                pause_cues=[PauseCue(kind="PAUSE", seconds=0.24, position="after")],
                visual_directive="收尾大留白衬线金句，右下角极细信号点缓慢收束。",
                framing_label="片尾收口 · 衬线定格",
                lufs_target=-14.0,
                active_variant_id="var-5a",
                source_kind="ai_image_still",
                voice_mood="干脆收尾",
                variants=[
                    BeatVariant(
                        variant_id="var-5a",
                        label="方案 A · 电影片尾字幕卡",
                        composition="纯暖黑底 + 象牙白衬线收束句 + 细线落款",
                        camera_note="淡出至黑 0.5s",
                        headline_overlay="少算一笔，白跑一柜",
                        sub_caption="外贸装柜实录 · 终镜",
                        visual_motif="quiet_slate",
                    ),
                    BeatVariant(
                        variant_id="var-5b",
                        label="方案 B · 账本合页收口",
                        composition="底部保留精简三行账目汇总与总时长",
                        camera_note="静帧收尾",
                        headline_overlay="账平了，再发船",
                        sub_caption="全片二十三秒 · 账目齐平",
                        visual_motif="receipt_proof",
                    ),
                ],
                source_evidence="外贸单柜杂费与利润率核对摘要",
            ),
        ]
    )

    ep2_beats = _recompute_timecodes(
        [
            Beat(
                beat_id="beat-01",
                scene_index=1,
                timecode="00:00:00",
                duration_sec=4.4,
                spoken_text="样品寄出去十二箱，客户说颜色发灰，翻开聊天记录却找不到当初确认的是哪张色卡。",
                pause_cues=[PauseCue(kind="PAUSE", seconds=0.4, position="after")],
                visual_directive="双栏色卡编号并排对照，右上角标注缺失的确认时间戳。",
                framing_label="色卡双联 · 编号核查",
                lufs_target=-14.0,
                active_variant_id="var-e2-1a",
                source_kind="ai_image_still",
                voice_mood="平实算账",
                variants=[
                    BeatVariant(
                        variant_id="var-e2-1a",
                        label="方案 A · 色卡档案双联",
                        composition="左右对照两张纸面色号卡片，底部等宽日期",
                        camera_note="定焦 50mm",
                        headline_overlay="十二箱样，一张色卡",
                        sub_caption="19 号打样记录 · 缺少确认签字",
                        visual_motif="split_invoice",
                    ),
                ],
                source_evidence="19 号打样色卡确认单据归档记录",
            ),
            Beat(
                beat_id="beat-02",
                scene_index=2,
                timecode="00:04:12",
                duration_sec=4.8,
                spoken_text="改过三次的报价单全叫「最终版」，真正出货那天，车间拿到的是两周前那一版。",
                pause_cues=[PauseCue(kind="SILENCE", seconds=0.9, position="after")],
                visual_directive="叠层文件名列表逐行划掉旧版，留出唯一带编号的当前版本。",
                framing_label="真机实操 · 版本归档",
                lufs_target=-14.0,
                active_variant_id="var-e2-2a",
                source_kind="computer_use_capture",
                voice_mood="略带无奈",
                variants=[
                    BeatVariant(
                        variant_id="var-e2-2a",
                        label="方案 A · 版本号层叠账单",
                        composition="四行同名报价单文件堆叠，末行高亮唯一编号",
                        camera_note="停顿 0.9s 定格",
                        headline_overlay="到底哪个是最终版",
                        sub_caption="三份同名报价单 · 车间拿错旧版",
                        visual_motif="ledger_diff",
                    ),
                ],
                source_evidence="车间错拿旧版报价单复盘笔记",
            ),
            Beat(
                beat_id="beat-03",
                scene_index=3,
                timecode="00:09:06",
                duration_sec=4.2,
                spoken_text="现在每张打样单只认一个编号，改一次留一次底，扯皮直接清零。",
                pause_cues=[PauseCue(kind="PAUSE", seconds=0.5, position="after")],
                visual_directive="极简封底衬线句，呈现单一编号印记。",
                framing_label="片尾收口 · 单号留底",
                lufs_target=-14.0,
                active_variant_id="var-e2-3a",
                source_kind="hyperframes_motion",
                voice_mood="干脆收尾",
                variants=[
                    BeatVariant(
                        variant_id="var-e2-3a",
                        label="方案 A · 单号留底收束",
                        composition="暖黑极简底色 + 朱砂红单点印记",
                        camera_note="静帧淡出",
                        headline_overlay="一单到底，不扯皮",
                        sub_caption="工厂打样留底 · 终镜",
                        visual_motif="macro_stamp",
                    ),
                ],
                source_evidence="工厂单号唯一留底制度记录",
            ),
        ]
    )

    ep3_beats = _recompute_timecodes(
        [
            Beat(
                beat_id="beat-01",
                scene_index=1,
                timecode="00:00:00",
                duration_sec=4.5,
                spoken_text="旺季一天发八十票散货，光是抄快递单号给老客户，客服手腕都抄酸了。",
                pause_cues=[PauseCue(kind="PAUSE", seconds=0.4, position="after")],
                visual_directive="长条物流面单流水在暖黑画布右侧匀速上卷，左侧极简大号数字 80。",
                framing_label="旺季发货 · 面单长卷",
                lufs_target=-14.0,
                active_variant_id="var-e3-1a",
                source_kind="ai_image_still",
                voice_mood="平实算账",
                variants=[
                    BeatVariant(
                        variant_id="var-e3-1a",
                        label="方案 A · 旺季面单长卷",
                        composition="非对称左大数字右流水单号",
                        camera_note="定焦匀速卷动",
                        headline_overlay="一天八十票散货",
                        sub_caption="批发档口 · 旺季晚班流水",
                        visual_motif="receipt_proof",
                    ),
                ],
                source_evidence="批发档口旺季日发 80 票散货流水",
            ),
            Beat(
                beat_id="beat-02",
                scene_index=2,
                timecode="00:04:15",
                duration_sec=4.8,
                spoken_text="发错一张单号，客户查不到物流就以为你没发货，回头客就是这么一点点磨没的。",
                pause_cues=[PauseCue(kind="SILENCE", seconds=0.9, position="after")],
                visual_directive="居中孤立的单号错位红线，静默 0.9 秒突出信任损耗。",
                framing_label="静默特写 · 客户信任",
                lufs_target=-14.0,
                active_variant_id="var-e3-2a",
                source_kind="hyperframes_motion",
                voice_mood="冷静复盘",
                variants=[
                    BeatVariant(
                        variant_id="var-e3-2a",
                        label="方案 A · 静默信任落差",
                        composition="大留白暖黑画布 + 单行错位运单",
                        camera_note="定格 0.9s",
                        headline_overlay="查不到，就当没发",
                        sub_caption="静默九百毫秒 · 老客信任",
                        visual_motif="quiet_slate",
                    ),
                ],
                source_evidence="售后查单异常原因归类记录",
            ),
        ]
    )

    episodes = [
        EpisodeSnapshot(
            episode_id="ep-sample-ledger-01",
            title="装柜前少了两板货：三张单据为什么总对不上",
            slate_label="01 · 外贸装柜对账",
            cover_image="/editorial/slate-01-warehouse.webp",
            is_sample_slate=True,
            beats=ep1_beats,
        ),
        EpisodeSnapshot(
            episode_id="ep-sample-swatch-02",
            title="十二箱样品色差扯皮：谁动了那张「最终版」报价单",
            slate_label="02 · 工厂打样留底",
            cover_image="/editorial/slate-02-swatch.webp",
            is_sample_slate=True,
            beats=ep2_beats,
        ),
        EpisodeSnapshot(
            episode_id="ep-sample-dispatch-03",
            title="旺季日发八十票散货：发错一张单号丢掉一个老客",
            slate_label="03 · 批发发货效率",
            cover_image="/editorial/slate-03-dispatch.webp",
            is_sample_slate=True,
            beats=ep3_beats,
        ),
    ]

    meta = {
        "ep-sample-ledger-01": {
            "index_code": "01",
            "owner_hook": "货都到港了，仓库对账才发现少了两板货——工厂手写单、货代水单、微信改数从来没平过。",
            "estimated_duration": "23 秒",
            "source_material": "402 号装箱单 + 货代水单对照记录",
            "angle_tag": "外贸装柜对账 · 老板真话",
            "cover_image": "/editorial/slate-01-warehouse.webp",
        },
        "ep-sample-swatch-02": {
            "index_code": "02",
            "owner_hook": "改了三次都叫「最终版」，出货那天车间抓走的偏偏是两周前的旧报价。",
            "estimated_duration": "14 秒",
            "source_material": "19 号打样色卡与报价版本复盘",
            "angle_tag": "工厂打样留底 · 避坑实录",
            "cover_image": "/editorial/slate-02-swatch.webp",
        },
        "ep-sample-dispatch-03": {
            "index_code": "03",
            "owner_hook": "旺季一天八十票散货，手抄错一位单号，老客户就以为你压根没发货。",
            "estimated_duration": "10 秒",
            "source_material": "批发档口旺季晚班发货流水",
            "angle_tag": "批发发货效率 · 客户信任",
            "cover_image": "/editorial/slate-03-dispatch.webp",
        },
    }
    return episodes, meta


class EpisodeDAGStore:
    """Immutable Revision DAG backed by local SHA-256 CAS blobs."""

    def __init__(self, cas_dir: Path, episodes_dir: Path) -> None:
        self.cas = CASPool(cas_dir)
        self.episodes_dir = episodes_dir
        self.episodes_dir.mkdir(parents=True, exist_ok=True)
        self._proposal_meta: dict[str, dict[str, object]] = {}
        self._seed_if_empty()

    def _index_path(self, episode_id: str) -> Path:
        return self.episodes_dir / f"{episode_id}.revisions.json"

    def _seed_if_empty(self) -> None:
        episodes, meta = _seed_sample_episodes()
        self._proposal_meta = meta
        for ep in episodes:
            if not self._index_path(ep.episode_id).exists():
                self._write_initial_revision(ep, summary="初始样片立项")

    def _write_initial_revision(self, snapshot: EpisodeSnapshot, summary: str) -> RevisionRecord:
        blob_hash = self.cas.put_json(snapshot.model_dump(mode="json"))
        rev = RevisionRecord(
            rev_id=_make_rev_id(1, blob_hash),
            rev_number=1,
            rev_label="REV 01",
            branch_id="main",
            parent_rev_id=None,
            pi_entry_id=None,
            blob_hash=blob_hash,
            parent_hash=None,
            summary=summary,
            changed_beat_id=None,
        )
        self._save_revisions(snapshot.episode_id, [rev])
        return rev

    def _load_revisions(self, episode_id: str) -> list[RevisionRecord]:
        path = self._index_path(episode_id)
        if not path.exists():
            raise KeyError(f"Episode not found: {episode_id}")
        raw = json.loads(path.read_text(encoding="utf-8"))
        return [RevisionRecord.model_validate(item) for item in raw]

    def _save_revisions(self, episode_id: str, revisions: list[RevisionRecord]) -> None:
        path = self._index_path(episode_id)
        serialized = [rev.model_dump(mode="json") for rev in revisions]
        path.write_text(json.dumps(serialized, ensure_ascii=False, indent=2), encoding="utf-8")

    def _load_snapshot_from_rev(self, rev: RevisionRecord) -> EpisodeSnapshot:
        payload = self.cas.get_json(rev.blob_hash)
        return EpisodeSnapshot.model_validate(payload)

    def list_episodes(self) -> list[EpisodeSnapshot]:
        result: list[EpisodeSnapshot] = []
        for path in sorted(self.episodes_dir.glob("*.revisions.json")):
            episode_id = path.name.removesuffix(".revisions.json")
            revs = self._load_revisions(episode_id)
            result.append(self._load_snapshot_from_rev(revs[-1]))
        return result

    def register_generated_episode(
        self,
        snapshot: EpisodeSnapshot,
        proposal: EpisodeProposal,
    ) -> RevisionRecord:
        """Persist a newly generated Domain-Pack topic episode into CAS DAG so it can enter Script stage immediately."""
        self._proposal_meta[snapshot.episode_id] = {
            "index_code": proposal.index_code,
            "pack_id": proposal.pack_id,
            "owner_hook": proposal.owner_hook,
            "estimated_duration": proposal.estimated_duration,
            "source_material": proposal.source_material,
            "angle_tag": proposal.angle_tag,
            "cover_image": proposal.cover_image,
            "cited_doc_ids": list(proposal.cited_doc_ids),
        }
        if self._index_path(snapshot.episode_id).exists():
            revs = self._load_revisions(snapshot.episode_id)
            return revs[-1]
        return self._write_initial_revision(
            snapshot,
            summary=f"基于弹药包 ({proposal.pack_id}) 生成选题立项",
        )

    def list_proposals(self, pack_id: str | None = None) -> list[EpisodeProposal]:
        proposals: list[EpisodeProposal] = []
        episodes = self.list_episodes()
        order = ["ep-sample-ledger-01", "ep-sample-swatch-02", "ep-sample-dispatch-03"]
        episodes.sort(key=lambda ep: order.index(ep.episode_id) if ep.episode_id in order else 99)
        for idx, ep in enumerate(episodes, start=1):
            m = self._proposal_meta.get(ep.episode_id, {})
            ep_pack = str(m.get("pack_id", "fde_enterprise"))
            if pack_id is not None and ep_pack != pack_id:
                continue
            total_sec = int(round(sum(b.duration_sec for b in ep.beats)))
            raw_cited = m.get("cited_doc_ids")
            cited_ids = [str(x) for x in raw_cited] if isinstance(raw_cited, list) else []
            proposals.append(
                EpisodeProposal(
                    index_code=str(m.get("index_code", f"{idx:02d}")),
                    episode_id=ep.episode_id,
                    pack_id=ep_pack,
                    title=ep.title,
                    owner_hook=str(m.get("owner_hook", ep.beats[0].spoken_text if ep.beats else ep.title)),
                    estimated_duration=str(m.get("estimated_duration", f"{total_sec} 秒")),
                    source_material=str(m.get("source_material", ep.slate_label)),
                    angle_tag=str(m.get("angle_tag", "真实案例")),
                    cover_image=str(m.get("cover_image", ep.cover_image)),
                    is_sample_slate=ep.is_sample_slate,
                    beat_count=len(ep.beats),
                    cited_doc_ids=cited_ids,
                )
            )
        return proposals

    def get_episode(self, episode_id: str) -> tuple[EpisodeSnapshot, list[RevisionRecord]]:
        revisions = self._load_revisions(episode_id)
        head = self._load_snapshot_from_rev(revisions[-1])
        return head, revisions

    def get_revision_record(self, episode_id: str, rev_number: int) -> RevisionRecord:
        revisions = self._load_revisions(episode_id)
        target = next((r for r in revisions if r.rev_number == rev_number), None)
        if target is None:
            raise KeyError(f"Revision REV {rev_number:02d} not found for {episode_id}")
        return target

    def get_snapshot_at_revision(self, episode_id: str, rev_number: int) -> EpisodeSnapshot:
        target = self.get_revision_record(episode_id, rev_number)
        return self._load_snapshot_from_rev(target)

    def bind_pi_entry_id(self, episode_id: str, rev_number: int, pi_entry_id: str) -> RevisionRecord:
        """Bind a durable Pi SessionManager entryId onto an existing RevisionRecord (e.g. initial REV 01)."""
        revisions = self._load_revisions(episode_id)
        updated_target: RevisionRecord | None = None
        next_revs: list[RevisionRecord] = []
        for rev in revisions:
            if rev.rev_number == rev_number:
                updated_target = rev.model_copy(update={"pi_entry_id": pi_entry_id})
                next_revs.append(updated_target)
            else:
                next_revs.append(rev)
        if updated_target is None:
            raise KeyError(f"Revision REV {rev_number:02d} not found for {episode_id}")
        self._save_revisions(episode_id, next_revs)
        return updated_target

    def fork_branch(
        self,
        episode_id: str,
        branch_id: str,
        *,
        from_rev: int | None = None,
        summary: str | None = None,
        pi_entry_id: str | None = None,
    ) -> tuple[EpisodeSnapshot, RevisionRecord, list[RevisionRecord]]:
        """Create a synced named branch node from target or HEAD revision."""
        clean_branch = branch_id.strip()
        if not clean_branch:
            raise ValueError("branch_id must not be empty")
        revisions = self._load_revisions(episode_id)
        base_rev = (
            self.get_revision_record(episode_id, from_rev)
            if from_rev is not None
            else revisions[-1]
        )
        snapshot = self._load_snapshot_from_rev(base_rev).model_copy(
            update={"updated_at": utc_now_iso()}
        )
        blob_hash = self.cas.put_json(snapshot.model_dump(mode="json"))
        next_num = revisions[-1].rev_number + 1
        note = (
            summary.strip()
            if summary and summary.strip()
            else f"从 {base_rev.rev_label} 分叉创建分支 {clean_branch}"
        )
        fork_rev = RevisionRecord(
            rev_id=_make_rev_id(next_num, blob_hash),
            rev_number=next_num,
            rev_label=f"REV {next_num:02d}",
            branch_id=clean_branch,
            parent_rev_id=base_rev.rev_id,
            pi_entry_id=pi_entry_id if pi_entry_id is not None else base_rev.pi_entry_id,
            blob_hash=blob_hash,
            parent_hash=base_rev.blob_hash,
            summary=note,
            changed_beat_id=None,
        )
        revisions.append(fork_rev)
        self._save_revisions(episode_id, revisions)
        return snapshot, fork_rev, revisions

    def rollback_synced(
        self,
        episode_id: str,
        target_rev: int,
        beat_id: str | None = None,
        *,
        pi_sync_fn: Callable[
            [RevisionRecord, Beat | None, Literal["episode", "beat"]],
            str | None,
        ]
        | None = None,
        pi_entry_id: str | None = None,
    ) -> tuple[EpisodeSnapshot, RevisionRecord, list[RevisionRecord]]:
        """1:1 dual-synced rollback across CAS DAG and Pi SessionManager.

        - Full-episode rollback (`beat_id is None`): branches from `target_record.rev_id`
          and rewinds Pi SessionManager active leaf to `target_record.pi_entry_id` so AI
          conversation memory matches the restored snapshot 100% (zero memory tear).
        - Single-beat rollback (`beat_id is not None`): preserves main trunk conversation
          history, restores only the target beat, and appends `<beat_rollback>` observation.
        """
        head, revisions = self.get_episode(episode_id)
        target_record = self.get_revision_record(episode_id, target_rev)
        historical = self._load_snapshot_from_rev(target_record)
        prev_rev = revisions[-1]

        if beat_id is None:
            restored = historical.model_copy(update={"updated_at": utc_now_iso()})
            summary = f"整片回退至 REV {target_rev:02d}"
            synced_entry = (
                pi_sync_fn(target_record, None, "episode")
                if pi_sync_fn is not None
                else (pi_entry_id if pi_entry_id is not None else target_record.pi_entry_id)
            )
            parent_rev_id = target_record.rev_id
            active_branch = target_record.branch_id or prev_rev.branch_id or "main"
        else:
            hist_beat = next((b for b in historical.beats if b.beat_id == beat_id), None)
            if hist_beat is None:
                raise KeyError(f"Beat '{beat_id}' not present in REV {target_rev:02d}")
            merged_beats = [hist_beat if b.beat_id == beat_id else b for b in head.beats]
            restored = head.model_copy(
                update={
                    "beats": _recompute_timecodes(merged_beats, fps=head.fps),
                    "updated_at": utc_now_iso(),
                }
            )
            summary = f"单镜 ({beat_id}) 回退至 REV {target_rev:02d}"
            synced_entry = (
                pi_sync_fn(target_record, hist_beat, "beat")
                if pi_sync_fn is not None
                else pi_entry_id
            )
            parent_rev_id = prev_rev.rev_id
            active_branch = prev_rev.branch_id or "main"

        blob_hash = self.cas.put_json(restored.model_dump(mode="json"))
        next_num = prev_rev.rev_number + 1
        rev = RevisionRecord(
            rev_id=_make_rev_id(next_num, blob_hash),
            rev_number=next_num,
            rev_label=f"REV {next_num:02d}",
            branch_id=active_branch,
            parent_rev_id=parent_rev_id,
            pi_entry_id=synced_entry,
            blob_hash=blob_hash,
            parent_hash=prev_rev.blob_hash,
            summary=summary,
            changed_beat_id=beat_id,
            restored_from_rev=target_rev,
        )
        revisions.append(rev)
        self._save_revisions(episode_id, revisions)
        return restored, rev, revisions

    def get_tree(
        self,
        episode_id: str,
        *,
        pi_session_file: str | None = None,
        pi_leaf_id: str | None = None,
        synced: bool = True,
    ) -> EpisodeTreeResponse:
        revisions = self._load_revisions(episode_id)
        head_rev = revisions[-1]
        branches: dict[str, str] = {}
        for rev in revisions:
            branches[rev.branch_id or "main"] = rev.rev_id
        nodes = [
            RevisionTreeNode(
                rev_id=rev.rev_id,
                rev_number=rev.rev_number,
                rev_label=rev.rev_label,
                branch_id=rev.branch_id or "main",
                parent_rev_id=rev.parent_rev_id,
                pi_entry_id=rev.pi_entry_id,
                blob_hash=rev.blob_hash,
                summary=rev.summary,
                changed_beat_id=rev.changed_beat_id,
                restored_from_rev=rev.restored_from_rev,
                is_head=(rev.rev_id == head_rev.rev_id),
                created_at=rev.created_at,
            )
            for rev in revisions
        ]
        return EpisodeTreeResponse(
            episode_id=episode_id,
            active_branch=head_rev.branch_id or "main",
            head_rev_id=head_rev.rev_id,
            pi_session_file=pi_session_file,
            pi_leaf_id=pi_leaf_id if pi_leaf_id is not None else head_rev.pi_entry_id,
            synced=synced,
            branches=branches,
            nodes=nodes,
        )

    def update_episode_creative_profile(
        self,
        episode_id: str,
        *,
        visual_theme: VideoThemeId | None = None,
        bgm_preset: BgmPresetId | None = None,
        pace_preset: VoicePacePreset | None = None,
        note: str | None = None,
        pi_entry_id: str | None = None,
    ) -> tuple[EpisodeSnapshot, RevisionRecord, list[RevisionRecord]]:
        head, _ = self.get_episode(episode_id)
        ep_updates: dict[str, object] = {}
        labels: list[str] = []
        if visual_theme is not None:
            ep_updates["visual_theme"] = visual_theme
            labels.append(visual_theme)
        if bgm_preset is not None:
            ep_updates["bgm_preset"] = bgm_preset
            labels.append(bgm_preset)
        if pace_preset is not None:
            ep_updates["pace_preset"] = pace_preset
            labels.append(pace_preset)
        if not ep_updates:
            revs = self._load_revisions(episode_id)
            return head, revs[-1], revs
        summary = note or f"更新成片风格与声音节奏（{' · '.join(labels)}）"
        next_snap = head.model_copy(update=ep_updates)
        return self.commit_snapshot(next_snap, summary=summary, pi_entry_id=pi_entry_id)

    def update_beat(
        self,
        episode_id: str,
        beat_id: str,
        patch: BeatUpdateRequest,
        *,
        branch_id: str | None = None,
        pi_entry_id: str | None = None,
    ) -> tuple[EpisodeSnapshot, RevisionRecord, list[RevisionRecord]]:
        head, revisions = self.get_episode(episode_id)
        found = False
        new_beats: list[Beat] = []
        for beat in head.beats:
            if beat.beat_id != beat_id:
                new_beats.append(beat)
                continue
            found = True
            updates: dict[str, object] = {}
            voice_content_mutated = False
            if patch.spoken_text is not None:
                next_spoken = patch.spoken_text.strip()
                if next_spoken != beat.spoken_text:
                    voice_content_mutated = True
                updates["spoken_text"] = next_spoken
            if patch.pause_cues is not None:
                if patch.pause_cues != beat.pause_cues:
                    voice_content_mutated = True
                updates["pause_cues"] = patch.pause_cues
                if patch.duration_sec is None:
                    old_p = sum(c.seconds for c in beat.pause_cues)
                    new_p = sum(c.seconds for c in patch.pause_cues)
                    if abs(new_p - old_p) > 1e-4:
                        updates["duration_sec"] = round(
                            max(1.2, beat.duration_sec + (new_p - old_p)),
                            2,
                        )
            if patch.visual_directive is not None:
                updates["visual_directive"] = patch.visual_directive.strip()
            if patch.source_kind is not None:
                updates["source_kind"] = patch.source_kind
            if patch.voice_mood is not None:
                next_mood = patch.voice_mood.strip()
                if next_mood != beat.voice_mood:
                    voice_content_mutated = True
                updates["voice_mood"] = next_mood
            if patch.duration_sec is not None:
                updates["duration_sec"] = round(float(patch.duration_sec), 2)
            if patch.voice_id is not None:
                updates["voice_id"] = patch.voice_id.strip() or None
            if patch.audio_sha256 is not None:
                updates["audio_sha256"] = patch.audio_sha256.strip() or None
            elif voice_content_mutated and beat.audio_sha256 is not None:
                updates["audio_sha256"] = None
                updates["audio_url"] = None
                updates["word_timestamps"] = []
            if patch.audio_url is not None:
                updates["audio_url"] = patch.audio_url.strip() or None
            if patch.audio_provider is not None:
                updates["audio_provider"] = patch.audio_provider.strip() or None
            if patch.audio_tier is not None:
                updates["audio_tier"] = patch.audio_tier.strip() or None
            if patch.measured_lufs is not None:
                updates["measured_lufs"] = round(float(patch.measured_lufs), 2)
            if patch.true_peak_dbfs is not None:
                updates["true_peak_dbfs"] = round(float(patch.true_peak_dbfs), 2)
            if patch.word_timestamps is not None:
                updates["word_timestamps"] = patch.word_timestamps
            if patch.visual_sha256 is not None:
                updates["visual_sha256"] = patch.visual_sha256.strip() or None
            if patch.visual_url is not None:
                updates["visual_url"] = patch.visual_url.strip() or None
            if patch.visual_thumb_url is not None:
                updates["visual_thumb_url"] = patch.visual_thumb_url.strip() or None
            if patch.visual_provider is not None:
                updates["visual_provider"] = patch.visual_provider.strip() or None
            if patch.visual_template_id is not None:
                updates["visual_template_id"] = patch.visual_template_id.strip() or None
            if patch.visual_fps is not None:
                updates["visual_fps"] = round(float(patch.visual_fps), 2)
            if patch.visual_width is not None:
                updates["visual_width"] = int(patch.visual_width)
            if patch.visual_height is not None:
                updates["visual_height"] = int(patch.visual_height)
            if patch.visual_codec is not None:
                updates["visual_codec"] = patch.visual_codec.strip() or None
            if patch.visual_theme is not None:
                updates["visual_theme"] = patch.visual_theme
            if patch.bgm_preset is not None:
                updates["bgm_preset"] = patch.bgm_preset
            if patch.pace_preset is not None:
                updates["pace_preset"] = patch.pace_preset
            if patch.effective_speaking_cps is not None:
                updates["effective_speaking_cps"] = round(float(patch.effective_speaking_cps), 2)
            if patch.active_variant_id is not None:
                valid_ids = {v.variant_id for v in beat.variants}
                if patch.active_variant_id not in valid_ids:
                    raise ValueError(f"Unknown variant '{patch.active_variant_id}' for {beat_id}")
                updates["active_variant_id"] = patch.active_variant_id
            new_beats.append(beat.model_copy(update=updates))

        if not found:
            raise KeyError(f"Beat '{beat_id}' not found in episode '{episode_id}'")

        next_snapshot = head.model_copy(
            update={
                "beats": _recompute_timecodes(new_beats, fps=head.fps),
                "updated_at": utc_now_iso(),
            }
        )
        blob_hash = self.cas.put_json(next_snapshot.model_dump(mode="json"))
        prev_rev = revisions[-1]
        next_num = prev_rev.rev_number + 1
        summary = patch.note.strip() if patch.note else f"修改 {beat_id}"
        rev = RevisionRecord(
            rev_id=_make_rev_id(next_num, blob_hash),
            rev_number=next_num,
            rev_label=f"REV {next_num:02d}",
            branch_id=branch_id or prev_rev.branch_id or "main",
            parent_rev_id=prev_rev.rev_id,
            pi_entry_id=pi_entry_id,
            blob_hash=blob_hash,
            parent_hash=prev_rev.blob_hash,
            summary=summary,
            changed_beat_id=beat_id,
        )
        revisions.append(rev)
        self._save_revisions(episode_id, revisions)
        return next_snapshot, rev, revisions

    def commit_snapshot(
        self,
        snapshot: EpisodeSnapshot,
        summary: str,
        *,
        changed_beat_id: str | None = None,
        branch_id: str | None = None,
        pi_entry_id: str | None = None,
    ) -> tuple[EpisodeSnapshot, RevisionRecord, list[RevisionRecord]]:
        _, revisions = self.get_episode(snapshot.episode_id)
        normalized = snapshot.model_copy(
            update={
                "beats": _recompute_timecodes(snapshot.beats, fps=snapshot.fps),
                "updated_at": utc_now_iso(),
            }
        )
        blob_hash = self.cas.put_json(normalized.model_dump(mode="json"))
        prev_rev = revisions[-1]
        next_num = prev_rev.rev_number + 1
        rev = RevisionRecord(
            rev_id=_make_rev_id(next_num, blob_hash),
            rev_number=next_num,
            rev_label=f"REV {next_num:02d}",
            branch_id=branch_id or prev_rev.branch_id or "main",
            parent_rev_id=prev_rev.rev_id,
            pi_entry_id=pi_entry_id,
            blob_hash=blob_hash,
            parent_hash=prev_rev.blob_hash,
            summary=summary,
            changed_beat_id=changed_beat_id,
        )
        revisions.append(rev)
        self._save_revisions(snapshot.episode_id, revisions)
        return normalized, rev, revisions

    def add_beat(
        self,
        episode_id: str,
        req: BeatCreateRequest,
        *,
        pi_entry_id: str | None = None,
    ) -> tuple[EpisodeSnapshot, RevisionRecord, list[RevisionRecord]]:
        head, _ = self.get_episode(episode_id)
        existing_ids = {b.beat_id for b in head.beats}
        next_idx = len(head.beats) + 1
        candidate_id = f"beat-{next_idx:02d}"
        if candidate_id in existing_ids:
            candidate_id = f"beat-{next_idx:02d}-{uuid4().hex[:4]}"

        clean_spoken = req.spoken_text.strip()
        pause_sum = sum(c.seconds for c in req.pause_cues)
        est_dur = round(max(2.4, min(14.0, len(clean_spoken) / 4.4 + pause_sum)), 1)
        var_id = f"var-{candidate_id}-a"
        headline = clean_spoken.split("，")[0].rstrip("。！？")[:12] or "新增现场单据镜头"

        new_beat = Beat(
            beat_id=candidate_id,
            scene_index=next_idx,
            timecode="00:00:00",
            duration_sec=est_dur,
            spoken_text=clean_spoken,
            pause_cues=list(req.pause_cues),
            visual_directive=req.visual_directive.strip(),
            framing_label="新增分镜 · 账目实录",
            lufs_target=-14.0,
            active_variant_id=var_id,
            source_kind="hyperframes_motion",
            voice_mood=req.voice_mood.strip() or "平实算账",
            variants=[
                BeatVariant(
                    variant_id=var_id,
                    label="方案 A · 暗房留白字幕卡",
                    composition="暖黑画布配象牙白衬线主句与单行依据细字",
                    camera_note="静帧克制切入",
                    headline_overlay=headline,
                    sub_caption=req.source_evidence.strip()[:36],
                    visual_motif="quiet_slate",
                )
            ],
            source_evidence=req.source_evidence.strip(),
        )

        beats_list = list(head.beats)
        if req.after_beat_id == "__start__":
            beats_list.insert(0, new_beat)
        elif req.after_beat_id:
            pos = next(
                (i for i, b in enumerate(beats_list) if b.beat_id == req.after_beat_id),
                None,
            )
            if pos is None:
                raise KeyError(f"after_beat_id '{req.after_beat_id}' not found in {episode_id}")
            beats_list.insert(pos + 1, new_beat)
        else:
            beats_list.append(new_beat)

        summary = req.note.strip() if req.note else f"新增分镜 ({candidate_id})"
        draft = head.model_copy(update={"beats": beats_list})
        return self.commit_snapshot(
            draft,
            summary=summary,
            changed_beat_id=candidate_id,
            pi_entry_id=pi_entry_id,
        )

    def delete_beat(
        self,
        episode_id: str,
        beat_id: str,
        *,
        pi_entry_id: str | None = None,
    ) -> tuple[EpisodeSnapshot, RevisionRecord, list[RevisionRecord]]:
        head, _ = self.get_episode(episode_id)
        if len(head.beats) <= 1:
            raise ValueError("至少需要保留 1 个分镜，无法删除最后一个镜头")
        remaining = [b for b in head.beats if b.beat_id != beat_id]
        if len(remaining) == len(head.beats):
            raise KeyError(f"Beat '{beat_id}' not found in episode '{episode_id}'")
        draft = head.model_copy(update={"beats": remaining})
        return self.commit_snapshot(
            draft,
            summary=f"删除分镜 ({beat_id}) 并重算时间码",
            changed_beat_id=beat_id,
            pi_entry_id=pi_entry_id,
        )

    def reorder_beats(
        self,
        episode_id: str,
        req: BeatsReorderRequest,
        *,
        pi_entry_id: str | None = None,
    ) -> tuple[EpisodeSnapshot, RevisionRecord, list[RevisionRecord]]:
        head, _ = self.get_episode(episode_id)
        by_id = {b.beat_id: b for b in head.beats}
        if len(req.beat_ids) != len(by_id) or set(req.beat_ids) != set(by_id.keys()):
            raise ValueError("重排列表必须包含当前分集的全部镜头且无重复")
        reordered = [by_id[bid] for bid in req.beat_ids]
        summary = req.note.strip() if req.note else "调整分镜先后顺序并重算时间码"
        draft = head.model_copy(update={"beats": reordered})
        return self.commit_snapshot(
            draft,
            summary=summary,
            pi_entry_id=pi_entry_id,
        )

    def rollback(
        self,
        episode_id: str,
        target_rev: int,
        beat_id: str | None = None,
        *,
        pi_entry_id: str | None = None,
    ) -> tuple[EpisodeSnapshot, RevisionRecord, list[RevisionRecord]]:
        return self.rollback_synced(
            episode_id,
            target_rev=target_rev,
            beat_id=beat_id,
            pi_entry_id=pi_entry_id,
        )
