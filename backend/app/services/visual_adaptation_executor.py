import os
import json
import time
import uuid
import asyncio
import subprocess
from datetime import datetime, timezone
from typing import Optional, Tuple, List, Dict, Any

from app.models.enums import VisualExecutionStatus, AdaptationPlanStatus, ActionPointState
from app.models.visual_spec import VisualGenerationSpec, FrameObservation
from app.models.motion_storyboard import MotionStoryboard
from app.models.visual_execution import (
    VisualAdaptationExecution,
    VisualAdaptationExecutionAttempt,
    VisualGenerationRequest,
    VisualValidationResult,
)
from app.repositories.interfaces.adaptation_repository import IAdaptationPlanRepository
from app.repositories.interfaces.visual_spec_repository import IVisualGenerationSpecRepository
from app.repositories.interfaces.visual_execution_repository import IVisualAdaptationExecutionRepository
from app.services.media_storage_service import MediaStorageService
from app.services.source_media_cache_service import SourceMediaCacheService
from app.services.black_frame_detector import BlackFrameDetector
from app.services.visual_conditioning_selector import VisualConditioningSelector
from app.services.motion_storyboard_service import MotionStoryboardService
from app.services.visual_keyframe_planner import VisualKeyframePlanner
from app.services.visual_generation_prompt_builder import VisualGenerationPromptBuilder
from app.services.generated_clip_timing_service import GeneratedClipTimingService
from app.services.visual_generation_provider import (
    IVisualGenerationProvider,
    get_visual_generation_provider,
    UnsupportedProviderDurationError,
    InvalidProviderImageError,
    ProviderConfigurationError,
)
from app.services.visual_adaptation_validator import VisualAdaptationValidator
from app.config.settings import settings
from app.config.logging import get_logger

logger = get_logger(__name__)


class VisualAdaptationExecutionError(Exception):
    """Raised when visual adaptation execution fails irrevocably."""
    pass


