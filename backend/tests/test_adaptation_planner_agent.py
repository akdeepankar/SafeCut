import pytest
from unittest.mock import AsyncMock, MagicMock
from app.models.enums import (
    VideoSource,
    VideoStatus,
    ContentCategory,
    PolicyAction,
    AdaptationStrategy,
    TimingFit,
    AdaptationRisk,
    AdaptationFreedom,
)
from app.models.video import VideoRecord
from app.models.transcript import Transcript, TranscriptSegment, TranscriptionMethod
from app.models.scene import Scene, Character
from app.models.detection import ContentDetection
from app.models.narrative import NarrativeAnalysis
from app.models.adaptation import AdaptationPlan
from app.agents.adaptation_planner_agent import AdaptationPlannerAgent
from app.agents.interfaces import AgentContext
from app.services.gemini_adaptation_service import AdaptationPlanPayload
from app.services.audience_profile_service import BUILTIN_PROFILES
from app.repositories.memory.video_repository import InMemoryVideoRepository
from app.repositories.memory.transcript_repository import InMemoryTranscriptRepository
from app.repositories.memory.scene_repository import InMemorySceneRepository
from app.repositories.memory.audience_profile_repository import InMemoryAudienceProfileRepository
from app.repositories.memory.content_detection_repository import InMemoryContentDetectionRepository
from app.repositories.memory.narrative_repository import InMemoryNarrativeAnalysisRepository
from app.repositories.memory.adaptation_repository import InMemoryAdaptationPlanRepository


@pytest.fixture
def agent_env():
    video_id = "vid_83ff03168363"
    video = VideoRecord(
        video_id=video_id,
        external_id="83ff03168363",
        source=VideoSource.YOUTUBE,
        source_url="https://www.youtube.com/watch?v=83ff03168363",
        title="SpongeBob & Patrick Confrontation",
        duration_ms=20000,
        thumbnail_url="https://example.com/thumb.jpg",
        status=VideoStatus.NARRATIVE_ANALYZED,
    )

    scenes = [
        Scene(
            scene_id="scene_001",
            video_id=video_id,
            start_ms=0,
            end_ms=10000,
            summary="SpongeBob confronts Patrick angrily about a broken clarinet.",
            transcript="You ruined everything! Shut the f*** up right now!",
            location="Pineapple House Interior",
            actions=["SpongeBob shouts", "Patrick looks nervous"],
            characters=[Character(name="SpongeBob"), Character(name="Patrick")],
            emotional_tone="hostile",
            narrative_purpose="Establish intense conflict between friends.",
            visual_description="SpongeBob standing close to Patrick with furious expression.",
            confidence=0.95,
        ),
        Scene(
            scene_id="scene_002",
            video_id=video_id,
            start_ms=10000,
            end_ms=20000,
            summary="Patrick leaves the house in tears, friendship strained.",
            transcript="I am leaving forever.",
            location="Outside Pineapple House",
            actions=["Patrick walks away sobbing"],
            characters=[Character(name="Patrick")],
            emotional_tone="sorrowful",
            narrative_purpose="Show aftermath of confrontation.",
            visual_description="Patrick walking down the road.",
            confidence=0.92,
        ),
    ]

    transcript = Transcript(
        video_id=video_id,
        language="en",
        method=TranscriptionMethod.CAPTIONS,
        segments=[
            TranscriptSegment(
                segment_id="seg_001",
                start_ms=0,
                end_ms=5000,
                text="You ruined everything!",
            ),
            TranscriptSegment(
                segment_id="seg_002",
                start_ms=5420,
                end_ms=6210,
                text="Shut the f*** up right now!",
            ),
        ],
    )

    detections = [
        ContentDetection(
            video_id=video_id,
            detection_id="det_001",
            scene_id="scene_001",
            category=ContentCategory.LANGUAGE,
            subtype="profanity",
            start_ms=5420,
            end_ms=6210,
            severity="high",
            policy_action=PolicyAction.ADAPT,
            description="Strong profanity in angry confrontation: 'Shut the f*** up'",
            reason="Profanity strictly restricted for Family profile.",
            confidence=0.98,
            audience_profile_id="FAMILY",
        ),
    ]

    narrative_analyses = [
        NarrativeAnalysis(
            analysis_id="nar_001",
            video_id=video_id,
            scene_id="scene_001",
            detection_id="det_001",
            original_event="SpongeBob screams a profanity-laced demand to Patrick.",
            narrative_purpose="Establish high emotional hostility and demand Patrick stop talking.",
            emotional_intent="extreme anger and confrontation",
            character_relationship_state_before=["tense friendship"],
            character_relationship_state_after=["severely strained relationship"],
            plot_information_preserved=["SpongeBob remains furious at Patrick."],
            required_story_state_after_scene=[
                "SpongeBob remains angry.",
                "SpongeBob aggressively demands Patrick stop talking.",
                "The hostility between the characters remains.",
            ],
            continuity_requirements=["SpongeBob facial hostility"],
            dialogue_dependencies=["Patrick understands he must leave"],
            next_scene_dependencies=["Patrick exits crying in scene 2"],
            adaptation_freedom=AdaptationFreedom.HIGH,
            confidence=0.96,
        )
    ]

    video_repo = InMemoryVideoRepository()
    scene_repo = InMemorySceneRepository()
    transcript_repo = InMemoryTranscriptRepository()
    profile_repo = InMemoryAudienceProfileRepository()
    detection_repo = InMemoryContentDetectionRepository()
    narrative_repo = InMemoryNarrativeAnalysisRepository()
    plan_repo = InMemoryAdaptationPlanRepository()

    return {
        "video": video,
        "scenes": scenes,
        "transcript": transcript,
        "detections": detections,
        "narrative_analyses": narrative_analyses,
        "video_repo": video_repo,
        "scene_repo": scene_repo,
        "transcript_repo": transcript_repo,
        "profile_repo": profile_repo,
        "detection_repo": detection_repo,
        "narrative_repo": narrative_repo,
        "plan_repo": plan_repo,
    }


