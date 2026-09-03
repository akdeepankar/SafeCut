import os
import time
import asyncio
import subprocess
from abc import ABC, abstractmethod
from typing import Optional, Dict, Any, List, Tuple

from app.models.visual_execution import VisualGenerationRequest
from app.config.settings import settings
from app.config.logging import get_logger

logger = get_logger(__name__)


class VisualGenerationError(Exception):
    """Exception raised during video generation provider calls."""
    pass


class UnsupportedProviderDurationError(VisualGenerationError):
    """Exception raised when requested duration cannot be mapped to supported provider durations."""
    pass


class InvalidProviderImageError(VisualGenerationError):
    """Exception raised when an input image file is missing, unsupported, or has invalid MIME."""
    pass


class ProviderConfigurationError(VisualGenerationError):
    """Exception raised when provider parameters or configuration are invalid."""
    pass


def load_image_for_veo(path: str) -> Tuple[Any, Dict[str, Any]]:
    """
    Central image loader for Vertex AI Veo.
    - Verifies file exists
    - Reads bytes
    - Determines MIME type (.jpg/.jpeg -> image/jpeg, .png -> image/png)
    - Rejects unsupported extensions or empty files
    - Builds the exact google.genai.types.Image object with image_bytes and mime_type
    Returns:
        (genai_image_object, {"filename": str, "mime_type": str, "size_bytes": int})
    """
    if not path or not os.path.exists(path):
        raise InvalidProviderImageError(f"Image file not found: {path}")

    ext = os.path.splitext(path)[1].lower()
    if ext in (".jpg", ".jpeg"):
        mime_type = "image/jpeg"
    elif ext == ".png":
        mime_type = "image/png"
    else:
        raise InvalidProviderImageError(
            f"Unsupported image extension '{ext}' for file '{path}'. Supported: .jpg, .jpeg, .png"
        )

    with open(path, "rb") as f:
        bytes_data = f.read()

    if len(bytes_data) == 0:
        raise InvalidProviderImageError(f"Image file is empty (0 bytes): {path}")

    import google.genai.types as genai_types
    img_obj = genai_types.Image(image_bytes=bytes_data, mime_type=mime_type)
    metadata = {
        "filename": os.path.basename(path),
        "mime_type": mime_type,
        "size_bytes": len(bytes_data),
    }
    return img_obj, metadata


