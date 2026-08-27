import pytest
from httpx import AsyncClient, ASGITransport
from unittest.mock import AsyncMock, MagicMock

from app.main import app
from app.models.video import VideoRecord
from app.models.transcript import Transcript, TranscriptSegment, TranscriptWord, TranscriptionStatus, TranscriptionMethod
from app.models.scene import Scene
from app.models.enums import VideoStatus, VideoSource, ContentCategory, PolicyAction
from app.api.deps import (
    get_video_repository,
    get_transcript_repository,
    get_scene_repository,
    get_audience_profile_repository,
    get_content_detection_repository,
    get_gemini_detection_service,
    get_clickhouse_detection_repository,
)
from app.repositories.memory.video_repository import InMemoryVideoRepository
from app.repositories.memory.transcript_repository import InMemoryTranscriptRepository
from app.repositories.memory.scene_repository import InMemorySceneRepository
from app.repositories.memory.audience_profile_repository import InMemoryAudienceProfileRepository
from app.repositories.memory.content_detection_repository import InMemoryContentDetectionRepository
from app.services.gemini_detection_service import DetectedEventPayload


@pytest.fixture
def mock_api_dependencies():
    video_repo = InMemoryVideoRepository()
    transcript_repo = InMemoryTranscriptRepository()
    scene_repo = InMemorySceneRepository()
    profile_repo = InMemoryAudienceProfileRepository()
    detection_repo = InMemoryContentDetectionRepository()
    mock_ch_repo = AsyncMock()

    mock_gemini = MagicMock()
    mock_gemini.model_name = "gemini-2.5-flash"

    async def fake_detect(video_id, scene_id, start_ms, end_ms, summary, visual_description, transcript_text, actions, audience_profile_name, audience_profile_description, context_notes=None):
        if "profan" in summary.lower() or "fuck" in transcript_text.lower():
            return [
                DetectedEventPayload(
                    category="language",
                    subtype="profanity",
                    target_phrase_or_text="fuck",
                    start_ms=start_ms + 100,
                    end_ms=start_ms + 400,
                    severity="high",
                    description="Strong profanity in heated discussion.",
                    confidence=0.98,
                )
            ]
        return []

    mock_gemini.detect_scene = AsyncMock(side_effect=fake_detect)

    app.dependency_overrides[get_video_repository] = lambda: video_repo
    app.dependency_overrides[get_transcript_repository] = lambda: transcript_repo
    app.dependency_overrides[get_scene_repository] = lambda: scene_repo
    app.dependency_overrides[get_audience_profile_repository] = lambda: profile_repo
    app.dependency_overrides[get_content_detection_repository] = lambda: detection_repo
    app.dependency_overrides[get_gemini_detection_service] = lambda: mock_gemini
    app.dependency_overrides[get_clickhouse_detection_repository] = lambda: mock_ch_repo

    yield {
        "video_repo": video_repo,
        "transcript_repo": transcript_repo,
        "scene_repo": scene_repo,
        "profile_repo": profile_repo,
        "detection_repo": detection_repo,
        "mock_gemini": mock_gemini,
    }

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_audience_profiles_endpoints(mock_api_dependencies):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. GET /api/audience-profiles
        res = await client.get("/api/audience-profiles")
        assert res.status_code == 200
        profiles = res.json()
        assert len(profiles) >= 5
        profile_ids = [p["profile_id"] for p in profiles]
        assert "FAMILY" in profile_ids
        assert "TEEN" in profile_ids

        # 2. GET /api/audience-profiles/FAMILY
        res = await client.get("/api/audience-profiles/FAMILY")
        assert res.status_code == 200
        fam = res.json()
        assert fam["name"] == "Family"
        assert fam["policies"]["cultural_sensitivity"] == "HUMAN_REVIEW"

        # 3. POST /api/audience-profiles/custom
        res = await client.post(
            "/api/audience-profiles/custom",
            json={
                "name": "Custom Strict",
                "description": "Strict profile for children.",
                "policies": {
                    "language": "ADAPT",
                    "intimacy": "ADAPT",
                    "general_violence": "ADAPT",
                    "cultural_sensitivity": "ALLOW",  # Must be forced to HUMAN_REVIEW
                },
            },
        )
        assert res.status_code == 201
        custom_data = res.json()
        assert custom_data["name"] == "Custom Strict"
        assert custom_data["policies"]["cultural_sensitivity"] == "HUMAN_REVIEW"