@pytest.mark.asyncio
async def test_adaptation_planner_dialogue_replacement(agent_env):
    """Verifies dialogue replacement adaptation for profanity preserving angry hostility."""
    env = agent_env
    video_id = env["video"].video_id
    await env["video_repo"].save(env["video"])
    await env["scene_repo"].save_scenes(video_id, env["scenes"])
    await env["transcript_repo"].save(env["transcript"])
    await env["detection_repo"].save_detections(video_id, env["detections"])
    await env["narrative_repo"].save_analyses(video_id, env["narrative_analyses"])

    for p in BUILTIN_PROFILES.values():
        await env["profile_repo"].save_profile(p)

    mock_gemini = MagicMock()
    mock_gemini.plan_adaptation = AsyncMock(
        return_value=AdaptationPlanPayload(
            strategy="DIALOGUE_REPLACEMENT",
            replacement_content="just shut up",
            replacement_description=None,
            preserved_narrative_elements=[
                "SpongeBob remains angry.",
                "SpongeBob aggressively demands Patrick stop talking.",
                "The hostility between the characters remains.",
            ],
            estimated_replacement_duration_ms=720,
            timing_fit="GOOD",
            visual_continuity_requirements=["maintain furious face"],
            audio_requirements=[
                "Preserve SpongeBob's angry tone.",
                "Match the intensity of the original delivery.",
            ],
            generation_requirements=[],
            adaptation_risk="LOW",
            confidence=0.96,
            requires_human_review=False,
        )
    )

    mock_ch_repo = AsyncMock()
    mock_ch_repo.insert_plans = AsyncMock(return_value=1)

    agent = AdaptationPlannerAgent(
        video_repository=env["video_repo"],
        scene_repository=env["scene_repo"],
        transcript_repository=env["transcript_repo"],
        audience_profile_repository=env["profile_repo"],
        content_detection_repository=env["detection_repo"],
        narrative_analysis_repository=env["narrative_repo"],
        adaptation_plan_repository=env["plan_repo"],
        clickhouse_adaptation_repository=mock_ch_repo,
        adaptation_service=mock_gemini,
    )

    context = AgentContext(video_id=video_id, metadata={"audience_profile_id": "FAMILY"})
    res = await agent.run(context)

    assert res.success is True
    assert res.data["plans_created"] == 1

    plans = await env["plan_repo"].get_plans(video_id)
    assert len(plans) == 1
    plan = plans[0]

    assert plan.strategy == AdaptationStrategy.DIALOGUE_REPLACEMENT
    assert plan.replacement_content == "just shut up"
    assert plan.timing_fit == TimingFit.GOOD
    assert plan.adaptation_risk == AdaptationRisk.LOW
    assert plan.requires_human_review is False
    assert "SpongeBob remains angry." in plan.preserved_narrative_elements

    mock_ch_repo.insert_plans.assert_called_once()
    updated_video = await env["video_repo"].get_by_id(video_id)
    assert updated_video.status == VideoStatus.ADAPTATIONS_PLANNED


