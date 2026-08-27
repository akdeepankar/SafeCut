import os
import json
import asyncio
import subprocess
from typing import Dict, Any, Optional

from app.config.logging import get_logger

logger = get_logger(__name__)


class VisualClipExtractionService:
    """
    Extracts exact source video intervals using FFmpeg for downstream visual adaptation.
    Preserves original resolution, frame rate, aspect ratio, and audio.
    Guarantees non-destructive extraction (source video is never modified).
    """

    def _probe_video_sync(self, video_path: str) -> Dict[str, Any]:
        """Probes video metadata via ffprobe."""
        cmd = [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration,size,bit_rate",
            "-show_entries", "stream=codec_name,channels,sample_rate,width,height,r_frame_rate",
            "-of", "json",
            video_path,
        ]
        try:
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
            return json.loads(res.stdout.decode("utf-8"))
        except Exception as e:
            logger.warning(f"[VisualClipExtractionService] FFprobe failed for '{video_path}': {e}")
            return {}

    def _extract_clip_sync(
        self,
        source_video_path: str,
        output_clip_path: str,
        start_ms: int,
        end_ms: int,
    ) -> Dict[str, Any]:
        """
        Synchronous worker: extracts [start_ms, end_ms] from source_video_path into output_clip_path.
        """
        if not os.path.exists(source_video_path):
            raise FileNotFoundError(f"Source video not found: {source_video_path}")

        duration_ms = max(0, end_ms - start_ms)
        if duration_ms <= 0:
            raise ValueError(f"Invalid clip duration: start={start_ms}ms, end={end_ms}ms (duration={duration_ms}ms)")

        os.makedirs(os.path.dirname(output_clip_path), exist_ok=True)

        start_sec = max(0.0, start_ms / 1000.0)
        dur_sec = duration_ms / 1000.0

        # High-quality frame-accurate re-encode slice
        cmd = [
            "ffmpeg", "-y",
            "-ss", f"{start_sec:.3f}",
            "-i", source_video_path,
            "-t", f"{dur_sec:.3f}",
            "-c:v", "libx264",
            "-preset", "fast",
            "-crf", "18",
            "-c:a", "aac",
            "-b:a", "192k",
            "-pix_fmt", "yuv420p",
            "-avoid_negative_ts", "make_zero",
            output_clip_path,
        ]

        logger.info(
            f"[VisualClipExtractionService] Slicing clip from {start_ms}ms to {end_ms}ms ({duration_ms}ms) -> '{output_clip_path}'"
        )
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if res.returncode != 0:
            err_msg = res.stderr.decode("utf-8", errors="replace")
            logger.error(f"[VisualClipExtractionService] FFmpeg clip extraction failed: {err_msg}")
            raise RuntimeError(f"FFmpeg visual clip extraction failed: {err_msg}")

        probe = self._probe_video_sync(output_clip_path)
        actual_dur_sec = 0.0
        width = 0
        height = 0
        try:
            actual_dur_sec = float(probe.get("format", {}).get("duration", 0.0))
            for st in probe.get("streams", []):
                if st.get("width") and st.get("height"):
                    width = int(st["width"])
                    height = int(st["height"])
                    break
        except Exception:
            actual_dur_sec = dur_sec

        actual_dur_ms = int(actual_dur_sec * 1000)
        logger.info(
            f"[VisualClipExtractionService] Extracted source clip: duration={actual_dur_ms}ms ({width}x{height}) at '{output_clip_path}'"
        )

        return {
            "output_path": output_clip_path,
            "start_ms": start_ms,
            "end_ms": end_ms,
            "target_duration_ms": duration_ms,
            "actual_duration_ms": actual_dur_ms,
            "width": width,
            "height": height,
            "file_size": os.path.getsize(output_clip_path) if os.path.exists(output_clip_path) else 0,
        }

    async def extract_clip(
        self,
        source_video_path: str,
        output_clip_path: str,
        start_ms: int,
        end_ms: int,
    ) -> Dict[str, Any]:
        """Async non-blocking extraction of source clip."""
        return await asyncio.to_thread(
            self._extract_clip_sync,
            source_video_path,
            output_clip_path,
            start_ms,
            end_ms,
        )
