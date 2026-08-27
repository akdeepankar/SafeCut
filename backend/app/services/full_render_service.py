import os
import uuid
import subprocess
import asyncio
from app.config.settings import settings
from typing import Optional, Dict, Any, List
from datetime import datetime, timezone

from app.models.enums import AdaptationRenderStatus, ExecutionStatus, AdaptationStrategy
from app.models.render import AdaptationRender, RenderValidationResult
from app.models.execution import AdaptationExecution
from app.repositories.interfaces.render_repository import IAdaptationRenderRepository
from app.repositories.interfaces.execution_repository import IAdaptationExecutionRepository
from app.repositories.interfaces.video_repository import IVideoRepository
from app.services.media_storage_service import MediaStorageService
from app.services.full_render_validator import FullRenderValidator
from app.services.source_media_cache_service import SourceMediaCacheService
from app.config.logging import get_logger

logger = get_logger(__name__)


class FullRenderService:
    """
    Service responsible for assembling and validating full-length adapted renders.
    Muxes the canonical source video stream with the adapted blended audio timeline.
    """

    def __init__(
        self,
        execution_repo: IAdaptationExecutionRepository,
        video_repo: IVideoRepository,
        render_repo: IAdaptationRenderRepository,
        storage_service: Optional[MediaStorageService] = None,
        validator: Optional[FullRenderValidator] = None,
        source_media_cache: Optional[SourceMediaCacheService] = None,
    ) -> None:
        self.execution_repo = execution_repo
        self.video_repo = video_repo
        self.render_repo = render_repo
        self.storage = storage_service or MediaStorageService()
        self.validator = validator or FullRenderValidator()
        self.source_media_cache = source_media_cache or SourceMediaCacheService(
            video_repo=video_repo, storage_service=self.storage
        )

    def _probe_duration_ms(self, file_path: str) -> int:
        """Probes container duration in milliseconds using ffprobe."""
        cmd = [
            "ffprobe",
            "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            file_path,
        ]
        try:
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True)
            sec = float(res.stdout.strip())
            return int(sec * 1000)
        except Exception as e:
            logger.warning(f"[FullRenderService] ffprobe duration failed for {file_path}: {e}")
            return 0

    def _mux_video_and_audio(self, source_video_path: str, blended_audio_path: str, output_path: str) -> bool:
        """
        Muxes video and audio using FFmpeg.
        First tries video stream copy (-c:v copy).
        If stream copy fails or container is incompatible, falls back to libx264 re-encode.
        """
        os.makedirs(os.path.dirname(output_path), exist_ok=True)

        # Attempt 1: Stream copy video
        cmd_copy = [
            "ffmpeg",
            "-y",
            "-i", source_video_path,
            "-i", blended_audio_path,
            "-map", "0:v:0",
            "-map", "1:a:0",
            "-c:v", "copy",
            "-c:a", "aac",
            "-b:a", "192k",
            "-shortest",
            "-movflags", "+faststart",
            output_path,
        ]

        logger.info(f"[FullRenderService] Attempting video stream copy mux: {' '.join(cmd_copy)}")
        res = subprocess.run(cmd_copy, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if res.returncode == 0 and os.path.exists(output_path) and os.path.getsize(output_path) > 0:
            logger.info(f"[FullRenderService] Stream copy mux succeeded for {output_path}")
            return True

        logger.warning(f"[FullRenderService] Stream copy mux failed (returncode {res.returncode}): {res.stderr}. Retrying with libx264 re-encode.")

        # Attempt 2: Re-encode video
        cmd_encode = [
            "ffmpeg",
            "-y",
            "-i", source_video_path,
            "-i", blended_audio_path,
            "-map", "0:v:0",
            "-map", "1:a:0",
            "-c:v", "libx264",
            "-pix_fmt", "yuv420p",
            "-preset", "fast",
            "-crf", "18",
            "-c:a", "aac",
            "-b:a", "192k",
            "-shortest",
            "-movflags", "+faststart",
            output_path,
        ]

        logger.info(f"[FullRenderService] Attempting libx264 re-encode mux: {' '.join(cmd_encode)}")
        res = subprocess.run(cmd_encode, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if res.returncode == 0 and os.path.exists(output_path) and os.path.getsize(output_path) > 0:
            logger.info(f"[FullRenderService] libx264 re-encode mux succeeded for {output_path}")
            return True

        logger.error(f"[FullRenderService] FFmpeg re-encode mux failed: {res.stderr}")
        return False

    async def render_execution(self, execution_id: str, force: bool = False) -> AdaptationRender:
        """
        Generates a full-length adapted MP4 video for a completed adaptation execution.
        """
        logger.info(f"[FullRenderService] Starting render for execution '{execution_id}' (force={force})")

        # 1. Retrieve and validate Execution
        lookup = await self.execution_repo.find_execution_by_id(execution_id)
        if not lookup:
            raise ValueError(f"Execution '{execution_id}' not found.")
        video_id, execution = lookup

        if execution.status != ExecutionStatus.COMPLETED:
            raise ValueError(
                f"Execution '{execution_id}' is not COMPLETED (current status: '{execution.status.value}')."
            )

        # 2. Re-use existing completed render if !force
        if not force:
            existing = await self.render_repo.get_latest_render_for_execution(video_id, execution_id)
            if existing and existing.status == AdaptationRenderStatus.COMPLETED:
                if existing.output_path and os.path.exists(existing.output_path) and os.path.getsize(existing.output_path) > 0:
                    logger.info(f"[FullRenderService] Reusing existing completed render '{existing.render_id}' for execution '{execution_id}'")
                    return existing

        # 3. Retrieve and validate Source Assets
        if hasattr(self.video_repo, "get_by_id"):
            video_rec = await self.video_repo.get_by_id(video_id)
        elif hasattr(self.video_repo, "get_video"):
            video_rec = await self.video_repo.get_video(video_id)
        else:
            video_rec = None

        if not video_rec:
            raise ValueError(f"Video '{video_id}' not found.")

        # Ensure canonical source video is cached and valid
        source_video_path = await self.source_media_cache.ensure_source_video(video_id=video_id)

        blended_audio_path_key = execution.blended_audio_path or self.storage.get_blended_audio_key(video_id, execution_id)
        try:
            blended_audio_path = await asyncio.to_thread(self.storage.download_if_needed, blended_audio_path_key)
        except FileNotFoundError:
            raise FileNotFoundError(f"Blended audio file not found at {blended_audio_path_key}")

        # 4. Determine original duration
        original_duration_ms = video_rec.duration_ms if video_rec.duration_ms > 0 else self._probe_duration_ms(source_video_path)

        # 5. Initialize Render entity
        render_id = f"render_{uuid.uuid4().hex[:12]}"
        output_path = self.storage.get_full_render_path(video_id, render_id)
        output_url = self.storage.get_full_render_url(render_id)

        render = AdaptationRender(
            render_id=render_id,
            execution_id=execution_id,
            plan_id=execution.plan_id,
            video_id=video_id,
            strategy=execution.strategy,
            status=AdaptationRenderStatus.RENDERING,
            output_path=output_path,
            output_url=output_url,
            original_duration_ms=original_duration_ms,
            adaptations_applied=1,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
        await self.render_repo.save_render(video_id, render)

        # 6. Execute Muxing
        try:
            mux_ok = await asyncio.to_thread(
                self._mux_video_and_audio,
                source_video_path,
                blended_audio_path,
                output_path,
            )
            if not mux_ok:
                raise RuntimeError("FFmpeg muxing failed to generate output MP4.")

            # 7. Validate Render Output
            render.status = AdaptationRenderStatus.VALIDATING
            val_result = await asyncio.to_thread(
                self.validator.validate_render,
                output_path=output_path,
                source_video_path=source_video_path,
                planned_start_ms=execution.planned_start_ms,
                planned_end_ms=execution.planned_end_ms,
                expected_duration_ms=original_duration_ms,
            )

            render.validation_result = val_result
            render.final_duration_ms = val_result.final_duration_ms
            render.video_stream_preserved = val_result.video_stream_preserved

            if val_result.is_valid:
                render.status = AdaptationRenderStatus.COMPLETED
                logger.info(
                    f"[FullRenderService] Full render '{render_id}' completed successfully: "
                    f"duration={render.final_duration_ms}ms, size={os.path.getsize(output_path)} bytes."
                )
                if settings.MEDIA_STORAGE_PROVIDER == "gcs":
                    render_key = self.storage.get_full_render_key(video_id, render_id)
                    await asyncio.to_thread(self.storage.upload_and_clean, output_path, render_key, "video/mp4")
                    output_path = render_key
                    render.output_path = render_key
            else:
                render.status = AdaptationRenderStatus.FAILED
                render.error_message = f"Render validation failed: {'; '.join(val_result.issues)}"
                logger.error(f"[FullRenderService] Full render '{render_id}' validation failed: {render.error_message}")

        except Exception as e:
            logger.exception(f"[FullRenderService] Render execution failed for '{render_id}': {e}")
            render.status = AdaptationRenderStatus.FAILED
            render.error_message = str(e)

        render.updated_at = datetime.now(timezone.utc)
        await self.render_repo.save_render(video_id, render)
        return render