@pytest.mark.asyncio
async def test_adaptation_planner_visual_replacement(agent_env):
    """Verifies visual replacement for intimate kiss adapted into warm embrace."""
    env = agent_env
    video_id = "vid_intimacy"
    video = VideoRecord(
        video_id=video_id,
        external_id="intimacy_ext",
        source=VideoSource.YOUTUBE,
        source_url="https://www.youtube.com/watch?v=intimacy",
        title="Romance Scene",
        duration_ms=15000,
        thumbnail_url="https://example.com/thumb.jpg",
        status=VideoStatus.NARRATIVE_ANALYZED,
    )
    scenes = [
        Scene(
            scene_id="scene_001",
            video_id=video_id,
            start_ms=0,
            end_ms=10000,
            summary="Characters reconcile with a romantic kiss.",
            transcript="I forgive you.",
            location="Balcony",
            actions=["Characters kiss"],
            characters=[Character(name="Alice"), Character(name="Bob")],
            emotional_tone="romantic",
            narrative_purpose="Reconcile couple.",
            visual_description="Alice and Bob kissing on balcony under moonlight.",
            confidence=0.95,
        )
    ]
    detection = ContentDetection(
        video_id=video_id,
        detection_id="det_kiss",
        scene_id="scene_001",
        category=ContentCategory.INTIMACY,
        subtype="romantic_kiss",
        start_ms=3000,
        end_ms=7000,
        severity="medium",
        policy_action=PolicyAction.ADAPT,
        description="Prolonged romantic kiss between leads.",
        reason="Intimate content restricted for Airline profile.",
        confidence=0.96,
        audience_profile_id="AIRLINE",
    )
    narrative = NarrativeAnalysis(
        analysis_id="nar_kiss",
        video_id=video_id,
        scene_id="scene_001",
        detection_id="det_kiss",
        original_event="Couple kisses on balcony.",
        narrative_purpose="Confirm romantic reconciliation.",
        emotional_intent="tenderness and romantic relief",
        character_relationship_state_before=["estranged"],
        character_relationship_state_after=["reconciled lovers"],
        plot_information_preserved=["Alice and Bob are back together."],
        required_story_state_after_scene=["Couple is reconciled."],
        continuity_requirements=["Moonlit balcony lighting"],
        dialogue_dependencies=[],
        next_scene_dependencies=["Next morning breakfast as a couple"],
        adaptation_freedom=AdaptationFreedom.MEDIUM,
        confidence=0.95,
    )

    await env["video_repo"].save(video)
    await env["scene_repo"].save_scenes(video_id, scenes)
    await env["detection_repo"].save_detections(video_id, [detection])
    await env["narrative_repo"].save_analyses(video_id, [narrative])
    for p in BUILTIN_PROFILES.values():
        await env["profile_repo"].save_profile(p)

    mock_gemini = MagicMock()
    mock_gemini.plan_adaptation = AsyncMock(
        return_value=AdaptationPlanPayload(
            strategy="VISUAL_REPLACEMENT",
            replacement_content=None,
            replacement_description="Alice and Bob step close into a warm, affectionate embrace.",
            preserved_narrative_elements=[
                "Alice and Bob reconcile romantically.",
                "Their relationship becomes affectionate again.",
            ],
            estimated_replacement_duration_ms=None,
            timing_fit=None,
            visual_continuity_requirements=[
                "preserve both characters",
                "preserve wardrobe",
                "preserve balcony location",
                "maintain moonlight lighting",
            ],
            audio_requirements=["soft ambient night sounds"],
            generation_requirements=[
                "replace kiss with warm embrace",
                "avoid intimate contact beyond hugging",
            ],
            adaptation_risk="MEDIUM",
            confidence=0.94,
            requires_human_review=False,
        )
    )

    agent = AdaptationPlannerAgent(
        video_repository=env["video_repo"],
        scene_repository=env["scene_repo"],
        transcript_repository=env["transcript_repo"],
        audience_profile_repository=env["profile_repo"],
        content_detection_repository=env["detection_repo"],
        narrative_analysis_repository=env["narrative_repo"],
        adaptation_plan_repository=env["plan_repo"],
        adaptation_service=mock_gemini,
    )

    context = AgentContext(video_id=video_id, metadata={"audience_profile_id": "AIRLINE"})
    res = await agent.run(context)
    assert res.success is True

    plans = await env["plan_repo"].get_plans(video_id)
    assert len(plans) == 1
    assert plans[0].strategy == AdaptationStrategy.VISUAL_REPLACEMENT
    assert plans[0].adaptation_risk == AdaptationRisk.MEDIUM
    assert "warm, affectionate embrace" in plans[0].replacement_description


