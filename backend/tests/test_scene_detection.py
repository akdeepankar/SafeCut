import pytest
from unittest.mock import patch
from app.services.scene_detection_service import SceneDetectionService
from app.models.scene import CandidateSceneBoundary


def test_detect_candidate_boundaries_with_cuts():
    service = SceneDetectionService(min_scene_duration_ms=2000)

    # Mock FFmpeg scene cuts at 5.5s, 12.0s
    with patch.object(service, "_run_ffmpeg_scene_detection", return_value=[5.5, 12.0]):
        boundaries = service.detect_candidate_boundaries(
            video_path="/mock/path/video.mp4",
            duration_ms=20000,
        )

        assert len(boundaries) == 3
        assert boundaries[0].start_ms == 0
        assert boundaries[0].end_ms == 5500
        assert boundaries[1].start_ms == 5500
        assert boundaries[1].end_ms == 12000
        assert boundaries[2].start_ms == 12000
        assert boundaries[2].end_ms == 20000


def test_detect_candidate_boundaries_no_cuts_partitioning():
    # Long video of 60 seconds with 0 cuts detected should partition by max_default_scene_duration_ms (30s)
    service = SceneDetectionService(max_default_scene_duration_ms=30000)

    with patch.object(service, "_run_ffmpeg_scene_detection", return_value=[]):
        boundaries = service.detect_candidate_boundaries(
            video_path="/mock/path/video.mp4",
            duration_ms=60000,
        )

        assert len(boundaries) == 2
        assert boundaries[0].start_ms == 0
        assert boundaries[0].end_ms == 30000
        assert boundaries[1].start_ms == 30000
        assert boundaries[1].end_ms == 60000
