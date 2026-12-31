"""MediaPilot Stage 5 Segment-Hashed Stitcher, Ripple Hotfix & RuthlessCritic Gate."""

from app.render.critic import (
    CRITIC_POINTER_MAX_BYTES,
    build_compact_critic_pointer,
    run_ruthless_critic_audit,
)
from app.render.stitcher import (
    SegmentStitcher,
    compute_beat_segment_hash,
)

__all__ = [
    "CRITIC_POINTER_MAX_BYTES",
    "SegmentStitcher",
    "build_compact_critic_pointer",
    "compute_beat_segment_hash",
    "run_ruthless_critic_audit",
]
