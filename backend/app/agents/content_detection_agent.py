import time
import uuid
from typing import List, Optional, Dict, Any
from datetime import datetime, timezone

from app.agents.base import BaseAgent
from app.agents.interfaces import AgentContext, AgentExecutionResult
from app.models.enums import (
    VideoStatus,
    ContentCategory,
    LanguageSubtype,
    ContentSeverity,
    PolicyAction,
)
from app.models.audience_profile import AudienceProfile
from app.models.scene import Scene
from app.models.transcript import Transcript, TranscriptSegment
from app.models.detection import (
    ContentDetection,
    SceneContentAnalysis,
    ContentAnalysisRun,
    DetectContentResponse,
)
from app.repositories.interfaces.video_repository import IVideoRepository
from app.repositories.interfaces.transcript_repository import ITranscriptRepository
from app.repositories.interfaces.scene_repository import ISceneRepository
from app.repositories.interfaces.audience_profile_repository import IAudienceProfileRepository
from app.repositories.interfaces.content_detection_repository import IContentDetectionRepository
from app.repositories.interfaces.clickhouse_detection_repository import IClickHouseContentDetectionIndexRepository
from app.services.gemini_detection_service import (
    GeminiContentDetectionService,
    DetectedEventPayload,
)
from app.services.language_timestamp_aligner import LanguageTimestampAligner
from app.services.visual_interval_verification_service import VisualIntervalVerificationService
from app.services.movie_context_service import MovieContextService
from app.core.exceptions import (
    VideoNotFoundError,
    ScenesNotFoundError,
    TranscriptNotFoundError,
    AudienceProfileNotFoundError,
    ContentDetectionError,
)
from app.config.logging import get_logger

logger = get_logger(__name__)

ACTION_PRIORITY = {
    PolicyAction.HUMAN_REVIEW: 4,
    PolicyAction.ADAPT: 3,
    PolicyAction.FLAG: 2,
    PolicyAction.ALLOW: 1,
}


