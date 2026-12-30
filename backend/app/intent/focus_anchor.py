"""Layer 1: Implicit & Explicit Visual Focus Anchor Resolver (`backend/app/intent/focus_anchor.py`).

Maps user natural-language utterances + `FocusContext` (`active_stage`, `focused_shot_id`,
`playback_sec`, `selected_text`, `selected_range`) onto an exact target Beat and scope
(`selected_text` | `beat` | `episode`), including:
  - Playback timecode reverse-lookup (`playback_sec` -> Beat interval)
  - Explicit ordinal/positional Chinese beat references ("第三镜", "最后一镜", "00:14 那镜")
  - Cross-beat text selection spanning two adjacent beats
  - Anti-interference negation stripping ("别动整片，只把这句改短")
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

from app.schemas import Beat, EpisodeSnapshot, FocusContext

_CN_NUM_MAP: dict[str, int] = {
    "一": 1,
    "首": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
    "十": 10,
}

# Negated episode/heavy clauses that must NEVER escalate blast radius
_NEGATED_CLAUSE_RE = re.compile(
    r"(?:别|不要|不用|无需|千万别|没必要|不打算|先别|先不要)"
    r"(?:去|再|给我|替我|帮我)?"
    r"(?:动|改|重做|重排|重录|重写|重配|重新配|重新渲染|回退|回滚|渲染|拍|调整|折腾|弄|出|给)?"
    r"(?:整片|全片|整条(?:片子|视频)?|全部镜头|所有镜头|整支视频|通篇|"
    r"真机录屏|真录屏|录屏|ai视频|生视频|"
    r"[两二三几个多]+个?(?:备选)?(?:画面|台词|开头|钩子)?方案|备选方案)"
)

# Meta-mentions where a keyword like "录屏" or "全片" is quoted literal script copy being edited
_META_QUOTED_WORD_EDIT_RE = re.compile(
    r"(?:台词|口播|文案|字幕|句子|字眼|词)"
    r"(?:里|中|里面|里头)?"
    r"(?:提到|出现|写着|写的)?"
    r"(?:的)?"
    r"[「『“\"']?[^，。；！？]{1,10}[」』”\"']?"
    r"(?:两个字|三个字|四个字|这几个字|这个词|那几个字)?"
    r"(?:改成|换成|替换成|改为|删掉|去掉)"
)

_EPISODE_SCOPE_KEYWORDS: tuple[str, ...] = (
    "整片",
    "全片",
    "整条片子",
    "整条视频",
    "整条",
    "全部镜头",
    "所有镜头",
    "整支视频",
    "通篇",
)

_BEAT_ID_RE = re.compile(r"\bbeat[-_]?0?(\d+)\b", re.IGNORECASE)
_ORDINAL_BEAT_RE = re.compile(
    r"第\s*([0-9]+|[一二三四五六七八九十两首])\s*(?:镜|个镜头|段|幕|画面)"
)
_TIMECODE_MMSS_RE = re.compile(r"\b(\d{1,2}):(\d{2})(?::\d{2})?\b")
_POSITIONAL_SEC_RE = re.compile(
    r"(?:停在|第|在)\s*(\d+(?:\.\d+)?)\s*秒(?:\s*(?:那儿|那里|那镜|那一镜|位置|处|左右))?"
    r"|(\d+(?:\.\d+)?)\s*秒\s*(?:那儿|那里|那镜|那一镜|位置|处)"
)


@dataclass(frozen=True)
class FocusResolution:
    target_beat: Beat
    scope: Literal["selected_text", "beat", "episode"]
    affected_beat_ids: list[str] = field(default_factory=list)
    is_cross_beat_selection: bool = False


def strip_negated_and_meta_clauses(utterance: str) -> str:
    """Remove negated scope/tool phrases and quoted word-replacement targets before keyword checks."""
    cleaned = _NEGATED_CLAUSE_RE.sub(" ", utterance)
    cleaned = _META_QUOTED_WORD_EDIT_RE.sub(" 局部词句替换 ", cleaned)
    return cleaned


def is_episode_wide_utterance(utterance: str) -> bool:
    effective = strip_negated_and_meta_clauses(utterance).lower()
    return any(kw in effective for kw in _EPISODE_SCOPE_KEYWORDS)


def find_beat_by_playback_sec(beats: list[Beat], playback_sec: float) -> Beat:
    cursor = 0.0
    for beat in beats:
        if cursor <= playback_sec < cursor + beat.duration_sec:
            return beat
        cursor += beat.duration_sec
    return beats[-1]


def _parse_cn_or_int(token: str) -> int | None:
    token = token.strip()
    if token.isdigit():
        return int(token)
    return _CN_NUM_MAP.get(token)


def extract_explicit_beat(episode: EpisodeSnapshot, utterance: str) -> Beat | None:
    """Detect explicit beat/scene/timecode references in natural Chinese speech."""
    beats = episode.beats
    if not beats:
        return None

    low = utterance.strip().lower()

    # 1. Explicit beat-XX identifier
    m_id = _BEAT_ID_RE.search(low)
    if m_id:
        idx = int(m_id.group(1))
        matched = next((b for b in beats if b.scene_index == idx or b.beat_id == f"beat-{idx:02d}"), None)
        if matched is not None:
            return matched

    # 2. Relative positional phrases ("最后一镜", "倒数第二镜", "首镜", "片头第一句")
    if any(p in low for p in ("最后一镜", "最后那镜", "最后那一镜", "结尾那镜", "结尾那一镜", "片尾那镜", "片尾收口那", "最后一句")):
        return beats[-1]
    if any(p in low for p in ("倒数第二镜", "倒数第2镜", "倒数第二句")) and len(beats) >= 2:
        return beats[-2]
    if any(p in low for p in ("首镜", "片头那镜", "开场第一句", "开头第一句", "开头那句", "第一句钩子")):
        return beats[0]

    # 3. Ordinal scene mention ("第 2 镜", "第三镜")
    m_ord = _ORDINAL_BEAT_RE.search(utterance)
    if m_ord:
        scene_num = _parse_cn_or_int(m_ord.group(1))
        if scene_num is not None:
            matched = next((b for b in beats if b.scene_index == scene_num), None)
            if matched is not None:
                return matched

    # 4. Explicit MM:SS timecode or positional second reference ("00:06 那镜", "第 14 秒那里")
    m_tc = _TIMECODE_MMSS_RE.search(utterance)
    if m_tc:
        sec = int(m_tc.group(1)) * 60 + int(m_tc.group(2))
        return find_beat_by_playback_sec(beats, float(sec))

    m_sec = _POSITIONAL_SEC_RE.search(utterance)
    if m_sec:
        raw_sec = m_sec.group(1) or m_sec.group(2)
        if raw_sec:
            return find_beat_by_playback_sec(beats, float(raw_sec))

    return None


def _normalize_compact(text: str) -> str:
    return re.sub(r"\s+", "", text)


def _match_cross_beat_selection(beats: list[Beat], selected_text: str) -> tuple[Beat, Beat] | None:
    """Check if `selected_text` spans across two adjacent beats `beats[i]` and `beats[i+1]`."""
    norm_sel = _normalize_compact(selected_text)
    if len(norm_sel) < 4:
        return None
    for idx in range(len(beats) - 1):
        b_curr = beats[idx]
        b_next = beats[idx + 1]
        norm_curr = _normalize_compact(b_curr.spoken_text)
        norm_next = _normalize_compact(b_next.spoken_text)
        if norm_sel in norm_curr or norm_sel in norm_next:
            continue
        combined = norm_curr + norm_next
        if norm_sel in combined:
            return b_curr, b_next
    return None


def resolve_focus_anchor(
    episode: EpisodeSnapshot,
    focus: FocusContext,
    utterance: str,
) -> FocusResolution:
    """Deterministically resolve the target Beat and blast scope for an utterance."""
    beats = episode.beats
    if not beats:
        raise ValueError(f"Episode '{episode.episode_id}' contains no beats")

    selected = (focus.selected_text or "").strip()

    # 1. Explicit non-negated episode-wide scope (only when user has NOT highlighted a local span)
    if not selected and is_episode_wide_utterance(utterance):
        return FocusResolution(
            target_beat=beats[0],
            scope="episode",
            affected_beat_ids=[b.beat_id for b in beats],
            is_cross_beat_selection=False,
        )

    # 2. Highlighted text selection (single beat or cross-beat span)
    if selected:
        # Prefer focused_shot_id if selected text lives inside it
        if focus.focused_shot_id:
            focused_match = next(
                (b for b in beats if b.beat_id == focus.focused_shot_id and selected in b.spoken_text),
                None,
            )
            if focused_match is not None:
                return FocusResolution(
                    target_beat=focused_match,
                    scope="selected_text",
                    affected_beat_ids=[focused_match.beat_id],
                )

        exact_beat = next((b for b in beats if selected in b.spoken_text), None)
        if exact_beat is not None:
            return FocusResolution(
                target_beat=exact_beat,
                scope="selected_text",
                affected_beat_ids=[exact_beat.beat_id],
            )

        cross = _match_cross_beat_selection(beats, selected)
        if cross is not None:
            b_first, b_second = cross
            return FocusResolution(
                target_beat=b_first,
                scope="selected_text",
                affected_beat_ids=[b_first.beat_id, b_second.beat_id],
                is_cross_beat_selection=True,
            )

    # 3. Explicit beat/timecode mention in natural language utterance overrides passive UI focus
    explicit = extract_explicit_beat(episode, utterance)
    if explicit is not None:
        return FocusResolution(
            target_beat=explicit,
            scope="selected_text" if selected else "beat",
            affected_beat_ids=[explicit.beat_id],
        )

    # 4. Implicit UI focus (`focused_shot_id` -> `playback_sec` reverse-lookup -> first beat)
    if focus.focused_shot_id:
        by_focus_id = next((b for b in beats if b.beat_id == focus.focused_shot_id), None)
        if by_focus_id is not None:
            return FocusResolution(
                target_beat=by_focus_id,
                scope="selected_text" if selected else "beat",
                affected_beat_ids=[by_focus_id.beat_id],
            )

    if focus.playback_sec is not None:
        by_sec = find_beat_by_playback_sec(beats, focus.playback_sec)
        return FocusResolution(
            target_beat=by_sec,
            scope="selected_text" if selected else "beat",
            affected_beat_ids=[by_sec.beat_id],
        )

    return FocusResolution(
        target_beat=beats[0],
        scope="selected_text" if selected else "beat",
        affected_beat_ids=[beats[0].beat_id],
    )
