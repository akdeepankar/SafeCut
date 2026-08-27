import pytest
from unittest.mock import AsyncMock, MagicMock

from app.models.video import VideoRecord
from app.models.transcript import (
    Transcript,
    TranscriptSegment,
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
    AdaptationFreedom,
)
from app.models.detection import ContentDetection
from app.agents.narrative_understanding_agent import NarrativeUnderstandingAgent
from app.agents.interfaces import AgentContext
from app.services.gemini_narrative_service import NarrativeAnalysisPayload
from app.repositories.memory.video_repository import InMemoryVideoRepository
from app.repositories.memory.transcript_repository import InMemoryTranscriptRepository
from app.repositories.memory.scene_repository import InMemorySceneRepository
from app.repositories.memory.audience_profile_repository import InMemoryAudienceProfileRepository
from app.repositories.memory.content_detection_repository import InMemoryContentDetectionRepository
from app.repositories.memory.narrative_repository import InMemoryNarrativeAnalysisRepository


@pytest.fixture
def narrative_agent_env():
    video_repo = InMemoryVideoRepository()
    transcript_repo = InMemoryTranscriptRepository()
    scene_repo = InMemorySceneRepository()
    profile_repo = InMemoryAudienceProfileRepository()
    detection_repo = InMemoryContentDetectionRepository()
    narrative_repo = InMemoryNarrativeAnalysisRepository()
    mock_ch_repo = AsyncMock()

    video_id = "vid_nar_test"
    video = VideoRecord(
        video_id=video_id,
        external_id="nar_mock",
        source=VideoSource.YOUTUBE,
        source_url="https://www.youtube.com/watch?v=nar_mock",
        title="Dramatic Film Trailer",
        duration_ms=60000,
        thumbnail_url="https://example.com/thumb.jpg",
        status=VideoStatus.CONTENT_ANALYZED,
    )

    transcript = Transcript(
        video_id=video_id,
        status=TranscriptionStatus.TRANSCRIBED,
        language="en",
        method=TranscriptionMethod.CAPTIONS,
        segments=[
            TranscriptSegment(
                segment_id="seg_01",
                start_ms=1000,
                end_ms=4000,
                text="What the fuck are you doing here?",
            ),
            TranscriptSegment(
                segment_id="seg_02",
                start_ms=15000,
                end_ms=20000,
                text="I forgive you Maya.",
            ),
        ],
    )

    scenes = [
        # Scene 1: Heated Argument with profanity (ADAPT -> HIGH freedom)
        Scene(
            scene_id="scene_001",
            video_id=video_id,
            start_ms=0,
            end_ms=10000,
            summary="Alex confronts Maya at her apartment",
            characters=[Character(name="Alex"), Character(name="Maya")],
            location="Apartment",
            actions=["shouting", "barging in"],
            dialogue_segment_ids=["seg_01"],
            transcript="What the fuck are you doing here?",
            emotional_tone="angry",
            visual_description="Alex bursts through the door angrily pointing at Maya.",
        ),
        # Scene 2: Reconciling kiss (ADAPT -> MEDIUM freedom)
        Scene(
            scene_id="scene_002",
            video_id=video_id,
            start_ms=12000,
            end_ms=25000,
            summary="Maya and Alex reconcile after the argument and kiss",
            characters=[Character(name="Alex"), Character(name="Maya")],
            location="Apartment living room",
            actions=["embracing", "kissing"],
            dialogue_segment_ids=["seg_02"],
            transcript="I forgive you Maya.",
            emotional_tone="romantic reconciliation",
            visual_description="Maya embraces Alex and they share a tender kiss.",
        ),
        # Scene 3: Clean Scene (ALLOW -> Should NOT be analyzed by NarrativeAgent)
        Scene(
            scene_id="scene_003",
            video_id=video_id,
            start_ms=26000,
            end_ms=40000,
            summary="Morning coffee together",
            characters=[Character(name="Alex"), Character(name="Maya")],
            location="Kitchen",
            actions=["drinking coffee"],
            dialogue_segment_ids=[],
            transcript="Good morning.",
            emotional_tone="peaceful",
            visual_description="Alex pours coffee for Maya in the morning sunlight.",
        ),
        # Scene 4: Sacred tribal temple ritual (HUMAN_REVIEW)
        Scene(
            scene_id="scene_004",
            video_id=video_id,
            start_ms=42000,
            end_ms=58000,
            summary="Traditional elder chanting ritual at sacred altar",
            characters=[Character(name="Elder")],
            location="Ancient Shrine",
            actions=["chanting", "lighting incense"],
            dialogue_segment_ids=[],
            transcript="[Ancient chants]",
            emotional_tone="reverent",
            visual_description="Elder lights sacred incense before an ancient altar.",
        ),
    ]

    detections = [
        # Det 1 on Scene 1: Profanity (ADAPT)
        ContentDetection(
            video_id=video_id,
            detection_id="det_001",
            scene_id="scene_001",
            category=ContentCategory.LANGUAGE,
            subtype="profanity",
            start_ms=1200,
            end_ms=1600,
            severity=ContentSeverity.HIGH,
            policy_action=PolicyAction.ADAPT,
            description="Strong profanity in confrontation.",
            reason="Exceeds Family profile language tolerance.",
            confidence=0.98,
            requires_action=True,
            audience_profile_id="FAMILY",
        ),
        # Det 2 on Scene 2: Intimacy kiss (ADAPT)
        ContentDetection(
            video_id=video_id,
            detection_id="det_002",
            scene_id="scene_002",
            category=ContentCategory.INTIMACY,
            subtype="romantic_kiss",
            start_ms=18000,
            end_ms=24000,
            severity=ContentSeverity.MEDIUM,
            policy_action=PolicyAction.ADAPT,
            description="Intimate romantic kiss confirming reconciliation.",
            reason="Policy requires adaptation for young audience.",
            confidence=0.95,
            requires_action=True,
            audience_profile_id="FAMILY",
        ),
        # Det 3 on Scene 3: Handshake (ALLOW -> should be skipped)
        ContentDetection(
            video_id=video_id,
            detection_id="det_003",
            scene_id="scene_003",
            category=ContentCategory.INTIMACY,
            subtype="affection",
            start_ms=30000,
            end_ms=32000,
            severity=ContentSeverity.LOW,
            policy_action=PolicyAction.ALLOW,
            description="Harmless friendly interaction.",
            reason="Affection is permitted.",
            confidence=0.99,
            requires_action=False,
            audience_profile_id="FAMILY",
        ),
        # Det 4 on Scene 4: Sacred ritual (HUMAN_REVIEW)
        ContentDetection(
            video_id=video_id,
            detection_id="det_004",
            scene_id="scene_004",
            category=ContentCategory.CULTURAL_SENSITIVITY,
            subtype="religious_ritual",
            start_ms=45000,
            end_ms=55000,
            severity=ContentSeverity.MEDIUM,
            policy_action=PolicyAction.HUMAN_REVIEW,
            description="Sacred cultural incense ritual.",
            reason="Cultural sensitivity requires human editorial discretion.",
            confidence=0.92,
            requires_action=True,
            audience_profile_id="FAMILY",
        ),
    ]

    return {
        "video_repo": video_repo,
        "transcript_repo": transcript_repo,
        "scene_repo": scene_repo,
        "profile_repo": profile_repo,
        "detection_repo": detection_repo,
        "narrative_repo": narrative_repo,
        "ch_repo": mock_ch_repo,
        "video": video,
        "transcript": transcript,
        "scenes": scenes,
        "detections": detections,
    }


