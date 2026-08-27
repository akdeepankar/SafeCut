import pytest
from unittest.mock import patch, AsyncMock, MagicMock
from contextlib import asynccontextmanager
from httpx import AsyncClient

from app.models.video import VideoMetadata
from app.services.youtube import YouTubeService
from app.services.caption_service import CaptionService, CaptionResult
from app.services.media_download_service import MediaDownloadService
from app.services.scene_detection_service import SceneDetectionService
from app.services.frame_extraction_service import FrameExtractionService
from app.services.gemini_service import GeminiSceneAnalysisService
from app.models.scene import Scene, Character, CandidateSceneBoundary


@pytest.mark.asyncio
async def test_full_intake_to_scenes_flow(async_client: AsyncClient):
    # 1. Import video
    mock_metadata = VideoMetadata(
        external_id="dQw4w9WgXcQ",
        title="Rick Astley Video",
        duration_ms=213000,
        thumbnail_url="https://i.ytimg.com/vi/dQw4w9WgXcQ/maxresdefault.jpg",
        source_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
    )

    with patch.object(YouTubeService, "fetch_metadata", new=AsyncMock(return_value=mock_metadata)):
        import_res = await async_client.post(
            "/api/videos/import",
            json={"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
        )
        assert import_res.status_code == 201
        video_id = import_res.json()["video_id"]

    # 2. Transcribe video
    mock_caption_res = CaptionResult(
        available=True,
        is_manual=True,
        language="en",
        raw_segments=[
            {
                "start_ms": 0,
                "end_ms": 4200,
                "text": "Never gonna give you up",
                "words": [{"text": "Never", "start_ms": 0, "end_ms": 500}],
            },
            {
                "start_ms": 4200,
                "end_ms": 9000,
                "text": "Never gonna let you down",
                "words": [{"text": "Never", "start_ms": 4200, "end_ms": 4700}],
            },
        ],
    )

    with patch.object(CaptionService, "get_captions", new=AsyncMock(return_value=mock_caption_res)):
        transcribe_res = await async_client.post(f"/api/videos/{video_id}/transcribe")
        assert transcribe_res.status_code == 200

    # 3. Analyze scenes
    @asynccontextmanager
    async def mock_access_video(self, url, vid):
        yield "/tmp/mock_video.mp4"

    mock_gemini_scene = Scene(
        scene_id="cand_001",
        video_id=video_id,
        start_ms=0,
        end_ms=9000,
        summary="A singer performs dance choreography under bridge lights.",
        characters=[Character(name="unknown_male_1", description="Young male singer with trenchcoat")],
        location="urban bridge underpass",
        actions=["dancing", "singing"],
        dialogue_segment_ids=["seg_001", "seg_002"],
        transcript="Never gonna give you up Never gonna let you down",
        emotional_tone="energetic",
        narrative_purpose="Music performance intro",
        visual_description="Full body shot of singer dancing",
        important_objects=["sunglasses"],
        continues_previous_scene=False,
    )

    with patch.object(MediaDownloadService, "access_video_media", mock_access_video):
        with patch.object(
            SceneDetectionService,
            "detect_scenes_async",
            new=AsyncMock(return_value=[CandidateSceneBoundary(start_ms=0, end_ms=9000)]),
        ):
            with patch.object(
                FrameExtractionService,
                "extract_representative_frames",
                return_value=["/tmp/f1.jpg", "/tmp/f2.jpg"],
            ):
                with patch.object(
                    GeminiSceneAnalysisService,
                    "analyze_scene",
                    new=AsyncMock(return_value=mock_gemini_scene),
                ):
                    analyze_res = await async_client.post(f"/api/videos/{video_id}/analyze-scenes")
                    assert analyze_res.status_code == 200
                    a_data = analyze_res.json()
                    assert a_data["video_id"] == video_id
                    assert a_data["status"] == "scenes_analyzed"
                    assert a_data["scene_count"] == 1

                    # 4. Get scenes
                    get_scenes_res = await async_client.get(f"/api/videos/{video_id}/scenes")
                    assert get_scenes_res.status_code == 200
                    s_data = get_scenes_res.json()
                    assert s_data["video_id"] == video_id
                    assert s_data["scene_count"] == 1
                    assert s_data["scenes"][0]["scene_id"] == "scene_001"
                    assert s_data["scenes"][0]["summary"] == "A singer performs dance choreography under bridge lights."
                    assert s_data["scenes"][0]["characters"][0]["name"] == "unknown_male_1"
                    assert s_data["scenes"][0]["location"] == "urban bridge underpass"


@pytest.mark.asyncio
async def test_analyze_scenes_video_not_found(async_client: AsyncClient):
    res = await async_client.post("/api/videos/vid_nonexistent/analyze-scenes")
    assert res.status_code == 404
    assert res.json()["error"] == "VideoNotFoundError"


@pytest.mark.asyncio
async def test_get_scenes_not_found(async_client: AsyncClient):
    res = await async_client.get("/api/videos/vid_not_analyzed/scenes")
    assert res.status_code == 404
    assert res.json()["error"] == "ScenesNotFoundError"
