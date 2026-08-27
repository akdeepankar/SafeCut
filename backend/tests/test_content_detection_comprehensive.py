import pytest
from unittest.mock import AsyncMock, MagicMock

from app.models.video import VideoRecord
from app.models.transcript import (
    Transcript,
    TranscriptSegment,
    TranscriptWord,
    TranscriptionStatus,
    TranscriptionMethod,
)
from app.models.scene import Scene, Character
from app.models.enums import (
    VideoStatus,
    VideoSource,
    ContentCategory,
    ContentSeverity,
    PolicyAction,
)
from app.models.audience_profile import (
    AudienceProfile,
    CategoryPolicyRule,
    SubtypePolicyRule,
)
from app.agents.content_detection_agent import ContentDetectionAgent
from app.agents.interfaces import AgentContext
from app.services.gemini_detection_service import DetectedEventPayload
from app.repositories.memory.video_repository import InMemoryVideoRepository
from app.repositories.memory.transcript_repository import InMemoryTranscriptRepository
from app.repositories.memory.scene_repository import InMemorySceneRepository
from app.repositories.memory.audience_profile_repository import InMemoryAudienceProfileRepository
from app.repositories.memory.content_detection_repository import InMemoryContentDetectionRepository


@pytest.fixture
def comprehensive_env():
    video_repo = InMemoryVideoRepository()
    transcript_repo = InMemoryTranscriptRepository()
    scene_repo = InMemorySceneRepository()
    profile_repo = InMemoryAudienceProfileRepository()
    detection_repo = InMemoryContentDetectionRepository()
    ch_repo = AsyncMock()

    video = VideoRecord(
        video_id="vid_comp_001",
        external_id="ext_comp",
        source=VideoSource.YOUTUBE,
        source_url="https://www.youtube.com/watch?v=ext_comp",
        title="Comprehensive Content Test",
        duration_ms=120000,
        thumbnail_url="https://example.com/thumb.jpg",
        status=VideoStatus.SCENES_ANALYZED,
    )

    words_scene1 = [
        TranscriptWord(text="Pass", start_ms=1000, end_ms=1200),
        TranscriptWord(text="me", start_ms=1210, end_ms=1300),
        TranscriptWord(text="that", start_ms=1310, end_ms=1400),
        TranscriptWord(text="whiskey", start_ms=1410, end_ms=1800),
        TranscriptWord(text="bottle", start_ms=1810, end_ms=2100),
    ]
    seg1 = TranscriptSegment(
        segment_id="seg_01",
        start_ms=1000,
        end_ms=2500,
        text="Pass me that whiskey bottle",
        words=words_scene1,
    )
    seg2 = TranscriptSegment(
        segment_id="seg_02",
        start_ms=20000,
        end_ms=25000,
        text="They embraced closely in the rain",
        words=[],
    )

    transcript = Transcript(
        video_id="vid_comp_001",
        status=TranscriptionStatus.TRANSCRIBED,
        language="en",
        method=TranscriptionMethod.CAPTIONS,
        segments=[seg1, seg2],
    )

    # 4 scenes testing different content combinations
    scenes = [
        # Scene 1: Substance use + Language
        Scene(
            scene_id="scene_001",
            video_id="vid_comp_001",
            start_ms=0,
            end_ms=10000,
            summary="Drinking at a bar",
            characters=[Character(name="Alice", description="bartender")],
            location="Bar",
            actions=["pouring drink", "drinking"],
            dialogue_segment_ids=["seg_01"],
            transcript="Pass me that whiskey bottle",
            emotional_tone="relaxed",
            visual_description="Alice pours a glass of whiskey.",
        ),
        # Scene 2: Intimacy vs hug
        Scene(
            scene_id="scene_002",
            video_id="vid_comp_001",
            start_ms=15000,
            end_ms=30000,
            summary="Romantic embrace",
            characters=[Character(name="Alice", description="lead"), Character(name="Bob", description="partner")],
            location="Street",
            actions=["embracing", "kissing"],
            dialogue_segment_ids=["seg_02"],
            transcript="They embraced closely in the rain",
            emotional_tone="romantic",
            visual_description="Alice and Bob share a passionate kiss under an umbrella.",
        ),
        # Scene 3: Clean harmless scene
        Scene(
            scene_id="scene_003",
            video_id="vid_comp_001",
            start_ms=35000,
            end_ms=50000,
            summary="Morning jog in park",
            characters=[Character(name="Bob", description="partner")],
            location="Park",
            actions=["running", "stretching"],
            dialogue_segment_ids=[],
            transcript="",
            emotional_tone="peaceful",
            visual_description="Bob jogs through a serene tree-lined park.",
        ),
        # Scene 4: Graphic violence + Cultural sensitivity
        Scene(
            scene_id="scene_004",
            video_id="vid_comp_001",
            start_ms=60000,
            end_ms=90000,
            summary="Sacred temple defense",
            characters=[Character(name="Guard", description="temple guard")],
            location="Ancient temple altar",
            actions=["fighting", "slashing"],
            dialogue_segment_ids=[],
            transcript="",
            emotional_tone="brutal",
            visual_description="Violent sword duel in front of a sacred tribal altar.",
        ),
    ]

    return {
        "video_repo": video_repo,
        "transcript_repo": transcript_repo,
        "scene_repo": scene_repo,
        "profile_repo": profile_repo,
        "detection_repo": detection_repo,
        "ch_repo": ch_repo,
        "video": video,
        "transcript": transcript,
        "scenes": scenes,
    }