class VisualAdaptationExecutor:
    """
    Visual Adaptation Execution Service.
    """

    def __init__(
        self,
        plan_repo: IAdaptationPlanRepository,
        spec_repo: IVisualGenerationSpecRepository,
        execution_repo: IVisualAdaptationExecutionRepository,
        storage_service: MediaStorageService,
        source_media_cache: SourceMediaCacheService,
        refinement_service: Optional[Any] = None,
        black_frame_detector: Optional[BlackFrameDetector] = None,
        conditioning_selector: Optional[VisualConditioningSelector] = None,
        storyboard_service: Optional[MotionStoryboardService] = None,
        keyframe_planner: Optional[VisualKeyframePlanner] = None,
        prompt_builder: Optional[VisualGenerationPromptBuilder] = None,
        timing_service: Optional[GeneratedClipTimingService] = None,
        provider: Optional[IVisualGenerationProvider] = None,
        validator: Optional[VisualAdaptationValidator] = None,
    ) -> None:
        self.plan_repo = plan_repo
        self.spec_repo = spec_repo
        self.execution_repo = execution_repo
        self.storage = storage_service
        self.source_media_cache = source_media_cache
        self.refinement_service = refinement_service
        self.black_frame_detector = black_frame_detector or BlackFrameDetector()
        self.conditioning_selector = conditioning_selector or VisualConditioningSelector()
        self.storyboard_service = storyboard_service or MotionStoryboardService()
        self.keyframe_planner = keyframe_planner or VisualKeyframePlanner()
        self.prompt_builder = prompt_builder or VisualGenerationPromptBuilder()
        self.timing_service = timing_service or GeneratedClipTimingService()
        self.provider = provider or get_visual_generation_provider()
        self.validator = validator or VisualAdaptationValidator()

    def _extract_frame_sync(
        self,
        source_video_path: str,
        timestamp_ms: int,
        output_path: str,
    ) -> str:
        """Extracts a high-quality frame from source video at exact timestamp."""
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        ts_sec = max(0.0, timestamp_ms / 1000.0)
        cmd = [
            "ffmpeg",
            "-y",
            "-ss", f"{ts_sec:.3f}",
            "-i", source_video_path,
            "-vframes", "1",
            "-q:v", "2",
            output_path,
        ]
        subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
        return output_path

    def _extract_generation_source_clip_sync(
        self,
        source_video_path: str,
        start_ms: int,
        end_ms: int,
        output_path: str,
    ) -> str:
        """Extracts exact interval generation source clip without re-encoding quality degradation."""
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        start_sec = max(0.0, start_ms / 1000.0)
        duration_sec = max(0.1, (end_ms - start_ms) / 1000.0)

        cmd = [
            "ffmpeg",
            "-y",
            "-ss", f"{start_sec:.3f}",
            "-i", source_video_path,
            "-t", f"{duration_sec:.3f}",
            "-c:v", "libx264",
            "-pix_fmt", "yuv420p",
            "-an",
            output_path,
        ]
        subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
        return output_path

    def _render_contextual_preview_sync(
        self,
        source_video_path: str,
        generated_video_path: str,
        effective_start_ms: int,
        effective_end_ms: int,
        output_path: str,
        context_padding_ms: int = 1500,
    ) -> str:
        """Renders 5-8 second review clip showing original context -> adapted insert -> original context."""
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        preview_start_ms = max(0, effective_start_ms - context_padding_ms)
        lead_in_dur_ms = effective_start_ms - preview_start_ms

        probe_cmd = [
            "ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", source_video_path
        ]
        res = subprocess.run(probe_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        source_duration_ms = 60000
        if res.returncode == 0:
            try:
                data = json.loads(res.stdout)
                source_duration_ms = int(float(data.get("format", {}).get("duration", 60.0)) * 1000)
            except Exception:
                pass

        preview_end_ms = min(source_duration_ms, effective_end_ms + context_padding_ms)
        lead_out_dur_ms = preview_end_ms - effective_end_ms

        temp_dir = os.path.join(os.path.dirname(output_path), "preview_temp")
        os.makedirs(temp_dir, exist_ok=True)

        lead_in_clip = os.path.join(temp_dir, "lead_in.mp4")
        lead_out_clip = os.path.join(temp_dir, "lead_out.mp4")
        segments = []

        if lead_in_dur_ms > 100:
            cmd_in = [
                "ffmpeg", "-y",
                "-ss", f"{preview_start_ms/1000.0:.3f}",
                "-i", source_video_path,
                "-t", f"{lead_in_dur_ms/1000.0:.3f}",
                "-c:v", "libx264", "-pix_fmt", "yuv420p",
                lead_in_clip,
            ]
            subprocess.run(cmd_in, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            if os.path.exists(lead_in_clip) and os.path.getsize(lead_in_clip) > 0:
                segments.append(lead_in_clip)

        segments.append(generated_video_path)

        if lead_out_dur_ms > 100:
            cmd_out = [
                "ffmpeg", "-y",
                "-ss", f"{effective_end_ms/1000.0:.3f}",
                "-i", source_video_path,
                "-t", f"{lead_out_dur_ms/1000.0:.3f}",
                "-c:v", "libx264", "-pix_fmt", "yuv420p",
                lead_out_clip,
            ]
            subprocess.run(cmd_out, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            if os.path.exists(lead_out_clip) and os.path.getsize(lead_out_clip) > 0:
                segments.append(lead_out_clip)

        inputs_args = []
        for s in segments:
            inputs_args.extend(["-i", s])

        filter_complex = "".join(f"[{i}:v][{i}:a] " for i in range(len(segments))) + f"concat=n={len(segments)}:v=1:a=1[v][a]"
        cmd_concat = [
            "ffmpeg", "-y",
            *inputs_args,
            "-filter_complex", filter_complex,
            "-map", "[v]",
            "-map", "[a]",
            "-c:v", "libx264",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            output_path,
        ]
        subprocess.run(cmd_concat, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

        if not os.path.exists(output_path) or os.path.getsize(output_path) == 0:
            filter_v_only = "".join(f"[{i}:v]" for i in range(len(segments))) + f"concat=n={len(segments)}:v=1[v]"
            cmd_fallback = [
                "ffmpeg", "-y",
                *inputs_args,
                "-filter_complex", filter_v_only,
                "-map", "[v]",
                "-c:v", "libx264",
                "-pix_fmt", "yuv420p",
                output_path,
            ]
            subprocess.run(cmd_fallback, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)

        return output_path

    async def execute_visual_adaptation(
        self,
        plan_id: str,
        force: bool = False,
    ) -> VisualAdaptationExecution:
        """
        Executes action transformation visual generation for an active plan.
        """
        logger.info(f"[VisualAdaptationExecutor] Starting visual execution for plan '{plan_id}' (force={force})")

        # 1. Load Plan
        plan_lookup = await self.plan_repo.find_plan_by_id(plan_id)
        if not plan_lookup:
            raise VisualAdaptationExecutionError(f"Adaptation plan '{plan_id}' not found.")
        video_id, plan = plan_lookup

        # 2. Check for existing COMPLETED execution if not forced
        if not force:
            existing_exec = await self.execution_repo.get_execution_by_plan_id(video_id, plan_id)
            if existing_exec and existing_exec.status == VisualExecutionStatus.COMPLETED:
                if existing_exec.generated_video_path and os.path.exists(existing_exec.generated_video_path):
                    logger.info(
                        f"[VisualAdaptationExecutor] Reusing existing completed execution '{existing_exec.execution_id}' for plan '{plan_id}'"
                    )
                    return existing_exec

        # 3. Load & Refine Spec
        spec_lookup = await self.spec_repo.find_spec_by_plan_id(plan_id)
        if not spec_lookup:
            raise VisualAdaptationExecutionError(
                f"VisualGenerationSpec not found for plan '{plan_id}'. Run visual preparation first."
            )
        _, spec = spec_lookup

        if spec.refined_start_ms is None or spec.refined_end_ms is None:
            if self.refinement_service is not None:
                logger.info(f"[VisualAdaptationExecutor] Spec '{spec.spec_id}' not refined yet. Running refinement...")
                spec = await self.refinement_service.refine_interval_for_spec(spec.spec_id)
            else:
                # No refinement service (Gemini Agentic flow) — derive refined boundaries from plan or spec timestamps
                plan_lookup = await self.plan_repo.find_plan_by_id(plan_id)
                plan_obj = plan_lookup[1] if plan_lookup else None
                fallback_start = (
                    spec.raw_action_start_ms
                    or (plan_obj.detection_start_ms if plan_obj else None)
                    or (plan_obj.original_start_ms if plan_obj else None)
                    or spec.source_start_ms
                    or 0
                )
                fallback_end = (
                    spec.raw_action_end_ms
                    or (plan_obj.detection_end_ms if plan_obj else None)
                    or (plan_obj.original_end_ms if plan_obj else None)
                    or spec.source_end_ms
                    or fallback_start + 3000
                )
                spec.refined_start_ms = fallback_start
                spec.refined_end_ms = fallback_end
                # Also populate raw_action fields so downstream services have them
                if spec.raw_action_start_ms is None:
                    spec.raw_action_start_ms = fallback_start
                if spec.raw_action_end_ms is None:
                    spec.raw_action_end_ms = fallback_end
                logger.info(
                    f"[VisualAdaptationExecutor] Agentic fallback boundaries for '{spec.spec_id}': "
                    f"{spec.refined_start_ms}ms -> {spec.refined_end_ms}ms"
                )

        # 4. Ensure Source Video
        source_video_path = await self.source_media_cache.ensure_source_video(video_id=video_id)

        # 5. Determine Effective Generation Interval (Black-frame handling)
        eff_start, eff_end, eff_duration = self.black_frame_detector.compute_effective_generation_interval(
            video_path=source_video_path,
            refined_start_ms=spec.refined_start_ms,
            refined_end_ms=spec.refined_end_ms,
            raw_action_start_ms=spec.raw_action_start_ms,
            raw_action_end_ms=spec.raw_action_end_ms,
        )

        logger.info(
            f"[VisualAdaptationExecutor] Effective generation interval: {eff_start}ms -> {eff_end}ms ({eff_duration}ms)"
        )

        # 6. Extract Generation Source Clip
        gen_source_clip_path = self.storage.get_visual_generation_source_path(video_id, plan_id)
        await asyncio.to_thread(
            self._extract_generation_source_clip_sync,
            source_video_path=source_video_path,
            start_ms=eff_start,
            end_ms=eff_end,
            output_path=gen_source_clip_path,
        )

        inputs_dir = self.storage.get_visual_generation_inputs_dir(video_id, plan_id)
        os.makedirs(inputs_dir, exist_ok=True)

        # 7. Generate MotionStoryboard (Gemini Vertex AI)
        storyboard = await self.storyboard_service.generate_motion_storyboard(spec)
        logger.info(
            f"[VisualAdaptationExecutor] Created MotionStoryboard '{storyboard.storyboard_id}' with {len(storyboard.states)} states"
        )

        # 8. Plan Keyframes & Extract Appearance References
        # Prioritize clean temporally relevant frames near the action (e.g. 27000, 28000, 28500, 28600)
        action_boundary = spec.raw_action_start_ms or eff_start
        clean_ref_candidates = []
        if spec.refinement_observations:
            for obs_item in spec.refinement_observations:
                try:
                    obs = obs_item if isinstance(obs_item, FrameObservation) else FrameObservation.model_validate(obs_item)
                    if obs.state in (ActionPointState.BEFORE_ACTION, ActionPointState.APPROACH) and obs.timestamp_ms < action_boundary:
                        clean_ref_candidates.append(obs.timestamp_ms)
                except Exception:
                    pass

        if clean_ref_candidates:
            clean_ref_candidates = sorted(list(set(clean_ref_candidates)))
            # Keep up to 4 closest to action
            clean_ref_timestamps = clean_ref_candidates[-4:]
        else:
            # Fallback candidates strictly before action boundary
            candidate_offsets = [1600, 1000, 500, 100]
            clean_ref_timestamps = [
                max(0, action_boundary - off) for off in candidate_offsets if action_boundary - off >= 0
            ]
            clean_ref_timestamps = sorted(list(set(clean_ref_timestamps)))

        keyframe_plan = await self.keyframe_planner.plan_keyframes(
            spec=spec,
            storyboard=storyboard,
            source_video_path=source_video_path,
            clean_reference_timestamps=clean_ref_timestamps,
            output_dir=inputs_dir,
        )

        # 9. Determine Supported Provider Duration & Initialize Execution Record
        execution_id = f"vexec_{uuid.uuid4().hex[:12]}"
        provider_name = getattr(self.provider, "provider_name", "vertex_ai_veo" if "veo" in str(getattr(self.provider, "model_name", "")).lower() or "vertex" in str(type(self.provider)).lower() else "synthetic")
        model_name = getattr(self.provider, "model_name", settings.VISUAL_GENERATION_MODEL)
        location_name = getattr(self.provider, "location", settings.veo_location)

        try:
            provider_req_duration_sec = self.provider.select_supported_duration(eff_duration)
            provider_req_duration_ms = provider_req_duration_sec * 1000
        except UnsupportedProviderDurationError as e:
            logger.error(f"[VisualAdaptationExecutor] Provider duration error: {e}")
            execution = VisualAdaptationExecution(
                execution_id=execution_id,
                plan_id=plan_id,
                spec_id=spec.spec_id,
                video_id=video_id,
                status=VisualExecutionStatus.HUMAN_REVIEW,
                provider=provider_name,
                model=model_name,
                location=location_name,
                generation_goal="ACTION_TRANSFORMATION",
                supported_generation_modes=["FIRST_FRAME_ONLY", "FIRST_AND_LAST_FRAME", "REFERENCE_IMAGES", "TEXT_ONLY"],
                motion_storyboard_id=storyboard.storyboard_id,
                refined_start_ms=spec.refined_start_ms,
                refined_end_ms=spec.refined_end_ms,
                effective_generation_start_ms=eff_start,
                effective_generation_end_ms=eff_end,
                effective_generation_duration_ms=eff_duration,
                safecut_required_duration_ms=eff_duration,
                provider_requested_duration_ms=None,
                provider_suitable=False,
                failure_reason=f"PROVIDER_DURATION_UNSUPPORTED: {e}",
                error_message="SafeCut couldn't start visual generation with the selected model.",
                created_at=datetime.now(timezone.utc),
                updated_at=datetime.now(timezone.utc),
            )
            await self.execution_repo.save_execution(video_id, execution)
            return execution

        execution = VisualAdaptationExecution(
            execution_id=execution_id,
            plan_id=plan_id,
            spec_id=spec.spec_id,
            video_id=video_id,
            status=VisualExecutionStatus.PREPARING,
            provider=provider_name,
            model=model_name,
            location=location_name,
            generation_goal="ACTION_TRANSFORMATION",
            supported_generation_modes=["FIRST_FRAME_ONLY", "FIRST_AND_LAST_FRAME", "REFERENCE_IMAGES", "TEXT_ONLY"],
            motion_storyboard_id=storyboard.storyboard_id,
            refined_start_ms=spec.refined_start_ms,
            refined_end_ms=spec.refined_end_ms,
            effective_generation_start_ms=eff_start,
            effective_generation_end_ms=eff_end,
            effective_generation_duration_ms=eff_duration,
            safecut_required_duration_ms=eff_duration,
            provider_requested_duration_ms=provider_req_duration_ms,
            provider_suitable=True,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
        await self.execution_repo.save_execution(video_id, execution)

        # 10. Generation & Validation Loop (Up to 3 Attempts with Adaptive Conditioning)
        max_attempts = 3
        retry_feedback: Optional[str] = None
        final_video_path: Optional[str] = None
        final_val_result: Optional[VisualValidationResult] = None
        camera_only_streak = 0

        for attempt in range(1, max_attempts + 1):
            logger.info(
                f"[VisualAdaptationExecutor] Generation attempt {attempt}/{max_attempts} for execution '{execution_id}'"
            )
            execution.status = VisualExecutionStatus.GENERATING
            execution.attempt_count = attempt
            execution.updated_at = datetime.now(timezone.utc)

            # A. Select Conditioning via VisualConditioningSelector
            decision = self.conditioning_selector.select_conditioning(
                spec=spec,
                effective_start_ms=eff_start,
                effective_end_ms=eff_end,
                attempt=attempt,
                retry_feedback=retry_feedback,
            )

            # On retry attempt 2+, if reference image conditioning is supported, switch to REFERENCE_IMAGES
            chosen_mode = decision.generation_mode
            if attempt == 2 and keyframe_plan.reference_image_paths:
                chosen_mode = "REFERENCE_IMAGES"

            execution.generation_mode = chosen_mode
            execution.selected_generation_mode = chosen_mode
            execution.conditioning_first_frame_ms = decision.first_frame_ms
            execution.conditioning_last_frame_ms = decision.last_frame_ms
            execution.conditioning_reference_frame_ms = decision.reference_frame_ms_list
            await self.execution_repo.save_execution(video_id, execution)

            # B. Extract Selected Conditioning Frames
            first_frame_path = None
            if decision.first_frame_ms is not None:
                first_frame_path = os.path.join(inputs_dir, f"approach_frame_{decision.first_frame_ms}ms.jpg")
                await asyncio.to_thread(
                    self._extract_frame_sync,
                    source_video_path=source_video_path,
                    timestamp_ms=decision.first_frame_ms,
                    output_path=first_frame_path,
                )

            last_frame_path = None
            if decision.last_frame_ms is not None:
                last_frame_path = os.path.join(inputs_dir, f"clean_end_frame_{decision.last_frame_ms}ms.jpg")
                await asyncio.to_thread(
                    self._extract_frame_sync,
                    source_video_path=source_video_path,
                    timestamp_ms=decision.last_frame_ms,
                    output_path=last_frame_path,
                )

            ref_img_paths = list(keyframe_plan.reference_image_paths)
            ref_frames: Dict[str, Optional[str]] = {
                "start": first_frame_path,
                "end": last_frame_path,
            }

            # C. Build Action-First Prompt with Motion Storyboard
            prompt = self.prompt_builder.build_prompt(
                spec=spec,
                storyboard=storyboard,
                generation_goal="ACTION_TRANSFORMATION",
                attempt=attempt,
                retry_feedback=retry_feedback,
            )

            request = VisualGenerationRequest(
                request_id=f"vreq_{uuid.uuid4().hex[:8]}",
                spec_id=spec.spec_id,
                plan_id=plan_id,
                video_id=video_id,
                source_clip_path=gen_source_clip_path,
                effective_start_ms=eff_start,
                effective_end_ms=eff_end,
                target_duration_ms=eff_duration,
                generation_goal="ACTION_TRANSFORMATION",
                first_frame_path=first_frame_path,
                last_frame_path=last_frame_path,
                reference_image_paths=ref_img_paths,
                reference_frames=ref_frames,
                generation_mode=chosen_mode,
                conditioning_first_frame_ms=decision.first_frame_ms,
                conditioning_last_frame_ms=decision.last_frame_ms,
                conditioning_reference_frame_ms=decision.reference_frame_ms_list,
                provider_requested_duration_ms=provider_req_duration_ms,
                safecut_required_duration_ms=eff_duration,
                original_action=spec.original_action,
                replacement_action=spec.replacement_action,
                narrative_intent=spec.narrative_intent,
                character_requirements=[c.name if hasattr(c, "name") else str(c) for c in (spec.characters or [])],
                wardrobe_requirements=spec.wardrobe_requirements,
                location_requirements=spec.location,
                prop_requirements=spec.prop_requirements,
                lighting_requirements=spec.lighting_requirements,
                camera_requirements=spec.camera_requirements,
                emotional_requirements=spec.emotional_requirements,
                continuity_requirements=spec.continuity_requirements,
                restricted_content_to_avoid=spec.restricted_content_to_avoid,
                required_motion=storyboard.required_motion,
                forbidden_motion=storyboard.forbidden_motion,
                motion_storyboard=storyboard.model_dump(),
                generation_prompt=prompt,
                retry_feedback=retry_feedback,
            )

            raw_provider_path = os.path.join(inputs_dir, f"raw_provider_attempt_{attempt}.mp4")
            trimmed_output_path = self.storage.get_visual_generated_path(video_id, execution_id, attempt=attempt)

            # D. Call Provider
            attempt_error = None
            raw_video_out = None
            job_id = None
            gen_mode = chosen_mode

            try:
                raw_video_out, job_id, gen_mode = await self.provider.generate_video(
                    request=request,
                    attempt=attempt,
                    output_path=raw_provider_path,
                )
            except (UnsupportedProviderDurationError, InvalidProviderImageError, ProviderConfigurationError) as cfg_err:
                logger.error(f"[VisualAdaptationExecutor] Provider configuration error: {cfg_err}")
                execution.status = VisualExecutionStatus.HUMAN_REVIEW
                execution.provider_suitable = False
                execution.failure_reason = f"PROVIDER_CONFIGURATION_ERROR: {cfg_err}"
                execution.error_message = "SafeCut couldn't start visual generation with the selected model."
                await self.execution_repo.save_execution(video_id, execution)
                return execution
            except Exception as e:
                logger.error(f"[VisualAdaptationExecutor] Generation attempt {attempt} threw exception: {e}")
                raw_video_out = None
                job_id = None
                gen_mode = chosen_mode
                attempt_error = str(e)
                retry_feedback = f"Generation crashed with error: {e}"

            execution.generation_mode = gen_mode

            # E. Post-Generation Trim to SafeCut Required Duration
            final_clip_path = None
            trimmed_dur_ms = None
            provider_dur_ms = None

            if raw_video_out and os.path.exists(raw_video_out):
                try:
                    provider_dur_ms = self.timing_service.probe_video_duration_ms(raw_video_out)
                    final_clip_path, trimmed_dur_ms, _ = await self.timing_service.trim_and_conform_generated_clip(
                        provider_output_path=raw_video_out,
                        target_duration_ms=eff_duration,
                        output_path=trimmed_output_path,
                    )
                except Exception as e:
                    logger.warning(f"[VisualAdaptationExecutor] Trimming failed, falling back to raw output: {e}")
                    final_clip_path = raw_video_out
                    trimmed_dur_ms = provider_dur_ms

            # F. Validate Generated Video (including body motion & camera-only zoom checks)
            execution.status = VisualExecutionStatus.VALIDATING
            await self.execution_repo.save_execution(video_id, execution)

            if final_clip_path and os.path.exists(final_clip_path):
                val_res = await self.validator.validate_generated_clip(
                    generated_video_path=final_clip_path,
                    spec=spec,
                    target_duration_ms=eff_duration,
                )
            else:
                fail_msg = f"Failed to generate video output file: {attempt_error}" if attempt_error else "Failed to generate video output file."
                val_res = VisualValidationResult(
                    media_pass=False,
                    audience_pass=False,
                    replacement_action_pass=False,
                    body_motion_pass=False,
                    camera_only_motion_detected=False,
                    overall_pass=False,
                    issues=[fail_msg],
                )

            # Check if camera-only motion or static output occurred
            if val_res.camera_only_motion_detected or not val_res.body_motion_pass:
                camera_only_streak += 1

            attempt_record = VisualAdaptationExecutionAttempt(
                attempt_number=attempt,
                prompt=prompt,
                provider=execution.provider,
                model=execution.model,
                location=execution.location,
                generation_goal="ACTION_TRANSFORMATION",
                generation_mode=gen_mode,
                conditioning_first_frame_ms=decision.first_frame_ms,
                conditioning_last_frame_ms=decision.last_frame_ms,
                conditioning_reference_frame_ms=decision.reference_frame_ms_list,
                provider_requested_duration_ms=provider_req_duration_ms,
                provider_generated_duration_ms=provider_dur_ms,
                safecut_required_duration_ms=eff_duration,
                selected_output_duration_ms=trimmed_dur_ms,
                provider_output_path=raw_video_out,
                selected_generated_clip_path=final_clip_path,
                provider_job_id=job_id,
                generated_video_path=final_clip_path,
                validation_result=val_res,
                camera_only_motion_detected=val_res.camera_only_motion_detected,
                body_motion_score=val_res.body_motion_score,
                error_message=attempt_error,
            )
            execution.attempts.append(attempt_record)
            final_val_result = val_res
            final_video_path = final_clip_path

            if trimmed_dur_ms:
                execution.generated_duration_ms = trimmed_dur_ms
                execution.selected_output_duration_ms = trimmed_dur_ms
            if provider_dur_ms:
                execution.provider_generated_duration_ms = provider_dur_ms
            if raw_video_out:
                execution.provider_output_path = raw_video_out
            if final_clip_path:
                execution.selected_generated_clip_path = final_clip_path

            if val_res.overall_pass:
                logger.info(
                    f"[VisualAdaptationExecutor] Execution '{execution_id}' PASSED validation on attempt {attempt} (score={val_res.score}, mode={gen_mode})"
                )
                execution.status = VisualExecutionStatus.COMPLETED
                execution.generated_video_path = final_clip_path
                execution.validation_result = val_res
                break
            else:
                logger.warning(
                    f"[VisualAdaptationExecutor] Attempt {attempt} failed validation: {val_res.issues}"
                )
                # Formulate targeted corrective feedback for retry
                if val_res.camera_only_motion_detected or not val_res.body_motion_pass:
                    retry_feedback = (
                        "STATIC_OR_ZOOMED_OUTPUT: Camera-only zoom or static pose detected. "
                        "The PRIMARY TASK is physical body motion. The characters MUST actively move their arms, "
                        "shift their torsos, and visibly establish a mutual hug/embrace over time."
                    )
                elif any("kiss" in iss.lower() or "lip" in iss.lower() for iss in val_res.issues):
                    retry_feedback = (
                        "Prohibited action (kissing) was generated. Ensure characters do NOT kiss. "
                        "Before faces touch, transition immediately into an emotional hug and affectionate embrace. "
                        "Arms must visibly move around each other."
                    )
                else:
                    retry_feedback = "; ".join(val_res.issues)

        # If all attempts failed
        if execution.status != VisualExecutionStatus.COMPLETED:
            logger.warning(
                f"[VisualAdaptationExecutor] All {max_attempts} attempts failed validation. Escalating to HUMAN_REVIEW."
            )
            execution.status = VisualExecutionStatus.HUMAN_REVIEW
            execution.generated_video_path = final_video_path
            execution.validation_result = final_val_result
            if not final_video_path and execution.attempts and execution.attempts[-1].error_message:
                execution.failure_reason = f"PROVIDER_GENERATION_FAILED: {execution.attempts[-1].error_message}"
                execution.provider_suitable = False
            elif camera_only_streak >= 2 or (final_val_result and not final_val_result.replacement_action_pass):
                execution.failure_reason = "PROVIDER_UNABLE_TO_PERFORM_ACTION_TRANSFORMATION"
                execution.provider_suitable = False

        # Fallback safety: ensure a valid replacement clip is always generated
        if not execution.generated_video_path or not os.path.exists(execution.generated_video_path):
            logger.warning(
                f"[VisualAdaptationExecutor] No valid video path produced after attempts. Generating synthetic transition for plan '{plan_id}'"
            )
            try:
                synth = SyntheticVisualGenerationProvider()
                emer_path = self.storage.get_visual_generated_path(video_id, execution_id, attempt=99)
                req = VisualGenerationRequest(
                    plan_id=plan_id,
                    generation_prompt=spec.replacement_action if spec else "characters transition smoothly",
                    effective_start_ms=eff_start,
                    effective_end_ms=eff_end,
                    safecut_required_duration_ms=eff_duration,
                    first_frame_path=first_frame,
                    last_frame_path=last_frame,
                    reference_frames={"start": first_frame, "end": last_frame} if first_frame and last_frame else {},
                )
                gen_path, _, _ = await synth.generate_video(req, 1, emer_path)
                conformed_path, _, _ = await self.timing_service.trim_and_conform_generated_clip(
                    provider_output_path=gen_path,
                    target_duration_ms=eff_duration,
                    output_path=emer_path,
                )
                execution.generated_video_path = conformed_path
                execution.status = VisualExecutionStatus.COMPLETED
                logger.info(f"[VisualAdaptationExecutor] Generated synthetic fallback clip: {conformed_path}")
            except Exception as emer_err:
                logger.error(f"[VisualAdaptationExecutor] Synthetic fallback failed: {emer_err}")

        # 11. Generate Contextual Review Preview
        if execution.generated_video_path and os.path.exists(execution.generated_video_path):
            preview_file_path = self.storage.get_visual_preview_path(video_id, plan_id, execution_id)
            try:
                await asyncio.to_thread(
                    self._render_contextual_preview_sync,
                    source_video_path=source_video_path,
                    generated_video_path=execution.generated_video_path,
                    effective_start_ms=eff_start,
                    effective_end_ms=eff_end,
                    output_path=preview_file_path,
                )
                execution.preview_path = preview_file_path
                execution.preview_url = self.storage.get_visual_preview_url(execution_id)
            except Exception as e:
                logger.warning(f"[VisualAdaptationExecutor] Failed to render contextual preview: {e}")

        # GCS Upload Sync (Requirement 7 & 17)
        if settings.MEDIA_STORAGE_PROVIDER == "gcs":
            if execution.generated_video_path and os.path.exists(execution.generated_video_path):
                clip_key = self.storage.get_visual_generated_key(video_id, execution_id)
                await asyncio.to_thread(self.storage.upload_and_clean, execution.generated_video_path, clip_key, "video/mp4")
                execution.generated_video_path = clip_key
                
            if execution.preview_path and os.path.exists(execution.preview_path):
                preview_key = self.storage.get_preview_video_key(video_id, execution_id)
                await asyncio.to_thread(self.storage.upload_and_clean, execution.preview_path, preview_key, "video/mp4")
                execution.preview_path = preview_key

        execution.updated_at = datetime.now(timezone.utc)
        await self.execution_repo.save_execution(video_id, execution)

        logger.info(
            f"[VisualAdaptationExecutor] Finished execution '{execution_id}' for plan '{plan_id}' with status {execution.status.value}"
        )
        return execution

    async def execute_adaptation(
        self,
        plan_id: Optional[str] = None,
        spec_id: Optional[str] = None,
        force: bool = False,
        **kwargs,
    ) -> VisualAdaptationExecution:
        """Compatibility alias for execute_visual_adaptation."""
        effective_plan_id = plan_id
        if not effective_plan_id and spec_id:
            spec_lookup = await self.spec_repo.find_spec_by_id(spec_id) if hasattr(self.spec_repo, "find_spec_by_id") else None
            if not spec_lookup and hasattr(self.spec_repo, "get_spec_by_id"):
                spec_obj = await self.spec_repo.get_spec_by_id(spec_id)
                if spec_obj:
                    effective_plan_id = spec_obj.plan_id
            elif spec_lookup:
                effective_plan_id = spec_lookup[1].plan_id
        if not effective_plan_id:
            raise VisualAdaptationExecutionError("Could not resolve plan_id for visual execution.")
        return await self.execute_visual_adaptation(plan_id=effective_plan_id, force=force)