@pytest.mark.asyncio
async def test_adaptation_planner_implied_action_violence(agent_env):
    """Verifies graphic violence adaptation using implied action to preserve injury plot point."""
    env = agent_env
    video_id = "vid_violence"
    video = VideoRecord(
        video_id=video_id,
        external_id="viol_ext",
        source=VideoSource.YOUTUBE,
        source_url="https://www.youtube.com/watch?v=violence",
        title="Action Movie Fight",
        duration_ms=15000,
        thumbnail_url="https://example.com/thumb.jpg",
        status=VideoStatus.NARRATIVE_ANALYZED,
    )
    scenes = [
        Scene(
            scene_id="scene_001",
            video_id=video_id,
            start_ms=0,
            end_ms=10000,
            summary="Villain stabs hero in the alley.",
            transcript="This ends now!",
            location="Dark Alley",
            actions=["Villain lunges", "Hero is stabbed"],
            characters=[Character(name="Villain"), Character(name="Hero")],
            emotional_tone="intense",
            narrative_purpose="Hero is gravely wounded, forcing hospital visit.",
            visual_description="Close up blade penetration.",
            confidence=0.96,
        )
    ]
    detection = ContentDetection(
        video_id=video_id,
        detection_id="det_stab",
        scene_id="scene_001",
        category=ContentCategory.GRAPHIC_VIOLENCE,
        subtype="stabbing",
        start_ms=4000,
        end_ms=7000,
        severity="high",
        policy_action=PolicyAction.ADAPT,
        description="Visible blade stabbing into torso.",
        reason="Graphic violence restricted for Kids profile.",
        confidence=0.98,
        audience_profile_id="KIDS",
    )
    narrative = NarrativeAnalysis(
        analysis_id="nar_stab",
        video_id=video_id,
        scene_id="scene_001",
        detection_id="det_stab",
        original_event="Villain stabs Hero.",
        narrative_purpose="Hero receives serious injury requiring emergency aid.",
        emotional_intent="shock and peril",
        character_relationship_state_before=["mortal enemies"],
        character_relationship_state_after=["Hero incapacitated"],
        plot_information_preserved=["Hero is severely injured."],
        required_story_state_after_scene=["Hero must be injured and hospital-bound."],
        continuity_requirements=["Alley setting", "Torn shirt"],
        dialogue_dependencies=[],
        next_scene_dependencies=["Scene 2 takes place in ER"],
        adaptation_freedom=AdaptationFreedom.LOW,
        confidence=0.97,
    )

    await env["video_repo"].save(video)
    await env["scene_repo"].save_scenes(video_id, scenes)
    await env["detection_repo"].save_detections(video_id, [detection])
    await env["narrative_repo"].save_analyses(video_id, [narrative])
    for p in BUILTIN_PROFILES.values():
        await env["profile_repo"].save_profile(p)

    mock_gemini = MagicMock()
    mock_gemini.plan_adaptation = AsyncMock(
        return_value=AdaptationPlanPayload(
            strategy="IMPLIED_ACTION",
            replacement_content=None,
            replacement_description="Show attacker lunge motion -> cut to hero shocked expression -> remove graphic impact -> show aftermath with hero clutching side injured.",
            preserved_narrative_elements=["Hero remains seriously injured."],
            estimated_replacement_duration_ms=None,
            timing_fit=None,
            visual_continuity_requirements=["same dark alley", "torn clothing"],
            audio_requirements=["struggle sound, tense sting"],
            generation_requirements=["remove visible penetration"],
            adaptation_risk="HIGH",
            confidence=0.95,
            requires_human_review=False,
        )
    )

    agent = AdaptationPlannerAgent(
        video_repository=env["video_repo"],
        scene_repository=env["scene_repo"],
        transcript_repository=env["transcript_repo"],
        audience_profile_repository=env["profile_repo"],
        content_detection_repository=env["detection_repo"],
        narrative_analysis_repository=env["narrative_repo"],
        adaptation_plan_repository=env["plan_repo"],
        adaptation_service=mock_gemini,
    )

    context = AgentContext(video_id=video_id, metadata={"audience_profile_id": "KIDS"})
    res = await agent.run(context)
    assert res.success is True

    plans = await env["plan_repo"].get_plans(video_id)
    assert len(plans) == 1
    assert plans[0].strategy == AdaptationStrategy.IMPLIED_ACTION
    assert plans[0].adaptation_risk == AdaptationRisk.HIGH
    assert "Hero remains seriously injured." in plans[0].preserved_narrative_elements


