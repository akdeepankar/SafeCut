import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from datetime import datetime, timezone

from app.models.enums import (
    PipelineStage,
    StageStatus,
    JobStatus,
    SensitiveCategory,
    ContentCategory,
    PolicyAction,
)
from app.models.audience_profile import AudienceProfile
from app.models.video import VideoRecord, VideoSource, VideoStatus
from app.models.detection import (
    SensitiveMoment,
    VideoUnderstandingAnalysis,
    VideoInputReference,
    VideoInputType,
)
from app.services.agentic_video_understanding_service import (
    AgenticVideoUnderstandingService,
    SensitiveMomentPayload,
    VideoUnderstandingPayload,
    VideoAnalysisCoordinator,
    RefinedIntervalPayload,
)
from app.agents.safecut_video_understanding_agent import SafeCutVideoUnderstandingAgent
from app.agents.interfaces import AgentContext


@pytest.fixture
def family_profile():
    return AudienceProfile(
        profile_id="FAMILY",
        name="Family",
        description="Safe for general family viewing",
        category_rules={},
        policies={},
    )


@pytest.fixture
def sample_video():
    return VideoRecord(
        video_id="vid_test_123",
        external_id="ext_123",
        title="Cinematic Test",
        duration_ms=120000,
        thumbnail_url="https://example.com/thumb.jpg",
        source=VideoSource.YOUTUBE,
        source_url="https://youtube.com/watch?v=dQw4w9WgXcQ",
        status=VideoStatus.IMPORTED,
    )


def test_agentic_service_category_normalization(family_profile):
    service = AgenticVideoUnderstandingService(model_name="gemini-3.7-flash")
    
    assert service._normalize_category("INTIMACY") == SensitiveCategory.INTIMACY
    assert service._normalize_category("passionate kiss") == SensitiveCategory.INTIMACY
    assert service._normalize_category("extreme violence") == SensitiveCategory.VIOLENCE
    assert service._normalize_category("blood & gore") == SensitiveCategory.GORE
    assert service._normalize_category("profanity") == SensitiveCategory.PROFANITY
    assert service._normalize_category("alcohol") == SensitiveCategory.ALCOHOL


def test_agentic_service_sanitize_and_deduplicate(family_profile):
    service = AgenticVideoUnderstandingService(model_name="gemini-3.7-flash")
    
    raw_payloads = [
        SensitiveMomentPayload(
            category="VIOLENCE",
            subtype="fist_fight",
            start_ms=10000,
            end_ms=15000,
            confidence=0.98,
            severity="high",
            description="Character initiates punch",
            characters=["Protagonist", "Antagonist"],
            dialogue="Take this!",
            context_before="Tense argument",
            context_after="Antagonist falls back",
            narrative_function="Escalate conflict",
            emotional_intent="Fear and surprise",
            why_sensitive="Violence exceeds family profile threshold",
            adaptation_constraints=["Keep hero defending self"],
            suggested_strategy="IMPLIED_ACTION",
        ),
        # Overlapping interval of the same category
        SensitiveMomentPayload(
            category="VIOLENCE",
            subtype="kick",
            start_ms=14500,
            end_ms=18000,
            confidence=0.95,
            severity="high",
            description="Antagonist retaliates with kick",
            characters=["Antagonist"],
            dialogue=None,
            context_before="",
            context_after="",
            narrative_function="",
            emotional_intent="",
            why_sensitive="Violence exceeds family profile threshold",
            adaptation_constraints=[],
            suggested_strategy=None,
        ),
        # Distinct interval
        SensitiveMomentPayload(
            category="PROFANITY",
            subtype="mild",
            start_ms=30000,
            end_ms=31000,
            confidence=0.99,
            severity="low",
            description="Mild curse word",
            characters=["Sidekick"],
            dialogue="Damn it",
            context_before="",
            context_after="",
            narrative_function="Comic frustration",
            emotional_intent="Annoyance",
            why_sensitive="Profanity in family profile",
            adaptation_constraints=[],
            suggested_strategy="DIALOGUE_REPLACEMENT",
        ),
    ]

    moments = service._validate_and_sanitize_detections(
        raw_detections=raw_payloads,
        video_id="vid_test_123",
        analysis_id="vua_test_001",
        profile=family_profile,
        video_duration_ms=120000,
    )

    # The 2 violence intervals (10000-15000 and 14500-18000) should merge into 10000-18000
    assert len(moments) == 2
    
    violence_moment = moments[0]
    assert violence_moment.category == SensitiveCategory.VIOLENCE
    assert violence_moment.start_ms == 10000
    assert violence_moment.end_ms == 18000
    assert "Protagonist" in violence_moment.characters
    assert "Antagonist" in violence_moment.characters
    assert "Keep hero defending self" in violence_moment.adaptation_constraints

    profanity_moment = moments[1]
    assert profanity_moment.category == SensitiveCategory.PROFANITY
    assert profanity_moment.start_ms == 30000
    assert profanity_moment.end_ms == 31000
    assert profanity_moment.dialogue == "Damn it"


@pytest.mark.asyncio
async def test_agentic_video_understanding_agent_run(family_profile, sample_video):
    # Mock repositories
    video_repo = AsyncMock()
    video_repo.get_by_id.return_value = sample_video
    
    profile_repo = AsyncMock()
    profile_repo.get_profile.return_value = family_profile
    
    detection_repo = AsyncMock()
    detection_repo.get_latest_analysis.return_value = None
    detection_repo.save_analysis.return_value = None
    detection_repo.save_detections.return_value = []
    
    ch_repo = AsyncMock()
    
    # Mock understanding service
    mock_service = MagicMock(spec=AgenticVideoUnderstandingService)
    mock_service.model_name = "gemini-3.7-flash"
    mock_service.processing_mode = "agentic"
    
    analysis_result = VideoUnderstandingAnalysis(
        analysis_id="vua_mock_1",
        video_id="vid_test_123",
        audience_profile_id="FAMILY",
        model="gemini-3.7-flash",
        status="completed",
        detections=[
            SensitiveMoment(
                detection_id="det_mock_1",
                video_id="vid_test_123",
                analysis_id="vua_mock_1",
                category=SensitiveCategory.INTIMACY,
                start_ms=28700,
                end_ms=30400,
                confidence=0.97,
                description="Intimate romantic embrace",
                characters=["Alice", "Bob"],
                dialogue="I love you",
                narrative_function="Declaration of love",
                emotional_intent="Romantic peak",
                why_sensitive="Passionate intimacy",
                adaptation_constraints=["Preserve mutual feelings"],
                suggested_strategy="ACTION_REPLACEMENT",
            )
        ],
        detections_count=1,
        scenes_requiring_action=1,
    )
    
    mock_coordinator = MagicMock(spec=VideoAnalysisCoordinator)
    mock_coordinator.analyze = AsyncMock(return_value=analysis_result)

    agent = SafeCutVideoUnderstandingAgent(
        video_repository=video_repo,
        audience_profile_repository=profile_repo,
        content_detection_repository=detection_repo,
        understanding_service=mock_service,
        coordinator=mock_coordinator,
        clickhouse_detection_repository=ch_repo,
    )

    context = AgentContext(
        video_id="vid_test_123",
        metadata={"audience_profile_id": "FAMILY", "force": True},
    )

    res = await agent.run(context)

    assert res.success is True
    assert res.data["detections_count"] == 1
    assert res.data["scenes_requiring_action"] == 1
    detection_repo.save_analysis.assert_awaited_once()
    detection_repo.save_detections.assert_awaited_once()
    ch_repo.insert_detections.assert_awaited_once()
