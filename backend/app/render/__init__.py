"""MediaPilot Stage 5 Segment-Hashed Stitcher, Ripple Hotfix & RuthlessCritic Gate."""

from app.render.stitcher import (
    SegmentStitcher,
    compute_beat_segment_hash,
)

__all__ = ["SegmentStitcher", "compute_beat_segment_hash"]
