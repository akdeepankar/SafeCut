import os
import re
import math
import wave
import struct
import subprocess
from typing import Optional, List, Dict, Any, Tuple
from pydantic import BaseModel, Field

from app.models.transcript import Transcript, TranscriptSegment
from app.models.scene import Scene
from app.models.enums import VoiceMatchQuality, VoiceMatchConfidence
from app.config.logging import get_logger

logger = get_logger(__name__)


class SpeakerReferenceResult(BaseModel):
    """Clean reference audio extracted for speaker voice matching."""
    reference_audio_path: Optional[str] = Field(None, description="Path to extracted reference WAV file.")
    duration_ms: int = Field(default=0, description="Duration of reference audio in ms.")
    speaker: Optional[str] = Field(None, description="Identified speaker or character name.")
    quality: VoiceMatchQuality = Field(default=VoiceMatchQuality.UNAVAILABLE, description="Reference audio quality.")
    confidence: VoiceMatchConfidence = Field(default=VoiceMatchConfidence.NONE, description="Speaker identification confidence.")
    start_ms: Optional[int] = Field(None, description="Start timestamp of reference segment in source timeline.")
    end_ms: Optional[int] = Field(None, description="End timestamp of reference segment in source timeline.")
    estimated_pitch_hz: Optional[float] = Field(None, description="Estimated fundamental frequency (F0) in Hz.")