class ContentDetectionAgent(BaseAgent):
    """
    Google ADK Agent for precise content sensitivity analysis and audience policy mapping:
    1. Retrieves structured cinematic scenes and transcript word timings.
    2. Evaluates scenes against the chosen Audience Profile.
    3. Pinpoints exact word-level and visual timestamps for detected content.
    4. Resolves policy actions (ALLOW, FLAG, ADAPT, HUMAN_REVIEW).
    5. Persists operational records in Firestore and indexes analytical memory into ClickHouse.
    """

    def __init__(
        self,
        video_repository: IVideoRepository,
        scene_repository: ISceneRepository,
        transcript_repository: ITranscriptRepository,
        audience_profile_repository: IAudienceProfileRepository,
        content_detection_repository: IContentDetectionRepository,
        clickhouse_detection_repository: Optional[IClickHouseContentDetectionIndexRepository] = None,
        detection_service: Optional[GeminiContentDetectionService] = None,
        movie_context_service: Optional[MovieContextService] = None,
    ) -> None:
        super().__init__(name="ContentDetectionAgent")
        self.video_repo = video_repository
        self.scene_repo = scene_repository
        self.transcript_repo = transcript_repository
        self.profile_repo = audience_profile_repository
        self.detection_repo = content_detection_repository
        self.ch_detection_repo = clickhouse_detection_repository
        self.detection_service = detection_service or GeminiContentDetectionService()
        self.context_service = movie_context_service

    async def execute(self, context: AgentContext) -> AgentExecutionResult:
        """Implements BaseAgent interface for Google ADK execution framework."""
        return await self.run(context)

    async def run(self, context: AgentContext) -> AgentExecutionResult:
        """Executes content detection across all scenes of a video."""
        video_id = context.video_id
        start_time = time.perf_counter()
        started_at = datetime.now(timezone.utc)
        
        force = context.metadata.get("force", False)
        audience_profile_id = context.metadata.get("audience_profile_id", "FAMILY")

        logger.info(
            f"[ContentDetectionAgent] Starting detection for video_id={video_id}, "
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

        # 4. Retrieve transcript
        transcript = await self.transcript_repo.get_by_video_id(video_id)
        if not transcript:
            raise TranscriptNotFoundError(video_id)

        # 5. Check cache if force=False
        if not force:
            latest_run = await self.detection_repo.get_latest_run(video_id, profile.profile_id)
            if latest_run and latest_run.status == "completed":
                existing_detections = await self.detection_repo.get_detections(video_id)
                if existing_detections or latest_run.scenes_processed == len(scenes):
                    logger.info(
                        f"[ContentDetectionAgent] Reusing cached detection results for video '{video_id}' "
                        f"and profile '{profile.profile_id}' ({len(existing_detections)} detections)."
                    )
                    action_scenes = {d.scene_id for d in existing_detections if d.requires_action}
                    resp = DetectContentResponse(
                        video_id=video_id,
                        audience_profile_id=profile.profile_id,
                        status="content_analyzed",
                        scene_count=len(scenes),
                        detections_count=len(existing_detections),
                        scenes_requiring_action=len(action_scenes),
                    )
                    return AgentExecutionResult(
                        agent_name=self.name,
                        success=True,
                        summary=f"Reusing {len(existing_detections)} cached detections for profile '{profile.profile_id}'.",
                        data=resp.model_dump(),
                    )

        # 6. Execute detection across scenes
        all_detections: List[ContentDetection] = []
        scene_analyses: List[SceneContentAnalysis] = []
        segments_by_id = {s.segment_id: s for s in transcript.segments}

        vertex_calls = 0
        context_tool_calls = 0

        for scene in scenes:
            scene_segments = [segments_by_id[sid] for sid in scene.dialogue_segment_ids if sid in segments_by_id]
            
            # Retrieve surrounding movie context if context service is available
            context_notes = None
            if self.context_service:
                try:
                    prev_scenes = await self.context_service.get_previous_scenes(video_id, scene.scene_id, count=2)
                    if prev_scenes:
                        context_tool_calls += 1
                        context_notes = "Previous Scenes:\n" + "\n".join(
                            [f"- [{s.start_ms}ms-{s.end_ms}ms] {s.summary} ({s.narrative_purpose})" for s in prev_scenes]
                        )
                except Exception as e:
                    logger.debug(f"Context retrieval skipped for scene {scene.scene_id}: {e}")

            # Call Gemini Content Detection
            detected_events = await self.detection_service.detect_scene(
                video_id=video_id,
                scene_id=scene.scene_id,
                start_ms=scene.start_ms,
                end_ms=scene.end_ms,
                summary=scene.summary,
                visual_description=scene.visual_description,
                transcript_text=scene.transcript,
                actions=scene.actions,
                audience_profile_name=profile.name,
                audience_profile_description=profile.description or "",
                context_notes=context_notes,
            )
            vertex_calls += 1

            scene_detections: List[ContentDetection] = []
            for ev in detected_events:
                # Resolve Category
                cat_enum = self._parse_category(ev.category)
                # Resolve Subtype
                sub_str = self._parse_subtype(ev.subtype)
                # Resolve Severity
                sev_enum = self._parse_severity(ev.severity)

                # Determine precise millisecond boundaries
                if cat_enum == ContentCategory.LANGUAGE or (sub_str and sub_str in [s.value for s in LanguageSubtype]):
                    phrase = ev.target_phrase_or_text or ev.description
                    start_ms, end_ms, _ = LanguageTimestampAligner.align_language_detection(
                        target_phrase=phrase,
                        segments=scene_segments,
                        scene_start_ms=scene.start_ms,
                        scene_end_ms=scene.end_ms,
                    )
                else:
                    start_ms, end_ms = VisualIntervalVerificationService.refine_visual_interval(
                        candidate_start_ms=ev.start_ms,
                        candidate_end_ms=ev.end_ms,
                        scene_start_ms=scene.start_ms,
                        scene_end_ms=scene.end_ms,
                    )

                # Resolve Policy Action using Audience Profile
                policy_action = profile.resolve_action(
                    category=cat_enum,
                    subtype=sub_str,
                    severity=sev_enum,
                )

                # Cultural sensitivity ALWAYS enforces HUMAN_REVIEW
                if cat_enum == ContentCategory.CULTURAL_SENSITIVITY:
                    policy_action = PolicyAction.HUMAN_REVIEW

                reason_text = (
                    f"The {profile.name} profile mandates {policy_action.value} for "
                    f"{cat_enum.value}{f' ({sub_str})' if sub_str else ''} with {sev_enum.value} severity."
                )

                det_id = f"det_{uuid.uuid4().hex[:12]}"
                detection = ContentDetection(
                    detection_id=det_id,
                    video_id=video_id,
                    scene_id=scene.scene_id,
                    category=cat_enum,
                    subtype=sub_str,
                    start_ms=start_ms,
                    end_ms=end_ms,
                    severity=sev_enum,
                    policy_action=policy_action,
                    description=ev.description,
                    reason=reason_text,
                    confidence=float(ev.confidence),
                    requires_action=(policy_action != PolicyAction.ALLOW),
                    audience_profile_id=profile.profile_id,
                    agent=self.name,
                    created_at=datetime.now(timezone.utc),
                )
                scene_detections.append(detection)
                all_detections.append(detection)

            # Determine overall action for scene
            if not scene_detections:
                overall_action = PolicyAction.ALLOW
            else:
                overall_action = max(
                    (d.policy_action for d in scene_detections),
                    key=lambda a: ACTION_PRIORITY.get(a, 0),
                )

            scene_analyses.append(
                SceneContentAnalysis(
                    scene_id=scene.scene_id,
                    overall_action=overall_action,
                    detections=scene_detections,
                )
            )

        # 7. Create Run metadata
        completed_at = datetime.now(timezone.utc)
        action_scenes_count = sum(1 for sa in scene_analyses if sa.overall_action != PolicyAction.ALLOW)
        run_record = ContentAnalysisRun(
            run_id=f"run_{uuid.uuid4().hex[:12]}",
            video_id=video_id,
            audience_profile_id=profile.profile_id,
            started_at=started_at,
            completed_at=completed_at,
            status="completed",
            scenes_processed=len(scenes),
            detections_count=len(all_detections),
            scenes_requiring_action=action_scenes_count,
            agent_model=getattr(self.detection_service, "model_name", "gemini-2.5-flash"),
        )

        # 8. Operational Persistence (Firestore first)
        await self.detection_repo.save_detections(
            video_id=video_id,
            detections=all_detections,
            run=run_record,
        )
        await self.video_repo.update_status(video_id, VideoStatus.CONTENT_ANALYZED)

        # 9. Analytical Indexing (ClickHouse memory)
        if self.ch_detection_repo:
            try:
                await self.ch_detection_repo.delete_by_video_id(video_id)
                await self.ch_detection_repo.insert_detections(video_id, all_detections)
                logger.info(f"[ContentDetectionAgent] Successfully indexed {len(all_detections)} detections into ClickHouse.")
            except Exception as e:
                logger.error(
                    f"[ContentDetectionAgent] ClickHouse detection indexing failed: {e}. "
                    "Firestore operational records remain safely preserved."
                )

        duration_sec = time.perf_counter() - start_time
        logger.info(
            f"[ContentDetectionAgent] Finished content analysis for video '{video_id}' in {duration_sec:.2f}s "
            f"(scenes={len(scenes)}, detections={len(all_detections)}, vertex_calls={vertex_calls}, "
            f"context_calls={context_tool_calls}, scenes_requiring_action={action_scenes_count})"
        )

        resp = DetectContentResponse(
            video_id=video_id,
            audience_profile_id=profile.profile_id,
            status="content_analyzed",
            scene_count=len(scenes),
            detections_count=len(all_detections),
            scenes_requiring_action=action_scenes_count,
        )

        return AgentExecutionResult(
            agent_name=self.name,
            success=True,
            summary=f"Detected {len(all_detections)} sensitive items across {len(scenes)} scenes.",
            data=resp.model_dump(),
        )

    def _parse_category(self, raw_cat: str) -> ContentCategory:
        clean = raw_cat.strip().lower()
        for cat in ContentCategory:
            if cat.value == clean:
                return cat
        if "profan" in clean or "swear" in clean or "language" in clean:
            return ContentCategory.LANGUAGE
        if "kiss" in clean or "romance" in clean or "intima" in clean:
            return ContentCategory.INTIMACY
        if "sex" in clean:
            return ContentCategory.SEXUAL_CONTENT
        if "graphic" in clean or "gore" in clean:
            return ContentCategory.GRAPHIC_VIOLENCE
        if "violen" in clean or "fight" in clean:
            return ContentCategory.GENERAL_VIOLENCE
        if "drug" in clean or "smoke" in clean or "alcohol" in clean or "substance" in clean:
            return ContentCategory.SUBSTANCE_USE
        if "disturb" in clean or "horror" in clean or "wound" in clean:
            return ContentCategory.DISTURBING_IMAGERY
        if "cultur" in clean or "relig" in clean:
            return ContentCategory.CULTURAL_SENSITIVITY
        return ContentCategory.LANGUAGE

    def _parse_subtype(self, raw_subtype: Optional[str]) -> Optional[str]:
        if not raw_subtype:
            return None
        clean = raw_subtype.strip().lower()
        for sub in LanguageSubtype:
            if sub.value == clean:
                return sub.value
        return clean

    def _parse_severity(self, raw_sev: str) -> ContentSeverity:
        clean = raw_sev.strip().lower()
        if "high" in clean or "severe" in clean:
            return ContentSeverity.HIGH
        if "med" in clean:
            return ContentSeverity.MEDIUM
        return ContentSeverity.LOW
