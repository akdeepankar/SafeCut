import os
import re
import subprocess
from typing import Optional, Tuple
from app.config.logging import get_logger

logger = get_logger(__name__)


class BlackFrameDetector:
    """
    Detects black/blank frames in video segments using ffmpeg's blackdetect filter.
    Ensures visual generation conditioning does not incorporate black tail frames.
    """

    def detect_black_start_in_window(
        self,
        video_path: str,
        window_start_ms: int,
        window_end_ms: int,
        pic_th: float = 0.90,
        pix_th: float = 0.10,
        min_duration_sec: float = 0.05,
    ) -> Optional[int]:
        """
        Detects if and where a black frame sequence starts within [window_start_ms, window_end_ms].
        Returns the absolute millisecond timestamp of the start of the black sequence, or None.
        """
        if not os.path.exists(video_path):
            logger.warning(f"[BlackFrameDetector] Video path not found: {video_path}")
            return None

        start_sec = window_start_ms / 1000.0
        end_sec = window_end_ms / 1000.0
        duration_sec = max(0.1, end_sec - start_sec)

        cmd = [
            "ffmpeg",
            "-ss", f"{start_sec:.3f}",
            "-t", f"{duration_sec:.3f}",
            "-i", video_path,
            "-vf", f"blackdetect=d={min_duration_sec}:pic_th={pic_th}:pix_th={pix_th}",
            "-f", "null",
            "-",
        ]

        try:
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False)
            # Example output: [Parsed_blackdetect_0 @ 0x...] black_start:2.44 black_end:3.84
            pattern = re.compile(r"black_start:([0-9.]+)")
            for line in res.stderr.splitlines():
                match = pattern.search(line)
                if match:
                    rel_black_start = float(match.group(1))
                    abs_black_start_ms = int((start_sec + rel_black_start) * 1000)
                    logger.info(
                        f"[BlackFrameDetector] Detected black start at rel={rel_black_start:.3f}s -> abs={abs_black_start_ms}ms"
                    )
                    return abs_black_start_ms
        except Exception as e:
            logger.warning(f"[BlackFrameDetector] ffmpeg blackdetect execution failed: {e}")

        return None

    def compute_effective_generation_interval(
        self,
        video_path: str,
        refined_start_ms: int,
        refined_end_ms: int,
        raw_action_start_ms: Optional[int] = None,
        raw_action_end_ms: Optional[int] = None,
    ) -> Tuple[int, int, int]:
        """
        Computes (effective_start_ms, effective_end_ms, effective_duration_ms).
        Clamps end_ms if black frames occur after the raw action.
        """
        eff_start = refined_start_ms
        eff_end = refined_end_ms

        black_start_ms = self.detect_black_start_in_window(
            video_path=video_path,
            window_start_ms=refined_start_ms,
            window_end_ms=refined_end_ms,
        )

        if black_start_ms is not None:
            # If black starts after raw_action_start, clamp effective end to black_start
            min_allowed_end = raw_action_end_ms or (refined_start_ms + 1000)
            if black_start_ms >= refined_start_ms:
                # Give a small safety margin or align with black onset
                eff_end = max(min_allowed_end, min(black_start_ms, refined_end_ms))
                logger.info(
                    f"[BlackFrameDetector] Clamped effective generation end from {refined_end_ms}ms to {eff_end}ms "
                    f"due to black tail frames at {black_start_ms}ms."
                )

        eff_duration = max(100, eff_end - eff_start)
        return eff_start, eff_end, eff_duration
