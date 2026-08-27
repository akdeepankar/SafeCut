import pytest
from httpx import AsyncClient, ASGITransport
from unittest.mock import AsyncMock, MagicMock

from app.main import app
from app.models.video import VideoRecord
from app.models.enums import VideoStatus, VideoSource, PolicyAction, AdaptationFreedom, ContentCategory, ContentSeverity
from app.models.scene import Scene, Character
from app.models.detection import ContentDetection
from app.models.narrative import NarrativeAnalysis
from app.models.adaptation import AdaptationPlan
from app.repositories.memory.video_repository import InMemoryVideoRepository
from app.repositories.memory.scene_repository import InMemorySceneRepository
from app.repositories.memory.transcript_repository import InMemoryTranscriptRepository
from app.repositories.memory.audience_profile_repository import InMemoryAudienceProfileRepository
from app.repositories.memory.content_detection_repository import InMemoryContentDetectionRepository
from app.repositories.memory.narrative_repository import InMemoryNarrativeAnalysisRepository
from app.repositories.memory.adaptation_repository import InMemoryAdaptationPlanRepository
from app.services.audience_profile_service import BUILTIN_PROFILES
from app.api.deps import (
    get_video_repository,
    get_scene_repository,
    get_transcript_repository,
    get_audience_profile_repository,
    get_content_detection_repository,
    get_narrative_analysis_repository,
    get_adaptation_plan_repository,
    get_gemini_adaptation_service,
    get_clickhouse_adaptation_repository,
)