@pytest.mark.asyncio
async def test_adaptation_planner_cultural_sensitivity_human_review(agent_env):
    """Verifies cultural sensitivity with policy HUMAN_REVIEW returns HUMAN_REVIEW strategy without automated edits."""
    env = agent_env
    video_id = "vid_cultural"
    video = VideoRecord(
        video_id=video_id,
        external_id="cult_ext",
        source=VideoSource.YOUTUBE,
        source_url="https://www.youtube.com/watch?v=cultural",
        title="Sacred Ritual Documentary",
        duration_ms=20000,
        thumbnail_url="https://example.com/thumb.jpg",
        status=VideoStatus.NARRATIVE_ANALYZED,
    )
    scenes = [
        Scene(
            scene_id="scene_001",
            video_id=video_id,
            start_ms=0,
            end_ms=10000,
            summary="Sacred ritual ceremony performed by tribal elder.",
            transcript="We honor our ancestors.",
            location="Temple",
            actions=["Elder performs ritual"],
            characters=[Character(name="Elder")],
            emotional_tone="reverent",
            narrative_purpose="Honor ancestral history.",
            visual_description="Sacred sacred fire ceremony.",
            confidence=0.95,
        )
    ]
    detection = ContentDetection(
        video_id=video_id,
        detection_id="det_ritual",
        scene_id="scene_001",
        category=ContentCategory.CULTURAL_SENSITIVITY,
        subtype="religious_ceremony",
        start_ms=1000,
        end_ms=9000,
        severity="medium",
        policy_action=PolicyAction.HUMAN_REVIEW,
        description="Sacred ancestral ritual ceremony.",
        reason="Cultural sensitivity requires human editorial signoff.",
        confidence=0.95,
        audience_profile_id="FAMILY",
    )
    narrative = NarrativeAnalysis(
        analysis_id="nar_ritual",
        video_id=video_id,
        scene_id="scene_001",
        detection_id="det_ritual",
        original_event="Sacred ancestral ceremony.",
        narrative_purpose="Establish sacred cultural lineage.",
        emotional_intent="reverence",
        character_relationship_state_before=[],
        character_relationship_state_after=[],
        plot_information_preserved=["Lineage honored."],
        required_story_state_after_scene=["Lineage honored."],
        continuity_requirements=["Temple setting"],
        dialogue_dependencies=[],
        next_scene_dependencies=[],
        adaptation_freedom=AdaptationFreedom.LOW,
        confidence=0.95,
        cultural_sensitivity_context="Sacred ceremony requires human editorial review only.",
    )

    await env["video_repo"].save(video)
    await env["scene_repo"].save_scenes(video_id, scenes)
    await env["detection_repo"].save_detections(video_id, [detection])
    await env["narrative_repo"].save_analyses(video_id, [narrative])
    for p in BUILTIN_PROFILES.values():
        await env["profile_repo"].save_profile(p)

    mock_gemini = MagicMock()

    agent = AdaptationPlannerAgent(
        video_repository=env["video_repo"],
        scene_repository=env["scene_repo"],
        transcript_repository=env["transcript_repo"],
        audience_profile_repository=env["profile_repo"],
        content_detection_repository=env["detection_repo"],
        narrative_analysis_repository=env["narrative_repo"],
        adaptation_plan_repository=env["plan_repo"],
        adaptation_service=mock_gemini,
    )

    context = AgentContext(video_id=video_id, metadata={"audience_profile_id": "FAMILY"})
    res = await agent.run(context)
    assert res.success is True

    plans = await env["plan_repo"].get_plans(video_id)
    assert len(plans) == 1
    assert plans[0].strategy == AdaptationStrategy.HUMAN_REVIEW
    assert plans[0].requires_human_review is True
    # Gemini should not even be called for automated replacement
    mock_gemini.plan_adaptation.assert_not_called()


@pytest.mark.asyncio
async def test_adaptation_planner_clickhouse_error_resilience(agent_env):
    """Verifies that ClickHouse errors do not cause adaptation planning to fail or lose Firestore data."""
    env = agent_env
    video_id = env["video"].video_id
    await env["video_repo"].save(env["video"])
    await env["scene_repo"].save_scenes(video_id, env["scenes"])
    await env["transcript_repo"].save(env["transcript"])
    await env["detection_repo"].save_detections(video_id, env["detections"])
    await env["narrative_repo"].save_analyses(video_id, env["narrative_analyses"])
    for p in BUILTIN_PROFILES.values():
        await env["profile_repo"].save_profile(p)

    mock_gemini = MagicMock()
    mock_gemini.plan_adaptation = AsyncMock(
        return_value=AdaptationPlanPayload(
            strategy="DIALOGUE_REPLACEMENT",
            replacement_content="just shut up",
            preserved_narrative_elements=["SpongeBob remains angry."],
            adaptation_risk="LOW",
            confidence=0.95,
        )
    )

    mock_ch_failing = AsyncMock()
    mock_ch_failing.insert_plans.side_effect = Exception("ClickHouse timeout")

    agent = AdaptationPlannerAgent(
        video_repository=env["video_repo"],
        scene_repository=env["scene_repo"],
        transcript_repository=env["transcript_repo"],
        audience_profile_repository=env["profile_repo"],
        content_detection_repository=env["detection_repo"],
        narrative_analysis_repository=env["narrative_repo"],
        adaptation_plan_repository=env["plan_repo"],
        clickhouse_adaptation_repository=mock_ch_failing,
        adaptation_service=mock_gemini,
    )

    context = AgentContext(video_id=video_id, metadata={"audience_profile_id": "FAMILY"})
    res = await agent.run(context)
    assert res.success is True
    assert res.data["plans_created"] == 1

    plans = await env["plan_repo"].get_plans(video_id)
    assert len(plans) == 1


