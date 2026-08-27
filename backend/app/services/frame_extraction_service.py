import os
import shutil
import asyncio
import subprocess
from contextlib import asynccontextmanager
from typing import List, AsyncGenerator
from app.config.settings import settings
from app.config.logging import get_logger

logger = get_logger(__name__)


class FrameExtractionService:
    """
    Extracts a sparse set of representative visual frames from video intervals
    using FFmpeg for Gemini multimodal scene understanding.
    """

    def __init__(self, temp_dir: str = settings.MEDIA_TEMP_DIR) -> None:
        self.temp_dir = temp_dir
        os.makedirs(self.temp_dir, exist_ok=True)

    def _extract_single_frame(self, video_path: str, timestamp_sec: float, output_image_path: str) -> bool:
        """Extracts a single JPEG frame at a specific timestamp in seconds using fast seek."""
        cmd = [
            "ffmpeg",
            "-y",
            "-ss", f"{timestamp_sec:.3f}",
            "-i", video_path,
            "-vframes", "1",
            "-q:v", "3",
            output_image_path,
        ]
        try:
            subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=True,
            )
            return os.path.exists(output_image_path) and os.path.getsize(output_image_path) > 0
        except Exception as e:
            logger.warning(f"Failed to extract frame at {timestamp_sec}s from {video_path}: {e}")
            return False

    def extract_representative_frames(
        self,
        video_path: str,
        start_ms: int,
        end_ms: int,
        scene_output_dir: str,
        scene_id: str,
    ) -> List[str]:
        """
        Extracts 1 to 3 representative frames for a candidate scene:
        - Near beginning (15% offset)
        - Near middle (50% offset)
        - Near end (85% offset)
        Returns list of local filesystem JPEG paths.
        """
        os.makedirs(scene_output_dir, exist_ok=True)
        duration_ms = max(100, end_ms - start_ms)
        duration_sec = duration_ms / 1000.0
        start_sec = start_ms / 1000.0

        sample_points_sec: List[float] = []

        if duration_sec < 2.0:
            # 1 frame in middle
            sample_points_sec = [start_sec + duration_sec * 0.5]
        elif duration_sec < 5.0:
            # 2 frames
            sample_points_sec = [
                start_sec + duration_sec * 0.25,
                start_sec + duration_sec * 0.75,
            ]
        else:
            # 3 frames (beginning, middle, end)
            sample_points_sec = [
                start_sec + max(0.5, duration_sec * 0.15),
                start_sec + duration_sec * 0.50,
                start_sec + min(duration_sec - 0.5, duration_sec * 0.85),
            ]

        extracted_paths: List[str] = []
        for idx, t_sec in enumerate(sample_points_sec):
            frame_filename = f"{scene_id}_frame_{idx + 1}.jpg"
            frame_path = os.path.join(scene_output_dir, frame_filename)
            success = self._extract_single_frame(video_path, t_sec, frame_path)
            if success:
                extracted_paths.append(frame_path)

        return extracted_paths

    @asynccontextmanager
    async def extract_scene_frames_session(
        self,
        video_path: str,
        video_id: str,
    ) -> AsyncGenerator["FrameExtractionService", None]:
        """
        Session context manager creating a temporary frames directory
        and ensuring cleanup after scene analysis completes.
        """
        frames_dir = os.path.join(self.temp_dir, video_id, "frames")
        os.makedirs(frames_dir, exist_ok=True)
        try:
            yield self
        finally:
            if os.path.exists(frames_dir):
                shutil.rmtree(frames_dir, ignore_errors=True)