@pytest.fixture
def app_with_adaptation_overrides():
    video_repo = InMemoryVideoRepository()
    scene_repo = InMemorySceneRepository()
    transcript_repo = InMemoryTranscriptRepository()
    profile_repo = InMemoryAudienceProfileRepository()
    detection_repo = InMemoryContentDetectionRepository()
    narrative_repo = InMemoryNarrativeAnalysisRepository()
    plan_repo = InMemoryAdaptationPlanRepository()

    mock_gemini = MagicMock()
    mock_ch = AsyncMock()

    app.dependency_overrides[get_video_repository] = lambda: video_repo
    app.dependency_overrides[get_scene_repository] = lambda: scene_repo
    app.dependency_overrides[get_transcript_repository] = lambda: transcript_repo
    app.dependency_overrides[get_audience_profile_repository] = lambda: profile_repo
    app.dependency_overrides[get_content_detection_repository] = lambda: detection_repo
    app.dependency_overrides[get_narrative_analysis_repository] = lambda: narrative_repo
    app.dependency_overrides[get_adaptation_plan_repository] = lambda: plan_repo
    app.dependency_overrides[get_gemini_adaptation_service] = lambda: mock_gemini
    app.dependency_overrides[get_clickhouse_adaptation_repository] = lambda: mock_ch

    yield {
        "video_repo": video_repo,
        "scene_repo": scene_repo,
        "transcript_repo": transcript_repo,
        "profile_repo": profile_repo,
        "detection_repo": detection_repo,
        "narrative_repo": narrative_repo,
        "plan_repo": plan_repo,
        "gemini": mock_gemini,
    }

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_adaptation_api_full_flow(app_with_adaptation_overrides):
    env = app_with_adaptation_overrides
    video_id = "vid_83ff03168363"

    for p in BUILTIN_PROFILES.values():
        await env["profile_repo"].save_profile(p)

    # 1. Seed Video
    await env["video_repo"].save(
        VideoRecord(
            video_id=video_id,
            external_id="83ff03168363",
            source=VideoSource.YOUTUBE,
            source_url="https://youtube.com/watch?v=83ff03168363",
            title="SpongeBob & Patrick Confrontation",
            duration_ms=20000,
            thumbnail_url="https://example.com/thumb.jpg",
            status=VideoStatus.NARRATIVE_ANALYZED,
        )
    )

    # 2. Seed Scene
    await env["scene_repo"].save_scenes(
        video_id,
        [
            Scene(
                scene_id="scene_001",
                video_id=video_id,
                start_ms=0,
                end_ms=10000,
                summary="SpongeBob shouts profanity at Patrick.",
                transcript="Shut the f*** up!",
                characters=[Character(name="SpongeBob"), Character(name="Patrick")],
                location="Pineapple House",
                actions=["shouting"],
                dialogue_segment_ids=[],
                emotional_tone="hostile",
                visual_description="SpongeBob furious.",
            )
        ],
    )

    # 3. Seed Detection
    await env["detection_repo"].save_detections(
        video_id,
        [
            ContentDetection(
                video_id=video_id,
                detection_id="det_001",
                scene_id="scene_001",
                category=ContentCategory.LANGUAGE,
                subtype="profanity",
                start_ms=5420,
                end_ms=6210,
                severity=ContentSeverity.HIGH,
                policy_action=PolicyAction.ADAPT,
                description="Shut the f*** up",
                reason="Language policy restricts profanity.",
                confidence=0.98,
                requires_action=True,
                audience_profile_id="FAMILY",
            )
        ],
    )

    # 4. Seed Narrative Analysis
    await env["narrative_repo"].save_analyses(
        video_id,
        [
            NarrativeAnalysis(
                analysis_id="nar_001",
                video_id=video_id,
                scene_id="scene_001",
                detection_id="det_001",
                original_event="SpongeBob screams profanity demand.",
                narrative_purpose="Hostile angry command.",
                emotional_intent="anger and hostility",
                character_relationship_state_before=["tense"],
                character_relationship_state_after=["severely strained"],
                plot_information_preserved=["SpongeBob remains furious."],
                required_story_state_after_scene=["SpongeBob remains angry.", "Hostility remains."],
                continuity_requirements=[],
                dialogue_dependencies=[],
                next_scene_dependencies=[],
                adaptation_freedom=AdaptationFreedom.HIGH,
                confidence=0.96,
            )
        ],
    )

    # Mock Gemini response
    from app.services.gemini_adaptation_service import AdaptationPlanPayload

    env["gemini"].plan_adaptation = AsyncMock(
        return_value=AdaptationPlanPayload(
            strategy="DIALOGUE_REPLACEMENT",
            replacement_content="just shut up",
            replacement_description=None,
            preserved_narrative_elements=["SpongeBob remains angry.", "Hostility remains."],
            estimated_replacement_duration_ms=720,
            timing_fit="GOOD",
            visual_continuity_requirements=["maintain angry face"],
            audio_requirements=["Preserve SpongeBob's angry tone."],
            generation_requirements=[],
            adaptation_risk="LOW",
            confidence=0.96,
            requires_human_review=False,
        )
    )

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        # 1. Trigger POST /api/videos/{video_id}/plan-adaptations
        res = await client.post(
            f"/api/videos/{video_id}/plan-adaptations",
            json={"audience_profile_id": "FAMILY"},
        )
        assert res.status_code == 200
        data = res.json()
        assert data["video_id"] == video_id
        assert data["status"] == "adaptations_planned"
        assert data["detections_processed"] == 1
        assert data["plans_created"] == 1

        # 2. Query GET /api/videos/{video_id}/adaptation-plans
        res_list = await client.get(f"/api/videos/{video_id}/adaptation-plans")
        assert res_list.status_code == 200
        list_data = res_list.json()
        assert list_data["plan_count"] == 1
        plan = list_data["plans"][0]
        assert plan["strategy"] == "DIALOGUE_REPLACEMENT"
        assert plan["replacement_content"] == "just shut up"
        assert plan["timing_fit"] == "GOOD"
        assert plan["adaptation_risk"] == "LOW"
        plan_id = plan["plan_id"]

        # 3. Query GET /api/videos/{video_id}/adaptation-plans/summary
        res_summary = await client.get(f"/api/videos/{video_id}/adaptation-plans/summary")
        assert res_summary.status_code == 200
        sum_data = res_summary.json()
        assert sum_data["total"] == 1
        assert sum_data["by_strategy"]["DIALOGUE_REPLACEMENT"] == 1
        assert sum_data["by_risk"]["LOW"] == 1

        # 4. Query GET /api/videos/{video_id}/adaptation-plans/{plan_id}
        res_single = await client.get(f"/api/videos/{video_id}/adaptation-plans/{plan_id}")
        assert res_single.status_code == 200
        single_plan = res_single.json()
        assert single_plan["plan_id"] == plan_id
        assert single_plan["replacement_content"] == "just shut up"

        # 5. Query with filters
        res_filter_strat = await client.get(
            f"/api/videos/{video_id}/adaptation-plans?strategy=DIALOGUE_REPLACEMENT"
        )
        assert res_filter_strat.status_code == 200
        assert res_filter_strat.json()["plan_count"] == 1

        res_filter_none = await client.get(
            f"/api/videos/{video_id}/adaptation-plans?strategy=VISUAL_REPLACEMENT"
        )
        assert res_filter_none.status_code == 200
        assert res_filter_none.json()["plan_count"] == 0

        # 6. Execute ACTIVE plan (v1) -> succeeds
        res_exec_v1 = await client.post(
            f"/api/videos/{video_id}/adaptation-plans/{plan_id}/execute"
        )
        assert res_exec_v1.status_code == 200
        assert res_exec_v1.json()["plan_id"] == plan_id

        # 7. Force re-planning with new replacement -> creates plan v2 and supersedes plan v1
        env["gemini"].plan_adaptation = AsyncMock(
            return_value=AdaptationPlanPayload(
                strategy="DIALOGUE_REPLACEMENT",
                replacement_content="be quiet right now",
                replacement_description=None,
                preserved_narrative_elements=["SpongeBob remains angry."],
                estimated_replacement_duration_ms=750,
                timing_fit="GOOD",
                adaptation_risk="LOW",
                confidence=0.98,
            )
        )
        res_force = await client.post(
            f"/api/videos/{video_id}/plan-adaptations?force=true",
            json={"audience_profile_id": "FAMILY"},
        )
        assert res_force.status_code == 200

        # 8. GET without include_history -> only ACTIVE plan (v2)
        res_active_only = await client.get(f"/api/videos/{video_id}/adaptation-plans")
        assert res_active_only.status_code == 200
        active_list = res_active_only.json()
        assert active_list["plan_count"] == 1
        plan_v2 = active_list["plans"][0]
        assert plan_v2["version"] == 2
        assert plan_v2["status"] == "ACTIVE"
        assert plan_v2["supersedes_plan_id"] == plan_id
        plan_v2_id = plan_v2["plan_id"]

        # 9. GET with include_history=true -> both v1 and v2
        res_all_hist = await client.get(f"/api/videos/{video_id}/adaptation-plans?include_history=true")
        assert res_all_hist.status_code == 200
        all_hist = res_all_hist.json()
        assert all_hist["plan_count"] == 2

        # 10. GET with status=SUPERSEDED -> returns old plan
        res_sup = await client.get(f"/api/videos/{video_id}/adaptation-plans?status=SUPERSEDED")
        assert res_sup.status_code == 200
        sup_plans = res_sup.json()["plans"]
        assert len(sup_plans) == 1
        assert sup_plans[0]["plan_id"] == plan_id
        assert sup_plans[0]["superseded_by_plan_id"] == plan_v2_id

        # 11. Execute SUPERSEDED plan -> returns 409 Conflict with AdaptationPlanSuperseded error
        res_exec_superseded = await client.post(
            f"/api/videos/{video_id}/adaptation-plans/{plan_id}/execute"
        )
        assert res_exec_superseded.status_code == 409
        err_data = res_exec_superseded.json()
        assert err_data["error"] == "AdaptationPlanSuperseded"
        assert plan_v2_id in err_data["message"]
        assert err_data["details"]["plan_id"] == plan_id
        assert err_data["details"]["superseded_by_plan_id"] == plan_v2_id

        # 12. Execute ACTIVE plan (v2) -> succeeds
        res_exec_active = await client.post(
            f"/api/videos/{video_id}/adaptation-plans/{plan_v2_id}/execute"
        )
        assert res_exec_active.status_code == 200
        assert res_exec_active.json()["plan_id"] == plan_v2_id
