import pytest
from unittest.mock import AsyncMock, MagicMock
from datetime import datetime, timezone

from app.models.video import VideoRecord
from app.models.transcript import Transcript, TranscriptSegment, TranscriptWord, TranscriptionStatus, TranscriptionMethod
from app.models.scene import Scene, Character
from app.models.enums import VideoStatus, VideoSource, ContentCategory, ContentSeverity, PolicyAction
from app.agents.content_detection_agent import ContentDetectionAgent
from app.agents.interfaces import AgentContext
from app.services.gemini_detection_service import DetectedEventPayload
from app.repositories.memory.video_repository import InMemoryVideoRepository
from app.repositories.memory.transcript_repository import InMemoryTranscriptRepository
from app.repositories.memory.scene_repository import InMemorySceneRepository
from app.repositories.memory.audience_profile_repository import InMemoryAudienceProfileRepository
from app.repositories.memory.content_detection_repository import InMemoryContentDetectionRepository


@pytest.fixture
def mock_detection_env():
    video_repo = InMemoryVideoRepository()
    transcript_repo = InMemoryTranscriptRepository()
    scene_repo = InMemorySceneRepository()
    profile_repo = InMemoryAudienceProfileRepository()
    detection_repo = InMemoryContentDetectionRepository()
    mock_ch_repo = AsyncMock()

    # Create dummy video
    video = VideoRecord(
        video_id="vid_test123",
        external_id="dQw4w9WgXcQ",
        source=VideoSource.YOUTUBE,
        source_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        title="Action Thriller Trailer",
        duration_ms=60000,
        thumbnail_url="https://example.com/thumb.jpg",
        status=VideoStatus.SCENES_ANALYZED,
    )

    # Create transcript with word-level timestamps
    words_1 = [
        TranscriptWord(text="Get", start_ms=1000, end_ms=1200),
        TranscriptWord(text="the", start_ms=1210, end_ms=1300),
        TranscriptWord(text="fuck", start_ms=1350, end_ms=1600),
        TranscriptWord(text="down", start_ms=1620, end_ms=1900),
    ]
    seg_1 = TranscriptSegment(
        segment_id="seg_001",
        start_ms=1000,
        end_ms=2000,
        text="Get the fuck down",
        words=words_1,
    )
    seg_2 = TranscriptSegment(
        segment_id="seg_002",
        start_ms=10000,
        end_ms=12000,
        text="We need to pray before the ancient shrine",
        words=[],
    )
    transcript = Transcript(
        video_id="vid_test123",
        status=TranscriptionStatus.TRANSCRIBED,
        language="en",
        method=TranscriptionMethod.CAPTIONS,
        segments=[seg_1, seg_2],
    )

    # Create 3 scenes:
    # Scene 1: Language profanity
    # Scene 2: Cultural/religious sensitivity
    # Scene 3: Clean harmless scene
    scene_1 = Scene(
        scene_id="scene_001",
        video_id="vid_test123",
        start_ms=0,
        end_ms=5000,
        summary="Confrontation under gunfire",
        characters=[Character(name="unknown_male_1", description="soldier")],
        location="warehouse",
        actions=["shouting", "taking cover"],
        dialogue_segment_ids=["seg_001"],
        transcript="Get the fuck down",
        emotional_tone="tense",
        visual_description="Soldier shouting while ducking behind crate.",
    )
    scene_2 = Scene(
        scene_id="scene_002",
        video_id="vid_test123",
        start_ms=8000,
        end_ms=15000,
        summary="Ritual at ancient shrine",
        characters=[Character(name="monk", description="monk in robes")],
        location="ancient shrine",
        actions=["kneeling", "chanting"],
        dialogue_segment_ids=["seg_002"],
        transcript="We need to pray before the ancient shrine",
        emotional_tone="reverent",
        visual_description="Monk chanting near sacred shrine.",
    )
    scene_3 = Scene(
        scene_id="scene_003",
        video_id="vid_test123",
        start_ms=16000,
        end_ms=25000,
        summary="A peaceful morning stroll",
        characters=[Character(name="hero", description="main character")],
        location="park",
        actions=["walking", "smiling"],
        dialogue_segment_ids=[],
        transcript="",
        emotional_tone="calm",
        visual_description="Character walking peacefully through green park.",
    )

    return {
        "video_repo": video_repo,
        "transcript_repo": transcript_repo,
        "scene_repo": scene_repo,
        "profile_repo": profile_repo,
        "detection_repo": detection_repo,
        "mock_ch_repo": mock_ch_repo,
        "video": video,
        "transcript": transcript,
        "scenes": [scene_1, scene_2, scene_3],
    }


@pytest.mark.asyncio
async def test_content_detection_agent_workflow(mock_detection_env):
    env = mock_detection_env
    await env["video_repo"].save(env["video"])
    await env["transcript_repo"].save(env["transcript"])
    await env["scene_repo"].save_scenes(env["video"].video_id, env["scenes"])

    # Mock Gemini Service returning detected events
    mock_detection_service = MagicMock()

    async def mock_detect_scene(video_id, scene_id, start_ms, end_ms, summary, visual_description, transcript_text, actions, audience_profile_name, audience_profile_description, context_notes=None):
        if scene_id == "scene_001":
            return [
                DetectedEventPayload(
                    category="language",
                    subtype="profanity",
                    target_phrase_or_text="fuck",
                    start_ms=1350,
                    end_ms=1600,
                    severity="high",
                    description="Strong profanity shouted under stress.",
                    confidence=0.99,
                )
            ]
        elif scene_id == "scene_002":
            return [
                DetectedEventPayload(
                    category="cultural_sensitivity",
                    subtype=None,
                    target_phrase_or_text=None,
                    start_ms=9000,
                    end_ms=14000,
                    severity="medium",
                    description="Depiction of sacred religious shrine ritual.",
                    confidence=0.92,
                )
            ]
        else:
            # Clean scene
            return []

    mock_detection_service.detect_scene = AsyncMock(side_effect=mock_detect_scene)
    mock_detection_service.model_name = "gemini-2.5-flash"

    agent = ContentDetectionAgent(
        video_repository=env["video_repo"],
        scene_repository=env["scene_repo"],
        transcript_repository=env["transcript_repo"],
        audience_profile_repository=env["profile_repo"],
        content_detection_repository=env["detection_repo"],
        clickhouse_detection_repository=env["mock_ch_repo"],
        detection_service=mock_detection_service,
    )

    context = AgentContext(
        video_id="vid_test123",
        metadata={"audience_profile_id": "FAMILY", "force": False},
    )

    result = await agent.run(context)
    assert result.success is True
    data = result.data
    assert data["video_id"] == "vid_test123"
    assert data["audience_profile_id"] == "FAMILY"
    assert data["scene_count"] == 3
    assert data["detections_count"] == 2
    assert data["scenes_requiring_action"] == 2

    # Verify word-level timestamp precision on profanity detection
    detections = await env["detection_repo"].get_detections("vid_test123")
    assert len(detections) == 2

    profanity_det = next(d for d in detections if d.category == ContentCategory.LANGUAGE)
    assert profanity_det.start_ms == 1350
    assert profanity_det.end_ms == 1600
    assert profanity_det.policy_action == PolicyAction.ADAPT

    # Verify cultural sensitivity is ALWAYS HUMAN_REVIEW
    cultural_det = next(d for d in detections if d.category == ContentCategory.CULTURAL_SENSITIVITY)
    assert cultural_det.policy_action == PolicyAction.HUMAN_REVIEW

    # Verify ClickHouse index was called
    env["mock_ch_repo"].insert_detections.assert_called_once()