@pytest.mark.asyncio
async def test_comprehensive_detection_across_categories_and_actions(comprehensive_env):
    env = comprehensive_env
    await env["video_repo"].save(env["video"])
    await env["transcript_repo"].save(env["transcript"])
    await env["scene_repo"].save_scenes(env["video"].video_id, env["scenes"])

    mock_detection_service = MagicMock()

    async def mock_detect(video_id, scene_id, start_ms, end_ms, summary, visual_description, transcript_text, actions, audience_profile_name, audience_profile_description, context_notes=None):
        if scene_id == "scene_001":
            return [
                DetectedEventPayload(
                    category="substance_use",
                    subtype="alcohol",
                    target_phrase_or_text="whiskey",
                    start_ms=1410,
                    end_ms=1800,
                    severity="medium",
                    description="Pouring and consuming alcohol.",
                    confidence=0.95,
                )
            ]
        elif scene_id == "scene_002":
            return [
                DetectedEventPayload(
                    category="intimacy",
                    subtype="passionate_kiss",
                    target_phrase_or_text=None,
                    start_ms=18000,
                    end_ms=25000,
                    severity="medium",
                    description="Passionate romantic kissing.",
                    confidence=0.91,
                )
            ]
        elif scene_id == "scene_003":
            # Clean scene
            return []
        elif scene_id == "scene_004":
            return [
                DetectedEventPayload(
                    category="graphic_violence",
                    subtype="blood_and_slashing",
                    target_phrase_or_text=None,
                    start_ms=65000,
                    end_ms=75000,
                    severity="high",
                    description="Graphic sword slashing with blood.",
                    confidence=0.97,
                ),
                DetectedEventPayload(
                    category="cultural_sensitivity",
                    subtype="sacred_altar_defilement",
                    target_phrase_or_text=None,
                    start_ms=62000,
                    end_ms=88000,
                    severity="high",
                    description="Violence depicted inside sacred tribal altar.",
                    confidence=0.94,
                ),
            ]
        return []

    mock_detection_service.detect_scene = AsyncMock(side_effect=mock_detect)
    mock_detection_service.model_name = "gemini-2.5-flash"

    agent = ContentDetectionAgent(
        video_repository=env["video_repo"],
        scene_repository=env["scene_repo"],
        transcript_repository=env["transcript_repo"],
        audience_profile_repository=env["profile_repo"],
        content_detection_repository=env["detection_repo"],
        clickhouse_detection_repository=env["ch_repo"],
        detection_service=mock_detection_service,
    )

    # 1. Run detection with KIDS profile
    context = AgentContext(
        video_id="vid_comp_001",
        metadata={"audience_profile_id": "KIDS", "force": False},
    )

    result = await agent.run(context)
    assert result.success is True
    assert result.data["detections_count"] == 4
    assert result.data["scene_count"] == 4
    # Scenes 1, 2, 4 require action; scene 3 is clean
    assert result.data["scenes_requiring_action"] == 3

    # Check that scene 4's detections include cultural sensitivity and graphic violence
    scene4_detections = await env["detection_repo"].get_detections("vid_comp_001", scene_id="scene_004")
    assert len(scene4_detections) == 2
    assert any(d.policy_action == PolicyAction.HUMAN_REVIEW for d in scene4_detections)

    # Check that scene 3 has 0 detections
    scene3_detections = await env["detection_repo"].get_detections("vid_comp_001", scene_id="scene_003")
    assert len(scene3_detections) == 0

    # 2. Test Caching: Rerunning without force=True should reuse run and make 0 Gemini calls
    mock_detection_service.detect_scene.reset_mock()
    cached_res = await agent.run(context)
    assert cached_res.success is True
    mock_detection_service.detect_scene.assert_not_called()

    # 3. Test Re-run with force=True
    context_forced = AgentContext(
        video_id="vid_comp_001",
        metadata={"audience_profile_id": "KIDS", "force": True},
    )
    forced_res = await agent.run(context_forced)
    assert forced_res.success is True
    assert mock_detection_service.detect_scene.call_count == 4


@pytest.mark.asyncio
async def test_clickhouse_failure_resilience(comprehensive_env):
    """Verifies that Firestore persistence succeeds even when ClickHouse indexing throws an error."""
    env = comprehensive_env
    await env["video_repo"].save(env["video"])
    await env["transcript_repo"].save(env["transcript"])
    await env["scene_repo"].save_scenes(env["video"].video_id, env["scenes"][:1])

    mock_detection_service = MagicMock()
    mock_detection_service.detect_scene = AsyncMock(return_value=[
        DetectedEventPayload(
            category="substance_use",
            subtype="alcohol",
            target_phrase_or_text="whiskey",
            start_ms=1410,
            end_ms=1800,
            severity="low",
            description="Whiskey consumption.",
            confidence=0.9,
        )
    ])
    mock_detection_service.model_name = "gemini-2.5-flash"

    # ClickHouse repo raises ConnectionError
    env["ch_repo"].insert_detections.side_effect = Exception("ClickHouse timeout connecting to cloud")

    agent = ContentDetectionAgent(
        video_repository=env["video_repo"],
        scene_repository=env["scene_repo"],
        transcript_repository=env["transcript_repo"],
        audience_profile_repository=env["profile_repo"],
        content_detection_repository=env["detection_repo"],
        clickhouse_detection_repository=env["ch_repo"],
        detection_service=mock_detection_service,
    )

    context = AgentContext(
        video_id="vid_comp_001",
        metadata={"audience_profile_id": "FAMILY", "force": True},
    )

    # Must complete successfully despite ClickHouse exception
    result = await agent.run(context)
    assert result.success is True
    assert result.data["detections_count"] == 1

    # Detections MUST be saved in Firestore repository
    saved = await env["detection_repo"].get_detections("vid_comp_001")
    assert len(saved) == 1
    assert saved[0].category == ContentCategory.SUBSTANCE_USE
