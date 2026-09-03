import time
import hashlib
from datetime import datetime, timezone
from typing import List, Optional, Dict, Any

from app.agents.base import BaseAgent
from app.agents.interfaces import AgentContext, AgentExecutionResult
from app.models.enums import VideoStatus, PolicyAction
from app.models.detection import (
    SensitiveMoment,
    ContentDetection,
    VideoUnderstandingAnalysis,
    VideoInputReference,
    VideoInputType,
    DetectContentResponse,
)
from app.models.audience_profile import AudienceProfile
from app.models.policy import MarketPolicy
from app.repositories.interfaces.video_repository import IVideoRepository
from app.repositories.interfaces.audience_profile_repository import IAudienceProfileRepository
from app.repositories.interfaces.content_detection_repository import IContentDetectionRepository
from app.repositories.interfaces.clickhouse_detection_repository import IClickHouseContentDetectionIndexRepository
from app.services.agentic_video_understanding_service import (
    AgenticVideoUnderstandingService,
    VideoAnalysisCoordinator,
)
from app.services.source_media_cache_service import SourceMediaCacheService
from app.core.exceptions import (
    VideoNotFoundError,
    AudienceProfileNotFoundError,
)
from app.config.logging import get_logger

logger = get_logger(__name__)


class SafeCutVideoUnderstandingAgent(BaseAgent):
    """
    Primary SafeCut Video Understanding Agent powered by Gemini 3.7 Flash Agentic Video Understanding.
    
    Replaces legacy multi-step manual video search (SceneUnderstandingAgent, ContentDetectionAgent,
    NarrativeUnderstandingAgent, VisualIntervalRefinementAgent).
    
    Directly extracts:
    - Precise temporal millisecond boundaries
    - Sensitive categories and violation reasons
    - Character identities and spoken dialogue
    - Preceding and following narrative context
    - Dramatic purpose and emotional intent
    - Story preservation invariants for downstream AdaptationPlannerAgent
    """

    def __init__(
        self,
        video_repository: IVideoRepository,
        audience_profile_repository: IAudienceProfileRepository,
        content_detection_repository: IContentDetectionRepository,
        understanding_service: Optional[AgenticVideoUnderstandingService] = None,
        coordinator: Optional[VideoAnalysisCoordinator] = None,
        clickhouse_detection_repository: Optional[IClickHouseContentDetectionIndexRepository] = None,
        source_media_cache: Optional[SourceMediaCacheService] = None,
        market_policy: Optional[MarketPolicy] = None,
        name: str = "SafeCutVideoUnderstandingAgent",
        model: Optional[str] = None,
    ) -> None:
        super().__init__(name=name, model=model)
        self.video_repo = video_repository
        self.profile_repo = audience_profile_repository
        self.detection_repo = content_detection_repository
        self.understanding_service = understanding_service or AgenticVideoUnderstandingService(
            model_name=model
        )
        self.coordinator = coordinator or VideoAnalysisCoordinator(service=self.understanding_service)
        self.ch_detection_repo = clickhouse_detection_repository
        self.source_media_cache = source_media_cache
        self.market_policy = market_policy

    def _compute_fingerprint(
        self,
        video_id: str,
        profile_id: str,
        model_name: str,
        video_duration_ms: Optional[int] = None,
    ) -> str:
        """Computes a deterministic fingerprint for idempotency caching."""
        data = f"{video_id}:{profile_id}:{model_name}:{video_duration_ms or 0}:v1_agentic"
        return hashlib.sha256(data.encode("utf-8")).hexdigest()[:16]

    async def execute(self, context: AgentContext) -> AgentExecutionResult:
        """Implements BaseAgent interface."""
        return await self.run(context)

    async def run(self, context: AgentContext) -> AgentExecutionResult:
        """
        Executes Gemini Agentic Video Understanding for the given video context.
        """
        video_id = context.video_id
        start_time = time.perf_counter()
        force = context.metadata.get("force", False)
        audience_profile_id = context.metadata.get("audience_profile_id", "FAMILY")

        logger.info(
            f"[{self.name}] Starting Agentic Video Understanding for video_id='{video_id}', "
            f"profile='{audience_profile_id}', force={force}"
        )

        # 1. Validate video exists
        video_record = None
        if hasattr(self.video_repo, "get_by_id"):
            video_record = await self.video_repo.get_by_id(video_id)
        elif hasattr(self.video_repo, "get_video"):
            video_record = await self.video_repo.get_video(video_id)

        if not video_record:
            raise VideoNotFoundError(video_id)

        # 2. Retrieve audience profile
        profile = None
        if self.profile_repo:
            try:
                profile = await self.profile_repo.get_profile(audience_profile_id)
            except Exception:
                profile = None

        if not profile:
            profile = AudienceProfile(
                profile_id=audience_profile_id,
                name=audience_profile_id.capitalize(),
                description=f"Standard policy for {audience_profile_id}",
                policies={},
                category_rules={},
            )

        # 3. Check idempotency cache if force=False
        fingerprint = self._compute_fingerprint(
            video_id=video_id,
            profile_id=profile.profile_id,
            model_name=self.understanding_service.model_name,
            video_duration_ms=video_record.duration_ms,
        )

        if not force:
            existing_analysis = await self.detection_repo.get_latest_analysis(
                video_id=video_id, audience_profile_id=profile.profile_id
            )
            if existing_analysis and existing_analysis.status == "completed":
                logger.info(
                    f"[{self.name}] Reusing cached agentic analysis '{existing_analysis.analysis_id}' "
                    f"for video '{video_id}' ({existing_analysis.detections_count} moments)."
                )
                resp = DetectContentResponse(
                    video_id=video_id,
                    audience_profile_id=profile.profile_id,
                    status="content_analyzed",
                    detections_count=existing_analysis.detections_count,
                    scenes_requiring_action=existing_analysis.scenes_requiring_action,
                )
                return AgentExecutionResult(
                    agent_name=self.name,
                    success=True,
                    summary=f"Reusing {existing_analysis.detections_count} cached sensitive moments for profile '{profile.name}'.",
                    data=resp.model_dump(),
                )

        # 4. Resolve video input reference
        video_input = None
        gcs_uri = None
        if video_record.object_path and str(video_record.object_path).startswith("gs://"):
            gcs_uri = str(video_record.object_path)
        elif video_record.bucket and video_record.object_path:
            gcs_uri = f"gs://{video_record.bucket}/{str(video_record.object_path).lstrip('/')}"
        elif video_record.source_url and "storage.googleapis.com/" in str(video_record.source_url):
            from urllib.parse import urlparse
            parsed = urlparse(str(video_record.source_url))
            path_parts = parsed.path.lstrip("/").split("/")
            if len(path_parts) >= 2:
                bucket_name = path_parts[0]
                obj_key = "/".join(path_parts[1:])
                gcs_uri = f"gs://{bucket_name}/{obj_key}"
        elif video_record.source_url and str(video_record.source_url).startswith("gs://"):
            gcs_uri = str(video_record.source_url)

        if gcs_uri:
            video_input = VideoInputReference(
                input_type=VideoInputType.GCS,
                uri=gcs_uri,
                duration_ms=video_record.duration_ms,
            )
        elif self.source_media_cache:
            try:
                local_path = await self.source_media_cache.ensure_source_video(video_id=video_id)
                if local_path and os.path.exists(local_path):
                    video_input = VideoInputReference(
                        input_type=VideoInputType.LOCAL,
                        uri=local_path,
                        duration_ms=video_record.duration_ms,
                    )
            except Exception as e:
                logger.warning(f"[{self.name}] Local cache lookup warning: {e}")

        if not video_input:
            video_input = VideoInputReference(
                input_type=VideoInputType.YOUTUBE if ("youtube.com" in (video_record.source_url or "") or "youtu.be" in (video_record.source_url or "")) else VideoInputType.UPLOAD,
                uri=video_record.source_url or f"video_{video_id}",
                duration_ms=video_record.duration_ms,
            )

        # 5. Execute Agentic Video Understanding via Coordinator
        market_policy = context.metadata.get("market_policy") or self.market_policy
        market_policy_id = context.metadata.get("policy_id") or (market_policy.policy_id if market_policy else None)
        if not market_policy and market_policy_id:
            try:
                from app.repositories.firestore.policy_repository import FirestorePolicyRepository
                market_policy = await FirestorePolicyRepository().get_by_id(market_policy_id)
            except Exception as e:
                logger.warning(f"[{self.name}] Error loading policy {market_policy_id}: {e}")

        analysis: VideoUnderstandingAnalysis = await self.coordinator.analyze(
            video_id=video_id,
            video_input=video_input,
            profile=profile,
            video_duration_ms=video_record.duration_ms,
            market_policy=market_policy,
        )
        analysis.fingerprint = fingerprint

        # 6. Operational Persistence in Firestore
        await self.detection_repo.save_analysis(video_id=video_id, analysis=analysis)
        await self.detection_repo.save_detections(
            video_id=video_id,
            detections=analysis.detections,
            run=analysis,
        )

        # Update video record state
        if hasattr(self.video_repo, "update_status"):
            await self.video_repo.update_status(video_id, VideoStatus.CONTENT_ANALYZED)

        # 7. Analytical Indexing into ClickHouse (Non-blocking)
        if self.ch_detection_repo and analysis.detections:
            try:
                # Convert SensitiveMoment to ContentDetection for ClickHouse schema
                compat_detections = [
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
                    for m in analysis.detections
                ]
                await self.ch_detection_repo.delete_by_video_id(video_id)
                await self.ch_detection_repo.insert_detections(video_id, compat_detections)
                logger.info(
                    f"[{self.name}] Successfully indexed {len(compat_detections)} sensitive moments into ClickHouse Cloud."
                )
            except Exception as ch_err:
                logger.warning(
                    f"[{self.name}] ClickHouse indexing non-fatal error: {ch_err}. Firestore truth preserved."
                )

        duration_sec = time.perf_counter() - start_time
        logger.info(
            f"[{self.name}] Completed Agentic Video Understanding for video '{video_id}' in {duration_sec:.2f}s "
            f"({len(analysis.detections)} moments found, {analysis.scenes_requiring_action} requiring action)."
        )

        resp = DetectContentResponse(
            video_id=video_id,
            audience_profile_id=profile.profile_id,
            status="content_analyzed",
            scene_count=len(analysis.detections),
            detections_count=len(analysis.detections),
            scenes_requiring_action=analysis.scenes_requiring_action,
        )

        return AgentExecutionResult(
            agent_name=self.name,
            success=True,
            summary=f"Discovered {len(analysis.detections)} sensitive moments using Gemini 3.7 Flash Agentic Video Understanding.",
            data=resp.model_dump(),
        )