@pytest.mark.asyncio
async def test_narrative_understanding_agent_execution(narrative_agent_env):
    env = narrative_agent_env
    await env["video_repo"].save(env["video"])
    await env["transcript_repo"].save(env["transcript"])
    await env["scene_repo"].save_scenes(env["video"].video_id, env["scenes"])
    await env["detection_repo"].save_detections(env["video"].video_id, env["detections"])

    mock_gemini = MagicMock()

    async def fake_gemini_analysis(
        video_id,
        scene_id,
        detection_category,
        detection_subtype,
        detection_description,
        policy_action,
        scene_summary,
        visual_description,
        transcript_text,
        emotional_tone,
        character_names,
        previous_scenes_context=None,
        next_scenes_context=None,
        character_history_context=None,
    ):
        if scene_id == "scene_001":
            return NarrativeAnalysisPayload(
                original_event="Alex bursts in and swears at Maya angrily.",
                narrative_purpose="Establish high emotional tension and Alex's feeling of betrayal.",
                emotional_intent="anger and confrontation",
                character_relationship_state_before=["Alex feels betrayed by Maya."],
                character_relationship_state_after=["Conflict is out in the open."],
                plot_information_preserved=["Alex discovers Maya's whereabouts."],
                required_story_state_after_scene=["Maya is aware of Alex's anger."],
                continuity_requirements=["Alex at apartment door", "tense atmosphere"],
                dialogue_dependencies=["Maya understands why Alex is upset."],
                next_scene_dependencies=["Scene 2 reconciliation stems directly from resolving this conflict."],
                adaptation_freedom="high",
                confidence=0.96,
            )
        elif scene_id == "scene_002":
            return NarrativeAnalysisPayload(
                original_event="Maya and Alex reconcile after their argument and kiss.",
                narrative_purpose="Confirm that the conflict is resolved and relationship is restored.",
                emotional_intent="relief and romantic reconciliation",
                character_relationship_state_before=["In conflict / arguing."],
                character_relationship_state_after=["Reconciled and together."],
                plot_information_preserved=["Argument is resolved", "They choose to remain together."],
                required_story_state_after_scene=["Next scene must treat Maya and Alex as reconciled."],
                continuity_requirements=["Same location", "no contradiction with Scene 3 morning together."],
                dialogue_dependencies=[],
                next_scene_dependencies=["Scene 3 shows them having breakfast peacefully."],
                adaptation_freedom="medium",
                confidence=0.94,
            )
        elif scene_id == "scene_004":
            return NarrativeAnalysisPayload(
                original_event="Elder performs sacred incense ritual at ancient altar.",
                narrative_purpose="Establish spiritual reverence and blessing for upcoming journey.",
                emotional_intent="solemn reverence",
                character_relationship_state_before=[],
                character_relationship_state_after=["Journey is spiritually blessed."],
                plot_information_preserved=["The ritual was performed according to tradition."],
                required_story_state_after_scene=["Community believes the blessing is active."],
                continuity_requirements=["Altar intact", "incense smoke"],
                dialogue_dependencies=[],
                next_scene_dependencies=["Upcoming challenges reference the ancestor blessing."],
                adaptation_freedom="low",
                confidence=0.92,
                cultural_sensitivity_context="Sacred religious ceremony depicted. SafeCut must not autonomously remove or alter.",
            )
        raise ValueError(f"Unexpected scene_id {scene_id}")

    mock_gemini.analyze_narrative = AsyncMock(side_effect=fake_gemini_analysis)

    agent = NarrativeUnderstandingAgent(
        video_repository=env["video_repo"],
        scene_repository=env["scene_repo"],
        transcript_repository=env["transcript_repo"],
        audience_profile_repository=env["profile_repo"],
        content_detection_repository=env["detection_repo"],
        narrative_analysis_repository=env["narrative_repo"],
        clickhouse_narrative_repository=env["ch_repo"],
        narrative_service=mock_gemini,
    )

    context = AgentContext(
        video_id="vid_nar_test",
        metadata={"audience_profile_id": "FAMILY", "force": False},
    )

    result = await agent.run(context)
    assert result.success is True
    # 3 detections processed: det_001 (ADAPT), det_002 (ADAPT), det_004 (HUMAN_REVIEW). det_003 (ALLOW) was skipped!
    assert result.data["detections_processed"] == 3
    assert result.data["analyses_created"] == 3

    # Check saved analyses in Firestore repo
    saved_analyses = await env["narrative_repo"].get_analyses("vid_nar_test")
    assert len(saved_analyses) == 3

    # Check Scene 1 analysis (Profanity -> HIGH freedom)
    sc1_analysis = next(a for a in saved_analyses if a.scene_id == "scene_001")
    assert sc1_analysis.adaptation_freedom == AdaptationFreedom.HIGH
    assert sc1_analysis.narrative_purpose == "Establish high emotional tension and Alex's feeling of betrayal."

    # Check Scene 2 analysis (Reconciliation Kiss -> MEDIUM freedom)
    sc2_analysis = next(a for a in saved_analyses if a.scene_id == "scene_002")
    assert sc2_analysis.adaptation_freedom == AdaptationFreedom.MEDIUM
    assert sc2_analysis.character_relationship_state_after == ["Reconciled and together."]

    # Check Scene 4 analysis (Cultural -> HUMAN_REVIEW context present)
    sc4_analysis = next(a for a in saved_analyses if a.scene_id == "scene_004")
    assert sc4_analysis.adaptation_freedom == AdaptationFreedom.LOW
    assert "Sacred religious ceremony" in sc4_analysis.cultural_sensitivity_context

    # Verify ClickHouse index insertion was called
    env["ch_repo"].insert_analyses.assert_called_once()

    # Verify video status was updated to NARRATIVE_ANALYZED
    vid_rec = await env["video_repo"].get_by_id("vid_nar_test")
    assert vid_rec.status == VideoStatus.NARRATIVE_ANALYZED

    # Test Caching: re-running without force=True must not call Gemini again
    mock_gemini.analyze_narrative.reset_mock()
    cached_res = await agent.run(context)
    assert cached_res.success is True
    mock_gemini.analyze_narrative.assert_not_called()

    # Test Re-run with force=True: must re-invoke Gemini for all 3 detections
    context_force = AgentContext(
        video_id="vid_nar_test",
        metadata={"audience_profile_id": "FAMILY", "force": True},
    )
    forced_res = await agent.run(context_force)
    assert forced_res.success is True
    assert mock_gemini.analyze_narrative.call_count == 3