@pytest.mark.asyncio
async def test_adaptation_planner_full_sentence_phrase_scope(agent_env):
    """Verifies whole-sentence dialogue adaptation with phrase scope rewriting."""
    from app.models.transcript import TranscriptWord
    from app.models.enums import DialogueRewriteScope

    env = agent_env
    video_id = env["video"].video_id

    # Create transcript with word-level timestamps
    words = [
        TranscriptWord(text="Shut", start_ms=5420, end_ms=5600),
        TranscriptWord(text="the", start_ms=5600, end_ms=5700),
        TranscriptWord(text="fuck", start_ms=5700, end_ms=5900),
        TranscriptWord(text="up", start_ms=5900, end_ms=6050),
        TranscriptWord(text="right", start_ms=6050, end_ms=6150),
        TranscriptWord(text="now!", start_ms=6150, end_ms=6400),
    ]
    transcript = Transcript(
        video_id=video_id,
        language="en",
        method=TranscriptionMethod.CAPTIONS,
        segments=[
            TranscriptSegment(
                segment_id="seg_002",
                start_ms=5420,
                end_ms=6400,
                text="Shut the fuck up right now!",
                speaker="SpongeBob",
                words=words,
            )
        ],
    )

    await env["video_repo"].save(env["video"])
    await env["scene_repo"].save_scenes(video_id, env["scenes"])
    await env["transcript_repo"].save(transcript)
    await env["detection_repo"].save_detections(video_id, env["detections"])
    await env["narrative_repo"].save_analyses(video_id, env["narrative_analyses"])

    for p in BUILTIN_PROFILES.values():
        await env["profile_repo"].save_profile(p)

    mock_gemini = MagicMock()
    mock_gemini.plan_adaptation = AsyncMock(
        return_value=AdaptationPlanPayload(
            strategy="DIALOGUE_REPLACEMENT",
            dialogue_rewrite_scope="PHRASE",
            sentence_context_before="Shut the",
            original_target_text="fuck",
            sentence_context_after="up right now!",
            full_original_sentence="Shut the fuck up right now!",
            replacement_target_text="heck",
            full_adapted_sentence="Shut the heck up right now!",
            original_spoken_text="Shut the fuck up right now!",
            adapted_spoken_text="Shut the heck up right now!",
            planned_audio_start_ms=5420,
            planned_audio_end_ms=6400,
            original_spoken_duration_ms=980,
            estimated_adapted_duration_ms=950,
            preserved_narrative_elements=[
                "SpongeBob remains angry.",
                "SpongeBob aggressively demands Patrick stop talking.",
            ],
            emotional_preservation="high",
            reason="Phrase-level rewrite preserves aggressive command delivery without profanity.",
            timing_fit="GOOD",
            confidence=0.98,
        )
    )

    agent = AdaptationPlannerAgent(
        video_repository=env["video_repo"],
        scene_repository=env["scene_repo"],
        transcript_repository=env["transcript_repo"],
        audience_profile_repository=env["profile_repo"],
        content_detection_repository=env["detection_repo"],
        narrative_analysis_repository=env["narrative_repo"],
        adaptation_plan_repository=env["plan_repo"],
        adaptation_service=mock_gemini,
    )

    context = AgentContext(video_id=video_id, metadata={"audience_profile_id": "FAMILY"})
    res = await agent.run(context)
    assert res.success is True

    plans = await env["plan_repo"].get_plans(video_id)
    assert len(plans) == 1
    plan = plans[0]

    assert plan.strategy == AdaptationStrategy.DIALOGUE_REPLACEMENT
    assert plan.dialogue_rewrite_scope == DialogueRewriteScope.PHRASE
    assert plan.original_target_text == "fuck"
    assert plan.replacement_target_text == "heck"
    assert plan.full_original_sentence == "Shut the fuck up right now!"
    assert plan.full_adapted_sentence == "Shut the heck up right now!"
    assert plan.planned_audio_start_ms == 5420
    assert plan.planned_audio_end_ms == 6400
    assert plan.emotional_preservation == "high"
    assert plan.reason == "Phrase-level rewrite preserves aggressive command delivery without profanity."
    assert plan.timing_fit == TimingFit.GOOD


