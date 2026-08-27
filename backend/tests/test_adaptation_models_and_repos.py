import pytest
from datetime import datetime, timezone
from unittest.mock import MagicMock
from app.models.enums import (
    ContentCategory,
    AdaptationStrategy,
    TimingFit,
    AdaptationRisk,
)
from app.models.adaptation import (
    AdaptationPlan,
    PlanAdaptationsRequest,
    PlanAdaptationsResponse,
    AdaptationPlansListResponse,
    AdaptationPlanSummaryResponse,
)
from app.repositories.memory.adaptation_repository import InMemoryAdaptationPlanRepository
from app.repositories.firestore.adaptation_repository import FirestoreAdaptationPlanRepository
from app.repositories.clickhouse.adaptation_index_repository import ClickHouseAdaptationPlanIndexRepository


def test_adaptation_plan_model_instantiation():
    plan = AdaptationPlan(
        plan_id="plan_test_001",
        video_id="vid_test",
        scene_id="scene_001",
        detection_id="det_001",
        narrative_analysis_id="nar_001",
        category=ContentCategory.LANGUAGE,
        subtype="profanity",
        strategy=AdaptationStrategy.DIALOGUE_REPLACEMENT,
        original_start_ms=1000,
        original_end_ms=2000,
        original_duration_ms=1000,
        original_content="shut the f*** up",
        replacement_content="just shut up",
        replacement_description=None,
        preserved_narrative_elements=["maintain anger", "maintain hostile demand"],
        estimated_replacement_duration_ms=900,
        timing_fit=TimingFit.GOOD,
        visual_continuity_requirements=["same character pose"],
        audio_requirements=["angry tone"],
        generation_requirements=[],
        adaptation_risk=AdaptationRisk.LOW,
        confidence=0.98,
        requires_human_review=False,
    )
    assert plan.plan_id == "plan_test_001"
    assert plan.strategy == AdaptationStrategy.DIALOGUE_REPLACEMENT
    assert plan.timing_fit == TimingFit.GOOD
    assert plan.adaptation_risk == AdaptationRisk.LOW
    assert len(plan.preserved_narrative_elements) == 2


@pytest.mark.asyncio
async def test_in_memory_adaptation_repository():
    repo = InMemoryAdaptationPlanRepository()
    video_id = "vid_repo_test"

    plan1 = AdaptationPlan(
        plan_id="plan_1",
        video_id=video_id,
        scene_id="scene_1",
        detection_id="det_1",
        category=ContentCategory.LANGUAGE,
        subtype="profanity",
        strategy=AdaptationStrategy.DIALOGUE_REPLACEMENT,
        original_start_ms=1000,
        original_end_ms=2000,
        original_duration_ms=1000,
        original_content="bad word",
        replacement_content="clean word",
        adaptation_risk=AdaptationRisk.LOW,
    )

    plan2 = AdaptationPlan(
        plan_id="plan_2",
        video_id=video_id,
        scene_id="scene_2",
        detection_id="det_2",
        category=ContentCategory.INTIMACY,
        subtype="kiss",
        strategy=AdaptationStrategy.VISUAL_REPLACEMENT,
        original_start_ms=5000,
        original_end_ms=8000,
        original_duration_ms=3000,
        original_content="characters kiss",
        replacement_description="warm embrace",
        adaptation_risk=AdaptationRisk.MEDIUM,
    )

    await repo.save_plans(video_id, [plan1, plan2])

    all_plans = await repo.get_plans(video_id)
    assert len(all_plans) == 2

    # Filter by strategy
    dialogue_plans = await repo.get_plans(video_id, strategy="DIALOGUE_REPLACEMENT")
    assert len(dialogue_plans) == 1
    assert dialogue_plans[0].plan_id == "plan_1"

    # Filter by category
    intimacy_plans = await repo.get_plans(video_id, category="intimacy")
    assert len(intimacy_plans) == 1
    assert intimacy_plans[0].plan_id == "plan_2"

    # Filter by scene_id
    scene1_plans = await repo.get_plans(video_id, scene_id="scene_1")
    assert len(scene1_plans) == 1

    # Single plan lookup
    single = await repo.get_plan(video_id, "plan_1")
    assert single is not None
    assert single.plan_id == "plan_1"

    # Delete
    deleted = await repo.delete_plans(video_id)
    assert deleted == 2
    remaining = await repo.get_plans(video_id)
    assert len(remaining) == 0