class SpeakerReferenceService:
    """
    Extracts clean reference speech clips from the source audio for the identified speaker,
    guaranteeing no overlap with sensitive target intervals and preserving local video job scoping.
    """

    @staticmethod
    def _estimate_pitch_hz(wav_path: str) -> Optional[float]:
        """
        Lightweight, pure-python fundamental frequency (F0) pitch estimator
        using short-time autocorrelation over PCM 16-bit frames.
        """
        try:
            with wave.open(wav_path, "rb") as wf:
                sr = wf.getframerate()
                n = wf.getnframes()
                channels = wf.getnchannels()
                if n <= 0 or sr <= 0:
                    return None
                raw = wf.readframes(n)

            count = n * channels
            shorts = struct.unpack(f"<{count}h", raw)
            if channels == 2:
                mono = [(shorts[i * 2] + shorts[i * 2 + 1]) // 2 for i in range(n)]
            else:
                mono = list(shorts)

            frame_len = int(sr * 0.04)  # 40ms window
            hop_len = int(sr * 0.02)    # 20ms step
            pitches: List[float] = []

            # Pitch bounds for human speech: 85 Hz to 450 Hz
            min_lag = max(1, int(sr / 450))
            max_lag = int(sr / 85)

            for start in range(0, len(mono) - frame_len, hop_len):
                frame = mono[start : start + frame_len]
                peak = max(abs(x) for x in frame)
                if peak < 800:
                    continue  # Noise floor threshold

                e0 = sum(x * x for x in frame)
                if e0 == 0:
                    continue

                best_corr = 0
                best_lag = 0
                for lag in range(min_lag, min(max_lag, frame_len)):
                    corr = sum(frame[i] * frame[i + lag] for i in range(frame_len - lag))
                    if corr > best_corr:
                        best_corr = corr
                        best_lag = lag

                if best_lag > 0 and best_corr > 0.35 * e0:
                    f0 = sr / float(best_lag)
                    pitches.append(f0)

            if pitches:
                pitches.sort()
                return round(pitches[len(pitches) // 2], 1)
        except Exception as e:
            logger.debug(f"[SpeakerReferenceService] Pitch estimation fallback: {e}")
        return None

    @staticmethod
    def _measure_volume_db(audio_path: str) -> Tuple[float, float]:
        """Measures (mean_volume_db, max_volume_db) using FFmpeg volumedetect."""
        cmd = ["ffmpeg", "-y", "-i", audio_path, "-af", "volumedetect", "-f", "null", "-"]
        try:
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            mean_vol = -100.0
            max_vol = -100.0
            for line in res.stderr.splitlines():
                if "mean_volume:" in line:
                    parts = line.split("mean_volume:")
                    mean_vol = float(parts[1].replace("dB", "").strip())
                elif "max_volume:" in line:
                    parts = line.split("max_volume:")
                    max_vol = float(parts[1].replace("dB", "").strip())
            return mean_vol, max_vol
        except Exception:
            return -100.0, -100.0

    def extract_reference_audio(
        self,
        video_id: str,
        scene_id: Optional[str],
        speaker: Optional[str],
        planned_start_ms: int,
        planned_end_ms: int,
        source_audio_path: str,
        transcript: Optional[Transcript] = None,
        scene: Optional[Scene] = None,
    ) -> SpeakerReferenceResult:
        """
        Extracts 2-8s of clean reference speech from the source audio timeline,
        avoiding the target interval and storing the clip in the video's local reference directory.
        """
        if not source_audio_path or not os.path.exists(source_audio_path):
            logger.warning(f"[SpeakerReferenceService] Source audio '{source_audio_path}' not found.")
            return SpeakerReferenceResult(
                speaker=speaker,
                quality=VoiceMatchQuality.UNAVAILABLE,
                confidence=VoiceMatchConfidence.NONE,
            )

        ref_dir = os.path.join(os.getcwd(), "data", "media", video_id, "references")
        os.makedirs(ref_dir, exist_ok=True)

        buffer_ms = 250
        sensitive_start = max(0, planned_start_ms - buffer_ms)
        sensitive_end = planned_end_ms + buffer_ms

        candidates: List[Tuple[int, int, bool]] = []  # (start_ms, end_ms, exact_speaker_match)

        # 1. Search transcript segments for non-overlapping candidate speech
        if transcript and transcript.segments:
            for seg in transcript.segments:
                seg_start = seg.start_ms
                seg_end = seg.end_ms
                dur = seg_end - seg_start
                if dur < 800:
                    continue

                # Check if segment overlaps with sensitive interval
                if max(seg_start, sensitive_start) < min(seg_end, sensitive_end):
                    continue

                exact_match = False
                if speaker and seg.speaker:
                    if speaker.lower() in seg.speaker.lower() or seg.speaker.lower() in speaker.lower():
                        exact_match = True

                candidates.append((seg_start, seg_end, exact_match))

        # 2. Select best candidate window (preferring 2000ms-8000ms duration)
        best_start = 0
        best_end = 0
        best_exact = False

        if candidates:
            # Sort: exact speaker match first, then closest duration to 4000ms
            candidates.sort(
                key=lambda c: (
                    not c[2],  # exact matches first
                    abs((c[1] - c[0]) - 4000),  # closest to 4s
                )
            )
            c_start, c_end, c_exact = candidates[0]
            # Cap maximum candidate slice to 6.0s
            dur = c_end - c_start
            if dur > 6000:
                c_end = c_start + 6000
            best_start, best_end, best_exact = c_start, c_end, c_exact
        else:
            # Fallback heuristic: take a 3.0s clean slice from earlier in the scene/video
            if planned_start_ms >= 3500:
                best_start = max(0, planned_start_ms - 3500)
                best_end = max(0, planned_start_ms - 500)
            else:
                best_start = planned_end_ms + 500
                best_end = planned_end_ms + 3500

        ref_dur_ms = best_end - best_start
        if ref_dur_ms < 500:
            return SpeakerReferenceResult(
                speaker=speaker,
                quality=VoiceMatchQuality.UNAVAILABLE,
                confidence=VoiceMatchConfidence.NONE,
            )

        # 3. Extract audio clip with FFmpeg
        safe_speaker = re.sub(r"[^\w\-]", "_", (speaker or "speaker").lower())
        out_name = f"speaker_ref_{safe_speaker}_{scene_id or 'scene'}_{best_start}_{best_end}.wav"
        out_path = os.path.join(ref_dir, out_name)

        start_sec = best_start / 1000.0
        dur_sec = ref_dur_ms / 1000.0

        extract_cmd = [
            "ffmpeg", "-y",
            "-ss", f"{start_sec:.3f}",
            "-i", source_audio_path,
            "-t", f"{dur_sec:.3f}",
            "-acodec", "pcm_s16le",
            "-ar", "44100",
            "-ac", "2",
            out_path,
        ]

        try:
            subprocess.run(extract_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True)
        except Exception as e:
            logger.warning(f"[SpeakerReferenceService] Audio extraction failed: {e}")
            return SpeakerReferenceResult(
                speaker=speaker,
                quality=VoiceMatchQuality.UNAVAILABLE,
                confidence=VoiceMatchConfidence.NONE,
            )

        # 4. Measure volume & pitch
        mean_vol, max_vol = self._measure_volume_db(out_path)
        pitch_hz = self._estimate_pitch_hz(out_path)

        # 5. Quality and confidence evaluation
        if mean_vol > -50.0 and ref_dur_ms >= 1800:
            quality = VoiceMatchQuality.GOOD
            confidence = VoiceMatchConfidence.HIGH if (best_exact or speaker) else VoiceMatchConfidence.MEDIUM
        elif mean_vol > -65.0 and ref_dur_ms >= 750:
            quality = VoiceMatchQuality.ACCEPTABLE
            confidence = VoiceMatchConfidence.MEDIUM if best_exact else VoiceMatchConfidence.LOW
        else:
            quality = VoiceMatchQuality.POOR
            confidence = VoiceMatchConfidence.LOW

        logger.info(
            f"[SpeakerReferenceService] Extracted speaker reference '{out_path}' "
            f"({ref_dur_ms}ms, speaker='{speaker}', pitch={pitch_hz}Hz, mean_vol={mean_vol:.1f}dB, "
            f"quality={quality.value}, confidence={confidence.value})"
        )

        return SpeakerReferenceResult(
            reference_audio_path=out_path,
            duration_ms=ref_dur_ms,
            speaker=speaker,
            quality=quality,
            confidence=confidence,
            start_ms=best_start,
            end_ms=best_end,
            estimated_pitch_hz=pitch_hz,
        )
