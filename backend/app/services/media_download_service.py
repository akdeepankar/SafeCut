import os
import shutil
import asyncio
from contextlib import asynccontextmanager
from typing import AsyncGenerator
import yt_dlp

from app.config.settings import settings
from app.core.exceptions import VideoProcessingError
from app.config.logging import get_logger

logger = get_logger(__name__)


class MediaDownloadService:
    """
    Downloads video media streams for frame extraction and shot boundary detection,
    and manages temporary media lifecycle.
    """

    def __init__(self, temp_dir: str = settings.MEDIA_TEMP_DIR) -> None:
        self.temp_dir = temp_dir
        os.makedirs(self.temp_dir, exist_ok=True)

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
    async def access_video_media(self, source_url: str, video_id: str) -> AsyncGenerator[str, None]:
        """
        Context manager that downloads the video file, yields the local video file path,
        and cleans up the video file upon exit.
        """
        video_temp_dir = os.path.join(self.temp_dir, video_id, "video")
        os.makedirs(video_temp_dir, exist_ok=True)
        raw_template = os.path.join(video_temp_dir, "source_video.%(ext)s")

        try:
            logger.info(f"Downloading video media for video {video_id} from {source_url}")
            video_path = await asyncio.to_thread(self._download_video_ytdlp, source_url, raw_template)
            yield video_path

        except Exception as e:
            logger.error(f"Failed to access video media for {video_id}: {e}")
            if isinstance(e, VideoProcessingError):
                raise
            raise VideoProcessingError(
                message=f"Could not access video media: {str(e)}",
                details={"video_id": video_id, "error": str(e)},
            ) from e

        finally:
            if os.path.exists(video_temp_dir):
                shutil.rmtree(video_temp_dir, ignore_errors=True)
