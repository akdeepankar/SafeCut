import time
import uuid
from datetime import datetime, timezone
from typing import List, Optional, Dict, Any

from app.agents.base import BaseAgent
from app.agents.interfaces import AgentContext, AgentExecutionResult
from app.models.enums import PolicyAction, AdaptationFreedom, VideoStatus
from app.models.detection import ContentDetection
from app.models.scene import Scene
from app.models.narrative import NarrativeAnalysis, AnalyzeNarrativeResponse
from app.repositories.interfaces.video_repository import IVideoRepository
from app.repositories.interfaces.scene_repository import ISceneRepository
from app.repositories.interfaces.transcript_repository import ITranscriptRepository
from app.repositories.interfaces.audience_profile_repository import IAudienceProfileRepository
from app.repositories.interfaces.content_detection_repository import IContentDetectionRepository
from app.repositories.interfaces.narrative_repository import INarrativeAnalysisRepository
from app.repositories.interfaces.clickhouse_narrative_repository import IClickHouseNarrativeIndexRepository
from app.services.movie_context_service import MovieContextService
from app.services.gemini_narrative_service import GeminiNarrativeService, NarrativeAnalysisPayload
from app.core.exceptions import (
    VideoNotFoundError,
    ScenesNotFoundError,
    DetectionsNotFoundError,
    AudienceProfileNotFoundError,
    NarrativeAnalysisError,
)
from app.config.logging import get_logger

logger = get_logger(__name__)


