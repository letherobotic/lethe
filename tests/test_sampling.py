from lethe.scan.models import SamplingPolicy
from lethe.scan.sampling import sample_indices


def test_sampling_is_deterministic_and_bounded() -> None:
    policy = SamplingPolicy(interval_seconds=1, min_frames_per_video=3, max_frames_per_video=10)
    first = sample_indices(3000, 30.0, policy)
    assert first == sample_indices(3000, 30.0, policy)
    assert len(first) == 10
    assert first == sorted(set(first))
    assert 0 <= first[0] and first[-1] < 3000


def test_short_video_still_gets_minimum_frames() -> None:
    policy = SamplingPolicy(interval_seconds=10, min_frames_per_video=3, max_frames_per_video=30)
    assert len(sample_indices(60, 30.0, policy)) == 3


def test_tiny_video_never_exceeds_frame_count() -> None:
    policy = SamplingPolicy(min_frames_per_video=5)
    assert sample_indices(2, 30.0, policy) == [0, 1]


def test_unknown_length_uses_interval_steps() -> None:
    policy = SamplingPolicy(interval_seconds=2, max_frames_per_video=4)
    assert sample_indices(None, 10.0, policy) == [0, 20, 40, 60]


def test_interval_is_a_target_and_cap_thins_candidates() -> None:
    policy = SamplingPolicy(
        interval_seconds=1,
        min_frames_per_video=1,
        max_frames_per_video=4,
    )
    indices = sample_indices(3000, 30.0, policy)
    assert len(indices) == 4
    # The 1-second target cannot be maintained with a four-frame cap.
    assert indices[1] - indices[0] > 30


def test_large_video_sampling_does_not_expand_all_candidate_frames() -> None:
    policy = SamplingPolicy(
        interval_seconds=0.001,
        min_frames_per_video=1,
        max_frames_per_video=30,
    )
    indices = sample_indices(10_000_000_000, 30.0, policy)
    assert len(indices) == 30
    assert indices == sorted(set(indices))
    assert indices[-1] < 10_000_000_000
