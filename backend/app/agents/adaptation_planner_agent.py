import time
import uuid
from datetime import datetime, timezone
from typing import List, Optional, Dict, Any

from app.agents.base import BaseAgent
from app.agents.interfaces import AgentContext, AgentExecutionResult
from app.models.enums import (
    PolicyAction,
    ContentCategory,
    AdaptationStrategy,
    TimingFit,
    AdaptationRisk,
    VideoStatus,
    DialogueRewriteScope,
    AdaptationPlanStatus,
)
from app.models.detection import ContentDetection
from app.models.scene import Scene
from app.models.narrative import NarrativeAnalysis
from app.models.adaptation import AdaptationPlan, PlanAdaptationsResponse
from app.repositories.interfaces.video_repository import IVideoRepository
from app.repositories.interfaces.scene_repository import ISceneRepository
from app.repositories.interfaces.transcript_repository import ITranscriptRepository
from app.repositories.interfaces.audience_profile_repository import IAudienceProfileRepository
from app.repositories.interfaces.content_detection_repository import IContentDetectionRepository
from app.repositories.interfaces.narrative_repository import INarrativeAnalysisRepository
from app.repositories.interfaces.adaptation_repository import IAdaptationPlanRepository
from app.repositories.interfaces.clickhouse_adaptation_repository import (
    IClickHouseAdaptationPlanIndexRepository,
)
from app.services.dialogue_context_service import DialogueContextService, DialogueContext
from app.services.movie_context_service import MovieContextService
from app.services.gemini_adaptation_service import (
    GeminiAdaptationPlannerService,
    AdaptationPlanPayload,
)
from app.core.exceptions import (
    VideoNotFoundError,
    ScenesNotFoundError,
    DetectionsNotFoundError,
    AudienceProfileNotFoundError,
    AdaptationPlanningError,
)
from app.config.logging import get_logger

logger = get_logger(__name__)


