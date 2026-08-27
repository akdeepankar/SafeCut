import os
import asyncio
from typing import Optional, List, Dict, Any, Tuple

from app.models.enums import ActionPointState, IntervalRefinementConfidence
from app.models.visual_spec import (
    VisualGenerationSpec,
    FrameObservation,
)
from app.services.media_storage_service import MediaStorageService
from app.services.source_media_cache_service import SourceMediaCacheService
from app.services.visual_frame_sampling_service import VisualFrameSamplingService
from app.services.gemini_visual_interval_service import GeminiVisualIntervalService
from app.repositories.interfaces.visual_spec_repository import IVisualGenerationSpecRepository
from app.config.settings import settings
from app.config.logging import get_logger

logger = get_logger(__name__)


class VisualIntervalRefinementError(Exception):
    """Exception raised during interval refinement operations."""
    pass


class VisualIntervalRefinementService:
    """
    Refines broad video detection intervals into precise visual action boundaries
    with adaptive context margins using coarse-to-fine frame sampling and multimodal AI analysis.
    """

    def __init__(
        self,
        spec_repo: IVisualGenerationSpecRepository,
        sampling_service: Optional[VisualFrameSamplingService] = None,
        gemini_service: Optional[GeminiVisualIntervalService] = None,
        source_media_cache: Optional[SourceMediaCacheService] = None,
        storage_service: Optional[MediaStorageService] = None,
    ) -> None:
        self.spec_repo = spec_repo
        self.sampling_service = sampling_service or VisualFrameSamplingService()
        self.gemini_service = gemini_service or GeminiVisualIntervalService()
        self.source_media_cache = source_media_cache
        self.storage = storage_service or MediaStorageService()

    def is_refinement_valid(self, spec: VisualGenerationSpec) -> bool:
        """Returns True if spec already contains complete and valid refined action timestamps."""
        return (
            spec.raw_action_start_ms is not None
            and spec.raw_action_end_ms is not None
            and spec.refined_start_ms is not None
            and spec.refined_end_ms is not None
            and spec.interval_refinement_confidence is not None
        )

    def requires_refinement(
        self,
        spec: VisualGenerationSpec,
        threshold_ms: Optional[int] = None,
        scene_duration_ms: Optional[int] = None,
    ) -> bool:
        """
        Determines whether a visual generation spec requires interval refinement before generation.
        Criteria:
        - If already validly refined -> False (reuse existing refinement)
        - Detection duration > threshold (e.g. VISUAL_REFINEMENT_THRESHOLD_MS = 5000ms) -> True
        - Scene duration is much larger than suspected sensitive action -> True
        - Detection confidence is based on scene-level understanding -> True
        - Start/end timestamps equal full scene boundaries -> True
        - Action timestamps have not already been verified -> True
        """
        if self.is_refinement_valid(spec):
            return False

        threshold = threshold_ms or getattr(settings, "VISUAL_REFINEMENT_THRESHOLD_MS", 5000)
        source_dur = spec.source_end_ms - spec.source_start_ms
        if source_dur >= threshold:
            return True

        if scene_duration_ms is not None and scene_duration_ms > 5000 and source_dur >= (scene_duration_ms * 0.8):
            return True

        if spec.interval_refinement_confidence is None:
            return True

        return False

    async def refine_interval_for_spec(
        self,
        spec_id: str,
        force: bool = False,
        discovery_frame_interval_ms: Optional[int] = None,
        boundary_refinement_interval_ms: Optional[int] = None,
    ) -> VisualGenerationSpec:
        """
        Refines the action boundaries for an existing VisualGenerationSpec.
        Updates and persists the spec in the repository.
        """
        logger.info(
            f"[VisualIntervalRefinementService] Starting interval refinement for spec '{spec_id}' "
            f"(force={force}, discovery_interval={discovery_frame_interval_ms}ms, boundary_refinement_interval={boundary_refinement_interval_ms}ms)"
        )

        # 1. Retrieve spec
        lookup = await self.spec_repo.find_spec_by_id(spec_id)
        if not lookup:
            raise VisualIntervalRefinementError(f"Visual generation spec '{spec_id}' not found.")
        video_id, spec = lookup

        # Check if already refined and not force
        if not force and self.is_refinement_valid(spec):
            logger.info(
                f"[VisualIntervalRefinementService] Spec '{spec_id}' already has refined interval "
                f"({spec.refined_start_ms}-{spec.refined_end_ms}ms). Reusing existing refinement."
            )
            return spec

        # 2. Ensure canonical source video exists
        if self.source_media_cache:
            source_video_path = await self.source_media_cache.ensure_source_video(video_id=video_id)
        else:
            source_video_path = self.storage.get_source_video_path(video_id)
            if not os.path.exists(source_video_path):
                raise FileNotFoundError(f"Source video file not found at: {source_video_path}")

        source_start_ms = spec.source_start_ms
        source_end_ms = spec.source_end_ms
        target_action = spec.original_action
        restricted_content = spec.restricted_content_to_avoid

        logger.info(
            f"[VisualIntervalRefinementService] Analyzing source window {source_start_ms}ms -> {source_end_ms}ms "
            f"for action: '{target_action}'"
        )

        all_observations: List[FrameObservation] = []

        # ==========================================
        # PASS 1: COARSE DISCOVERY SCAN (user-configured or ~500ms default)
        # ==========================================
        cand_duration = source_end_ms - source_start_ms
        if discovery_frame_interval_ms is not None and discovery_frame_interval_ms > 0:
            coarse_interval_ms = discovery_frame_interval_ms
        else:
            coarse_interval_ms = 1000 if cand_duration > 15000 else 500

        coarse_frames = await self.sampling_service.sample_coarse_frames(
            video_id=video_id,
            plan_id=spec.plan_id,
            source_video_path=source_video_path,
            start_ms=source_start_ms,
            end_ms=source_end_ms,
            interval_ms=coarse_interval_ms,
        )

        coarse_obs = await self.gemini_service.analyze_frame_sequence(
            target_action=target_action,
            restricted_content=restricted_content,
            frames=coarse_frames,
        )
        all_observations.extend(coarse_obs)

        # Filter active or relevant action points
        active_coarse = [o for o in coarse_obs if o.state == ActionPointState.ACTION_ACTIVE]

        if not active_coarse:
            # Fallback when no active action is found in coarse scan
            approach_or_ending = [
                o for o in coarse_obs if o.state in (ActionPointState.APPROACH, ActionPointState.ACTION_ENDING)
            ]
            if approach_or_ending:
                first_active_ts = min(o.timestamp_ms for o in approach_or_ending)
                last_active_ts = max(o.timestamp_ms for o in approach_or_ending)
                confidence_level = IntervalRefinementConfidence.MEDIUM
                requires_human_review = False
                score = 0.70
            else:
                logger.warning(
                    f"[VisualIntervalRefinementService] No action frames detected in coarse scan for spec '{spec_id}'. "
                    "Keeping original broad interval with LOW confidence and human review flag."
                )
                spec.raw_action_start_ms = source_start_ms
                spec.raw_action_end_ms = source_end_ms
                spec.refined_start_ms = source_start_ms
                spec.refined_end_ms = source_end_ms
                spec.refined_duration_ms = source_end_ms - source_start_ms
                spec.context_before_ms = 0
                spec.context_after_ms = 0
                spec.interval_refinement_confidence = IntervalRefinementConfidence.LOW
                spec.interval_refinement_score = 0.30
                spec.interval_refinement_method = "gemini_frame_sampling_coarse_to_fine"
                spec.requires_human_review = True
                spec.refinement_observations = [o.model_dump(mode="json") for o in coarse_obs]

                await self.spec_repo.save_spec(video_id, spec)
                return spec
        else:
            first_active_ts = min(o.timestamp_ms for o in active_coarse)
            last_active_ts = max(o.timestamp_ms for o in active_coarse)
            confidence_level = IntervalRefinementConfidence.HIGH
            requires_human_review = False
            score = sum(o.confidence for o in active_coarse) / max(1, len(active_coarse))

        logger.info(
            f"[VisualIntervalRefinementService] Coarse pass determined approximate action boundaries: "
            f"{first_active_ts}ms -> {last_active_ts}ms"
        )

        # ==========================================
        # PASS 2: FINE BOUNDARY SCANS (~100ms intervals)
        # ==========================================
        fine_interval_ms = boundary_refinement_interval_ms if (boundary_refinement_interval_ms is not None and boundary_refinement_interval_ms > 0) else 100

        # 2a. Start boundary refinement
        start_win_min = max(source_start_ms, first_active_ts - 500)
        start_win_max = min(source_end_ms, first_active_ts + 300)
        start_boundary_frames = await self.sampling_service.sample_boundary_frames(
            video_id=video_id,
            plan_id=spec.plan_id,
            source_video_path=source_video_path,
            stage="start_boundary",
            window_start_ms=start_win_min,
            window_end_ms=start_win_max,
            interval_ms=fine_interval_ms,
        )

        start_boundary_obs = await self.gemini_service.analyze_frame_sequence(
            target_action=target_action,
            restricted_content=restricted_content,
            frames=start_boundary_frames,
        )
        all_observations.extend(start_boundary_obs)

        # Determine precise raw_action_start_ms
        fine_start_active = [o for o in start_boundary_obs if o.state == ActionPointState.ACTION_ACTIVE]
        if fine_start_active:
            raw_action_start_ms = min(o.timestamp_ms for o in fine_start_active)
        else:
            raw_action_start_ms = first_active_ts

        # 2b. End boundary refinement
        end_win_min = max(raw_action_start_ms, last_active_ts - 300)
        end_win_max = min(source_end_ms, last_active_ts + 600)
        end_boundary_frames = await self.sampling_service.sample_boundary_frames(
            video_id=video_id,
            plan_id=spec.plan_id,
            source_video_path=source_video_path,
            stage="end_boundary",
            window_start_ms=end_win_min,
            window_end_ms=end_win_max,
            interval_ms=fine_interval_ms,
        )

        end_boundary_obs = await self.gemini_service.analyze_frame_sequence(
            target_action=target_action,
            restricted_content=restricted_content,
            frames=end_boundary_frames,
        )
        all_observations.extend(end_boundary_obs)

        # Determine precise raw_action_end_ms
        fine_end_active = [o for o in end_boundary_obs if o.state == ActionPointState.ACTION_ACTIVE]
        if fine_end_active:
            raw_action_end_ms = max(o.timestamp_ms for o in fine_end_active)
        else:
            fine_end_transition = [o for o in end_boundary_obs if o.state == ActionPointState.ACTION_ENDING]
            if fine_end_transition:
                raw_action_end_ms = max(o.timestamp_ms for o in fine_end_transition)
            else:
                raw_action_end_ms = last_active_ts

        # Boundary sanity validation
        if raw_action_start_ms >= raw_action_end_ms:
            raw_action_end_ms = min(source_end_ms, raw_action_start_ms + 1000)

        raw_action_start_ms = max(source_start_ms, raw_action_start_ms)
        raw_action_end_ms = min(source_end_ms, raw_action_end_ms)

        # ==========================================
        # STEP 3: ADAPTIVE CONTEXT MARGINS
        # ==========================================
        room_before = raw_action_start_ms - source_start_ms
        room_after = source_end_ms - raw_action_end_ms

        # Adaptive margins: aim for 600ms (500-1000ms allowed)
        target_margin_before = 600
        target_margin_after = 600

        context_before_ms = min(target_margin_before, max(0, room_before))
        context_after_ms = min(target_margin_after, max(0, room_after))

        refined_start_ms = raw_action_start_ms - context_before_ms
        refined_end_ms = raw_action_end_ms + context_after_ms
        refined_duration_ms = refined_end_ms - refined_start_ms

        # ==========================================
        # STEP 4: STRICT VALIDATION RULES (Section 15)
        # ==========================================
        assert source_start_ms <= refined_start_ms, "source_start_ms must be <= refined_start_ms"
        assert refined_start_ms < refined_end_ms, "refined_start_ms must be < refined_end_ms"
        assert refined_end_ms <= source_end_ms, "refined_end_ms must be <= source_end_ms"
        assert raw_action_start_ms >= refined_start_ms, "raw_action_start_ms must be >= refined_start_ms"
        assert raw_action_end_ms <= refined_end_ms, "raw_action_end_ms must be <= refined_end_ms"

        # Deduplicate and sort all observations for auditability
        seen_keys = set()
        unique_obs: List[Dict[str, Any]] = []
        for o in sorted(all_observations, key=lambda x: x.timestamp_ms):
            key = (o.timestamp_ms, o.state)
            if key not in seen_keys:
                seen_keys.add(key)
                unique_obs.append(o.model_dump(mode="json"))

        # Update spec fields
        spec.raw_action_start_ms = raw_action_start_ms
        spec.raw_action_end_ms = raw_action_end_ms
        spec.refined_start_ms = refined_start_ms
        spec.refined_end_ms = refined_end_ms
        spec.refined_duration_ms = refined_duration_ms
        spec.context_before_ms = context_before_ms
        spec.context_after_ms = context_after_ms
        spec.interval_refinement_confidence = confidence_level
        spec.interval_refinement_score = round(score, 3)
        spec.interval_refinement_method = "gemini_frame_sampling_coarse_to_fine"
        spec.requires_human_review = requires_human_review
        spec.refinement_observations = unique_obs

        # Persist updated spec
        await self.spec_repo.save_spec(video_id, spec)

        logger.info(
            f"[VisualIntervalRefinementService] Successfully refined spec '{spec_id}': "
            f"source={source_start_ms}-{source_end_ms}ms (12000ms) -> "
            f"raw={raw_action_start_ms}-{raw_action_end_ms}ms -> "
            f"refined={refined_start_ms}-{refined_end_ms}ms ({refined_duration_ms}ms) "
            f"context=[-{context_before_ms}ms, +{context_after_ms}ms] "
            f"confidence={confidence_level.value} score={score:.2f}"
        )

        return spec