@pytest.mark.asyncio
async def test_narrative_agent_zero_adaptations(narrative_agent_env):
    """Verifies behavior when video only has ALLOW detections (no adaptations needed)."""
    env = narrative_agent_env
    video_id = "vid_clean"
    video = VideoRecord(
        video_id=video_id,
        external_id="clean_ext",
        source=VideoSource.YOUTUBE,
        source_url="https://www.youtube.com/watch?v=clean",
        title="Clean Video",
        duration_ms=10000,
        thumbnail_url="https://example.com/thumb.jpg",
        status=VideoStatus.CONTENT_ANALYZED,
    )
    await env["video_repo"].save(video)
    await env["scene_repo"].save_scenes(video_id, env["scenes"][:1])
    from app.services.audience_profile_service import BUILTIN_PROFILES
    for p in BUILTIN_PROFILES.values():
        await env["profile_repo"].save_profile(p)

    clean_detection = ContentDetection(
        video_id=video_id,
        detection_id="det_clean",
        scene_id="scene_001",
        category=ContentCategory.LANGUAGE,
        subtype="clean_speech",
        start_ms=0,
        end_ms=5000,
        severity=ContentSeverity.LOW,
        policy_action=PolicyAction.ALLOW,
        description="Clean content",
        reason="No sensitivity found.",
        confidence=0.99,
        requires_action=False,
        audience_profile_id="FAMILY",
    )
    await env["detection_repo"].save_detections(video_id, [clean_detection])

    mock_gemini = MagicMock()
    mock_gemini.analyze_narrative = AsyncMock()

    agent = NarrativeUnderstandingAgent(
        video_repository=env["video_repo"],
        scene_repository=env["scene_repo"],
        transcript_repository=env["transcript_repo"],
        audience_profile_repository=env["profile_repo"],
        content_detection_repository=env["detection_repo"],
        narrative_analysis_repository=env["narrative_repo"],
        clickhouse_narrative_repository=env["ch_repo"],
        narrative_service=mock_gemini,
    )

    context = AgentContext(video_id=video_id)
    res = await agent.run(context)
    assert res.success is True
    assert res.data["detections_processed"] == 0
    assert res.data["analyses_created"] == 0
    mock_gemini.analyze_narrative.assert_not_called()


