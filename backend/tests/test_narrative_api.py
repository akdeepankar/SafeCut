import pytest
from httpx import AsyncClient, ASGITransport
from unittest.mock import AsyncMock, MagicMock

from app.main import app
from app.models.video import VideoRecord
from app.models.enums import VideoStatus, VideoSource, PolicyAction, AdaptationFreedom, ContentCategory, ContentSeverity
from app.models.scene import Scene, Character
from app.models.detection import ContentDetection
from app.models.narrative import NarrativeAnalysis
from app.repositories.memory.video_repository import InMemoryVideoRepository
from app.repositories.memory.scene_repository import InMemorySceneRepository
from app.repositories.memory.transcript_repository import InMemoryTranscriptRepository
from app.repositories.memory.audience_profile_repository import InMemoryAudienceProfileRepository
from app.repositories.memory.content_detection_repository import InMemoryContentDetectionRepository
from app.repositories.memory.narrative_repository import InMemoryNarrativeAnalysisRepository
from app.api.deps import (
    get_video_repository,
    get_scene_repository,
    get_transcript_repository,
    get_audience_profile_repository,
    get_content_detection_repository,
    get_narrative_analysis_repository,
    get_gemini_narrative_service,
    get_clickhouse_narrative_repository,
)


@pytest.fixture
def app_with_narrative_overrides():
    video_repo = InMemoryVideoRepository()
    scene_repo = InMemorySceneRepository()
    transcript_repo = InMemoryTranscriptRepository()
    profile_repo = InMemoryAudienceProfileRepository()
    detection_repo = InMemoryContentDetectionRepository()
    narrative_repo = InMemoryNarrativeAnalysisRepository()

    mock_gemini = MagicMock()
    mock_ch = AsyncMock()

    app.dependency_overrides[get_video_repository] = lambda: video_repo
    app.dependency_overrides[get_scene_repository] = lambda: scene_repo
    app.dependency_overrides[get_transcript_repository] = lambda: transcript_repo
    app.dependency_overrides[get_audience_profile_repository] = lambda: profile_repo
    app.dependency_overrides[get_content_detection_repository] = lambda: detection_repo
    app.dependency_overrides[get_narrative_analysis_repository] = lambda: narrative_repo
    app.dependency_overrides[get_gemini_narrative_service] = lambda: mock_gemini
    app.dependency_overrides[get_clickhouse_narrative_repository] = lambda: mock_ch

    yield {
        "video_repo": video_repo,
        "scene_repo": scene_repo,
        "transcript_repo": transcript_repo,
        "profile_repo": profile_repo,
        "detection_repo": detection_repo,
        "narrative_repo": narrative_repo,
        "gemini": mock_gemini,
    }

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_narrative_api_lifecycle(app_with_narrative_overrides):
    env = app_with_narrative_overrides
    video_id = "vid_api_narrative_1"

    # Seed Video
    await env["video_repo"].save(
        VideoRecord(
            video_id=video_id,
            external_id="ext_nar_api",
            source=VideoSource.YOUTUBE,
            source_url="https://youtube.com/watch?v=api_test",
            title="Narrative API Video",
            duration_ms=30000,
            thumbnail_url="https://example.com/thumb.jpg",
            status=VideoStatus.CONTENT_ANALYZED,
        )
    )

    # Seed Scene
    await env["scene_repo"].save_scenes(
        video_id,
        [
            Scene(
                scene_id="scene_001",
                video_id=video_id,
                start_ms=0,
                end_ms=15000,
                summary="Dramatic confrontation and kiss",
                characters=[Character(name="Maya"), Character(name="Alex")],
                location="Loft",
                actions=["arguing", "kissing"],
                dialogue_segment_ids=[],
                transcript="I hate you... but I love you.",
                emotional_tone="intense passion",
                visual_description="Close up on intense argument turning into an emotional kiss.",
            )
        ],
    )

    # Seed Detection
    await env["detection_repo"].save_detections(
        video_id,
        [
            ContentDetection(
                video_id=video_id,
                detection_id="det_001",
                scene_id="scene_001",
                category=ContentCategory.INTIMACY,
                subtype="passionate_kiss",
                start_ms=8000,
                end_ms=14000,
                severity=ContentSeverity.MEDIUM,
                policy_action=PolicyAction.ADAPT,
                description="Passionate kiss resolving conflict.",
                reason="Policy requires adaptation for Family profile.",
                confidence=0.96,
                requires_action=True,
                audience_profile_id="FAMILY",
            )
        ],
    )

    # Mock Gemini response
    from app.services.gemini_narrative_service import NarrativeAnalysisPayload

    env["gemini"].analyze_narrative = AsyncMock(
        return_value=NarrativeAnalysisPayload(
            original_event="Maya and Alex kiss passionately after arguing.",
            narrative_purpose="Resolve personal tension and affirm their romantic commitment.",
            emotional_intent="passionate relief",
            character_relationship_state_before=["Maya and Alex are angry and distant."],
            character_relationship_state_after=["Maya and Alex have reaffirmed their relationship."],
            plot_information_preserved=["The breakup is called off."],
            required_story_state_after_scene=["Maya and Alex remain together for future scenes."],
            continuity_requirements=["Loft setting", "same evening attire"],
            dialogue_dependencies=[],
            next_scene_dependencies=["Scene 2 takes place the next day with both happy."],
            adaptation_freedom="medium",
            confidence=0.97,
        )
    )

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        # 1. Trigger POST /api/videos/{video_id}/analyze-narrative
        res = await client.post(
            f"/api/videos/{video_id}/analyze-narrative",
            json={"audience_profile_id": "FAMILY"},
        )
        assert res.status_code == 200
        data = res.json()
        assert data["video_id"] == video_id
        assert data["status"] == "narrative_analyzed"
        assert data["detections_processed"] == 1
        assert data["analyses_created"] == 1

        # 2. Query GET /api/videos/{video_id}/narrative-analyses
        res_list = await client.get(f"/api/videos/{video_id}/narrative-analyses")
        assert res_list.status_code == 200
        list_data = res_list.json()
        assert list_data["count"] == 1
        analysis = list_data["analyses"][0]
        assert analysis["scene_id"] == "scene_001"
        assert analysis["detection_id"] == "det_001"
        assert analysis["adaptation_freedom"] == "medium"
        assert "breakup is called off" in analysis["plot_information_preserved"][0]

        # 3. Query with scene_id filter
        res_filter_match = await client.get(
            f"/api/videos/{video_id}/narrative-analyses?scene_id=scene_001"
        )
        assert res_filter_match.status_code == 200
        assert res_filter_match.json()["count"] == 1

        res_filter_miss = await client.get(
            f"/api/videos/{video_id}/narrative-analyses?scene_id=scene_999"
        )
        assert res_filter_miss.status_code == 200
        assert res_filter_miss.json()["count"] == 0

        # 4. Query with detection_id filter
        res_det_match = await client.get(
            f"/api/videos/{video_id}/narrative-analyses?detection_id=det_001"
        )
        assert res_det_match.status_code == 200
        assert res_det_match.json()["count"] == 1
