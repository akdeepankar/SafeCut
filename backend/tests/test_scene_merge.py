import pytest
from app.models.scene import Scene, Character
from app.services.scene_merge_service import SceneMergeService


def test_merge_continuous_scenes():
    service = SceneMergeService()

    cand1 = Scene(
        scene_id="cand_001",
        video_id="vid_test_merge",
        start_ms=0,
        end_ms=4000,
        summary="Close up of speaker on stage.",
        characters=[Character(name="unknown_male_1", description="Speaker in black shirt")],
        location="indoor auditorium stage",
        actions=["speaking passionately"],
        dialogue_segment_ids=["seg_001"],
        transcript="You have to believe in your dream.",
        emotional_tone="motivational",
        narrative_purpose="Deliver core message",
        visual_description="Close up camera angle on speaker face",
        important_objects=[],
        continues_previous_scene=False,
    )

    cand2 = Scene(
        scene_id="cand_002",
        video_id="vid_test_merge",
        start_ms=4000,
        end_ms=8500,
        summary="Wide shot of the same speaker on stage.",
        characters=[Character(name="unknown_male_1", description="Speaker in black shirt")],
        location="indoor auditorium stage",
        actions=["gesturing to audience"],
        dialogue_segment_ids=["seg_002"],
        transcript="Because it is possible.",
        emotional_tone="motivational",
        narrative_purpose="Engage the crowd",
        visual_description="Wide angle showing speaker and crowd",
        important_objects=["microphone"],
        continues_previous_scene=True,
    )

    cand3 = Scene(
        scene_id="cand_003",
        video_id="vid_test_merge",
        start_ms=9000,
        end_ms=15000,
        summary="Cut to an outdoor running track.",
        characters=[Character(name="unknown_female_1", description="Runner in athletic wear")],
        location="outdoor running track",
        actions=["running on track"],
        dialogue_segment_ids=[],
        transcript="",
        emotional_tone="focused",
        narrative_purpose="Visual metaphor for discipline",
        visual_description="Cinematic tracking shot of athlete",
        important_objects=["running shoes"],
        continues_previous_scene=False,
    )

    merged = service.merge_scenes([cand1, cand2, cand3])

    # cand1 and cand2 should merge into 1 scene, cand3 remains separate -> total 2 scenes
    assert len(merged) == 2

    scene1 = merged[0]
    assert scene1.scene_id == "scene_001"
    assert scene1.start_ms == 0
    assert scene1.end_ms == 8500
    assert scene1.location == "indoor auditorium stage"
    assert len(scene1.characters) == 1
    assert scene1.characters[0].name == "unknown_male_1"
    assert "speaking passionately" in scene1.actions
    assert "gesturing to audience" in scene1.actions
    assert scene1.dialogue_segment_ids == ["seg_001", "seg_002"]
    assert "microphone" in scene1.important_objects

    scene2 = merged[1]
    assert scene2.scene_id == "scene_002"
    assert scene2.start_ms == 9000
    assert scene2.end_ms == 15000
    assert scene2.location == "outdoor running track"
    assert scene2.characters[0].name == "unknown_female_1"