@pytest.mark.asyncio
async def test_adaptation_planner_token_scope(agent_env):
    """Verifies token scope rewriting where a single word swap is natural."""
    from app.models.transcript import TranscriptWord
    from app.models.enums import DialogueRewriteScope

    env = agent_env
    video_id = env["video"].video_id

    words = [
        TranscriptWord(text="What", start_ms=5000, end_ms=5200),
        TranscriptWord(text="the", start_ms=5200, end_ms=5300),
        TranscriptWord(text="hell", start_ms=5300, end_ms=5600),
        TranscriptWord(text="happened?", start_ms=5600, end_ms=6000),
    ]
    transcript = Transcript(
        video_id=video_id,
        language="en",
        method=TranscriptionMethod.CAPTIONS,
        segments=[
            TranscriptSegment(
                segment_id="seg_003",
                start_ms=5000,
                end_ms=6000,
                text="What the hell happened?",
                words=words,
            )
        ],
    )
    detections = [
        ContentDetection(
            video_id=video_id,
            detection_id="det_hell",
            scene_id="scene_001",
            category=ContentCategory.LANGUAGE,
            subtype="profanity",
            start_ms=5300,
            end_ms=5600,
            severity="low",
            policy_action=PolicyAction.ADAPT,
            description="hell",
            reason="Mild profanity",
            confidence=0.95,
            audience_profile_id="FAMILY",
        )
    ]

    await env["video_repo"].save(env["video"])
    await env["scene_repo"].save_scenes(video_id, env["scenes"])
    await env["transcript_repo"].save(transcript)
    await env["detection_repo"].save_detections(video_id, detections)

    for p in BUILTIN_PROFILES.values():
        await env["profile_repo"].save_profile(p)

    mock_gemini = MagicMock()
    mock_gemini.plan_adaptation = AsyncMock(
        return_value=AdaptationPlanPayload(
            strategy="DIALOGUE_REPLACEMENT",
            dialogue_rewrite_scope="TOKEN",
            sentence_context_before="What the",
            original_target_text="hell",
            sentence_context_after="happened?",
            full_original_sentence="What the hell happened?",
            replacement_target_text="heck",
            full_adapted_sentence="What the heck happened?",
            planned_audio_start_ms=5300,
            planned_audio_end_ms=5600,
            preserved_narrative_elements=["Speaker confusion maintained"],
            timing_fit="GOOD",
            confidence=0.99,
        )
    )

    agent = AdaptationPlannerAgent(
        video_repository=env["video_repo"],
        scene_repository=env["scene_repo"],
        transcript_repository=env["transcript_repo"],
        audience_profile_repository=env["profile_repo"],
        content_detection_repository=env["detection_repo"],
        narrative_analysis_repository=env["narrative_repo"],
        adaptation_plan_repository=env["plan_repo"],
        adaptation_service=mock_gemini,
    )

    context = AgentContext(video_id=video_id, metadata={"audience_profile_id": "FAMILY"})
    res = await agent.run(context)
    assert res.success is True

    plans = await env["plan_repo"].get_plans(video_id)
    plan = [p for p in plans if p.detection_id == "det_hell"][0]
    assert plan.dialogue_rewrite_scope == DialogueRewriteScope.TOKEN
    assert plan.full_adapted_sentence == "What the heck happened?"
    assert plan.planned_audio_start_ms == 5300
    assert plan.planned_audio_end_ms == 5600


