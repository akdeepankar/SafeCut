import os
import uuid
import time
from datetime import datetime, timezone
from app.config.settings import settings
from typing import Optional, Dict, Any, List

from app.models.enums import (
    AdaptationStrategy,
    AdaptationPlanStatus,
    ExecutionStatus,
    TimingFit,
)
from app.models.adaptation import AdaptationPlan
from app.models.execution import (
    AdaptationExecution,
    ExecutionAttemptRecord,
    ValidationResult,
)
from app.core.exceptions import (
    AdaptationPlanNotFoundError,
    AdaptationPlanSupersededError,
    UnsupportedAdaptationStrategyError,
    AdaptationExecutionFailedError,
    VideoNotFoundError,
)
from app.repositories.interfaces.video_repository import IVideoRepository
from app.repositories.interfaces.adaptation_repository import IAdaptationPlanRepository
from app.repositories.interfaces.execution_repository import IAdaptationExecutionRepository
from app.repositories.interfaces.scene_repository import ISceneRepository
from app.repositories.interfaces.narrative_repository import INarrativeAnalysisRepository
from app.repositories.interfaces.transcript_repository import ITranscriptRepository
from app.services.media_storage_service import MediaStorageService
from app.services.audio_extraction_service import AudioExtractionService
from app.services.speech_generation_service import SpeechGenerationService, _measure_audio_duration_ms
from app.services.voice_match_service import VoiceMatchService
from app.services.audio_timing_service import AudioTimingService
from app.services.audio_replacement_service import AudioReplacementService
from app.services.audio_preview_service import AudioPreviewService
from app.services.audio_adaptation_validator import AudioAdaptationValidator
from app.config.logging import get_logger

logger = get_logger(__name__)


