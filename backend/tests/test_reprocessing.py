import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from httpx import AsyncClient
from app.models.video import VideoMetadata, VideoRecord
from app.models.enums import VideoStatus, VideoSource
from app.models.transcript import (
    Transcript,
    TranscriptSegment,
    TranscriptionMethod,
    TranscriptionStatus,
)
from app.services.caption_service import CaptionResult
from app.models.scene import Scene, Character, CandidateSceneBoundary
from app.services.youtube import YouTubeService
from app.services.caption_service import CaptionService
from app.agents.video_intake_agent import VideoIntakeAgent
from app.agents.scene_understanding_agent import SceneUnderstandingAgent
from app.core.exceptions import SceneAnalysisError, TranscriptionError


@pytest.mark.asyncio
async def test_transcribe_reprocessing_without_force_uses_cache(async_client: AsyncClient, override_repositories):
    v_repo, t_repo, *_ = override_repositories

    video_id = "vid_cache_transcribe"
    # 1. Seed video and transcript
    await v_repo.save(
        VideoRecord(
            video_id=video_id,
            external_id="dQw4w9WgXcQ",
            source=VideoSource.YOUTUBE,
            source_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            title="Rick Astley Video",
            duration_ms=213000,
            thumbnail_url="https://example.com/thumb.jpg",
            status=VideoStatus.TRANSCRIBED,
        )
    )

    existing_transcript = Transcript(
        video_id=video_id,
        status=TranscriptionStatus.TRANSCRIBED,
        language="en",
        method=TranscriptionMethod.CAPTIONS,
        segments=[
            TranscriptSegment(
                segment_id="seg_001",
                start_ms=0,
                end_ms=4000,
                text="Cached transcript line.",
            )
        ],
    )
    await t_repo.save(existing_transcript)

    # Mock agent.run to verify it is NOT called
    with patch.object(VideoIntakeAgent, "run", new=AsyncMock()) as mock_run:
        res = await async_client.post(f"/api/videos/{video_id}/transcribe")
        assert res.status_code == 200
        data = res.json()
        assert data["video_id"] == video_id
        assert data["segment_count"] == 1
        assert data["method"] == "captions"

        # Agent should not have been called!
        mock_run.assert_not_called()


@pytest.mark.asyncio
async def test_transcribe_reprocessing_with_force_triggers_agent(async_client: AsyncClient, override_repositories):
    v_repo, t_repo, *_ = override_repositories

    video_id = "vid_force_transcribe"
    await v_repo.save(
        VideoRecord(
            video_id=video_id,
            external_id="dQw4w9WgXcQ",
            source=VideoSource.YOUTUBE,
            source_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            title="Video for Force Transcribe",
            duration_ms=60000,
            thumbnail_url="https://example.com/thumb.jpg",
            status=VideoStatus.TRANSCRIBED,
        )
    )

    existing_transcript = Transcript(
        video_id=video_id,
        status=TranscriptionStatus.TRANSCRIBED,
        language="en",
        method=TranscriptionMethod.CAPTIONS,
        segments=[
            TranscriptSegment(
                segment_id="seg_001",
                start_ms=0,
                end_ms=2000,
                text="Old transcript line.",
            )
        ],
    )
    await t_repo.save(existing_transcript)

    new_transcript = Transcript(
        video_id=video_id,
        status=TranscriptionStatus.TRANSCRIBED,
        language="en",
        method=TranscriptionMethod.CAPTIONS,
        segments=[
            TranscriptSegment(
                segment_id="seg_001",
                start_ms=0,
                end_ms=3000,
                text="Newly regenerated transcript line.",
            ),
            TranscriptSegment(
                segment_id="seg_002",
                start_ms=3000,
                end_ms=6000,
                text="Second segment.",
            ),
        ],
    )

    with patch.object(VideoIntakeAgent, "run", new=AsyncMock(return_value=new_transcript)) as mock_run:
        res = await async_client.post(f"/api/videos/{video_id}/transcribe?force=true")
        assert res.status_code == 200
        data = res.json()
        assert data["segment_count"] == 2

        # Agent MUST have been called because force=true
        mock_run.assert_called_once()


@pytest.mark.asyncio
async def test_analyze_scenes_reprocessing_without_force_uses_cache(async_client: AsyncClient, override_repositories):
    v_repo, t_repo, s_repo, *_ = override_repositories

    video_id = "vid_cache_scenes"
    await v_repo.save(
        VideoRecord(
            video_id=video_id,
            external_id="dQw4w9WgXcQ",
            source=VideoSource.YOUTUBE,
            source_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            title="Video with Scenes",
            duration_ms=30000,
            thumbnail_url="https://example.com/thumb.jpg",
            status=VideoStatus.SCENES_ANALYZED,
        )
    )

    existing_scenes = [
        Scene(
            scene_id="scene_001",
            video_id=video_id,
            start_ms=0,
            end_ms=15000,
            summary="Cached scene summary.",
            characters=[],
            location="studio",
            actions=[],
            dialogue_segment_ids=[],
            transcript="Cached text",
            emotional_tone="neutral",
            narrative_purpose="Introduction",
            visual_description="",
            important_objects=[],
            continues_previous_scene=False,
        )
    ]
    await s_repo.save_scenes(video_id, existing_scenes)

    with patch.object(SceneUnderstandingAgent, "run", new=AsyncMock()) as mock_run:
        res = await async_client.post(f"/api/videos/{video_id}/analyze-scenes")
        assert res.status_code == 200
        data = res.json()
        assert data["video_id"] == video_id
        assert data["scene_count"] == 1
        assert data["status"] == "scenes_analyzed"

        mock_run.assert_not_called()


@pytest.mark.asyncio
async def test_failed_forced_reprocessing_preserves_previous_data(async_client: AsyncClient, override_repositories):
    v_repo, t_repo, s_repo, *_ = override_repositories

    video_id = "vid_fail_safe"
    await v_repo.save(
        VideoRecord(
            video_id=video_id,
            external_id="dQw4w9WgXcQ",
            source=VideoSource.YOUTUBE,
            source_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            title="Fail Safe Test",
            duration_ms=30000,
            thumbnail_url="https://example.com/thumb.jpg",
            status=VideoStatus.SCENES_ANALYZED,
        )
    )

    # Previous valid scenes
    existing_scenes = [
        Scene(
            scene_id="scene_001",
            video_id=video_id,
            start_ms=0,
            end_ms=10000,
            summary="Pre-existing valid scene.",
            characters=[Character(name="unknown_male_1")],
            location="studio",
            actions=[],
            dialogue_segment_ids=[],
            transcript="Existing transcript",
            emotional_tone="happy",
            narrative_purpose="Opening",
            visual_description="",
            important_objects=[],
            continues_previous_scene=False,
        )
    ]
    await s_repo.save_scenes(video_id, existing_scenes)

    # Force re-analysis with Gemini failure
    with patch.object(SceneUnderstandingAgent, "run", new=AsyncMock(side_effect=SceneAnalysisError("Vertex AI 503 unavailable"))):
        res = await async_client.post(f"/api/videos/{video_id}/analyze-scenes?force=true")
        assert res.status_code == 422

    # Verify previous scenes are preserved
    preserved_scenes = await s_repo.get_by_video_id(video_id)
    assert len(preserved_scenes) == 1
    assert preserved_scenes[0].summary == "Pre-existing valid scene."

    # Verify video record is NOT corrupted
    v = await v_repo.get_by_id(video_id)
    assert v is not None
    assert v.status == VideoStatus.SCENES_ANALYZED