class NarrativeUnderstandingAgent(BaseAgent):
    """
    SafeCut Narrative Understanding Agent.
    
    Determines what story information, emotional meaning, relationship change,
    or plot event must remain true if a flagged piece of content is adapted.
    Operates strictly on detections requiring ADAPT or HUMAN_REVIEW.
    Does not modify video, rewrite dialogue, or delete story events.
    """

    def __init__(
        self,
        video_repository: IVideoRepository,
        scene_repository: ISceneRepository,
        transcript_repository: ITranscriptRepository,
        audience_profile_repository: IAudienceProfileRepository,
        content_detection_repository: IContentDetectionRepository,
        narrative_analysis_repository: INarrativeAnalysisRepository,
        clickhouse_narrative_repository: Optional[IClickHouseNarrativeIndexRepository] = None,
        narrative_service: Optional[GeminiNarrativeService] = None,
        movie_context_service: Optional[MovieContextService] = None,
    ) -> None:
        super().__init__(name="NarrativeUnderstandingAgent")
        self.video_repo = video_repository
        self.scene_repo = scene_repository
        self.transcript_repo = transcript_repository
        self.profile_repo = audience_profile_repository
        self.detection_repo = content_detection_repository
        self.narrative_repo = narrative_analysis_repository
        self.ch_narrative_repo = clickhouse_narrative_repository
        self.narrative_service = narrative_service or GeminiNarrativeService()
        self.context_service = movie_context_service

    async def execute(self, context: AgentContext) -> AgentExecutionResult:
        """BaseAgent implementation."""
        return await self.run(context)

    async def run(self, context: AgentContext) -> AgentExecutionResult:
        """Executes narrative analysis for all ADAPT and HUMAN_REVIEW detections of a video."""
        video_id = context.video_id
        start_time = time.perf_counter()
        force = context.metadata.get("force", False)
        audience_profile_id = context.metadata.get("audience_profile_id", "FAMILY")

        logger.info(
            f"[NarrativeUnderstandingAgent] Starting narrative analysis for video_id={video_id}, "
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

        # 3. Retrieve scenes
        scenes = await self.scene_repo.get_by_video_id(video_id)
        if not scenes:
            raise ScenesNotFoundError(video_id)
        scenes_by_id: Dict[str, Scene] = {s.scene_id: s for s in scenes}

        # 4. Retrieve detections requiring ADAPT or HUMAN_REVIEW
        all_detections = await self.detection_repo.get_detections(video_id)
        if not all_detections:
            # Check if there is any analysis run
            run = await self.detection_repo.get_latest_run(video_id, audience_profile_id)
            if not run:
                raise DetectionsNotFoundError(video_id)

        adaptable_detections: List[ContentDetection] = [
            d for d in all_detections
            if d.policy_action in (PolicyAction.ADAPT, PolicyAction.HUMAN_REVIEW)
        ]

        logger.info(
            f"[NarrativeUnderstandingAgent] Found {len(adaptable_detections)} detections "
            f"requiring narrative understanding out of {len(all_detections)} total."
        )

        # 5. Check cache if force=False
        if not force and adaptable_detections:
            existing_analyses = await self.narrative_repo.get_analyses(video_id)
            existing_det_ids = {a.detection_id for a in existing_analyses}
            target_det_ids = {d.detection_id for d in adaptable_detections}
            
            if target_det_ids.issubset(existing_det_ids) and len(existing_analyses) >= len(adaptable_detections):
                logger.info(
                    f"[NarrativeUnderstandingAgent] Reusing {len(existing_analyses)} cached narrative analyses "
                    f"for video '{video_id}'."
                )
                resp = AnalyzeNarrativeResponse(
                    video_id=video_id,
                    status="narrative_analyzed",
                    audience_profile_id=audience_profile_id,
                    detections_processed=len(adaptable_detections),
                    analyses_created=len(existing_analyses),
                )
                return AgentExecutionResult(
                    agent_name=self.name,
                    success=True,
                    summary=f"Reusing {len(existing_analyses)} cached narrative analyses for video '{video_id}'.",
                    data=resp.model_dump(),
                )

        # 6. Execute narrative understanding on each adaptable detection
        narrative_analyses: List[NarrativeAnalysis] = []

        for det in adaptable_detections:
            scene = scenes_by_id.get(det.scene_id)
            if not scene:
                logger.warning(
                    f"[NarrativeUnderstandingAgent] Scene '{det.scene_id}' not found for detection '{det.detection_id}'. Skipping."
                )
                continue

            # Context retrieval tools
            prev_context_str: Optional[str] = None
            next_context_str: Optional[str] = None
            char_history_str: Optional[str] = None

            if self.context_service:
                try:
                    # 1. Previous scenes
                    prev_scenes = await self.context_service.get_previous_scenes(
                        video_id=video_id, scene_id=scene.scene_id, limit=2
                    )
                    if prev_scenes:
                        prev_context_str = "\n".join(
                            f"- Scene {ps.scene_id} ({ps.summary}): {ps.visual_description}"
                            for ps in prev_scenes
                        )

                    # 2. Next scenes
                    next_scenes = await self.context_service.get_next_scenes(
                        video_id=video_id, scene_id=scene.scene_id, limit=2
                    )
                    if next_scenes:
                        next_context_str = "\n".join(
                            f"- Scene {ns.scene_id} ({ns.summary}): {ns.visual_description}"
                            for ns in next_scenes
                        )

                    # 3. Character history
                    char_summaries = []
                    for c in scene.characters:
                        char_name = c.name if hasattr(c, "name") else str(c)
                        if char_name and char_name.lower() not in ("unknown", "none"):
                            history = await self.context_service.get_character_history(
                                video_id=video_id, character_name=char_name
                            )
                            if history:
                                char_summaries.append(
                                    f"Character {char_name}: appeared in scenes {[h.scene_id for h in history]}"
                                )
                    if char_summaries:
                        char_history_str = "\n".join(char_summaries)

                except Exception as ctx_err:
                    logger.warning(
                        f"[NarrativeUnderstandingAgent] MovieContext lookup failed for scene {scene.scene_id}: {ctx_err}"
                    )

            # Character names list
            char_names = [
                c.name if hasattr(c, "name") else str(c)
                for c in scene.characters
            ]

            cat_str = det.category.value if hasattr(det.category, "value") else str(det.category)
            sub_str = det.subtype.value if hasattr(det.subtype, "value") else (str(det.subtype) if det.subtype else None)
            act_str = det.policy_action.value if hasattr(det.policy_action, "value") else str(det.policy_action)

            # Call Gemini
            try:
                payload: NarrativeAnalysisPayload = await self.narrative_service.analyze_narrative(
                    video_id=video_id,
                    scene_id=scene.scene_id,
                    detection_category=cat_str,
                    detection_subtype=sub_str,
                    detection_description=det.description,
                    policy_action=act_str,
                    scene_summary=scene.summary,
                    visual_description=scene.visual_description,
                    transcript_text=scene.transcript,
                    emotional_tone=scene.emotional_tone,
                    character_names=char_names,
                    previous_scenes_context=prev_context_str,
                    next_scenes_context=next_context_str,
                    character_history_context=char_history_str,
                )

                # Parse adaptation freedom
                freedom_clean = payload.adaptation_freedom.strip().lower()
                freedom = (
                    AdaptationFreedom(freedom_clean)
                    if freedom_clean in ("low", "medium", "high")
                    else AdaptationFreedom.MEDIUM
                )

                analysis = NarrativeAnalysis(
                    analysis_id=f"nar_{uuid.uuid4().hex[:12]}",
                    video_id=video_id,
                    scene_id=scene.scene_id,
                    detection_id=det.detection_id,
                    original_event=payload.original_event,
                    narrative_purpose=payload.narrative_purpose,
                    emotional_intent=payload.emotional_intent,
                    character_relationship_state_before=payload.character_relationship_state_before,
                    character_relationship_state_after=payload.character_relationship_state_after,
                    plot_information_preserved=payload.plot_information_preserved,
                    required_story_state_after_scene=payload.required_story_state_after_scene,
                    continuity_requirements=payload.continuity_requirements,
                    dialogue_dependencies=payload.dialogue_dependencies,
                    next_scene_dependencies=payload.next_scene_dependencies,
                    adaptation_freedom=freedom,
                    confidence=payload.confidence,
                    cultural_sensitivity_context=payload.cultural_sensitivity_context,
                    model_metadata={"model": self.model, "agent": self.name},
                )
                narrative_analyses.append(analysis)

            except Exception as item_err:
                logger.error(
                    f"[NarrativeUnderstandingAgent] Failed narrative analysis for detection {det.detection_id}: {item_err}"
                )
                raise NarrativeAnalysisError(
                    message=f"Narrative analysis failed for detection {det.detection_id}: {str(item_err)}",
                    details={"video_id": video_id, "detection_id": det.detection_id, "error": str(item_err)},
                ) from item_err

        # 7. Operational Persistence in Firestore (Source of Truth)
        if force:
            await self.narrative_repo.delete_analyses(video_id)
        await self.narrative_repo.save_analyses(video_id, narrative_analyses)

        # 8. Analytical Memory Indexing in ClickHouse Cloud
        if self.ch_narrative_repo and narrative_analyses:
            try:
                await self.ch_narrative_repo.insert_analyses(video_id, narrative_analyses)
                logger.info(
                    f"[NarrativeUnderstandingAgent] Successfully indexed {len(narrative_analyses)} "
                    f"narrative analyses into ClickHouse Cloud."
                )
            except Exception as ch_err:
                logger.warning(
                    f"[NarrativeUnderstandingAgent] ClickHouse indexing failed for video '{video_id}' "
                    f"(operational Firestore results preserved): {ch_err}"
                )

        # 9. Update Video Status
        if video.status != VideoStatus.COMPLETED:
            await self.video_repo.update_status(
                video_id=video_id,
                status=VideoStatus.NARRATIVE_ANALYZED,
            )

        elapsed = time.perf_counter() - start_time
        logger.info(
            f"[NarrativeUnderstandingAgent] Finished narrative analysis for video '{video_id}' "
            f"in {elapsed:.2f}s ({len(narrative_analyses)} analyses created)."
        )

        resp = AnalyzeNarrativeResponse(
            video_id=video_id,
            status="narrative_analyzed",
            audience_profile_id=audience_profile_id,
            detections_processed=len(adaptable_detections),
            analyses_created=len(narrative_analyses),
        )

        return AgentExecutionResult(
            agent_name=self.name,
            success=True,
            summary=f"Produced {len(narrative_analyses)} narrative understanding analyses across {len(adaptable_detections)} flagged detections.",
            data=resp.model_dump(),
        )