@pytest.mark.asyncio
async def test_detect_content_and_query_endpoints(mock_api_dependencies):
    env = mock_api_dependencies
    video_id = "vid_detect_test"

    # Seed video, transcript, and scenes
    video = VideoRecord(
        video_id=video_id,
        external_id="mocktest",
        source=VideoSource.YOUTUBE,
        source_url="https://www.youtube.com/watch?v=mocktest",
        title="Action Movie",
        duration_ms=30000,
        thumbnail_url="https://example.com/thumb.jpg",
        status=VideoStatus.SCENES_ANALYZED,
    )
    words = [
        TranscriptWord(text="What", start_ms=1000, end_ms=1200),
        TranscriptWord(text="the", start_ms=1210, end_ms=1300),
        TranscriptWord(text="fuck", start_ms=1350, end_ms=1600),
    ]
    segment = TranscriptSegment(
        segment_id="seg_01",
        start_ms=1000,
        end_ms=1600,
        text="What the fuck",
        words=words,
    )
    transcript = Transcript(
        video_id=video_id,
        status=TranscriptionStatus.TRANSCRIBED,
        language="en",
        method=TranscriptionMethod.CAPTIONS,
        segments=[segment],
    )
    scene = Scene(
        scene_id="scene_001",
        video_id=video_id,
        start_ms=0,
        end_ms=5000,
        summary="A heated profanity argument",
        characters=[],
        location="room",
        actions=["talking"],
        dialogue_segment_ids=["seg_01"],
        transcript="What the fuck",
        emotional_tone="tense",
        visual_description="Two people arguing in a room.",
    )

    await env["video_repo"].save(video)
    await env["transcript_repo"].save(transcript)
    await env["scene_repo"].save_scenes(video_id, [scene])

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. POST /api/videos/{video_id}/detect-content
        res = await client.post(
            f"/api/videos/{video_id}/detect-content",
            json={"audience_profile_id": "FAMILY"},
        )
        assert res.status_code == 200
        detect_resp = res.json()
        assert detect_resp["video_id"] == video_id
        assert detect_resp["audience_profile_id"] == "FAMILY"
        assert detect_resp["scene_count"] == 1
        assert detect_resp["detections_count"] == 1
        assert detect_resp["scenes_requiring_action"] == 1

        # 2. GET /api/videos/{video_id}/detections
        res = await client.get(f"/api/videos/{video_id}/detections")
        assert res.status_code == 200
        det_list = res.json()
        assert det_list["count"] == 1
        d = det_list["detections"][0]
        assert d["category"] == "language"
        assert d["subtype"] == "profanity"
        assert d["start_ms"] == 1350
        assert d["end_ms"] == 1600
        assert d["policy_action"] == "ADAPT"

        # 3. Filter GET /api/videos/{video_id}/detections?action=ADAPT
        res = await client.get(f"/api/videos/{video_id}/detections?action=ADAPT")
        assert res.status_code == 200
        assert res.json()["count"] == 1

        # 4. Filter GET /api/videos/{video_id}/detections?action=ALLOW (should be 0)
        res = await client.get(f"/api/videos/{video_id}/detections?action=ALLOW")
        assert res.status_code == 200
        assert res.json()["count"] == 0

        # 5. GET /api/videos/{video_id}/detections/summary
        res = await client.get(f"/api/videos/{video_id}/detections/summary")
        assert res.status_code == 200
        summary = res.json()
        assert summary["total"] == 1
        assert summary["by_category"]["language"] == 1
        assert summary["by_subtype"]["profanity"] == 1
        assert summary["by_action"]["ADAPT"] == 1
