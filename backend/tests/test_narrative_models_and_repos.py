import pytest
from datetime import datetime, timezone
from unittest.mock import MagicMock

from app.models.enums import AdaptationFreedom
from app.models.narrative import NarrativeAnalysis
from app.repositories.memory.narrative_repository import InMemoryNarrativeAnalysisRepository
from app.repositories.clickhouse.narrative_index_repository import ClickHouseNarrativeIndexRepository


def test_narrative_analysis_model_validation():
    analysis = NarrativeAnalysis(
        analysis_id="nar_001",
        video_id="vid_001",
        scene_id="scene_001",
        detection_id="det_001",
        original_event="Maya and Alex argue and then kiss.",
        narrative_purpose="Confirm reconciliation after intense conflict.",
        emotional_intent="romantic relief",
        character_relationship_state_before=["Maya and Alex are estranged."],
        character_relationship_state_after=["Maya and Alex have reconciled."],
        plot_information_preserved=["Conflict is resolved."],
        required_story_state_after_scene=["Next scene treats them as a couple."],
        continuity_requirements=["Same location", "Maya wearing ring"],
        dialogue_dependencies=[],
        next_scene_dependencies=["Scene 2 references their date."],
        adaptation_freedom="MEDIUM",  # test string case-insensitive normalization
        confidence=0.95,
    )
    assert analysis.adaptation_freedom == AdaptationFreedom.MEDIUM
    assert analysis.analysis_id == "nar_001"
    assert len(analysis.character_relationship_state_before) == 1
    assert analysis.character_relationship_state_after[0] == "Maya and Alex have reconciled."


@pytest.mark.asyncio
async def test_in_memory_narrative_repository():
    repo = InMemoryNarrativeAnalysisRepository()

    analysis1 = NarrativeAnalysis(
        analysis_id="nar_1",
        video_id="vid_100",
        scene_id="scene_01",
        detection_id="det_01",
        original_event="Character stabs guard.",
        narrative_purpose="Guard is disabled so protagonist can escape.",
        emotional_intent="tension and danger",
        character_relationship_state_before=["Hostile"],
        character_relationship_state_after=["Guard incapacitated"],
        plot_information_preserved=["Guard cannot sound alarm"],
        required_story_state_after_scene=["Door is accessible"],
        continuity_requirements=["Guard on floor"],
        dialogue_dependencies=[],
        next_scene_dependencies=["Protagonist unlocks vault"],
        adaptation_freedom=AdaptationFreedom.LOW,
        confidence=0.98,
    )

    analysis2 = NarrativeAnalysis(
        analysis_id="nar_2",
        video_id="vid_100",
        scene_id="scene_02",
        detection_id="det_02",
        original_event="Character says 'What the fuck'.",
        narrative_purpose="Convey sudden surprise and panic.",
        emotional_intent="shock",
        character_relationship_state_before=[],
        character_relationship_state_after=[],
        plot_information_preserved=["Character notices the alarm is silent"],
        required_story_state_after_scene=["Character is on alert"],
        continuity_requirements=[],
        dialogue_dependencies=[],
        next_scene_dependencies=[],
        adaptation_freedom=AdaptationFreedom.HIGH,
        confidence=0.96,
    )

    # 1. Save
    await repo.save_analyses("vid_100", [analysis1, analysis2])

    # 2. Query all
    all_analyses = await repo.get_analyses("vid_100")
    assert len(all_analyses) == 2

    # 3. Filter by scene_id
    sc1 = await repo.get_analyses("vid_100", scene_id="scene_01")
    assert len(sc1) == 1
    assert sc1[0].analysis_id == "nar_1"

    # 4. Filter by detection_id
    det2 = await repo.get_analyses("vid_100", detection_id="det_02")
    assert len(det2) == 1
    assert det2[0].analysis_id == "nar_2"

    # 5. Get by ID
    single = await repo.get_analysis("vid_100", "nar_1")
    assert single is not None
    assert single.original_event == "Character stabs guard."

    # 6. Delete
    deleted_count = await repo.delete_analyses("vid_100")
    assert deleted_count == 2
    assert len(await repo.get_analyses("vid_100")) == 0


@pytest.mark.asyncio
async def test_clickhouse_narrative_index_repository():
    mock_client = MagicMock()
    repo = ClickHouseNarrativeIndexRepository(client=mock_client)

    analysis = NarrativeAnalysis(
        analysis_id="nar_ch_1",
        video_id="vid_ch_1",
        scene_id="scene_01",
        detection_id="det_01",
        original_event="Kiss confirms reconciliation",
        narrative_purpose="Relationship milestone",
        emotional_intent="warmth",
        character_relationship_state_before=["Conflict"],
        character_relationship_state_after=["Together"],
        plot_information_preserved=["Date happened"],
        required_story_state_after_scene=["Together in next scene"],
        continuity_requirements=["Rain outside"],
        dialogue_dependencies=[],
        next_scene_dependencies=["Next scene in morning"],
        adaptation_freedom=AdaptationFreedom.MEDIUM,
        confidence=0.94,
    )

    inserted = await repo.insert_analyses("vid_ch_1", [analysis])
    assert inserted == 1
    mock_client.insert.assert_called_once()
    args, kwargs = mock_client.insert.call_args
    assert kwargs["table"] == "safecut_narrative_analyses"
    assert len(kwargs["data"]) == 1
    row = kwargs["data"][0]
    assert row[0] == "vid_ch_1"
    assert row[1] == "nar_ch_1"
    assert row[14] == "medium"
