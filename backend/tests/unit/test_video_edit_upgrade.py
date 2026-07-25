"""视频粗剪升级单测（2026-07-22）

覆盖：
- SRT 字幕时间戳重映射到剪辑后时间轴
- 切点 padding + 相邻段合并
- 语义重说检测
- 删除区间并集合并
- 失败退费契约
"""
import os
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from backend.services.video_edit_service import VideoEditService, VideoEditConfig


@pytest.fixture
def svc(tmp_path):
    return VideoEditService(upload_dir=str(tmp_path), db_session=MagicMock(), transcribe_engine=None)


class TestSubtitleReoffset:
    def test_srt_times_remapped_to_edited_timeline(self, svc, tmp_path):
        words = [
            ["你好。", 0.0, 0.8],        # 段1 (0-1s)，句号触发分块
            ["这是。", 2.0, 2.5],        # 段2 (2-3s) → 剪辑后应接在 ~1s 后
            ["测试。", 5.0, 5.6],        # 段3 (5-6s) → 剪辑后接在 ~2s 后
        ]
        kept = [(0.0, 1.0), (2.0, 3.0), (5.0, 6.0)]
        out = str(tmp_path / "out.srt")
        ok = svc._generate_subtitle(words, kept, out)
        assert ok
        content = open(out, encoding="utf-8").read()
        # 段2 词原始 2.0-2.5s，剪辑后应为 1.0-1.5s
        assert "00:00:01,000 --> 00:00:01,500" in content
        # 段3 词原始 5.0-5.6s，剪辑后应为 ~2.0-2.6s（浮点毫秒级容差）
        assert "00:00:02,000 --> 00:00:02,5" in content

    def test_words_outside_kept_segments_excluded(self, svc, tmp_path):
        words = [["删", 1.0, 1.5], ["留", 3.0, 3.5]]
        kept = [(3.0, 4.0)]
        out = str(tmp_path / "out.srt")
        ok = svc._generate_subtitle(words, kept, out)
        assert ok
        content = open(out, encoding="utf-8").read()
        assert "删" not in content
        assert "留" in content


class TestPadAndMerge:
    def test_padding_expands_boundaries(self, svc):
        cfg = VideoEditConfig(cut_padding=0.12, merge_gap=0.3)
        padded = svc._pad_and_merge_segments([(1.0, 2.0)], duration=10.0, cfg=cfg)
        assert padded == [(0.88, 2.12)]

    def test_close_segments_merged(self, svc):
        cfg = VideoEditConfig(cut_padding=0.0, merge_gap=0.3)
        merged = svc._pad_and_merge_segments([(1.0, 2.0), (2.2, 3.0), (5.0, 6.0)], duration=10.0, cfg=cfg)
        assert merged == [(1.0, 3.0), (5.0, 6.0)]

    def test_padding_clamped_to_duration(self, svc):
        cfg = VideoEditConfig(cut_padding=0.5, merge_gap=0.3)
        padded = svc._pad_and_merge_segments([(0.2, 9.8)], duration=10.0, cfg=cfg)
        assert padded == [(0.0, 10.0)]


class TestRetakeDetection:
    def _sentences(self, texts):
        return [
            {"id": i, "text": t, "start": float(i * 3), "end": float(i * 3 + 2)}
            for i, t in enumerate(texts)
        ]

    def test_similar_adjacent_sentence_marked(self, svc):
        sents = self._sentences([
            "今天给大家分享三个实用的方法",
            "今天分享三个特别实用的方法给大家",
            "完全不同的一句内容了",
        ])
        delete_ids, reasons = svc._detect_retakes(sents)
        assert delete_ids == [0]
        assert "疑似重说" in reasons[0]

    def test_short_sentences_ignored(self, svc):
        sents = self._sentences(["好的", "好的", "好的"])
        delete_ids, _ = svc._detect_retakes(sents)
        assert delete_ids == []

    def test_different_sentences_kept(self, svc):
        sents = self._sentences([
            "第一段讲完全不一样的内容啊",
            "第二段是另一个话题的讨论",
        ])
        delete_ids, _ = svc._detect_retakes(sents)
        assert delete_ids == []


class TestMergeIntervalDicts:
    def test_overlapping_merged(self):
        items = [
            {"start": 1.0, "end": 2.0},
            {"start": 1.9, "end": 3.0},
            {"start": 5.0, "end": 6.0},
        ]
        merged = VideoEditService._merge_interval_dicts(items)
        assert len(merged) == 2
        assert merged[0] == {"start": 1.0, "end": 3.0}


class TestFailureRefund:
    @pytest.mark.asyncio
    async def test_failed_task_refunds_quota(self, svc):
        """管线抛错 → 任务 failed + video_edit 配额退回"""
        task_id = "t-refund"
        user_id = 42

        mock_repo = MagicMock()
        mock_auth = MagicMock()
        mock_auth.refund_quota.return_value = (True, 99)

        with patch("backend.services.video_edit_service.SessionLocal") as mock_sl, \
             patch("backend.services.video_edit_service.VideoEditRepository", return_value=mock_repo), \
             patch("backend.services.auth_service_typed.auth_service", mock_auth), \
             patch.object(svc, "_do_edit_pipeline", new=AsyncMock(side_effect=RuntimeError("转写失败"))):
            mock_sl.return_value = MagicMock()
            await svc._process_video_edit_bg(task_id, "/fake/video.mp4", user_id, VideoEditConfig())

        # 任务被标记 failed
        fail_calls = [c for c in mock_repo.update_status.call_args_list if c.args[1] == "failed"]
        assert fail_calls, "任务必须标记 failed"
        # 配额退回
        mock_auth.refund_quota.assert_called_once()
        assert mock_auth.refund_quota.call_args.args[1] == user_id
        assert mock_auth.refund_quota.call_args.args[2] == "video_edit"


class TestSegmentAudioValidation:
    @pytest.mark.asyncio
    async def test_invalid_duration_rejected(self, svc):
        task = MagicMock()
        task.source_video_path = "/fake.mp4"
        with pytest.raises(ValueError):
            await svc.extract_segment_audio(task, 5.0, 3.0)  # end < start

    @pytest.mark.asyncio
    async def test_missing_source_returns_none(self, svc):
        task = MagicMock()
        task.source_video_path = "/nonexistent/video.mp4"
        result = await svc.extract_segment_audio(task, 0.0, 5.0)
        assert result is None