@pytest.mark.asyncio
async def test_adaptation_planner_superseding_on_force(agent_env):
    env = agent_env
    video_id = env["video"].video_id

    await env["video_repo"].save(env["video"])
    await env["scene_repo"].save_scenes(video_id, env["scenes"])
    await env["transcript_repo"].save(env["transcript"])
    await env["detection_repo"].save_detections(video_id, env["detections"])
    await env["narrative_repo"].save_analyses(video_id, env["narrative_analyses"])

    for p in BUILTIN_PROFILES.values():
        await env["profile_repo"].save_profile(p)

    mock_gemini = MagicMock()
    mock_gemini.model_name = "gemini-2.5-flash"
    mock_gemini.plan_adaptation = AsyncMock(
        side_effect=[
            AdaptationPlanPayload(
                strategy="DIALOGUE_REPLACEMENT",
                dialogue_rewrite_scope="PHRASE",
                replacement_target_text="be quiet",
                full_adapted_sentence="You ruined everything! Be quiet right now!",
                confidence=0.95,
            ),
            AdaptationPlanPayload(
                strategy="DIALOGUE_REPLACEMENT",
                dialogue_rewrite_scope="PHRASE",
                replacement_target_text="hold your tongue",
                full_adapted_sentence="You ruined everything! Hold your tongue right now!",
                confidence=0.98,
            ),
        ]
    )

    agent = AdaptationPlannerAgent(
        video_repository=env["video_repo"],
        scene_repository=env["scene_repo"],
        transcript_repository=env["transcript_repo"],
        audience_profile_repository=env["profile_repo"],
        content_detection_repository=env["detection_repo"],
        narrative_analysis_repository=env["narrative_repo"],
        adaptation_plan_repository=env["plan_repo"],
        adaptation_service=mock_gemini,
    )

    # 1. First run: generates plan version 1
    ctx1 = AgentContext(video_id=video_id, metadata={"audience_profile_id": "FAMILY", "force": False})
    res1 = await agent.run(ctx1)
    assert res1.success is True
    assert mock_gemini.plan_adaptation.call_count == 1

    plans_v1 = await env["plan_repo"].get_plans(video_id)
    assert len(plans_v1) == 1
    plan_v1 = plans_v1[0]
    assert plan_v1.version == 1
    assert plan_v1.status.value == "ACTIVE"
    assert plan_v1.supersedes_plan_id is None
    assert plan_v1.superseded_by_plan_id is None

    # 2. Second run without force: reuses cached ACTIVE plan
    ctx2 = AgentContext(video_id=video_id, metadata={"audience_profile_id": "FAMILY", "force": False})
    res2 = await agent.run(ctx2)
    assert res2.success is True
    assert mock_gemini.plan_adaptation.call_count == 1  # No new Gemini calls

    # 3. Third run with force=True: creates plan version 2 and supersedes plan version 1
    ctx3 = AgentContext(video_id=video_id, metadata={"audience_profile_id": "FAMILY", "force": True})
    res3 = await agent.run(ctx3)
    assert res3.success is True
    assert mock_gemini.plan_adaptation.call_count == 2

    # Default query returns ONLY version 2 (ACTIVE)
    active_plans = await env["plan_repo"].get_plans(video_id)
    assert len(active_plans) == 1
    plan_v2 = active_plans[0]
    assert plan_v2.version == 2
    assert plan_v2.status.value == "ACTIVE"
    assert plan_v2.supersedes_plan_id == plan_v1.plan_id
    assert plan_v2.superseded_by_plan_id is None

    # History query returns both v1 (SUPERSEDED) and v2 (ACTIVE)
    all_plans = await env["plan_repo"].get_plans(video_id, include_history=True)
    assert len(all_plans) == 2
    by_id = {p.plan_id: p for p in all_plans}
    assert by_id[plan_v1.plan_id].status.value == "SUPERSEDED"
    assert by_id[plan_v1.plan_id].superseded_by_plan_id == plan_v2.plan_id
    assert by_id[plan_v2.plan_id].status.value == "ACTIVE"
    assert by_id[plan_v2.plan_id].supersedes_plan_id == plan_v1.plan_id


@pytest.mark.asyncio
async def test_adaptation_planner_preserves_active_on_gemini_failure(agent_env):
    env = agent_env
    video_id = env["video"].video_id

    await env["video_repo"].save(env["video"])
    await env["scene_repo"].save_scenes(video_id, env["scenes"])
    await env["transcript_repo"].save(env["transcript"])
    await env["detection_repo"].save_detections(video_id, env["detections"])
    await env["narrative_repo"].save_analyses(video_id, env["narrative_analyses"])

    for p in BUILTIN_PROFILES.values():
        await env["profile_repo"].save_profile(p)

    mock_gemini = MagicMock()
    mock_gemini.model_name = "gemini-2.5-flash"
    mock_gemini.plan_adaptation = AsyncMock(
        side_effect=[
            AdaptationPlanPayload(
                strategy="DIALOGUE_REPLACEMENT",
                dialogue_rewrite_scope="PHRASE",
                replacement_target_text="be quiet",
                full_adapted_sentence="You ruined everything! Be quiet right now!",
                confidence=0.95,
            ),
            Exception("Gemini quota exceeded or network failure"),
        ]
    )

    agent = AdaptationPlannerAgent(
        video_repository=env["video_repo"],
        scene_repository=env["scene_repo"],
        transcript_repository=env["transcript_repo"],
        audience_profile_repository=env["profile_repo"],
        content_detection_repository=env["detection_repo"],
        narrative_analysis_repository=env["narrative_repo"],
        adaptation_plan_repository=env["plan_repo"],
        adaptation_service=mock_gemini,
    )

    # 1. Initial success: plan v1 is ACTIVE
    ctx1 = AgentContext(video_id=video_id, metadata={"audience_profile_id": "FAMILY", "force": False})
    res1 = await agent.run(ctx1)
    assert res1.success is True

    # 2. Force planning fails due to exception
    ctx2 = AgentContext(video_id=video_id, metadata={"audience_profile_id": "FAMILY", "force": True})
    res2 = await agent.run(ctx2)
    assert res2.success is False

    # Original plan v1 must remain ACTIVE!
    active_plans = await env["plan_repo"].get_plans(video_id)
    assert len(active_plans) == 1
    assert active_plans[0].status.value == "ACTIVE"
    assert active_plans[0].superseded_by_plan_id is None