@pytest.mark.asyncio
async def test_firestore_adaptation_repository_mock():
    mock_client = MagicMock()
    mock_batch = MagicMock()
    mock_client.batch.return_value = mock_batch

    repo = FirestoreAdaptationPlanRepository(client=mock_client)
    video_id = "vid_fs_test"

    plan = AdaptationPlan(
        plan_id="plan_fs_1",
        video_id=video_id,
        scene_id="scene_1",
        detection_id="det_1",
        category=ContentCategory.GRAPHIC_VIOLENCE,
        subtype="stabbing",
        strategy=AdaptationStrategy.IMPLIED_ACTION,
        original_start_ms=3000,
        original_end_ms=6000,
        original_duration_ms=3000,
        original_content="visible stab",
        replacement_description="attacker motion cut to reaction",
        adaptation_risk=AdaptationRisk.HIGH,
    )

    res = await repo.save_plans(video_id, [plan])
    assert len(res) == 1
    mock_batch.commit.assert_called_once()


@pytest.mark.asyncio
async def test_clickhouse_adaptation_repository_mock():
    mock_client = MagicMock()
    repo = ClickHouseAdaptationPlanIndexRepository(client=mock_client)

    plan = AdaptationPlan(
        plan_id="plan_ch_1",
        video_id="vid_ch_test",
        scene_id="scene_1",
        detection_id="det_1",
        narrative_analysis_id="nar_1",
        category=ContentCategory.LANGUAGE,
        subtype="profanity",
        strategy=AdaptationStrategy.DIALOGUE_REPLACEMENT,
        original_start_ms=1000,
        original_end_ms=2000,
        original_duration_ms=1000,
        original_content="bad word",
        replacement_content="clean word",
        adaptation_risk=AdaptationRisk.LOW,
        confidence=0.95,
        requires_human_review=False,
    )

    count = await repo.insert_plans("vid_ch_test", [plan])
    assert count == 1
    mock_client.insert.assert_called_once()


@pytest.mark.asyncio
async def test_adaptation_plan_versioning_and_superseding_in_memory():
    repo = InMemoryAdaptationPlanRepository()
    video_id = "vid_version_test"
    det_id = "det_version_1"

    # 1. Create version 1 (ACTIVE)
    plan_v1 = AdaptationPlan(
        plan_id="plan_v1",
        video_id=video_id,
        scene_id="scene_1",
        detection_id=det_id,
        audience_profile_id="FAMILY",
        status="ACTIVE",
        version=1,
        supersedes_plan_id=None,
        superseded_by_plan_id=None,
        category=ContentCategory.LANGUAGE,
        subtype="profanity",
        strategy=AdaptationStrategy.DIALOGUE_REPLACEMENT,
        original_start_ms=1000,
        original_end_ms=2000,
        original_duration_ms=1000,
        original_content="shut the f***",
        replacement_content="shut the front door",
        adaptation_risk=AdaptationRisk.LOW,
    )
    await repo.save_plans(video_id, [plan_v1])

    # Query active plans (default)
    active_plans = await repo.get_plans(video_id)
    assert len(active_plans) == 1
    assert active_plans[0].plan_id == "plan_v1"
    assert active_plans[0].version == 1

    # 2. Create version 2 (ACTIVE) and mark version 1 as SUPERSEDED
    plan_v2 = AdaptationPlan(
        plan_id="plan_v2",
        video_id=video_id,
        scene_id="scene_1",
        detection_id=det_id,
        audience_profile_id="FAMILY",
        status="ACTIVE",
        version=2,
        supersedes_plan_id="plan_v1",
        superseded_by_plan_id=None,
        category=ContentCategory.LANGUAGE,
        subtype="profanity",
        strategy=AdaptationStrategy.DIALOGUE_REPLACEMENT,
        original_start_ms=1000,
        original_end_ms=2000,
        original_duration_ms=1000,
        original_content="shut the f***",
        replacement_content="be quiet",
        adaptation_risk=AdaptationRisk.LOW,
    )
    plan_v1_superseded = plan_v1.model_copy(update={
        "status": "SUPERSEDED",
        "superseded_by_plan_id": "plan_v2",
    })
    await repo.save_plans(video_id, [plan_v2, plan_v1_superseded])

    # Default query returns ONLY ACTIVE (plan_v2)
    current_active = await repo.get_plans(video_id)
    assert len(current_active) == 1
    assert current_active[0].plan_id == "plan_v2"
    assert current_active[0].version == 2
    assert current_active[0].supersedes_plan_id == "plan_v1"

    # include_history=True returns BOTH v1 and v2
    all_history = await repo.get_plans(video_id, include_history=True)
    assert len(all_history) == 2
    plan_ids = [p.plan_id for p in all_history]
    assert "plan_v1" in plan_ids
    assert "plan_v2" in plan_ids

    # Query by status=SUPERSEDED
    superseded_list = await repo.get_plans(video_id, status="SUPERSEDED")
    assert len(superseded_list) == 1
    assert superseded_list[0].plan_id == "plan_v1"
    assert superseded_list[0].superseded_by_plan_id == "plan_v2"


