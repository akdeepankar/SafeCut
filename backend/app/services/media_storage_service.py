import os
import shutil
from typing import Optional, Dict, Any
from app.config.settings import settings
from app.config.logging import get_logger
from app.services.storage_provider import MediaStorageProvider, get_storage_provider

logger = get_logger(__name__)


class MediaStorageService:
    """
    Requirement 3, 8, 16, 17, 23: Refactored MediaStorageService consuming the unified MediaStorageProvider.
    Uses GCS durable storage in production, and supports ephemeral local /tmp directories for high-performance FFmpeg rendering.
    """

    def __init__(self, base_media_dir: Optional[str] = None, provider: Optional[MediaStorageProvider] = None) -> None:
        self.provider = provider or get_storage_provider()
        self.base_dir = base_media_dir or os.path.join(os.getcwd(), "data", "media")
        os.makedirs(self.base_dir, exist_ok=True)
        logger.info(f"[MediaStorageService] Initialized with provider: {self.provider.__class__.__name__}")

    # =========================================================================
    # 1. Ephemeral Local /tmp Working Directory Resolvers (Requirement 8)
    # =========================================================================

    def get_local_working_path(self, object_path: str) -> str:
        """Resolves stable path inside local ephemeral working directory (/tmp/safecut)."""
        sanitized = object_path.lstrip("/")
        full_path = os.path.abspath(os.path.join("/tmp", "safecut", sanitized))
        return full_path

    # =========================================================================
    # 2. Predictable Durable Storage Object Path Builders (Requirement 2)
    # =========================================================================

    def get_source_video_key(self, video_id: str, project_id: str = "default_project") -> str:
        return f"projects/{project_id}/videos/{video_id}/source/source_video.mp4"

    def get_source_audio_key(self, video_id: str, project_id: str = "default_project") -> str:
        return f"projects/{project_id}/videos/{video_id}/source/audio.wav"

    def get_thumbnail_key(self, video_id: str, project_id: str = "default_project") -> str:
        return f"projects/{project_id}/videos/{video_id}/thumbnails/cover.jpg"

    def get_extracted_interval_audio_key(self, video_id: str, plan_id: str, project_id: str = "default_project") -> str:
        return f"projects/{project_id}/videos/{video_id}/transient/audio_target_{plan_id}.wav"

    def get_extracted_context_audio_key(self, video_id: str, plan_id: str, project_id: str = "default_project") -> str:
        return f"projects/{project_id}/videos/{video_id}/transient/audio_context_{plan_id}.wav"

    def get_generated_speech_key(self, video_id: str, execution_id: str, project_id: str = "default_project") -> str:
        return f"projects/{project_id}/videos/{video_id}/adaptations/audio/{execution_id}/generated.wav"

    def get_blended_audio_key(self, video_id: str, execution_id: str, project_id: str = "default_project") -> str:
        return f"projects/{project_id}/videos/{video_id}/adaptations/audio/{execution_id}/blended.wav"

    def get_preview_video_key(self, video_id: str, execution_id: str, project_id: str = "default_project") -> str:
        return f"projects/{project_id}/videos/{video_id}/previews/{execution_id}.mp4"

    def get_visual_source_clip_key(self, video_id: str, plan_id: str, project_id: str = "default_project") -> str:
        return f"projects/{project_id}/videos/{video_id}/transient/source_clip_{plan_id}.mp4"

    def get_visual_frame_key(self, video_id: str, plan_id: str, position: str, project_id: str = "default_project") -> str:
        return f"projects/{project_id}/videos/{video_id}/frames/{plan_id}_{position}.jpg"

    def get_visual_generated_key(self, video_id: str, execution_id: str, project_id: str = "default_project") -> str:
        return f"projects/{project_id}/videos/{video_id}/adaptations/visual/{execution_id}/generated.mp4"

    def get_full_render_key(self, video_id: str, render_id: str, project_id: str = "default_project") -> str:
        return f"projects/{project_id}/videos/{video_id}/renders/{render_id}/final.mp4"

    # =========================================================================
    # 3. High-level Action & Fallback Wrappers (Requirement 15, 17, 18)
    # =========================================================================

    def download_if_needed(self, object_path: str) -> str:
        """Resolves the object. If missing locally, downloads from GCS to local temp working path."""
        if os.path.isabs(object_path) and os.path.exists(object_path) and os.path.getsize(object_path) > 0:
            return object_path

        local_path = self.get_local_working_path(object_path)
        if os.path.exists(local_path) and os.path.getsize(local_path) > 0:
            return local_path

        os.makedirs(os.path.dirname(local_path), exist_ok=True)
        if self.provider.exists(object_path):
            temp_path = self.provider.download_to_temp(object_path)
            shutil.copy2(temp_path, local_path)
            try:
                os.remove(temp_path)
            except Exception:
                pass
            logger.debug(f"[MediaStorageService] Successfully staged {object_path} locally at {local_path}")
            return local_path
        
        # If running locally under LocalMediaStorageProvider, try direct file mapping
        direct_local = os.path.join(self.base_dir, object_path.lstrip("/"))
        if os.path.exists(direct_local):
            shutil.copy2(direct_local, local_path)
            return local_path

        raise FileNotFoundError(f"Object {object_path} does not exist in persistent storage.")

    def upload_and_clean(self, local_path: str, object_path: str, content_type: Optional[str] = None) -> str:
        """Uploads local file to persistent storage, then clears the local temporary working file."""
        if not os.path.exists(local_path):
            raise FileNotFoundError(f"Local file to upload not found: {local_path}")

        self.provider.upload_file(local_path, object_path, content_type=content_type)
        
        # Also copy it to local_working_path for immediate backend reuse if requested
        working_path = self.get_local_working_path(object_path)
        if local_path != working_path:
            os.makedirs(os.path.dirname(working_path), exist_ok=True)
            shutil.copy2(local_path, working_path)
            try:
                os.remove(local_path)
            except Exception:
                pass
        
        logger.info(f"[MediaStorageService] Uploaded & sync completed: {object_path}")
        return object_path

    def exists(self, object_path: str) -> bool:
        return self.provider.exists(object_path)

    def delete(self, object_path: str) -> bool:
        local_path = self.get_local_working_path(object_path)
        if os.path.exists(local_path):
            try:
                os.remove(local_path)
            except Exception:
                pass
        return self.provider.delete(object_path)

    def generate_access_url(self, object_path: str, expiration_mins: int = 15) -> str:
        """Returns signed GCS access URL or stream link depending on environment."""
        return self.provider.generate_access_url(object_path, expiration_mins=expiration_mins)

    def get_metadata(self, object_path: str) -> Dict[str, Any]:
        """Returns metadata of the storage object from underlying provider."""
        return self.provider.get_metadata(object_path)

    # =========================================================================
    # 4. Backward-Compatible Path Mappers (Bypasses breaking legacy code)
    # =========================================================================

    def _get_fallback_or_working_path(self, object_path: str) -> str:
        if isinstance(self.provider, get_storage_provider().__class__) and settings.MEDIA_STORAGE_PROVIDER == "local":
            path = os.path.join(self.base_dir, object_path.lstrip("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            return path
        path = self.get_local_working_path(object_path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        return path

    def ensure_video_media_dirs(self, video_id: str) -> dict:
        video_root = self.get_local_working_path(f"projects/default_project/videos/{video_id}")
        dirs = {
            "root": video_root,
            "source": os.path.join(video_root, "source"),
            "audio": os.path.join(video_root, "audio"),
            "adaptations": os.path.join(video_root, "adaptations"),
            "previews": os.path.join(video_root, "previews"),
            "visual": os.path.join(video_root, "visual"),
            "references": os.path.join(video_root, "references"),
            "outputs": os.path.join(video_root, "outputs"),
        }
        for d in dirs.values():
            os.makedirs(d, exist_ok=True)
        return dirs

    def get_video_dir(self, video_id: str) -> str:
        return self._get_fallback_or_working_path(f"projects/default_project/videos/{video_id}")

    def get_source_dir(self, video_id: str) -> str:
        return self._get_fallback_or_working_path(f"projects/default_project/videos/{video_id}/source")

    def get_audio_dir(self, video_id: str) -> str:
        return self._get_fallback_or_working_path(f"projects/default_project/videos/{video_id}/audio")

    def get_adaptations_dir(self, video_id: str) -> str:
        return self._get_fallback_or_working_path(f"projects/default_project/videos/{video_id}/adaptations")

    def get_previews_dir(self, video_id: str) -> str:
        return self._get_fallback_or_working_path(f"projects/default_project/videos/{video_id}/previews")

    def get_visual_dir(self, video_id: str) -> str:
        return self._get_fallback_or_working_path(f"projects/default_project/videos/{video_id}/visual")

    def get_outputs_dir(self, video_id: str) -> str:
        return self._get_fallback_or_working_path(f"projects/default_project/videos/{video_id}/outputs")

    def get_source_video_path(self, video_id: str) -> str:
        return self._get_fallback_or_working_path(self.get_source_video_key(video_id))

    def get_source_audio_path(self, video_id: str) -> str:
        return self._get_fallback_or_working_path(self.get_source_audio_key(video_id))

    def get_extracted_interval_audio_path(self, video_id: str, plan_id: str) -> str:
        return self._get_fallback_or_working_path(self.get_extracted_interval_audio_key(video_id, plan_id))

    def get_extracted_context_audio_path(self, video_id: str, plan_id: str) -> str:
        return self._get_fallback_or_working_path(self.get_extracted_context_audio_key(video_id, plan_id))

    def get_generated_speech_path(self, video_id: str, plan_id: str, execution_id: str, attempt: int = 1) -> str:
        return self._get_fallback_or_working_path(self.get_generated_speech_key(video_id, execution_id))

    def get_blended_audio_path(self, video_id: str, plan_id: str, execution_id: str) -> str:
        return self._get_fallback_or_working_path(self.get_blended_audio_key(video_id, execution_id))

    def get_preview_video_path(self, video_id: str, plan_id: str, execution_id: str) -> str:
        return self._get_fallback_or_working_path(self.get_preview_video_key(video_id, execution_id))

    def get_visual_source_clip_path(self, video_id: str, plan_id: str) -> str:
        return self._get_fallback_or_working_path(self.get_visual_source_clip_key(video_id, plan_id))

    def get_visual_frames_dir(self, video_id: str, plan_id: str) -> str:
        return self._get_fallback_or_working_path(f"projects/default_project/videos/{video_id}/frames")

    def get_visual_frame_path(self, video_id: str, plan_id: str, position: str) -> str:
        return self._get_fallback_or_working_path(self.get_visual_frame_key(video_id, plan_id, position))

    def get_visual_refinement_dir(self, video_id: str, plan_id: str) -> str:
        return self._get_fallback_or_working_path(f"projects/default_project/videos/{video_id}/visual/refinement/{plan_id}")

    def get_visual_refinement_stage_dir(self, video_id: str, plan_id: str, stage: str) -> str:
        return self._get_fallback_or_working_path(f"projects/default_project/videos/{video_id}/visual/refinement/{plan_id}/{stage}")

    def get_full_render_path(self, video_id: str, render_id: str) -> str:
        return self._get_fallback_or_working_path(self.get_full_render_key(video_id, render_id))

    def get_visual_generation_inputs_dir(self, video_id: str, plan_id: str) -> str:
        return self._get_fallback_or_working_path(f"projects/default_project/videos/{video_id}/visual/generation_inputs/{plan_id}")

    def get_visual_generation_source_path(self, video_id: str, plan_id: str) -> str:
        return self._get_fallback_or_working_path(f"projects/default_project/videos/{video_id}/visual/generation_inputs/{plan_id}/generation_source.mp4")

    def get_visual_generated_dir(self, video_id: str) -> str:
        return self._get_fallback_or_working_path(f"projects/default_project/videos/{video_id}/visual/generated")

    def get_visual_generated_path(self, video_id: str, execution_id: str, attempt: int = 1) -> str:
        return self._get_fallback_or_working_path(self.get_visual_generated_key(video_id, execution_id))

    def get_visual_preview_dir(self, video_id: str, plan_id: str) -> str:
        return self._get_fallback_or_working_path(f"projects/default_project/videos/{video_id}/visual/previews/{plan_id}")

    def get_visual_preview_path(self, video_id: str, plan_id: str, execution_id: str) -> str:
        return self._get_fallback_or_working_path(self.get_preview_video_key(video_id, execution_id))

    def get_visual_render_output_path(self, video_id: str, render_id: str) -> str:
        return self._get_fallback_or_working_path(self.get_full_render_key(video_id, render_id))

    # Existing URL builders (maintained for relative browser API routing)
    def get_preview_url(self, execution_id: str) -> str:
        return f"/api/executions/{execution_id}/preview"

    def get_visual_source_clip_url(self, spec_id: str) -> str:
        return f"/api/visual-specs/{spec_id}/source-clip"

    def get_visual_frame_url(self, spec_id: str, position: str) -> str:
        return f"/api/visual-specs/{spec_id}/frames/{position}"

    def get_full_render_url(self, render_id: str) -> str:
        return f"/api/renders/{render_id}/output"

    def get_visual_preview_url(self, execution_id: str) -> str:
        return f"/api/visual-executions/{execution_id}/preview"

    def get_visual_generated_url(self, execution_id: str) -> str:
        return f"/api/visual-executions/{execution_id}/generated"

    def get_visual_render_output_url(self, render_id: str) -> str:
        return f"/api/visual-renders/{render_id}/output"
