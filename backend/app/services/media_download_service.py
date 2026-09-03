import os
import re
import shutil
import asyncio
from contextlib import asynccontextmanager
from typing import AsyncGenerator, Optional
import yt_dlp

from app.config.settings import settings
from app.core.exceptions import VideoProcessingError
from app.config.logging import get_logger
from app.services.media_storage_service import MediaStorageService

logger = get_logger(__name__)

# Patterns that require yt-dlp (YouTube, Vimeo, etc.)
_YTDLP_URL_PATTERNS = re.compile(
    r"(?:https?://)?(?:www\.)?"
    r"(?:youtube\.com|youtu\.be|youtube-nocookie\.com|vimeo\.com)",
    re.IGNORECASE,
)


class MediaDownloadService:
    """
    Downloads video media streams for frame extraction and shot boundary detection,
    and manages temporary media lifecycle.
    """

    def __init__(
        self, 
        temp_dir: str = settings.MEDIA_TEMP_DIR,
        media_storage_service: Optional[MediaStorageService] = None
    ) -> None:
        self.temp_dir = temp_dir
        os.makedirs(self.temp_dir, exist_ok=True)
        self.media_storage_service = media_storage_service or MediaStorageService()

    def _needs_ytdlp(self, source_url: str) -> bool:
        """Returns True if the URL requires yt-dlp (YouTube/Vimeo), False for local paths or direct HTTPS."""
        if not source_url.startswith("http"):
            return False  # local file path
        return bool(_YTDLP_URL_PATTERNS.search(source_url))

    def _download_video_ytdlp(self, source_url: str, output_template: str) -> str:
        """Downloads standard quality video stream for scene understanding analysis."""
        ydl_opts = {
            # Prefer 720p or 480p for fast download and frame analysis
            "format": "bestvideo[height<=720]+bestaudio/best[height<=720]/best",
            "outtmpl": output_template,
            "no_warnings": True,
            "quiet": True,
            "noplaylist": True,
            "socket_timeout": 30,
            "merge_output_format": "mp4",
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([source_url])

        base_dir = os.path.dirname(output_template)
        base_name = os.path.basename(output_template).split(".")[0]
        for fname in os.listdir(base_dir):
            if fname.startswith(base_name):
                return os.path.join(base_dir, fname)

        if os.path.exists(output_template):
            return output_template

        raise VideoProcessingError(f"Downloaded video file not found for template {output_template}")

    @asynccontextmanager
    async def access_video_media(self, source_url: str, video_id: str, object_path: Optional[str] = None) -> AsyncGenerator[str, None]:
        """
        Context manager that downloads the video file, yields the local video file path,
        and cleans up the video file upon exit.
        """
        video_temp_dir = os.path.join(self.temp_dir, video_id, "video")
        os.makedirs(video_temp_dir, exist_ok=True)
        raw_template = os.path.join(video_temp_dir, "source_video.%(ext)s")
        video_path = None

        logger.info(f"Accessing video media for video {video_id} (object_path={object_path})")

        # 1. Resolve media source (either staging GCS copy or fallback download)
        try:
            if object_path:
                try:
                    local_staged_path = await asyncio.to_thread(
                        self.media_storage_service.download_if_needed, object_path
                    )
                    logger.info(f"[MediaAccess] Using staged GCS video: {local_staged_path}")
                    video_path = local_staged_path
                except Exception as gcs_err:
                    logger.warning(f"[MediaAccess] Staged GCS media unavailable: {gcs_err}. Falling back to source download.")
            
            if not video_path:
                # Fallback to direct download
                if self._needs_ytdlp(source_url):
                    logger.info(f"Downloading video from platform URL via yt-dlp: {source_url}")
                    video_path = await asyncio.to_thread(self._download_video_ytdlp, source_url, raw_template)
                else:
                    # Direct download or copy for custom HTTPS/file URLs
                    logger.info(f"Downloading video from direct source path: {source_url[:80]}...")
                    local_file = os.path.join(video_temp_dir, "source_video.mp4")
                    if source_url.startswith("http"):
                        import httpx
                        async with httpx.AsyncClient() as client:
                            async with client.stream("GET", source_url) as r:
                                with open(local_file, "wb") as f:
                                    async for chunk in r.aiter_bytes():
                                        f.write(chunk)
                        video_path = local_file
                    else:
                        shutil.copy2(source_url, local_file)
                        video_path = local_file
        except Exception as prep_err:
            # Cleanup temp directory if setup fails
            if os.path.exists(video_temp_dir):
                shutil.rmtree(video_temp_dir, ignore_errors=True)
            logger.error(f"Failed to access/prepare video media for {video_id}: {prep_err}")
            if isinstance(prep_err, VideoProcessingError):
                raise
            raise VideoProcessingError(
                message=f"Could not access video media: {str(prep_err)}",
                details={"video_id": video_id, "error": str(prep_err)},
            ) from prep_err

        # 2. Yield resolved path. Errors inside consumer block propagate normally
        try:
            yield video_path
        finally:
            if os.path.exists(video_temp_dir):
                shutil.rmtree(video_temp_dir, ignore_errors=True)
