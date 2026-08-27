import os
import json
import asyncio
import subprocess
from typing import Tuple, Optional, Dict, Any

from app.config.logging import get_logger

logger = get_logger(__name__)


class GeneratedClipTimingService:
    """
    Service for analyzing Veo provider generated output clips (e.g. 4s/6s/8s)
    and selecting/trimming the best temporal window to match the exact SafeCut required duration.
    """

    def probe_video_duration_ms(self, video_path: str) -> int:
        """Probes the video stream duration in milliseconds using ffprobe."""
        if not os.path.exists(video_path):
            raise FileNotFoundError(f"Video file not found at: {video_path}")
        cmd = [
            "ffprobe",
            "-v", "error",
            "-show_entries", "format=duration:stream=duration",
            "-of", "json",
            video_path,
        ]
        try:
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True)
            info = json.loads(res.stdout)
            streams = info.get("streams", [])
            dur_sec = None
            for s in streams:
                if "duration" in s:
                    try:
                        dur_sec = float(s["duration"])
                        break
                    except (ValueError, TypeError):
                        pass
            if dur_sec is None and "format" in info and "duration" in info["format"]:
                try:
                    dur_sec = float(info["format"]["duration"])
                except (ValueError, TypeError):
                    pass
            if dur_sec is None:
                dur_sec = 0.0
            return int(round(dur_sec * 1000.0))
        except Exception as e:
            logger.error(f"[GeneratedClipTimingService] Failed to probe duration for {video_path}: {e}")
            raise RuntimeError(f"Could not probe duration of video: {video_path}") from e

    def _trim_and_conform_clip_sync(
        self,
        provider_output_path: str,
        target_duration_ms: int,
        output_path: str,
        start_offset_ms: int = 0,
        target_fps: float = 24.0,
    ) -> Tuple[str, int, int]:
        """
        Trims generated clip to target duration starting at start_offset_ms.
        Returns:
            Tuple[output_path, actual_trimmed_duration_ms, start_offset_ms]
        """
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        provider_dur_ms = self.probe_video_duration_ms(provider_output_path)
        
        # Determine effective trim duration
        trim_duration_ms = min(target_duration_ms, provider_dur_ms) if target_duration_ms > 0 else provider_dur_ms
        start_sec = max(0.0, start_offset_ms / 1000.0)
        dur_sec = max(0.1, trim_duration_ms / 1000.0)

        logger.info(
            f"[GeneratedClipTimingService] Trimming provider clip ({provider_dur_ms}ms) -> target={target_duration_ms}ms "
            f"(offset={start_offset_ms}ms, duration={dur_sec:.3f}s) -> '{output_path}'"
        )

        cmd = [
            "ffmpeg", "-y",
            "-ss", f"{start_sec:.3f}",
            "-i", provider_output_path,
            "-t", f"{dur_sec:.3f}",
            "-vf", f"fps={target_fps}",
            "-c:v", "libx264",
            "-preset", "fast",
            "-crf", "18",
            "-pix_fmt", "yuv420p",
            "-an",
            output_path,
        ]

        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if res.returncode != 0 or not os.path.exists(output_path) or os.path.getsize(output_path) == 0:
            logger.error(f"[GeneratedClipTimingService] FFmpeg trim failed: {res.stderr}")
            raise RuntimeError(f"FFmpeg trim failed: {res.stderr}")

        trimmed_dur_ms = self.probe_video_duration_ms(output_path)
        return output_path, trimmed_dur_ms, start_offset_ms

    async def trim_and_conform_generated_clip(
        self,
        provider_output_path: str,
        target_duration_ms: int,
        output_path: str,
        start_offset_ms: int = 0,
        target_fps: float = 24.0,
    ) -> Tuple[str, int, int]:
        """
        Asynchronously trims generated provider output video to the desired duration.
        """
        return await asyncio.to_thread(
            self._trim_and_conform_clip_sync,
            provider_output_path=provider_output_path,
            target_duration_ms=target_duration_ms,
            output_path=output_path,
            start_offset_ms=start_offset_ms,
            target_fps=target_fps,
        )