class AudioAdaptationExecutor:
    """
    Orchestrates end-to-end execution of DIALOGUE_REPLACEMENT adaptation plans:
    1. Plan & Dialogue validation
    2. Speaker voice matching & clean reference audio extraction
    3. Emotion- and duration-aware speech generation with voice-matching retry loop
    4. Safe tempo correction
    5. Smooth non-destructive audio track replacement
    6. Contextual preview video rendering
    7. Multi-pillar quality validation
    8. Execution persistence
    """

    def __init__(
        self,
        video_repository: IVideoRepository,
        adaptation_plan_repository: IAdaptationPlanRepository,
        execution_repository: IAdaptationExecutionRepository,
        scene_repository: Optional[ISceneRepository] = None,
        narrative_repository: Optional[INarrativeAnalysisRepository] = None,
        transcript_repository: Optional[ITranscriptRepository] = None,
        storage_service: Optional[MediaStorageService] = None,
        extraction_service: Optional[AudioExtractionService] = None,
        speech_service: Optional[SpeechGenerationService] = None,
        voice_match_service: Optional[VoiceMatchService] = None,
        timing_service: Optional[AudioTimingService] = None,
        replacement_service: Optional[AudioReplacementService] = None,
        preview_service: Optional[AudioPreviewService] = None,
        validator: Optional[AudioAdaptationValidator] = None,
    ) -> None:
        self.video_repo = video_repository
        self.plan_repo = adaptation_plan_repository
        self.exec_repo = execution_repository
        self.scene_repo = scene_repository
        self.narrative_repo = narrative_repository
        self.transcript_repo = transcript_repository
        self.storage = storage_service or MediaStorageService()
        self.extraction_service = extraction_service or AudioExtractionService(self.storage)
        self.speech_service = speech_service or SpeechGenerationService()
        self.voice_match_service = voice_match_service or VoiceMatchService()
        self.timing_service = timing_service or AudioTimingService()
        self.replacement_service = replacement_service or AudioReplacementService()
        self.preview_service = preview_service or AudioPreviewService()
        self.validator = validator or AudioAdaptationValidator()

    async def _resolve_plan(self, plan_id: str, video_id: Optional[str] = None) -> tuple[str, AdaptationPlan]:
        """Resolves plan and video_id from repositories."""
        if video_id:
            plan = await self.plan_repo.get_plan(video_id, plan_id)
            if plan:
                return video_id, plan

        # If video_id not supplied or not found under given video_id, search
        found = await self.plan_repo.find_plan_by_id(plan_id)
        if not found:
            raise AdaptationPlanNotFoundError(plan_id)
        return found[0], found[1]

    async def execute_plan(
        self,
        plan_id: str,
        video_id: Optional[str] = None,
        force: bool = False,
        voice_name: Optional[str] = None,
    ) -> AdaptationExecution:
        """Executes the dialogue adaptation pipeline for a given adaptation plan."""
        start_time = time.perf_counter()
        vid_id, plan = await self._resolve_plan(plan_id, video_id)

        logger.info(
            f"[AudioAdaptationExecutor] Starting execution for plan '{plan_id}' "
            f"(video='{vid_id}', strategy={plan.strategy.value}, status={plan.status.value}, force={force})"
        )

        # 1. Plan Eligibility Checks
        if plan.status == AdaptationPlanStatus.SUPERSEDED:
            logger.warning(
                f"[AudioAdaptationExecutor] Rejection: Plan '{plan_id}' is SUPERSEDED by '{plan.superseded_by_plan_id}'."
            )
            raise AdaptationPlanSupersededError(plan_id, plan.superseded_by_plan_id)

        if plan.strategy != AdaptationStrategy.DIALOGUE_REPLACEMENT:
            logger.warning(
                f"[AudioAdaptationExecutor] Rejection: Plan strategy '{plan.strategy.value}' is unsupported for automated audio execution."
            )
            raise UnsupportedAdaptationStrategyError(plan.strategy.value)

        # 2. Idempotency without force=True
        if not force:
            existing_exec = await self.exec_repo.get_latest_execution_for_plan(vid_id, plan_id)
            if existing_exec and existing_exec.status == ExecutionStatus.COMPLETED:
                logger.info(
                    f"[AudioAdaptationExecutor] Returning existing COMPLETED execution '{existing_exec.execution_id}' for plan '{plan_id}'"
                )
                return existing_exec

        # 3. Resolve Target Interval & Spoken Text (Must use planned_audio_* interval)
        planned_start = plan.planned_audio_start_ms if plan.planned_audio_start_ms is not None else plan.original_start_ms
        planned_end = plan.planned_audio_end_ms if plan.planned_audio_end_ms is not None else plan.original_end_ms
        target_dur_ms = max(50, planned_end - planned_start)

        replacement_text = (
            plan.adapted_spoken_text or
            plan.replacement_target_text or
            plan.replacement_content or
            ""
        )
        original_text = (
            plan.original_spoken_text or
            plan.original_target_text or
            plan.original_content or
            ""
        )
        full_adapted_sent = plan.full_adapted_sentence or replacement_text

        execution_id = f"exec_{uuid.uuid4().hex[:12]}"
        self.storage.ensure_video_media_dirs(vid_id)

        video_rec = await self.video_repo.get_by_id(vid_id)
        source_url = video_rec.source_url if video_rec else None

        # 4. Extract Source Audio Interval & Context
        extracted_ctx = await self.extraction_service.extract_adaptation_context(
            video_id=vid_id,
            plan_id=plan_id,
            planned_start_ms=planned_start,
            planned_end_ms=planned_end,
            source_url=source_url,
        )

        # 5. Resolve Speaker Voice Matching Context & Reference Audio
        scene = None
        if self.scene_repo and plan.scene_id:
            try:
                scene = await self.scene_repo.get_scene(vid_id, plan.scene_id)
            except Exception as e:
                logger.debug(f"[AudioAdaptationExecutor] Scene retrieval fallback: {e}")

        narrative = None
        if self.narrative_repo:
            try:
                narratives = await self.narrative_repo.get_analyses(video_id=vid_id, scene_id=plan.scene_id)
                if narratives:
                    narrative = narratives[0]
            except Exception as e:
                logger.debug(f"[AudioAdaptationExecutor] Narrative retrieval fallback: {e}")

        transcript = None
        if self.transcript_repo:
            try:
                transcript = await self.transcript_repo.get_by_video_id(vid_id)
            except Exception as e:
                logger.debug(f"[AudioAdaptationExecutor] Transcript retrieval fallback: {e}")

        voice_ctx = self.voice_match_service.resolve_voice_context(
            video_id=vid_id,
            plan=plan,
            source_audio_path=extracted_ctx.source_audio_path,
            scene=scene,
            narrative=narrative,
            transcript=transcript,
        )

        # 6. Speech Generation and Timing Retry Loop (Max 3 attempts)
        history_attempts: List[ExecutionAttemptRecord] = []
        final_speech_path: Optional[str] = None
        final_duration_ms = 0
        final_timing_fit = TimingFit.POOR
        speaking_rate = 1.0

        for attempt_num in range(1, 4):
            speech_out_path = self.storage.get_generated_speech_path(
                vid_id, plan_id, execution_id, attempt=attempt_num
            )
            
            gen_res = await self.speech_service.generate_speech(
                text=replacement_text,
                output_path=speech_out_path,
                language="en",
                emotional_tone=voice_ctx.emotional_tone,
                target_duration_ms=target_dur_ms,
                speaker=voice_ctx.speaker,
                reference_audio_path=voice_ctx.reference_audio_path or extracted_ctx.target_audio_path,
                audio_requirements=voice_ctx.audio_requirements,
                speaking_rate=speaking_rate,
                speaker_description=voice_ctx.speaker_description,
                estimated_pitch_hz=voice_ctx.estimated_pitch_hz,
            )

            actual_dur_ms = gen_res.get("duration_ms", _measure_audio_duration_ms(speech_out_path))
            timing_fit, diff_ratio = self.timing_service.classify_timing(target_dur_ms, actual_dur_ms)

            logger.info(
                f"[AudioAdaptationExecutor] Attempt {attempt_num}/3 for plan '{plan_id}': "
                f"duration={actual_dur_ms}ms (target={target_dur_ms}ms, fit={timing_fit.value}, diff={diff_ratio*100:.1f}%)"
            )

            # Apply safe FFmpeg tempo adjustment if off
            if timing_fit in [TimingFit.GOOD, TimingFit.ACCEPTABLE] or (0.10 < diff_ratio <= 0.60):
                tempo_adj_path = self.storage.get_generated_speech_path(
                    vid_id, plan_id, execution_id, attempt=attempt_num + 10
                )
                adjusted_path, adj_dur, adj_fit = await self.timing_service.adjust_tempo(
                    input_audio_path=speech_out_path,
                    output_audio_path=tempo_adj_path,
                    target_duration_ms=target_dur_ms,
                )
                if adj_fit in [TimingFit.GOOD, TimingFit.ACCEPTABLE]:
                    speech_out_path = adjusted_path
                    actual_dur_ms = adj_dur
                    timing_fit = adj_fit

            attempt_rec = ExecutionAttemptRecord(
                attempt_number=attempt_num,
                provider=gen_res.get("provider", "tts"),
                speaking_rate=speaking_rate,
                generated_duration_ms=actual_dur_ms,
                timing_fit=timing_fit,
                audio_path=speech_out_path,
            )
            history_attempts.append(attempt_rec)

            final_speech_path = speech_out_path
            final_duration_ms = actual_dur_ms
            final_timing_fit = timing_fit

            if timing_fit in [TimingFit.GOOD, TimingFit.ACCEPTABLE]:
                break

            # Adjust speaking rate for next attempt
            if actual_dur_ms > target_dur_ms:
                speaking_rate = min(1.6, speaking_rate * 1.25)
            else:
                speaking_rate = max(0.7, speaking_rate * 0.85)

        # 7. Audio Replacement & Blending
        blended_path = self.storage.get_blended_audio_path(vid_id, plan_id, execution_id)
        await self.replacement_service.blend_audio(
            source_audio_path=extracted_ctx.source_audio_path,
            replacement_audio_path=final_speech_path,
            planned_start_ms=planned_start,
            planned_end_ms=planned_end,
            output_blended_path=blended_path,
            crossfade_ms=15,
            video_id=vid_id,
            execution_id=execution_id,
        )

        # 8. Render Context Preview Video Clip
        preview_path = self.storage.get_preview_video_path(vid_id, plan_id, execution_id)
        source_video = self.storage.get_source_video_path(vid_id)
        await self.preview_service.generate_preview(
            source_video_path=source_video,
            blended_audio_path=blended_path,
            planned_start_ms=planned_start,
            planned_end_ms=planned_end,
            output_preview_path=preview_path,
            source_url=source_url,
            video_id=vid_id,
        )
        
        # GCS Upload & Sync (Requirement 7 & 17)
        if settings.MEDIA_STORAGE_PROVIDER == "gcs":
            import asyncio
            speech_key = self.storage.get_generated_speech_key(vid_id, execution_id)
            blended_key = self.storage.get_blended_audio_key(vid_id, execution_id)
            preview_key = self.storage.get_preview_video_key(vid_id, execution_id)
            
            await asyncio.to_thread(self.storage.upload_and_clean, final_speech_path, speech_key, "audio/wav")
            await asyncio.to_thread(self.storage.upload_and_clean, blended_path, blended_key, "audio/wav")
            await asyncio.to_thread(self.storage.upload_and_clean, preview_path, preview_key, "video/mp4")
            
            final_speech_path = speech_key
            blended_path = blended_key
            preview_path = preview_key

        preview_url = self.storage.get_preview_url(execution_id)

        # 9. Multi-pillar Validation
        source_audio_dur_ms = _measure_audio_duration_ms(extracted_ctx.source_audio_path)
        val_result = self.validator.validate(
            plan=plan,
            replacement_text=replacement_text,
            full_adapted_sentence=full_adapted_sent,
            target_duration_ms=target_dur_ms,
            generated_duration_ms=final_duration_ms,
            audio_path=final_speech_path,
            timing_fit=final_timing_fit,
            blended_audio_path=blended_path,
            planned_start_ms=planned_start,
            planned_end_ms=planned_end,
            expected_total_duration_ms=source_audio_dur_ms,
            voice_match_quality=voice_ctx.voice_match_quality,
            voice_match_confidence=voice_ctx.voice_match_confidence,
        )

        # Resolve final execution status
        if val_result.overall_pass:
            status = ExecutionStatus.COMPLETED
        elif not val_result.text_pass or not val_result.audio_pass:
            status = ExecutionStatus.HUMAN_REVIEW
        else:
            status = ExecutionStatus.HUMAN_REVIEW if final_timing_fit == TimingFit.POOR else ExecutionStatus.COMPLETED

        elapsed_ms = (time.perf_counter() - start_time) * 1000
        logger.info(
            f"[AudioAdaptationExecutor] Execution '{execution_id}' completed with status={status.value} in {elapsed_ms:.2f}ms"
        )

        execution = AdaptationExecution(
            execution_id=execution_id,
            plan_id=plan_id,
            video_id=vid_id,
            scene_id=plan.scene_id,
            strategy=plan.strategy,
            status=status,
            planned_start_ms=planned_start,
            planned_end_ms=planned_end,
            target_duration_ms=target_dur_ms,
            original_spoken_text=original_text,
            replacement_spoken_text=replacement_text,
            full_adapted_sentence=full_adapted_sent,
            generated_duration_ms=final_duration_ms,
            timing_fit=final_timing_fit,
            generated_audio_path=final_speech_path,
            blended_audio_path=blended_path,
            preview_path=preview_path,
            preview_url=preview_url,
            validation_result=val_result,
            attempt_count=len(history_attempts),
            future_visual_requirement=True,
            provider_metadata={
                "provider": history_attempts[-1].provider if history_attempts else "tts",
                "sample_rate": extracted_ctx.sample_rate,
                "channels": extracted_ctx.channels,
                "elapsed_ms": elapsed_ms,
                "voice_match": {
                    "speaker": voice_ctx.speaker,
                    "reference_audio_path": voice_ctx.reference_audio_path,
                    "reference_duration_ms": voice_ctx.reference_duration_ms,
                    "estimated_pitch_hz": voice_ctx.estimated_pitch_hz,
                    "voice_match_quality": voice_ctx.voice_match_quality.value,
                    "voice_match_confidence": voice_ctx.voice_match_confidence.value,
                    "emotional_tone": voice_ctx.emotional_tone,
                },
            },
            history_attempts=history_attempts,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )

        # 9. Persist execution record in Firestore
        await self.exec_repo.save_execution(vid_id, execution)
        return execution
