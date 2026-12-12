"""Deterministic frame sampling plan."""

import math

from lethe.scan.models import SamplingPolicy

_FALLBACK_FPS = 25.0


def sample_indices(frame_count: int | None, fps: float | None, policy: SamplingPolicy) -> list[int]:
    """Return deterministic sample indices without allocating an unbounded candidate list.

    The interval defines candidate positions. If the candidate count exceeds the cap,
    candidate positions are uniformly thinned; actual spacing can then exceed the target.
    """
    effective_fps = fps if fps and math.isfinite(fps) and fps > 0 else _FALLBACK_FPS
    step = max(1, round(policy.interval_seconds * effective_fps))
    if not frame_count or frame_count <= 0:
        return [i * step for i in range(policy.max_frames_per_video)]

    candidate_count = (frame_count + step - 1) // step
    if candidate_count < policy.min_frames_per_video:
        count = min(policy.min_frames_per_video, frame_count)
        return sorted({(2 * i + 1) * frame_count // (2 * count) for i in range(count)})
    if candidate_count > policy.max_frames_per_video:
        count = policy.max_frames_per_video
        return [
            ((2 * i + 1) * candidate_count // (2 * count)) * step
            for i in range(count)
        ]
    return [i * step for i in range(candidate_count)]
