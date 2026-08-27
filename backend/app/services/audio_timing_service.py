import os
import asyncio
import subprocess
from typing import Tuple, Dict, Any, Optional

from app.models.enums import TimingFit
from app.services.speech_generation_service import _measure_audio_duration_ms
from app.config.logging import get_logger

logger = get_logger(__name__)


class AudioTimingService:
    """
    Evaluates timing fit of generated replacement speech against the planned target duration,
    and performs safe, pitch-preserving tempo corrections via FFmpeg.
    """

    @staticmethod
    def classify_timing(target_duration_ms: int, actual_duration_ms: int) -> Tuple[TimingFit, float]:
        """
        Classifies timing difference:
        - GOOD: within ±10%
        - ACCEPTABLE: within ±20%
        - POOR: more than ±20%
        """
        if target_duration_ms <= 0:
            return TimingFit.GOOD, 0.0

        diff_ratio = abs(actual_duration_ms - target_duration_ms) / float(target_duration_ms)
        if diff_ratio <= 0.10:
            return TimingFit.GOOD, diff_ratio
        elif diff_ratio <= 0.20:
            return TimingFit.ACCEPTABLE, diff_ratio
        else:
            return TimingFit.POOR, diff_ratio

    def _adjust_tempo_sync(
        self,
        input_audio_path: str,
        output_audio_path: str,
        target_duration_ms: int,
    ) -> Tuple[str, int, TimingFit]:
        """Applies FFmpeg atempo filter to conform duration to target_duration_ms."""
        current_dur_ms = _measure_audio_duration_ms(input_audio_path)
        if current_dur_ms <= 0 or target_duration_ms <= 0:
            return input_audio_path, current_dur_ms, TimingFit.GOOD

        tempo_factor = current_dur_ms / float(target_duration_ms)
        # Constrain tempo factor to safe non-distorting atempo range (0.50 to 2.00)
        tempo_factor = max(0.50, min(2.00, tempo_factor))

        cmd = [
            "ffmpeg", "-y",
            "-i", input_audio_path,
            "-filter:a", f"atempo={tempo_factor:.3f}",
            "-acodec", "pcm_s16le",
            output_audio_path,
        ]
        try:
            subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
            adjusted_dur = _measure_audio_duration_ms(output_audio_path)
            timing_fit, _ = self.classify_timing(target_duration_ms, adjusted_dur)
            logger.info(
                f"[AudioTimingService] Adjusted tempo by factor {tempo_factor:.2f}: "
                f"{current_dur_ms}ms -> {adjusted_dur}ms (target={target_duration_ms}ms, fit={timing_fit.value})"
            )
            return output_audio_path, adjusted_dur, timing_fit
        except Exception as e:
            logger.warning(f"[AudioTimingService] FFmpeg tempo adjustment failed: {e}")
            timing_fit, _ = self.classify_timing(target_duration_ms, current_dur_ms)
            return input_audio_path, current_dur_ms, timing_fit

    async def adjust_tempo(
        self,
        input_audio_path: str,
        output_audio_path: str,
        target_duration_ms: int,
    ) -> Tuple[str, int, TimingFit]:
        """Async wrapper for pitch-preserving tempo adjustment."""
        return await asyncio.to_thread(
            self._adjust_tempo_sync,
            input_audio_path,
            output_audio_path,
            target_duration_ms,
        )
