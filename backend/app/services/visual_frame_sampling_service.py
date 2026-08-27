import os
import asyncio
import subprocess
from typing import List, Tuple, Optional
from app.services.media_storage_service import MediaStorageService
from app.config.logging import get_logger

logger = get_logger(__name__)


class VisualFrameSamplingError(Exception):
    """Exception raised for frame extraction failures during interval refinement."""
    pass


class VisualFrameSamplingService:
    """
    Service responsible for sampling video frames across broad and boundary intervals
    for visual action localization and refinement.
    """

    def __init__(self, storage_service: Optional[MediaStorageService] = None) -> None:
        self.storage = storage_service or MediaStorageService()

    def _extract_single_frame_sync(self, source_path: str, timestamp_ms: int, output_path: str) -> str:
        """Extracts a single JPEG frame at timestamp_ms using ffmpeg."""
        if os.path.exists(output_path) and os.path.getsize(output_path) > 0:
            return output_path

        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        ts_sec = timestamp_ms / 1000.0

        # Fast seek before input + accurate seek
        cmd = [
            "ffmpeg",
            "-y",
            "-ss", f"{ts_sec:.3f}",
            "-i", source_path,
            "-frames:v", "1",
            "-q:v", "2",
            output_path,
        ]

        result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if result.returncode != 0 or not os.path.exists(output_path) or os.path.getsize(output_path) == 0:
            logger.warning(
                f"[VisualFrameSamplingService] ffmpeg single frame extraction failed at {timestamp_ms}ms: {result.stderr.strip()}"
            )
            # Try fallback without -ss before -i if seeking at keyframes was problematic
            fallback_cmd = [
                "ffmpeg",
                "-y",
                "-i", source_path,
                "-ss", f"{ts_sec:.3f}",
                "-frames:v", "1",
                "-q:v", "2",
                output_path,
            ]
            fallback_res = subprocess.run(fallback_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            if fallback_res.returncode != 0 or not os.path.exists(output_path) or os.path.getsize(output_path) == 0:
                raise VisualFrameSamplingError(
                    f"Failed to extract frame at {timestamp_ms}ms ({ts_sec:.3f}s) from '{source_path}': {fallback_res.stderr.strip()}"
                )

        return output_path

    def _probe_duration_ms(self, source_path: str) -> Optional[int]:
        """Probes video duration in milliseconds via ffprobe."""
        cmd = [
            "ffprobe",
            "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            source_path,
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if res.returncode == 0 and res.stdout.strip():
            try:
                dur_sec = float(res.stdout.strip())
                return int(dur_sec * 1000)
            except ValueError:
                pass
        return None

    def _sample_interval_sync(
        self,
        video_id: str,
        plan_id: str,
        source_video_path: str,
        stage: str,
        start_ms: int,
        end_ms: int,
        interval_ms: int,
    ) -> List[Tuple[int, str]]:
        """Synchronously extracts frames at given interval across [start_ms, end_ms]."""
        if not os.path.exists(source_video_path):
            raise FileNotFoundError(f"Source video file not found at: {source_video_path}")

        stage_dir = self.storage.get_visual_refinement_stage_dir(video_id, plan_id, stage)
        os.makedirs(stage_dir, exist_ok=True)

        # Probe video duration to avoid seeking past EOF
        max_duration_ms = self._probe_duration_ms(source_video_path)
        if max_duration_ms is not None and max_duration_ms > 100:
            end_ms = min(end_ms, max_duration_ms - 50)
            start_ms = min(start_ms, end_ms)

        if start_ms > end_ms:
            start_ms, end_ms = end_ms, start_ms

        # Generate timestamps
        timestamps: List[int] = []
        cur = start_ms
        while cur <= end_ms:
            timestamps.append(cur)
            cur += interval_ms

        if not timestamps:
            timestamps = [start_ms]
        elif timestamps[-1] < end_ms:
            timestamps.append(end_ms)


        results: List[Tuple[int, str]] = []
        for ts in timestamps:
            frame_filename = f"frame_{ts:06d}.jpg"
            out_path = os.path.join(stage_dir, frame_filename)
            try:
                extracted_path = self._extract_single_frame_sync(source_video_path, ts, out_path)
                results.append((ts, extracted_path))
            except Exception as e:
                logger.warning(f"[VisualFrameSamplingService] Could not extract frame at {ts}ms for stage '{stage}': {e}")

        logger.info(
            f"[VisualFrameSamplingService] Sampled {len(results)}/{len(timestamps)} frames for stage '{stage}' "
            f"across {start_ms}-{end_ms}ms (interval={interval_ms}ms) -> '{stage_dir}'"
        )
        return results

    async def sample_coarse_frames(
        self,
        video_id: str,
        plan_id: str,
        source_video_path: str,
        start_ms: int,
        end_ms: int,
        interval_ms: int = 500,
    ) -> List[Tuple[int, str]]:
        """Samples frames at coarse intervals (~500ms) across broad range [start_ms, end_ms]."""
        return await asyncio.to_thread(
            self._sample_interval_sync,
            video_id,
            plan_id,
            source_video_path,
            "coarse",
            start_ms,
            end_ms,
            interval_ms,
        )

    async def sample_boundary_frames(
        self,
        video_id: str,
        plan_id: str,
        source_video_path: str,
        stage: str,
        window_start_ms: int,
        window_end_ms: int,
        interval_ms: int = 100,
    ) -> List[Tuple[int, str]]:
        """Samples frames at fine intervals (~100ms) around a specific boundary window."""
        return await asyncio.to_thread(
            self._sample_interval_sync,
            video_id,
            plan_id,
            source_video_path,
            stage,
            window_start_ms,
            window_end_ms,
            interval_ms,
        )
