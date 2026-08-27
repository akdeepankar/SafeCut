import re
import asyncio
import subprocess
from typing import List
from app.models.scene import CandidateSceneBoundary
from app.config.logging import get_logger

logger = get_logger(__name__)

# Pattern to extract pts_time from ffmpeg showinfo / scene filter output
# Example: [Parsed_showinfo_1 @ 0x...] n:  42 pts: 21021 pts_time:0.84084 pos: 12345 fmt:yuv420p ...
PTS_TIME_REGEX = re.compile(r"pts_time:\s*([\d.]+)")


class SceneDetectionService:
    """
    Detects candidate visual scene and shot boundaries in video media
    using FFmpeg visual scene change detection.
    """

    def __init__(
        self,
        scene_threshold: float = 0.3,
        min_scene_duration_ms: int = 2000,
        max_default_scene_duration_ms: int = 30000,
    ) -> None:
        self.scene_threshold = scene_threshold
        self.min_scene_duration_ms = min_scene_duration_ms
        self.max_default_scene_duration_ms = max_default_scene_duration_ms

    def _run_ffmpeg_scene_detection(self, video_path: str) -> List[float]:
        """Runs FFmpeg scene change detection and returns cut timestamps in seconds."""
        cmd = [
            "ffmpeg",
            "-i", video_path,
            "-filter_complex", f"select='gt(scene,{self.scene_threshold})',showinfo",
            "-f", "null",
            "-",
        ]

        try:
            result = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
            )
            # FFmpeg writes showinfo logs to stderr
            output = result.stderr
            timestamps = []
            for line in output.splitlines():
                if "Parsed_showinfo" in line:
                    match = PTS_TIME_REGEX.search(line)
                    if match:
                        timestamps.append(float(match.group(1)))
            return sorted(list(set(timestamps)))

        except Exception as e:
            logger.warning(f"FFmpeg scene detection execution failed: {e}")
            return []

    def detect_candidate_boundaries(
        self,
        video_path: str,
        duration_ms: int,
    ) -> List[CandidateSceneBoundary]:
        """
        Detects candidate boundaries and produces a contiguous list of CandidateSceneBoundary
        covering the full duration [0, duration_ms].
        """
        if duration_ms <= 0:
            return []

        # Run FFmpeg scene detection
        cut_seconds = self._run_ffmpeg_scene_detection(video_path)
        cut_ms_list = [int(round(s * 1000)) for s in cut_seconds if 0 < int(round(s * 1000)) < duration_ms]

        # Filter out cuts that are too close together
        filtered_cuts: List[int] = []
        last_cut = 0
        for cut in cut_ms_list:
            if (cut - last_cut) >= self.min_scene_duration_ms and (duration_ms - cut) >= self.min_scene_duration_ms:
                filtered_cuts.append(cut)
                last_cut = cut

        # If no cuts were detected or video has very long uncut intervals, partition if exceeding max length
        all_points = [0] + filtered_cuts + [duration_ms]
        boundaries: List[CandidateSceneBoundary] = []

        for i in range(len(all_points) - 1):
            start = all_points[i]
            end = all_points[i + 1]

            # If a candidate interval is exceptionally long (e.g. static podcast/screen share), partition logically
            if (end - start) > self.max_default_scene_duration_ms:
                sub_start = start
                while sub_start < end:
                    sub_end = min(sub_start + self.max_default_scene_duration_ms, end)
                    # If remaining segment would be too small, absorb it
                    if (end - sub_end) < self.min_scene_duration_ms:
                        sub_end = end
                    boundaries.append(CandidateSceneBoundary(start_ms=sub_start, end_ms=sub_end))
                    sub_start = sub_end
            else:
                boundaries.append(CandidateSceneBoundary(start_ms=start, end_ms=end))

        logger.info(
            f"Detected {len(boundaries)} candidate scene boundaries for {video_path} "
            f"(duration={duration_ms}ms, detected_cuts={len(cut_ms_list)})"
        )
        return boundaries

    async def detect_scenes_async(
        self,
        video_path: str,
        duration_ms: int,
    ) -> List[CandidateSceneBoundary]:
        """Asynchronous wrapper for scene boundary detection."""
        return await asyncio.to_thread(self.detect_candidate_boundaries, video_path, duration_ms)