@pytest.mark.asyncio
async def test_narrative_agent_clickhouse_failure_resilience(narrative_agent_env):
    """Verifies that if ClickHouse analytical indexing fails, Firestore data remains intact."""
    env = narrative_agent_env
    await env["video_repo"].save(env["video"])
    await env["transcript_repo"].save(env["transcript"])
    await env["scene_repo"].save_scenes(env["video"].video_id, env["scenes"][:1])
    await env["detection_repo"].save_detections(env["video"].video_id, env["detections"][:1])
    from app.services.audience_profile_service import BUILTIN_PROFILES
    for p in BUILTIN_PROFILES.values():
        await env["profile_repo"].save_profile(p)

    mock_gemini = MagicMock()
    mock_gemini.analyze_narrative = AsyncMock(
        return_value=NarrativeAnalysisPayload(
            original_event="Alex swears.",
            narrative_purpose="Anger display.",
            emotional_intent="frustration",
            character_relationship_state_before=[],
            character_relationship_state_after=[],
            plot_information_preserved=["Alex arrived."],
            required_story_state_after_scene=["Alex is present."],
            continuity_requirements=[],
            dialogue_dependencies=[],
            next_scene_dependencies=[],
            adaptation_freedom="high",
            confidence=0.95,
        )
    )

    # Simulate ClickHouse database connection failure
    mock_ch_failing = AsyncMock()
    mock_ch_failing.insert_analyses.side_effect = Exception("ClickHouse connection reset by peer")

    agent = NarrativeUnderstandingAgent(
        video_repository=env["video_repo"],
        scene_repository=env["scene_repo"],
        transcript_repository=env["transcript_repo"],
        audience_profile_repository=env["profile_repo"],
        content_detection_repository=env["detection_repo"],
        narrative_analysis_repository=env["narrative_repo"],
        clickhouse_narrative_repository=mock_ch_failing,
        narrative_service=mock_gemini,
    )

    context = AgentContext(video_id=env["video"].video_id)
    res = await agent.run(context)
    assert res.success is True
    assert res.data["analyses_created"] == 1

    # Verify Firestore still has the analysis
    saved = await env["narrative_repo"].get_analyses(env["video"].video_id)
    assert len(saved) == 1
    assert saved[0].original_event == "Alex swears."
