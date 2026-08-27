import os
import asyncio
import subprocess
from typing import Dict, Optional, Any

from app.models.visual_spec import VisualReferenceFrames
from app.config.logging import get_logger

logger = get_logger(__name__)


class ReferenceFrameService:
    """
    Extracts high-fidelity boundary and context reference frames from source video using FFmpeg.
    Extracted frames (before, start, middle, end, after) provide visual continuity conditioning
    for downstream visual generative models and human review.
    """

    def _extract_single_frame_sync(
        self,
        source_video_path: str,
        timestamp_ms: int,
        output_frame_path: str,
    ) -> Optional[str]:
        """Extracts a single JPEG image frame at timestamp_ms from source video."""
        if not os.path.exists(source_video_path):
            return None

        os.makedirs(os.path.dirname(output_frame_path), exist_ok=True)
        ts_sec = max(0.0, timestamp_ms / 1000.0)

        cmd = [
            "ffmpeg", "-y",
            "-ss", f"{ts_sec:.3f}",
            "-i", source_video_path,
            "-vframes", "1",
            "-q:v", "2",
            output_frame_path,
        ]

        try:
            subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
            if os.path.exists(output_frame_path) and os.path.getsize(output_frame_path) > 0:
                return output_frame_path
            return None
        except Exception as e:
            logger.warning(
                f"[ReferenceFrameService] Failed extracting frame at {timestamp_ms}ms ({output_frame_path}): {e}"
            )
            return None

    def _extract_reference_frames_sync(
        self,
        source_video_path: str,
        frames_dir: str,
        start_ms: int,
        end_ms: int,
        video_duration_ms: Optional[int] = None,
    ) -> VisualReferenceFrames:
        """
        Extracts start, middle, end, and optional before/after reference frames.
        """
        os.makedirs(frames_dir, exist_ok=True)

        frames_result = VisualReferenceFrames()

        # 1. Start frame
        start_path = os.path.join(frames_dir, "frame_start.jpg")
        frames_result.start = self._extract_single_frame_sync(source_video_path, start_ms, start_path)

        # 2. Middle frame
        mid_ms = int((start_ms + end_ms) / 2)
        mid_path = os.path.join(frames_dir, "frame_middle.jpg")
        frames_result.middle = self._extract_single_frame_sync(source_video_path, mid_ms, mid_path)

        # 3. End frame (slightly before end to avoid boundary overflow)
        safe_end_ms = max(start_ms, end_ms - 40)
        end_path = os.path.join(frames_dir, "frame_end.jpg")
        frames_result.end = self._extract_single_frame_sync(source_video_path, safe_end_ms, end_path)

        # 4. Context frame before (250ms before start if start > 0)
        if start_ms > 0:
            before_ms = max(0, start_ms - 250)
            before_path = os.path.join(frames_dir, "frame_before.jpg")
            frames_result.before = self._extract_single_frame_sync(source_video_path, before_ms, before_path)

        # 5. Context frame after (250ms after end if not beyond video duration)
        after_ms = end_ms + 250
        if video_duration_ms is None or after_ms <= video_duration_ms:
            after_path = os.path.join(frames_dir, "frame_after.jpg")
            frames_result.after = self._extract_single_frame_sync(source_video_path, after_ms, after_path)

        logger.info(
            f"[ReferenceFrameService] Extracted reference frames for window {start_ms}-{end_ms}ms to '{frames_dir}' "
            f"(start={bool(frames_result.start)}, mid={bool(frames_result.middle)}, end={bool(frames_result.end)}, "
            f"before={bool(frames_result.before)}, after={bool(frames_result.after)})"
        )
        return frames_result

    async def extract_reference_frames(
        self,
        source_video_path: str,
        frames_dir: str,
        start_ms: int,
        end_ms: int,
        video_duration_ms: Optional[int] = None,
    ) -> VisualReferenceFrames:
        """Async non-blocking reference frames extraction."""
        return await asyncio.to_thread(
            self._extract_reference_frames_sync,
            source_video_path,
            frames_dir,
            start_ms,
            end_ms,
            video_duration_ms,
        )