@pytest.mark.asyncio
async def test_legacy_plans_normalization_and_resolution():
    repo = InMemoryAdaptationPlanRepository()
    video_id = "vid_legacy_test"
    det_id = "det_legacy_1"

    # Two legacy plans for the same detection without explicit superseding links
    legacy_old = AdaptationPlan(
        plan_id="plan_legacy_old",
        video_id=video_id,
        scene_id="scene_1",
        detection_id=det_id,
        audience_profile_id="FAMILY",
        status="ACTIVE",
        version=1,
        category=ContentCategory.LANGUAGE,
        subtype="profanity",
        strategy=AdaptationStrategy.DIALOGUE_REPLACEMENT,
        original_start_ms=1000,
        original_end_ms=2000,
        original_duration_ms=1000,
        original_content="curse",
        replacement_content="shush",
        adaptation_risk=AdaptationRisk.LOW,
    )
    legacy_new = AdaptationPlan(
        plan_id="plan_legacy_new",
        video_id=video_id,
        scene_id="scene_1",
        detection_id=det_id,
        audience_profile_id="FAMILY",
        status="ACTIVE",
        version=2,
        category=ContentCategory.LANGUAGE,
        subtype="profanity",
        strategy=AdaptationStrategy.DIALOGUE_REPLACEMENT,
        original_start_ms=1000,
        original_end_ms=2000,
        original_duration_ms=1000,
        original_content="curse",
        replacement_content="quiet down",
        adaptation_risk=AdaptationRisk.LOW,
    )

    await repo.save_plans(video_id, [legacy_old, legacy_new])

    # Default query should normalize and return ONLY the newest as ACTIVE
    active_plans = await repo.get_plans(video_id)
    assert len(active_plans) == 1
    assert active_plans[0].plan_id == "plan_legacy_new"

    # History query should return both, with legacy_old marked SUPERSEDED
    history = await repo.get_plans(video_id, include_history=True)
    assert len(history) == 2
    by_id = {p.plan_id: p for p in history}
    assert by_id["plan_legacy_new"].status.value == "ACTIVE"
    assert by_id["plan_legacy_old"].status.value == "SUPERSEDED"
    assert by_id["plan_legacy_old"].superseded_by_plan_id == "plan_legacy_new"


def test_adaptation_plan_optional_subtype():
    """Validates that AdaptationPlan permits subtype=None (e.g. intimacy, graphic violence)."""
    plan = AdaptationPlan(
        plan_id="plan_intimacy_001",
        video_id="vid_intimacy",
        scene_id="scene_002",
        detection_id="det_intimacy",
        category=ContentCategory.INTIMACY,
        subtype=None,
        strategy=AdaptationStrategy.VISUAL_REPLACEMENT,
        original_start_ms=3000,
        original_end_ms=4500,
        original_duration_ms=1500,
        original_content="intimacy scene",
        replacement_description="Cutaway to fireplace and subtle exterior lighting",
    )
    assert plan.plan_id == "plan_intimacy_001"
    assert plan.category == ContentCategory.INTIMACY
    assert plan.subtype is None
    assert plan.strategy == AdaptationStrategy.VISUAL_REPLACEMENT


@pytest.mark.asyncio
async def test_adaptation_repository_subtype_filtering():
    """Validates subtype filtering when querying adaptation plans."""
    repo = InMemoryAdaptationPlanRepository()
    video_id = "vid_filter_test"

    plan_lang = AdaptationPlan(
        plan_id="plan_lang_1",
        video_id=video_id,
        scene_id="scene_1",
        detection_id="det_1",
        category=ContentCategory.LANGUAGE,
        subtype="profanity",
        strategy=AdaptationStrategy.DIALOGUE_REPLACEMENT,
        original_start_ms=1000,
        original_end_ms=2000,
        original_duration_ms=1000,
        original_content="profanity word",
    )
    plan_intimacy = AdaptationPlan(
        plan_id="plan_intim_1",
        video_id=video_id,
        scene_id="scene_2",
        detection_id="det_2",
        category=ContentCategory.INTIMACY,
        subtype=None,
        strategy=AdaptationStrategy.VISUAL_REPLACEMENT,
        original_start_ms=3000,
        original_end_ms=4000,
        original_duration_ms=1000,
        original_content="intimacy scene",
    )

    await repo.save_plans(video_id, [plan_lang, plan_intimacy])

    # Query all
    all_plans = await repo.get_plans(video_id)
    assert len(all_plans) == 2

    # Query by subtype=profanity
    profanity_plans = await repo.get_plans(video_id, subtype="profanity")
    assert len(profanity_plans) == 1
    assert profanity_plans[0].plan_id == "plan_lang_1"

    # Query by non-existent subtype
    empty_plans = await repo.get_plans(video_id, subtype="stabbing")
    assert len(empty_plans) == 0