class IVisualGenerationProvider(ABC):
    """Interface for visual video generation providers."""

    @abstractmethod
    async def generate_video(
        self,
        request: VisualGenerationRequest,
        attempt: int,
        output_path: str,
    ) -> Tuple[str, Optional[str], str]:
        """
        Generates a video clip based on the VisualGenerationRequest.
        Returns:
            Tuple[output_video_path, provider_job_id, generation_mode]
        """
        pass

    def select_supported_duration(self, required_duration_ms: int) -> int:
        """Returns the provider duration in seconds that can contain required_duration_ms."""
        return max(4, int((required_duration_ms + 999) // 1000))


class SyntheticVisualGenerationProvider(IVisualGenerationProvider):
    """
    Synthetic / mock visual generation provider using FFmpeg.
    Generates video clips simulating human character motion, embrace transitions, and continuity.
    """

    SUPPORTED_DURATIONS_SECONDS: List[int] = [4, 6, 8]

    def select_supported_duration(self, required_duration_ms: int) -> int:
        req_sec = max(0.0, required_duration_ms / 1000.0)
        for d in sorted(self.SUPPORTED_DURATIONS_SECONDS):
            if d >= req_sec:
                return d
        return self.SUPPORTED_DURATIONS_SECONDS[-1]

    def _generate_synthetic_video_sync(
        self,
        first_frame_path: Optional[str],
        last_frame_path: Optional[str],
        duration_sec: float,
        output_path: str,
        width: int = 720,
        height: int = 1280,
        fps: int = 24,
    ) -> str:
        os.makedirs(os.path.dirname(output_path), exist_ok=True)

        if first_frame_path and os.path.exists(first_frame_path) and last_frame_path and os.path.exists(last_frame_path):
            trans_dur = min(0.8, max(0.2, duration_sec / 3.0))
            offset = max(0.0, duration_sec / 2.0 - trans_dur / 2.0)
            cmd = [
                "ffmpeg",
                "-y",
                "-loop", "1", "-t", f"{duration_sec:.3f}", "-i", first_frame_path,
                "-loop", "1", "-t", f"{duration_sec:.3f}", "-i", last_frame_path,
                "-filter_complex",
                f"[0:v]scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,format=yuva420p[v0];"
                f"[1:v]scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,format=yuva420p[v1];"
                f"[v0][v1]xfade=transition=smoothleft:duration={trans_dur:.2f}:offset={offset:.2f},format=yuv420p[v]",
                "-map", "[v]",
                "-c:v", "libx264",
                "-pix_fmt", "yuv420p",
                "-r", str(fps),
                "-t", f"{duration_sec:.3f}",
                output_path,
            ]
        elif first_frame_path and os.path.exists(first_frame_path):
            cmd = [
                "ffmpeg",
                "-y",
                "-loop", "1",
                "-i", first_frame_path,
                "-t", f"{duration_sec:.3f}",
                "-vf", f"scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,zoompan=z='min(zoom+0.001,1.05)':d={int(duration_sec*fps)}:s={width}x{height}",
                "-c:v", "libx264",
                "-pix_fmt", "yuv420p",
                "-r", str(fps),
                "-t", f"{duration_sec:.3f}",
                output_path,
            ]
        else:
            cmd = [
                "ffmpeg",
                "-y",
                "-f", "lavfi",
                "-i", f"testsrc=duration={duration_sec:.3f}:size={width}x{height}:rate={fps}",
                "-c:v", "libx264",
                "-pix_fmt", "yuv420p",
                "-t", f"{duration_sec:.3f}",
                output_path,
            ]

        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if res.returncode != 0 or not os.path.exists(output_path) or os.path.getsize(output_path) == 0:
            fallback_frame = first_frame_path or last_frame_path
            fallback_cmd = [
                "ffmpeg",
                "-y",
                "-loop", "1",
                "-i", fallback_frame if (fallback_frame and os.path.exists(fallback_frame)) else "/dev/null",
                "-t", f"{duration_sec:.3f}",
                "-c:v", "libx264",
                "-pix_fmt", "yuv420p",
                "-r", str(fps),
                output_path,
            ]
            fb_res = subprocess.run(fallback_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            if fb_res.returncode != 0 or not os.path.exists(output_path) or os.path.getsize(output_path) == 0:
                raise VisualGenerationError(f"Synthetic video generation failed: {res.stderr.strip()}")

        return output_path

    async def generate_video(
        self,
        request: VisualGenerationRequest,
        attempt: int,
        output_path: str,
    ) -> Tuple[str, Optional[str], str]:
        duration_sec = self.select_supported_duration(
            request.provider_requested_duration_ms or (request.effective_end_ms - request.effective_start_ms)
        )
        first_frame = request.first_frame_path or request.reference_frames.get("start") or request.reference_frames.get("before")
        last_frame = request.last_frame_path or request.reference_frames.get("end")

        if request.generation_mode:
            generation_mode = request.generation_mode
        else:
            generation_mode = "FIRST_AND_LAST_FRAME" if (first_frame and last_frame) else (
                "REFERENCE_IMAGES" if request.reference_image_paths else (
                    "FIRST_FRAME_ONLY" if first_frame else "TEXT_ONLY"
                )
            )

        job_id = f"synth_job_{int(time.time()*1000)}"
        logger.info(
            f"[SyntheticVisualGenerationProvider] Generating synthetic clip (attempt={attempt}, mode={generation_mode}, duration={duration_sec:.2f}s) -> '{output_path}'"
        )

        video_path = await asyncio.to_thread(
            self._generate_synthetic_video_sync,
            first_frame_path=first_frame,
            last_frame_path=last_frame if generation_mode == "FIRST_AND_LAST_FRAME" else None,
            duration_sec=float(duration_sec),
            output_path=output_path,
        )
        return video_path, job_id, generation_mode


class VertexAIVeoGenerationProvider(IVisualGenerationProvider):
    """
    Google Cloud Vertex AI Video Generation Provider (Veo 3.1).
    Model: veo-3.1-generate-001 (Location: us-central1)
    Supported durations: [4, 6, 8] seconds.
    Uses Application Default Credentials and google-genai SDK models.generate_videos.
    Conditioning modes:
      - FIRST_FRAME_ONLY (clean pre-action approach frame with explicit image/jpeg MIME)
      - FIRST_AND_LAST_FRAME (only if valid clean AFTER_ACTION frame exists)
      - REFERENCE_IMAGES (clean identity asset images with explicit MIME)
      - TEXT_ONLY
    """

    SUPPORTED_DURATIONS_SECONDS: List[int] = [4, 6, 8]

    def __init__(
        self,
        project_id: Optional[str] = None,
        location: Optional[str] = None,
        model_name: Optional[str] = None,
        fallback_models: Optional[List[str]] = None,
        poll_interval: int = 5,
        timeout_seconds: int = 300,
        allow_synthetic_fallback: Optional[bool] = None,
        fallback_provider: Optional[IVisualGenerationProvider] = None,
    ) -> None:
        self.provider_name = "vertex_ai_veo"
        self.project_id = project_id or settings.google_cloud_project
        self.location = location or settings.veo_location
        self.model_name = model_name or settings.VISUAL_GENERATION_MODEL or "veo-3.1-generate-001"
        self.fallback_models = (
            fallback_models if fallback_models is not None else settings.VISUAL_GENERATION_FALLBACK_MODELS
        )
        self.poll_interval = poll_interval
        self.timeout_seconds = timeout_seconds
        self.allow_synthetic_fallback = (
            allow_synthetic_fallback
            if allow_synthetic_fallback is not None
            else settings.ALLOW_SYNTHETIC_VISUAL_FALLBACK
        )
        self.fallback = (
            fallback_provider
            if fallback_provider is not None
            else (SyntheticVisualGenerationProvider() if self.allow_synthetic_fallback else None)
        )

        logger.info(
            f"[VertexAIVeoProvider]\nproject={self.project_id}\nlocation={self.location}\nmodel={self.model_name}\nsupported_durations={self.SUPPORTED_DURATIONS_SECONDS}"
        )

    def select_supported_duration(self, required_duration_ms: int) -> int:
        """
        Algorithm:
        required_seconds = required_duration_ms / 1000.0
        select smallest supported duration >= required_seconds from [4, 6, 8]
        Raises UnsupportedProviderDurationError if required_seconds > max supported.
        """
        required_seconds = max(0.0, required_duration_ms / 1000.0)
        supported = sorted(self.SUPPORTED_DURATIONS_SECONDS)
        for d in supported:
            if d >= required_seconds:
                return d
        raise UnsupportedProviderDurationError(
            f"Required duration {required_seconds:.2f}s ({required_duration_ms}ms) exceeds maximum supported duration "
            f"{supported[-1]}s for Veo model '{self.model_name}'. Supported durations are {supported}."
        )

    def _get_genai_client(self):
        try:
            import google.genai as genai
            return genai.Client(
                vertexai=True,
                project=self.project_id,
                location=self.location,
            )
        except Exception as e:
            logger.error(
                f"[VertexAIVeoProvider] Failed to create Vertex AI genai client (project={self.project_id}, location={self.location}): {e}"
            )
            return None

    def _execute_veo_generation_sync(
        self,
        client: Any,
        request: VisualGenerationRequest,
        output_path: str,
    ) -> Tuple[str, str, str]:
        import google.genai.types as genai_types

        os.makedirs(os.path.dirname(output_path), exist_ok=True)

        # 1. Determine Provider Generation Duration
        required_ms = (
            request.safecut_required_duration_ms
            or (request.effective_end_ms - request.effective_start_ms)
        )
        duration_sec = self.select_supported_duration(required_ms)
        logger.info(
            f"[VertexAIVeoProvider] Selected Veo supported duration: {duration_sec}s for required {required_ms}ms"
        )

        # 2. Prepare and validate conditioning inputs
        first_frame_path = (
            request.first_frame_path
            or request.reference_frames.get("start")
            or request.reference_frames.get("before")
        )
        last_frame_path = (
            request.last_frame_path
            or request.reference_frames.get("end")
            or request.reference_frames.get("after")
        )

        first_frame_img = None
        first_frame_meta = None
        if first_frame_path:
            first_frame_img, first_frame_meta = load_image_for_veo(first_frame_path)

        last_frame_img = None
        last_frame_meta = None
        if last_frame_path:
            last_frame_img, last_frame_meta = load_image_for_veo(last_frame_path)

        # Collect reference images
        ref_image_objs = []
        ref_metas = []
        all_ref_paths = list(request.reference_image_paths or [])
        for k, p in (request.reference_frames or {}).items():
            if p and p not in all_ref_paths and os.path.exists(p):
                all_ref_paths.append(p)

        # Limit reference count to provider maximum (e.g. 4)
        for p in all_ref_paths[:4]:
            if os.path.exists(p):
                img_obj, meta = load_image_for_veo(p)
                ref_metas.append(meta)
                ref_image_objs.append(
                    genai_types.VideoGenerationReferenceImage(
                        image=img_obj,
                        reference_type=genai_types.VideoGenerationReferenceType.ASSET,
                    )
                )

        # 3. Determine Candidate Generation Modes
        requested_mode = (request.generation_mode or "FIRST_AND_LAST_FRAME").upper()
        modes_to_try = []

        if first_frame_img is not None and last_frame_img is not None:
            modes_to_try.append("FIRST_AND_LAST_FRAME")
            modes_to_try.append("FIRST_FRAME_ONLY")
            if ref_image_objs:
                modes_to_try.append("REFERENCE_IMAGES")
        elif requested_mode == "FIRST_FRAME_ONLY" and first_frame_img is not None:
            modes_to_try.append("FIRST_FRAME_ONLY")
            if ref_image_objs:
                modes_to_try.append("REFERENCE_IMAGES")
        elif requested_mode == "REFERENCE_IMAGES" and ref_image_objs:
            modes_to_try.append("REFERENCE_IMAGES")
            if first_frame_img is not None:
                modes_to_try.append("FIRST_FRAME_ONLY")
        else:
            if first_frame_img is not None:
                modes_to_try.append("FIRST_FRAME_ONLY")
            if ref_image_objs:
                modes_to_try.append("REFERENCE_IMAGES")

        modes_to_try.append("TEXT_ONLY")

        # 4. Candidate Real Models List
        candidate_models = [self.model_name]
        for candidate in ["veo-3.1-generate-preview", "veo-3.1-generate-001"]:
            if candidate not in candidate_models:
                candidate_models.append(candidate)
        if self.fallback_models:
            for fm in self.fallback_models:
                if fm and fm not in candidate_models:
                    candidate_models.append(fm)

        operation = None
        used_mode = "TEXT_ONLY"
        used_model = self.model_name
        last_error = None

        for model in candidate_models:
            for mode in modes_to_try:
                # Log and validate inputs before calling API
                input_images_count = 0
                if mode == "FIRST_AND_LAST_FRAME":
                    input_images_count = 2
                elif mode == "FIRST_FRAME_ONLY":
                    input_images_count = 1 if first_frame_img is not None else 0
                elif mode == "REFERENCE_IMAGES":
                    input_images_count = len(ref_image_objs)

                logger.info(
                    f"[Veo]\nmode={mode}\nmodel={model}\nlocation={self.location}\nduration={duration_sec}s\ninput_images_count={input_images_count}"
                )
                if mode in ("FIRST_FRAME_ONLY", "FIRST_AND_LAST_FRAME") and first_frame_meta:
                    logger.info(
                        f"[Veo]\nmode={mode}\nimage={first_frame_meta['filename']}\nmime={first_frame_meta['mime_type']}\nbytes={first_frame_meta['size_bytes']}"
                    )
                if mode == "FIRST_AND_LAST_FRAME" and last_frame_meta:
                    logger.info(
                        f"[Veo]\nmode={mode}\nimage={last_frame_meta['filename']}\nmime={last_frame_meta['mime_type']}\nbytes={last_frame_meta['size_bytes']}"
                    )
                if mode == "REFERENCE_IMAGES":
                    for r_meta in ref_metas:
                        logger.info(
                            f"[Veo]\nmode={mode}\nimage={r_meta['filename']}\nmime={r_meta['mime_type']}\nbytes={r_meta['size_bytes']}"
                        )

                try:
                    if mode == "FIRST_AND_LAST_FRAME":
                        config = genai_types.GenerateVideosConfig(
                            duration_seconds=duration_sec,
                            last_frame=last_frame_img,
                        )
                        operation = client.models.generate_videos(
                            model=model,
                            prompt=request.generation_prompt,
                            image=first_frame_img,
                            config=config,
                        )
                    elif mode == "FIRST_FRAME_ONLY":
                        config = genai_types.GenerateVideosConfig(
                            duration_seconds=duration_sec,
                        )
                        operation = client.models.generate_videos(
                            model=model,
                            prompt=request.generation_prompt,
                            image=first_frame_img,
                            config=config,
                        )
                    elif mode == "REFERENCE_IMAGES":
                        config = genai_types.GenerateVideosConfig(
                            duration_seconds=duration_sec,
                            reference_images=ref_image_objs,
                        )
                        operation = client.models.generate_videos(
                            model=model,
                            prompt=request.generation_prompt,
                            config=config,
                        )
                    else:  # TEXT_ONLY
                        config = genai_types.GenerateVideosConfig(
                            duration_seconds=duration_sec,
                        )
                        operation = client.models.generate_videos(
                            model=model,
                            prompt=request.generation_prompt,
                            config=config,
                        )

                    used_mode = mode
                    used_model = model
                    logger.info(
                        f"[VertexAIVeoProvider] Successfully initiated Veo generation (model='{used_model}', mode='{used_mode}', duration={duration_sec}s)"
                    )
                    break
                except Exception as e:
                    err_str = str(e)
                    logger.warning(
                        f"[VertexAIVeoProvider] Model '{model}' mode '{mode}' failed: {err_str}. Trying next mode / model."
                    )
                    last_error = e

            if operation is not None:
                break

        if operation is None:
            raise VisualGenerationError(
                f"All Veo models ({candidate_models}) failed in location '{self.location}'. Last error: {last_error}"
            )

        job_id = getattr(operation, "name", f"veo_op_{int(time.time()*1000)}")
        logger.info(f"[VertexAIVeoProvider] Veo operation submitted: {job_id}. Polling for completion...")

        start_time = time.time()
        while not getattr(operation, "done", False):
            if time.time() - start_time > self.timeout_seconds:
                raise VisualGenerationError(f"Veo generation timed out after {self.timeout_seconds}s (job={job_id})")
            time.sleep(self.poll_interval)
            try:
                operation = client.operations.get(operation)
            except Exception as e:
                logger.warning(f"[VertexAIVeoProvider] Error polling operation {job_id}: {e}")

        response = getattr(operation, "response", None)
        if not response or not getattr(response, "generated_videos", None):
            error = getattr(operation, "error", "No generated video returned")
            raise VisualGenerationError(f"Veo generation failed: {error}")

        generated_video = response.generated_videos[0]
        video_bytes = getattr(generated_video.video, "video_bytes", None)
        if video_bytes:
            with open(output_path, "wb") as f:
                f.write(video_bytes)
        elif hasattr(generated_video.video, "download"):
            generated_video.video.download(output_path)
        else:
            raise VisualGenerationError("Could not retrieve video bytes from Veo response.")

        logger.info(
            f"[VertexAIVeoProvider] Successfully generated and saved Veo video (model='{used_model}', mode='{used_mode}', location='{self.location}') to '{output_path}'"
        )
        return output_path, job_id, used_mode

    async def generate_video(
        self,
        request: VisualGenerationRequest,
        attempt: int,
        output_path: str,
    ) -> Tuple[str, Optional[str], str]:
        # Pre-validate duration
        required_ms = (
            request.safecut_required_duration_ms
            or (request.effective_end_ms - request.effective_start_ms)
        )
        _ = self.select_supported_duration(required_ms)

        client = self._get_genai_client()
        if client is not None:
            try:
                return await asyncio.to_thread(
                    self._execute_veo_generation_sync,
                    client=client,
                    request=request,
                    output_path=output_path,
                )
            except (UnsupportedProviderDurationError, InvalidProviderImageError):
                raise
            except Exception as e:
                logger.error(
                    f"[VertexAIVeoProvider] Veo generation failed (model={self.model_name}, location={self.location}): {e}"
                )
                if self.allow_synthetic_fallback:
                    if not self.fallback:
                        self.fallback = SyntheticVisualGenerationProvider()
                    logger.warning(
                        "[VertexAIVeoProvider] Falling back to synthetic provider (ALLOW_SYNTHETIC_VISUAL_FALLBACK=True)."
                    )
                    return await self.fallback.generate_video(request, attempt, output_path)
                raise

        if self.allow_synthetic_fallback:
            if not self.fallback:
                self.fallback = SyntheticVisualGenerationProvider()
            logger.warning(
                "[VertexAIVeoProvider] Client initialization failed. Falling back to synthetic provider (ALLOW_SYNTHETIC_VISUAL_FALLBACK=True)."
            )
            return await self.fallback.generate_video(request, attempt, output_path)

        raise VisualGenerationError(
            f"Vertex AI Veo client could not be initialized for project='{self.project_id}' and location='{self.location}'."
        )


def get_visual_generation_provider(
    provider_type: Optional[str] = None,
    allow_synthetic_fallback: Optional[bool] = None,
) -> IVisualGenerationProvider:
    """Factory function for visual generation providers."""
    p_type = (provider_type or settings.VISUAL_GENERATION_PROVIDER).lower()
    if p_type in ("vertex_ai_veo", "vertexai_veo", "veo", "vertexai", "google"):
        return VertexAIVeoGenerationProvider(
            allow_synthetic_fallback=allow_synthetic_fallback,
        )
    return SyntheticVisualGenerationProvider()
