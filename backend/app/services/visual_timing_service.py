import asyncio
import json
import os
import subprocess
from typing import Tuple, Optional

from app.models.enums import TimingFit
from app.config.logging import get_logger

logger = get_logger(__name__)


class VisualTimingService:
    """
    Service for analyzing and safely fitting generated visual replacement clips
    to the exact target replacement interval in the source video.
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
            # Try stream duration first, then format duration
            streams = info.get("streams", [])
            dur_sec = None
            for s in streams:
                if "duration" in s:
                    dur_sec = float(s["duration"])
                    break
            if dur_sec is None and "format" in info and "duration" in info["format"]:
                dur_sec = float(info["format"]["duration"])
            if dur_sec is None:
                dur_sec = 0.0
            return int(round(dur_sec * 1000.0))
        except Exception as e:
            logger.error(f"[VisualTimingService] Failed to probe duration for {video_path}: {e}")
            raise RuntimeError(f"Could not probe duration of video: {video_path}") from e

    def analyze_duration_fit(self, actual_duration_ms: int, target_duration_ms: int) -> Tuple[TimingFit, float, int]:
        """
        Analyzes the duration compatibility between generated clip and target interval.
        Returns (TimingFit, speed_ratio, diff_ms).
        """
        if target_duration_ms <= 0:
            return TimingFit.POOR, 1.0, actual_duration_ms

        ratio = actual_duration_ms / target_duration_ms
        diff_ms = abs(actual_duration_ms - target_duration_ms)

        # Tolerance bands
        if diff_ms <= 150 or (0.95 <= ratio <= 1.05):
            fit = TimingFit.GOOD
        elif diff_ms <= 600 or (0.80 <= ratio <= 1.25):
            fit = TimingFit.ACCEPTABLE
        else:
            fit = TimingFit.POOR

        return fit, ratio, diff_ms

    async def fit_clip_to_duration(
        self,
        generated_clip_path: str,
        target_duration_ms: int,
        output_path: str,
        target_width: Optional[int] = None,
        target_height: Optional[int] = None,
        target_fps: float = 24.0,
    ) -> str:
        """
        Safely adjusts and conforms the generated visual clip to target duration, resolution, and fps.
        """
        return await asyncio.to_thread(
            self._fit_clip_sync,
            generated_clip_path,
            target_duration_ms,
            output_path,
            target_width,
            target_height,
            target_fps,
        )

    def _fit_clip_sync(
        self,
        generated_clip_path: str,
        target_duration_ms: int,
        output_path: str,
        target_width: Optional[int] = None,
        target_height: Optional[int] = None,
        target_fps: float = 24.0,
    ) -> str:
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        actual_dur_ms = self.probe_video_duration_ms(generated_clip_path)
        fit, ratio, diff_ms = self.analyze_duration_fit(actual_dur_ms, target_duration_ms)
        target_sec = target_duration_ms / 1000.0

        logger.info(
            f"[VisualTimingService] Fitting clip: actual={actual_dur_ms}ms, target={target_duration_ms}ms, fit={fit.value}, ratio={ratio:.3f}"
        )

        vf_filters = []

        # 1. Video scaling / padding if target resolution provided
        if target_width and target_height:
            # Scale while preserving aspect ratio and pad to exact target resolution
            scale_filter = (
                f"scale={target_width}:{target_height}:force_original_aspect_ratio=decrease,"
                f"pad={target_width}:{target_height}:(ow-iw)/2:(oh-ih)/2:black"
            )
            vf_filters.append(scale_filter)

        # 2. Frame rate conformity
        vf_filters.append(f"fps={target_fps}")

        # 3. Speed/PTS adjustment or trimming
        if fit == TimingFit.GOOD and diff_ms <= 50:
            # Direct conform with trimming
            vf_chain = ",".join(vf_filters) if vf_filters else "null"
            cmd = [
                "ffmpeg", "-y",
                "-i", generated_clip_path,
                "-vf", vf_chain,
                "-t", f"{target_sec:.3f}",
                "-c:v", "libx264",
                "-preset", "fast",
                "-crf", "18",
                "-pix_fmt", "yuv420p",
                "-an",
                output_path,
            ]
        elif fit in (TimingFit.GOOD, TimingFit.ACCEPTABLE) and (0.80 <= ratio <= 1.25):
            # Apply setpts to smoothly match duration without abrupt cut
            pts_factor = target_duration_ms / float(actual_dur_ms)
            vf_filters.append(f"setpts={pts_factor:.6f}*PTS")
            vf_chain = ",".join(vf_filters)
            cmd = [
                "ffmpeg", "-y",
                "-i", generated_clip_path,
                "-vf", vf_chain,
                "-t", f"{target_sec:.3f}",
                "-c:v", "libx264",
                "-preset", "fast",
                "-crf", "18",
                "-pix_fmt", "yuv420p",
                "-an",
                output_path,
            ]
        else:
            # Fallback: Trim or loop/pad with freeze
            vf_chain = ",".join(vf_filters) if vf_filters else "null"
            cmd = [
                "ffmpeg", "-y",
                "-i", generated_clip_path,
                "-vf", vf_chain,
                "-t", f"{target_sec:.3f}",
                "-c:v", "libx264",
                "-preset", "fast",
                "-crf", "18",
                "-pix_fmt", "yuv420p",
                "-an",
                output_path,
            ]

        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if res.returncode != 0:
            logger.error(f"[VisualTimingService] FFmpeg fit failed: {res.stderr}")
            raise RuntimeError(f"FFmpeg duration fit failed: {res.stderr}")

        return output_path
