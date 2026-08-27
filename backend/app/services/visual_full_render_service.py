import asyncio
import json
import os
import subprocess
from app.config.settings import settings
import uuid
from typing import Optional, Dict, Any, Tuple

from app.models.enums import VisualExecutionStatus, VisualRenderStatus, HumanReviewStatus
from app.models.visual_execution import VisualAdaptationExecution
from app.models.visual_render import VisualAdaptationRender, VisualFullRenderValidationResult
from app.repositories.interfaces.visual_execution_repository import IVisualAdaptationExecutionRepository
from app.repositories.interfaces.visual_render_repository import IVisualRenderRepository
from app.repositories.interfaces.adaptation_repository import IAdaptationPlanRepository
from app.services.media_storage_service import MediaStorageService
from app.services.source_media_cache_service import SourceMediaCacheService
from app.services.visual_timing_service import VisualTimingService
from app.services.visual_full_render_validator import VisualFullRenderValidator
from app.config.logging import get_logger

logger = get_logger(__name__)


class VisualFullRenderService:
    """
    Renders full-length adapted videos by seamlessly splicing generated visual adaptations
    into the original source video while preserving the complete source audio timeline.
    """

    def __init__(
        self,
        execution_repo: IVisualAdaptationExecutionRepository,
        render_repo: IVisualRenderRepository,
        plan_repo: IAdaptationPlanRepository,
        storage_service: MediaStorageService,
        source_media_cache: SourceMediaCacheService,
        timing_service: Optional[VisualTimingService] = None,
        validator: Optional[VisualFullRenderValidator] = None,
    ) -> None:
        self.execution_repo = execution_repo
        self.render_repo = render_repo
        self.plan_repo = plan_repo
        self.storage_service = storage_service
        self.source_media_cache = source_media_cache
        self.timing_service = timing_service or VisualTimingService()
        self.validator = validator or VisualFullRenderValidator()

    def _probe_video(self, path: str) -> Dict[str, Any]:
        """Probes video metadata using ffprobe."""
        cmd = [
            "ffprobe",
            "-v", "error",
            "-show_entries", "stream=index,codec_name,codec_type,width,height,duration,r_frame_rate,channels",
            "-show_entries", "format=duration",
            "-of", "json",
            path,
        ]
        try:
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True)
            return json.loads(res.stdout)
        except Exception as e:
            logger.error(f"[VisualFullRenderService] ffprobe failed for {path}: {e}")
            return {"streams": [], "format": {}}

    async def render_full_visual_adaptation(
        self,
        execution_id: str,
        force: bool = False,
    ) -> VisualAdaptationRender:
        """
        Main entry point to construct a full-length render from a completed visual execution.
        """
        # 1. Retrieve execution
        lookup = await self.execution_repo.find_execution_by_id(execution_id)
        if not lookup:
            raise ValueError(f"Visual execution '{execution_id}' not found.")
        video_id, execution = lookup

        is_eligible = (
            execution.status == VisualExecutionStatus.COMPLETED
            or (
                execution.status == VisualExecutionStatus.HUMAN_REVIEW
                and (execution.human_review_status == HumanReviewStatus.APPROVED or execution.human_review_status == "APPROVED")
                and execution.render_approved is True
            )
        )
        if not is_eligible:
            if execution.status == VisualExecutionStatus.HUMAN_REVIEW:
                raise ValueError(
                    f"Visual execution '{execution_id}' has status 'HUMAN_REVIEW' and has not been approved for rendering. "
                    f"Please submit a review approval via POST /api/visual-executions/{execution_id}/review."
                )
            raise ValueError(
                f"Visual execution '{execution_id}' has status '{execution.status.value}', but must be 'COMPLETED' or 'APPROVED' to render."
            )

        # GCS staging download (Requirement 7 & 17)
        local_generated_video_path = await asyncio.to_thread(self.storage_service.download_if_needed, execution.generated_video_path)
        if not local_generated_video_path or not os.path.exists(local_generated_video_path):
            raise ValueError(f"Generated replacement video file not found at: {execution.generated_video_path}")


        # 2. Check existing render if not force
        if not force:
            existing_render = await self.render_repo.get_latest_render_for_execution(video_id, execution_id)
            if (
                existing_render
                and existing_render.status == VisualRenderStatus.COMPLETED
                and existing_render.output_path
                and os.path.exists(existing_render.output_path)
            ):
                logger.info(f"[VisualFullRenderService] Reusing existing completed render: {existing_render.render_id}")
                return existing_render

        # 3. Ensure original source video is cached locally
        source_video_path = await self.source_media_cache.ensure_source_video(video_id)
        if not os.path.exists(source_video_path):
            raise FileNotFoundError(f"Original source video not found for {video_id} at {source_video_path}")

        # 4. Generate unique render ID and target path
        render_id = f"vrender_{uuid.uuid4().hex[:12]}"
        output_path = self.storage_service.get_visual_render_output_path(video_id, render_id)
        output_url = self.storage_service.get_visual_render_output_url(render_id)
        os.makedirs(os.path.dirname(output_path), exist_ok=True)

        work_dir = os.path.join(self.storage_service.get_visual_dir(video_id), "render_work", render_id)
        os.makedirs(work_dir, exist_ok=True)

        rep_start_ms = execution.effective_generation_start_ms or 0
        rep_end_ms = execution.effective_generation_end_ms or 0
        target_dur_ms = getattr(execution, "effective_generation_duration_ms", None) or (rep_end_ms - rep_start_ms)


        # Probe source properties
        src_probe = self._probe_video(source_video_path)
        src_streams = src_probe.get("streams", [])
        src_format = src_probe.get("format", {})
        src_video = next((s for s in src_streams if s.get("codec_type") == "video"), None)
        src_audio = next((s for s in src_streams if s.get("codec_type") == "audio"), None)

        width = int(src_video.get("width", 720)) if src_video else 720
        height = int(src_video.get("height", 1280)) if src_video else 1280
        
        fps = 24.0
        if src_video and "r_frame_rate" in src_video:
            r_rate = src_video["r_frame_rate"]
            if "/" in r_rate:
                n, d = r_rate.split("/")
                if float(d) > 0:
                    fps = float(n) / float(d)

        src_duration_sec = 0.0
        if "duration" in src_format and src_format["duration"]:
            try:
                src_duration_sec = float(src_format["duration"])
            except ValueError:
                pass
        elif src_video and "duration" in src_video and src_video["duration"]:
            try:
                src_duration_sec = float(src_video["duration"])
            except ValueError:
                pass
        original_duration_ms = int(round(src_duration_sec * 1000.0))

        logger.info(
            f"[VisualFullRenderService] Starting render {render_id} for video {video_id}: "
            f"replacement=[{rep_start_ms}ms -> {rep_end_ms}ms], total={original_duration_ms}ms"
        )

        # 5. Extract and conform segments
        # 5a. BEFORE segment (0 -> rep_start_ms)
        before_seg_path = os.path.join(work_dir, "segment_before.mp4")
        has_before = rep_start_ms > 50
        if has_before:
            start_sec = rep_start_ms / 1000.0
            cmd_before = [
                "ffmpeg", "-y",
                "-ss", "0",
                "-i", source_video_path,
                "-t", f"{start_sec:.3f}",
                "-vf", f"scale={width}:{height},fps={fps:.3f}",
                "-c:v", "libx264",
                "-preset", "fast",
                "-crf", "18",
                "-pix_fmt", "yuv420p",
                "-an",
                before_seg_path,
            ]
            subprocess.run(cmd_before, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)

        # 5b. REPLACEMENT segment (conformed using VisualTimingService)
        rep_seg_path = os.path.join(work_dir, "segment_replacement.mp4")
        await self.timing_service.fit_clip_to_duration(
            generated_clip_path=local_generated_video_path,
            target_duration_ms=target_dur_ms,
            output_path=rep_seg_path,
            target_width=width,
            target_height=height,
            target_fps=fps,
        )

        # 5c. AFTER segment (rep_end_ms -> end)
        after_seg_path = os.path.join(work_dir, "segment_after.mp4")
        has_after = (original_duration_ms - rep_end_ms) > 50
        if has_after:
            end_sec = rep_end_ms / 1000.0
            cmd_after = [
                "ffmpeg", "-y",
                "-ss", f"{end_sec:.3f}",
                "-i", source_video_path,
                "-vf", f"scale={width}:{height},fps={fps:.3f}",
                "-c:v", "libx264",
                "-preset", "fast",
                "-crf", "18",
                "-pix_fmt", "yuv420p",
                "-an",
                after_seg_path,
            ]
            subprocess.run(cmd_after, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)

        # 6. Concatenate video segments
        segments = []
        if has_before:
            segments.append(before_seg_path)
        segments.append(rep_seg_path)
        if has_after:
            segments.append(after_seg_path)

        combined_video_path = os.path.join(work_dir, "combined_video.mp4")
        if len(segments) == 1:
            combined_video_path = segments[0]
        else:
            inputs = []
            filter_inputs = ""
            for i, seg in enumerate(segments):
                inputs.extend(["-i", seg])
                filter_inputs += f"[{i}:v]"
            filter_complex = f"{filter_inputs}concat=n={len(segments)}:v=1:a=0[v]"
            cmd_concat = [
                "ffmpeg", "-y",
                *inputs,
                "-filter_complex", filter_complex,
                "-map", "[v]",
                "-c:v", "libx264",
                "-preset", "fast",
                "-crf", "18",
                "-pix_fmt", "yuv420p",
                "-an",
                combined_video_path,
            ]
            res_concat = subprocess.run(cmd_concat, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            if res_concat.returncode != 0:
                logger.error(f"[VisualFullRenderService] Concat failed: {res_concat.stderr}")
                raise RuntimeError(f"Video concatenation failed: {res_concat.stderr}")

        # 7. Mux combined video track with original complete audio track
        if src_audio:
            cmd_mux = [
                "ffmpeg", "-y",
                "-i", combined_video_path,
                "-i", source_video_path,
                "-map", "0:v:0",
                "-map", "1:a:0",
                "-c:v", "copy",
                "-c:a", "aac",
                "-b:a", "192k",
                "-shortest",
                output_path,
            ]
        else:
            cmd_mux = [
                "ffmpeg", "-y",
                "-i", combined_video_path,
                "-c:v", "copy",
                output_path,
            ]

        res_mux = subprocess.run(cmd_mux, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if res_mux.returncode != 0:
            logger.error(f"[VisualFullRenderService] Audio mux failed: {res_mux.stderr}")
            raise RuntimeError(f"Final render mux failed: {res_mux.stderr}")

        # 8. Validate output using VisualFullRenderValidator
        val_result = self.validator.validate_render(
            output_path=output_path,
            source_video_path=source_video_path,
            replacement_start_ms=rep_start_ms,
            replacement_end_ms=rep_end_ms,
            expected_duration_ms=original_duration_ms,
        )

        final_status = VisualRenderStatus.COMPLETED if val_result.overall_pass else VisualRenderStatus.FAILED
        if not val_result.overall_pass and val_result.video_stream_valid:
            final_status = VisualRenderStatus.HUMAN_REVIEW

        # GCS Upload Sync (Requirement 7 & 17)
        if final_status == VisualRenderStatus.COMPLETED and settings.MEDIA_STORAGE_PROVIDER == "gcs":
            render_key = self.storage_service.get_full_render_key(video_id, render_id)
            await asyncio.to_thread(self.storage_service.upload_and_clean, output_path, render_key, "video/mp4")
            output_path = render_key

        # 9. Build and persist VisualAdaptationRender entity
        render = VisualAdaptationRender(
            render_id=render_id,
            visual_execution_id=execution_id,
            plan_id=execution.plan_id,
            video_id=video_id,
            status=final_status,
            output_path=output_path,
            output_url=output_url,
            replacement_start_ms=rep_start_ms,
            replacement_end_ms=rep_end_ms,
            original_duration_ms=original_duration_ms,
            final_duration_ms=val_result.final_duration_ms or original_duration_ms,
            video_adaptations_applied=1,
            provider=execution.provider,
            model=execution.model,
            generation_mode=execution.generation_mode,
            validation_result=val_result,
            error_message="; ".join(val_result.issues) if val_result.issues else None,
        )

        await self.render_repo.save_render(video_id, render)
        logger.info(
            f"[VisualFullRenderService] Render {render_id} finished with status={render.status.value}, "
            f"final_duration={render.final_duration_ms}ms"
        )
        return render

    async def render_full_video(self, execution_id: str, force: bool = False) -> VisualAdaptationRender:
        """Alias for render_full_visual_adaptation for backwards compatibility."""
        return await self.render_full_visual_adaptation(execution_id=execution_id, force=force)