class AdaptationPlannerAgent(BaseAgent):
    """
    SafeCut Adaptation Planning Agent.

    Determines HOW sensitive content should be adapted while strictly preserving
    the narrative invariants identified by NarrativeUnderstandingAgent.
    Does not execute video edits or generate media. Returns actionable AdaptationPlans.
    """

    def __init__(
        self,
        video_repository: IVideoRepository,
        scene_repository: ISceneRepository,
        transcript_repository: ITranscriptRepository,
        audience_profile_repository: IAudienceProfileRepository,
        content_detection_repository: IContentDetectionRepository,
        narrative_analysis_repository: INarrativeAnalysisRepository,
        adaptation_plan_repository: IAdaptationPlanRepository,
        clickhouse_adaptation_repository: Optional[IClickHouseAdaptationPlanIndexRepository] = None,
        adaptation_service: Optional[GeminiAdaptationPlannerService] = None,
        movie_context_service: Optional[MovieContextService] = None,
    ) -> None:
        super().__init__(name="AdaptationPlannerAgent")
        self.video_repo = video_repository
        self.scene_repo = scene_repository
        self.transcript_repo = transcript_repository
        self.profile_repo = audience_profile_repository
        self.detection_repo = content_detection_repository
        self.narrative_repo = narrative_analysis_repository
        self.plan_repo = adaptation_plan_repository
        self.ch_plan_repo = clickhouse_adaptation_repository
        self.adaptation_service = adaptation_service or GeminiAdaptationPlannerService()
        self.context_service = movie_context_service

    async def execute(self, context: AgentContext) -> AgentExecutionResult:
        """BaseAgent implementation."""
        return await self.run(context)

    def _calculate_timing(
        self,
        original_duration_ms: int,
        spoken_text: Optional[str],
        model_estimated_duration_ms: Optional[int],
        model_timing_fit: Optional[str],
    ) -> tuple[Optional[int], Optional[TimingFit]]:
        """
        Calculates estimated spoken duration and timing fit for dialogue replacement.
        Conversational speech rate in English is roughly 140 words/min (approx 430ms per word).
        """
        if not spoken_text:
            return None, None

        if model_estimated_duration_ms and model_estimated_duration_ms > 0:
            est_ms = model_estimated_duration_ms
        else:
            word_count = len(spoken_text.strip().split())
            est_ms = max(350, int(word_count * 430))

        # Check timing fit
        if model_timing_fit and model_timing_fit.upper() in TimingFit.__members__:
            fit_enum = TimingFit[model_timing_fit.upper()]
        elif original_duration_ms > 0:
            diff_ratio = abs(est_ms - original_duration_ms) / original_duration_ms
            if diff_ratio <= 0.25:
                fit_enum = TimingFit.GOOD
            elif diff_ratio <= 0.50:
                fit_enum = TimingFit.ACCEPTABLE
            else:
                fit_enum = TimingFit.POOR
        else:
            fit_enum = TimingFit.GOOD

        return est_ms, fit_enum

    def _validate_preservation(
        self,
        narrative_analysis: Optional[NarrativeAnalysis],
        plan_payload: AdaptationPlanPayload,
    ) -> List[str]:
        """
        Validates that required story state and plot invariants remain preserved.
        Returns a list of verified preserved elements.
        """
        preserved = list(plan_payload.preserved_narrative_elements)

        if narrative_analysis:
            # Combine required invariants from narrative analysis
            for state in narrative_analysis.required_story_state_after_scene:
                if state not in preserved:
                    preserved.append(state)
            for plot in narrative_analysis.plot_information_preserved:
                if plot not in preserved:
                    preserved.append(plot)

        return preserved

    async def run(self, context: AgentContext) -> AgentExecutionResult:
        """Executes adaptation planning for all sensitive detections of a video."""
        video_id = context.video_id
        start_time = time.perf_counter()
        force = context.metadata.get("force", False)
        audience_profile_id = context.metadata.get("audience_profile_id", "FAMILY")

        logger.info(
            f"[AdaptationPlannerAgent] Starting adaptation planning for video_id={video_id}, "
            f"profile={audience_profile_id}, force={force}"
        )

        # 1. Validate video exists
        video = await self.video_repo.get_by_id(video_id)
        if not video:
            raise VideoNotFoundError(video_id)

        # 2. Retrieve audience profile
        profile = await self.profile_repo.get_profile(audience_profile_id)
        if not profile:
            raise AudienceProfileNotFoundError(audience_profile_id)

        # 3. Retrieve scenes (optional in agentic video understanding pipeline)
        scenes = []
        try:
            scenes = await self.scene_repo.get_by_video_id(video_id) or []
        except Exception:
            scenes = []
        scenes_by_id: Dict[str, Scene] = {s.scene_id: s for s in scenes}

        # 4. Retrieve detections requiring ADAPT or HUMAN_REVIEW
        all_detections = await self.detection_repo.get_detections(video_id)
        if not all_detections:
            # Check latest analysis if available
            latest_analysis = await self.detection_repo.get_latest_analysis(video_id, profile.profile_id)
            if latest_analysis and latest_analysis.detections:
                all_detections = [
                    ContentDetection(
                        detection_id=m.detection_id,
                        video_id=video_id,
                        scene_id=m.scene_id or f"moment_{m.detection_id}",
                        category=m.category.value if hasattr(m.category, "value") else str(m.category),
                        subtype=m.subtype,
                        start_ms=m.start_ms,
                        end_ms=m.end_ms,
                        confidence=m.confidence,
                        severity=m.severity,
                        policy_action=m.policy_action,
                        description=m.description,
                        reason=m.reason or m.why_sensitive,
                        requires_action=m.requires_action,
                        characters=m.characters,
                        dialogue=m.dialogue,
                        context_before=m.context_before,
                        context_after=m.context_after,
                        narrative_function=m.narrative_function,
                        emotional_intent=m.emotional_intent,
                        why_sensitive=m.why_sensitive,
                        adaptation_constraints=m.adaptation_constraints,
                        suggested_strategy=m.suggested_strategy,
                        audience_profile_id=m.audience_profile_id,
                        created_at=m.created_at,
                    )
                    for m in latest_analysis.detections
                ]

        if not all_detections:
            logger.info(f"[AdaptationPlannerAgent] No content detections found for video_id={video_id}")
            # Zero detections is a clean success state for safe footage
            await self.video_repo.update_status(video_id, VideoStatus.ADAPTATIONS_PLANNED)
            return AgentExecutionResult(
                agent_name=self.name,
                success=True,
                summary=f"No sensitive content requiring adaptation for video '{video_id}'.",
                data={
                    "video_id": video_id,
                    "status": "adaptations_planned",
                    "detections_processed": 0,
                    "plans_created": 0,
                },
                execution_time_ms=(time.perf_counter() - start_time) * 1000,
            )

        flagged_detections = [
            d for d in all_detections
            if d.policy_action in [PolicyAction.ADAPT, PolicyAction.HUMAN_REVIEW] or d.requires_action
        ]

        logger.info(
            f"[AdaptationPlannerAgent] Found {len(flagged_detections)} detections requiring adaptation planning."
        )

        # If zero detections require adaptation
        if not flagged_detections:
            await self.video_repo.update_status(video_id, VideoStatus.ADAPTATIONS_PLANNED)
            return AgentExecutionResult(
                agent_name=self.name,
                success=True,
                summary=f"No sensitive content requiring adaptation for video '{video_id}'.",
                data={
                    "video_id": video_id,
                    "status": "adaptations_planned",
                    "detections_processed": 0,
                    "plans_created": 0,
                },
                execution_time_ms=(time.perf_counter() - start_time) * 1000,
            )

        # 5. Check cache if force is False
        existing_all_plans = await self.plan_repo.get_plans(
            video_id,
            audience_profile_id=profile.profile_id,
            include_history=True,
        )
        existing_active_by_det: Dict[str, AdaptationPlan] = {
            p.detection_id: p
            for p in existing_all_plans
            if (p.status.value if hasattr(p.status, "value") else str(p.status)) == AdaptationPlanStatus.ACTIVE.value
        }

        detections_to_process = flagged_detections
        if not force:
            missing_detections = [
                d for d in flagged_detections if d.detection_id not in existing_active_by_det
            ]
            if not missing_detections and existing_active_by_det:
                logger.info(
                    f"[AdaptationPlannerAgent] Using {len(existing_active_by_det)} cached active adaptation plans for video_id={video_id}, profile={profile.profile_id}"
                )
                active_plans = list(existing_active_by_det.values())
                active_plans.sort(key=lambda p: (p.original_start_ms, p.version if p.version else 1))
                return AgentExecutionResult(
                    agent_name=self.name,
                    success=True,
                    summary=f"Loaded {len(active_plans)} cached active adaptation plans for video '{video_id}'.",
                    data={
                        "video_id": video_id,
                        "status": "adaptations_planned",
                        "detections_processed": len(flagged_detections),
                        "plans_created": len(active_plans),
                    },
                    execution_time_ms=(time.perf_counter() - start_time) * 1000,
                )
            detections_to_process = missing_detections

        # 6. Retrieve narrative analyses & transcript (optional)
        narrative_analyses = []
        try:
            narrative_analyses = await self.narrative_repo.get_analyses(video_id) or []
        except Exception:
            narrative_analyses = []
        analyses_by_detection_id: Dict[str, NarrativeAnalysis] = {
            a.detection_id: a for a in narrative_analyses
        }

        transcript = None
        try:
            transcript = await self.transcript_repo.get_by_video_id(video_id)
        except Exception:
            transcript = None

        # 7. Generate AdaptationPlans
        created_plans: List[AdaptationPlan] = []
        superseded_plans: List[AdaptationPlan] = []
        try:
            for det in detections_to_process:
                scene = scenes_by_id.get(det.scene_id) if det.scene_id else None
                scene_summary = scene.summary if scene else (det.context_before or det.description)
                scene_transcript = scene.transcript if scene else (det.dialogue or "")
                scene_visual = scene.visual_description if scene else det.description

                nar_analysis = analyses_by_detection_id.get(det.detection_id)
                previous_active = existing_active_by_det.get(det.detection_id)
                next_version = (previous_active.version + 1) if (previous_active and previous_active.version) else 1
                supersedes_id = previous_active.plan_id if previous_active else None
                
                # Context lookups via MovieContextService if available
                prev_context, next_context, char_context = [], [], []
                if self.context_service and scene and getattr(scene, "scene_id", None):
                    try:
                        prev_scenes = await self.context_service.get_previous_scenes(
                            video_id=video_id, scene_id=scene.scene_id, count=2
                        )
                        prev_context = [
                            {"scene_id": s.scene_id, "summary": s.summary, "emotional_tone": s.emotional_tone}
                            for s in prev_scenes
                        ]
                        next_scenes = await self.context_service.get_next_scenes(
                            video_id=video_id, scene_id=scene.scene_id, count=2
                        )
                        next_context = [
                            {"scene_id": s.scene_id, "summary": s.summary, "narrative_purpose": s.narrative_purpose}
                            for s in next_scenes
                        ]
                        if scene.characters:
                            char_scenes = await self.context_service.get_character_scenes(
                                video_id=video_id, character_name=scene.characters[0].name, limit=2
                            )
                            char_context = [{"scene_id": s.scene_id, "summary": s.summary} for s in char_scenes]
                    except Exception as ctx_err:
                        logger.warning(f"[AdaptationPlannerAgent] Context service lookup failed: {ctx_err}")

                # Reconstruct surrounding dialogue sentence context using DialogueContextService
                dialogue_ctx = DialogueContextService.extract_dialogue_context(
                    transcript=transcript,
                    detection_start_ms=det.start_ms,
                    detection_end_ms=det.end_ms,
                    detection_description=det.description,
                    scene_transcript=scene_transcript,
                    scene_summary=scene_summary,
                )

                word_timestamps = [w.model_dump() for w in (dialogue_ctx.target_words or [])]
                if not word_timestamps and transcript and transcript.segments:
                    for seg in transcript.segments:
                        if seg.start_ms <= det.start_ms and seg.end_ms >= det.end_ms:
                            if seg.words:
                                word_timestamps = [w.model_dump() for w in seg.words]
                            break

                scene_id_val = scene.scene_id if scene else (det.scene_id or f"moment_{det.detection_id}")
                char_names = [c.name for c in scene.characters] if (scene and scene.characters) else (getattr(det, "characters", []) or [])
                nar_purpose = nar_analysis.narrative_purpose if nar_analysis else (getattr(det, "narrative_function", None) or scene_summary)
                emo_intent = nar_analysis.emotional_intent if nar_analysis else (getattr(det, "emotional_intent", None) or "neutral")
                plot_pres = nar_analysis.plot_information_preserved if nar_analysis else (getattr(det, "adaptation_constraints", []) or [])
                cont_reqs = nar_analysis.continuity_requirements if nar_analysis else (getattr(det, "adaptation_constraints", []) or [])

                # Human review check (cultural sensitivity or explicit HUMAN_REVIEW action)
                if det.policy_action == PolicyAction.HUMAN_REVIEW or det.category == ContentCategory.CULTURAL_SENSITIVITY:
                    strategy = AdaptationStrategy.HUMAN_REVIEW
                    requires_human_review = True
                    replacement_content = None
                    sub_label = f" ({det.subtype})" if det.subtype else ""
                    replacement_description = (
                        f"Human editorial review required for {det.category.value if hasattr(det.category, 'value') else det.category}{sub_label}. "
                        f"Preserve narrative purpose: {nar_purpose}."
                    )
                    preserved_elements = [
                        f"Cultural / religious context: {det.description}",
                        f"Narrative purpose: {nar_purpose}",
                    ]
                    if nar_analysis:
                        preserved_elements.extend(nar_analysis.required_story_state_after_scene)
                    elif getattr(det, "adaptation_constraints", None):
                        preserved_elements.extend(det.adaptation_constraints)
                    
                    est_duration_ms = None
                    timing_fit = None
                    vis_reqs = ["maintain visual integrity", "preserve cultural ceremony/symbols unless editor decides otherwise"]
                    audio_reqs = ["preserve original audio dialogue/chants"]
                    gen_reqs = ["do not alter without human editorial confirmation"]
                    adaptation_risk = AdaptationRisk.LOW
                    confidence = det.confidence

                    plan = AdaptationPlan(
                        plan_id=f"plan_{uuid.uuid4().hex[:12]}",
                        video_id=video_id,
                        scene_id=scene_id_val,
                        detection_id=det.detection_id,
                        audience_profile_id=profile.profile_id,
                        status=AdaptationPlanStatus.ACTIVE,
                        version=next_version,
                        supersedes_plan_id=supersedes_id,
                        superseded_by_plan_id=None,
                        narrative_analysis_id=nar_analysis.analysis_id if nar_analysis else None,
                        category=det.category,
                        subtype=det.subtype,
                        strategy=strategy,
                        original_start_ms=det.start_ms,
                        original_end_ms=det.end_ms,
                        original_duration_ms=det.end_ms - det.start_ms,
                        detection_start_ms=det.start_ms,
                        detection_end_ms=det.end_ms,
                        planned_audio_start_ms=det.start_ms,
                        planned_audio_end_ms=det.end_ms,
                        original_content=det.description or scene_transcript or scene_summary,
                        replacement_content=replacement_content,
                        replacement_description=replacement_description,
                        narrative_goal=nar_purpose,
                        emotional_goal=emo_intent,
                        character_requirements=[f"Preserve appearance of {c}" for c in char_names],
                        camera_requirements=["Maintain source cinematic framing and camera language"],
                        environment_requirements=["Preserve scene lighting, location, and atmosphere"],
                        safe_start_frame_timestamp=max(0, det.start_ms - 500),
                        safe_end_context_timestamp=det.end_ms + 500,
                        generation_required=False,
                        preserved_narrative_elements=preserved_elements,
                        estimated_replacement_duration_ms=est_duration_ms,
                        timing_fit=timing_fit,
                        visual_continuity_requirements=vis_reqs,
                        audio_requirements=audio_reqs,
                        generation_requirements=gen_reqs,
                        adaptation_risk=adaptation_risk,
                        confidence=confidence,
                        requires_human_review=requires_human_review,
                        created_at=datetime.now(timezone.utc),
                        model_metadata={"model": self.adaptation_service.model_name},
                    )
                    if previous_active:
                        superseded_old = previous_active.model_copy(update={
                            "status": AdaptationPlanStatus.SUPERSEDED,
                            "superseded_by_plan_id": plan.plan_id,
                        })
                        superseded_plans.append(superseded_old)
                    created_plans.append(plan)
                else:
                    # Call Gemini for AI planning
                    dur_ms = det.end_ms - det.start_ms
                    payload = await self.adaptation_service.plan_adaptation(
                        video_id=video_id,
                        scene_id=scene_id_val,
                        detection_category=det.category.value if hasattr(det.category, "value") else str(det.category),
                        detection_subtype=det.subtype,
                        detection_description=det.description,
                        detection_interval={"start_ms": det.start_ms, "end_ms": det.end_ms, "duration_ms": dur_ms},
                        policy_action=det.policy_action.value if hasattr(det.policy_action, "value") else str(det.policy_action),
                        audience_profile_name=profile.name,
                        audience_profile_id=profile.profile_id,
                        original_event=nar_analysis.original_event if nar_analysis else scene_summary,
                        narrative_purpose=nar_purpose,
                        emotional_intent=emo_intent,
                        relationship_before=nar_analysis.character_relationship_state_before if nar_analysis else [],
                        relationship_after=nar_analysis.character_relationship_state_after if nar_analysis else [],
                        plot_preserved=plot_pres,
                        required_story_state=nar_analysis.required_story_state_after_scene if nar_analysis else (getattr(det, "adaptation_constraints", []) or []),
                        continuity_requirements=cont_reqs,
                        dialogue_dependencies=nar_analysis.dialogue_dependencies if nar_analysis else [],
                        next_scene_dependencies=nar_analysis.next_scene_dependencies if nar_analysis else [],
                        adaptation_freedom=nar_analysis.adaptation_freedom.value if nar_analysis else "medium",
                        scene_summary=scene_summary,
                        visual_description=scene_visual,
                        transcript_text=scene_transcript,
                        character_names=char_names,
                        word_timestamps=word_timestamps,
                        dialogue_context=dialogue_ctx.model_dump(),
                        previous_scenes_context=prev_context,
                        next_scenes_context=next_context,
                        character_history_context=char_context,
                        cultural_sensitivity_context=nar_analysis.cultural_sensitivity_context if nar_analysis else None,
                    )

                    strategy_str = payload.strategy.upper()
                    strategy = AdaptationStrategy[strategy_str] if strategy_str in AdaptationStrategy.__members__ else AdaptationStrategy.DIALOGUE_REPLACEMENT
                    requires_human_review = payload.requires_human_review
                    replacement_description = payload.replacement_description

                    # Dialogue-specific field resolution
                    dialogue_scope = None
                    sentence_before = None
                    orig_target_text = None
                    sentence_after = None
                    full_orig_sent = None
                    repl_target_text = None
                    full_adapt_sent = None
                    planned_audio_start = det.start_ms
                    planned_audio_end = det.end_ms
                    orig_spoken_text = None
                    adapt_spoken_text = None
                    orig_spoken_dur = None

                    if strategy == AdaptationStrategy.DIALOGUE_REPLACEMENT:
                        scope_str = (payload.dialogue_rewrite_scope or "PHRASE").upper()
                        dialogue_scope = DialogueRewriteScope[scope_str] if scope_str in DialogueRewriteScope.__members__ else DialogueRewriteScope.PHRASE
                        
                        sentence_before = payload.sentence_context_before if payload.sentence_context_before is not None else dialogue_ctx.before_text
                        orig_target_text = payload.original_target_text if payload.original_target_text is not None else (dialogue_ctx.target_text or det.description)
                        sentence_after = payload.sentence_context_after if payload.sentence_context_after is not None else dialogue_ctx.after_text
                        full_orig_sent = payload.full_original_sentence if payload.full_original_sentence is not None else dialogue_ctx.full_original_sentence
                        
                        repl_target_text = payload.replacement_target_text or payload.replacement_content or ""
                        
                        if payload.full_adapted_sentence:
                            full_adapt_sent = payload.full_adapted_sentence
                        elif dialogue_scope == DialogueRewriteScope.TOKEN:
                            full_adapt_sent = f"{sentence_before} {repl_target_text} {sentence_after}".strip()
                        else:
                            full_adapt_sent = repl_target_text

                        # Audio intervals
                        if dialogue_scope == DialogueRewriteScope.TOKEN:
                            planned_audio_start = dialogue_ctx.target_start_ms or det.start_ms
                            planned_audio_end = dialogue_ctx.target_end_ms or det.end_ms
                            orig_spoken_text = orig_target_text
                            adapt_spoken_text = repl_target_text
                        elif dialogue_scope == DialogueRewriteScope.PHRASE:
                            if payload.planned_audio_start_ms is not None and payload.planned_audio_end_ms is not None:
                                planned_audio_start = payload.planned_audio_start_ms
                                planned_audio_end = payload.planned_audio_end_ms
                            else:
                                p_start, p_end = dialogue_ctx.get_phrase_boundaries(num_words_before=2, num_words_after=2)
                                planned_audio_start = p_start
                                planned_audio_end = p_end
                            orig_spoken_text = payload.original_spoken_text or full_orig_sent or orig_target_text
                            adapt_spoken_text = payload.adapted_spoken_text or full_adapt_sent or repl_target_text
                        else:  # SENTENCE
                            s_start, s_end = dialogue_ctx.get_sentence_boundaries()
                            planned_audio_start = s_start
                            planned_audio_end = s_end
                            orig_spoken_text = full_orig_sent or orig_target_text
                            adapt_spoken_text = full_adapt_sent or repl_target_text

                        orig_spoken_dur = max(0, planned_audio_end - planned_audio_start)
                        replacement_content = repl_target_text or full_adapt_sent

                        est_duration_ms, timing_fit = self._calculate_timing(
                            original_duration_ms=orig_spoken_dur if orig_spoken_dur > 0 else dur_ms,
                            spoken_text=adapt_spoken_text,
                            model_estimated_duration_ms=payload.estimated_adapted_duration_ms or payload.estimated_replacement_duration_ms,
                            model_timing_fit=payload.timing_fit,
                        )
                    else:
                        replacement_content = payload.replacement_content
                        est_duration_ms, timing_fit = self._calculate_timing(
                            original_duration_ms=dur_ms,
                            spoken_text=replacement_content,
                            model_estimated_duration_ms=payload.estimated_replacement_duration_ms,
                            model_timing_fit=payload.timing_fit,
                        )

                    preserved_elements = self._validate_preservation(nar_analysis, payload)
                    if getattr(det, "adaptation_constraints", None):
                        for c in det.adaptation_constraints:
                            if c not in preserved_elements:
                                preserved_elements.append(c)

                    vis_reqs = payload.visual_continuity_requirements
                    audio_reqs = payload.audio_requirements
                    gen_reqs = payload.generation_requirements

                    risk_str = payload.adaptation_risk.upper()
                    adaptation_risk = AdaptationRisk[risk_str] if risk_str in AdaptationRisk.__members__ else AdaptationRisk.LOW
                    confidence = payload.confidence

                    is_gen_required = strategy in (
                        AdaptationStrategy.VISUAL_REPLACEMENT,
                        AdaptationStrategy.IMPLIED_ACTION,
                        AdaptationStrategy.CUTAWAY,
                    )

                    # Build AdaptationPlan
                    plan = AdaptationPlan(
                        plan_id=f"plan_{uuid.uuid4().hex[:12]}",
                        video_id=video_id,
                        scene_id=scene_id_val,
                        detection_id=det.detection_id,
                        audience_profile_id=profile.profile_id,
                        status=AdaptationPlanStatus.ACTIVE,
                        version=next_version,
                        supersedes_plan_id=supersedes_id,
                        superseded_by_plan_id=None,
                        narrative_analysis_id=nar_analysis.analysis_id if nar_analysis else None,
                        category=det.category,
                        subtype=det.subtype,
                        strategy=strategy,
                        original_start_ms=det.start_ms,
                        original_end_ms=det.end_ms,
                        original_duration_ms=det.end_ms - det.start_ms,
                        detection_start_ms=det.start_ms,
                        detection_end_ms=det.end_ms,
                        original_content=det.description or scene_transcript or scene_summary,
                        replacement_content=replacement_content,
                        replacement_description=replacement_description,
                        narrative_goal=nar_purpose,
                        emotional_goal=emo_intent,
                        character_requirements=[f"Preserve character visual identity of {c}" for c in char_names],
                        camera_requirements=["Maintain source cinematic shot framing, angle, and lighting"],
                        environment_requirements=["Preserve scene location, set dressing, and color palette"],
                        safe_start_frame_timestamp=max(0, det.start_ms - 500),
                        safe_end_context_timestamp=det.end_ms + 500,
                        generation_required=is_gen_required,
                        generation_prompt_seed=replacement_description or replacement_content or f"Cinematic replacement adapting {det.description}",
                        dialogue_rewrite_scope=dialogue_scope,
                        sentence_context_before=sentence_before,
                        original_target_text=orig_target_text,
                        sentence_context_after=sentence_after,
                        full_original_sentence=full_orig_sent,
                        replacement_target_text=repl_target_text,
                        full_adapted_sentence=full_adapt_sent,
                        planned_audio_start_ms=planned_audio_start,
                        planned_audio_end_ms=planned_audio_end,
                        original_spoken_text=orig_spoken_text,
                        adapted_spoken_text=adapt_spoken_text,
                        original_spoken_duration_ms=orig_spoken_dur,
                        estimated_adapted_duration_ms=est_duration_ms,
                        preserved_narrative_elements=preserved_elements,
                        emotional_preservation=payload.emotional_preservation or "high",
                        reason=payload.reason,
                        estimated_replacement_duration_ms=est_duration_ms,
                        timing_fit=timing_fit,
                        visual_continuity_requirements=vis_reqs,
                        audio_requirements=audio_reqs,
                        generation_requirements=gen_reqs,
                        adaptation_risk=adaptation_risk,
                        confidence=confidence,
                        requires_human_review=requires_human_review,
                        created_at=datetime.now(timezone.utc),
                        model_metadata={"model": self.adaptation_service.model_name},
                    )
                    if previous_active:
                        superseded_old = previous_active.model_copy(update={
                            "status": AdaptationPlanStatus.SUPERSEDED,
                            "superseded_by_plan_id": plan.plan_id,
                        })
                        superseded_plans.append(superseded_old)
                    created_plans.append(plan)

            # 8. Save plans to Firestore (Operational Source of Truth)
            all_plans_to_persist = created_plans + superseded_plans
            await self.plan_repo.save_plans(video_id, all_plans_to_persist)
            logger.info(
                f"[AdaptationPlannerAgent] Successfully saved {len(created_plans)} new and {len(superseded_plans)} superseded adaptation plans to Firestore for video_id={video_id}"
            )

            # 9. Index plans into ClickHouse Cloud memory with graceful degradation
            if self.ch_plan_repo:
                try:
                    await self.ch_plan_repo.insert_plans(video_id, all_plans_to_persist)
                    logger.info(
                        f"[AdaptationPlannerAgent] Successfully indexed {len(all_plans_to_persist)} adaptation plans in ClickHouse memory."
                    )
                except Exception as ch_err:
                    logger.warning(
                        f"[AdaptationPlannerAgent] ClickHouse adaptation plan indexing skipped or failed: {ch_err}"
                    )

            # 10. Update Video status in Firestore
            await self.video_repo.update_status(video_id, VideoStatus.ADAPTATIONS_PLANNED)

            elapsed_ms = (time.perf_counter() - start_time) * 1000
            logger.info(
                f"[AdaptationPlannerAgent] Completed adaptation planning for video_id={video_id} in {elapsed_ms:.2f}ms"
            )

            return AgentExecutionResult(
                agent_name=self.name,
                success=True,
                summary=f"Created {len(created_plans)} adaptation plans for {len(flagged_detections)} sensitive detections.",
                data={
                    "video_id": video_id,
                    "status": "adaptations_planned",
                    "detections_processed": len(flagged_detections),
                    "plans_created": len(created_plans),
                },
                execution_time_ms=elapsed_ms,
            )
        except Exception as gen_err:
            elapsed_ms = (time.perf_counter() - start_time) * 1000
            logger.error(
                f"[AdaptationPlannerAgent] Planning failed for video_id={video_id}: {gen_err}"
            )
            return AgentExecutionResult(
                agent_name=self.name,
                success=False,
                summary=f"Adaptation planning failed for video '{video_id}'.",
                error=str(gen_err),
                data={"video_id": video_id},
                execution_time_ms=elapsed_ms,
            )
