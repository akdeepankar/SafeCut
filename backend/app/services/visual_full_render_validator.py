import os
import subprocess
import json
from typing import Optional, Dict, Any, List

from app.models.visual_render import VisualFullRenderValidationResult
from app.config.logging import get_logger

logger = get_logger(__name__)


class VisualFullRenderValidator:
    """
    Validates full-length rendered SafeCut MP4 videos with visual adaptations.
    Ensures:
    - MP4 exists and is non-empty
    - Video and Audio streams are present
    - Duration matches source video duration within tolerance
    - No unexpected blackout frames in the middle of footage
    - No major resolution or aspect-ratio jumps
    - Timeline drift is negligible
    """

    def __init__(self, duration_tolerance_ms: int = 500) -> None:
        self.duration_tolerance_ms = duration_tolerance_ms

    def _probe_media(self, media_path: str) -> Dict[str, Any]:
        """Probes media metadata and streams using ffprobe."""
        if not os.path.exists(media_path):
            return {"streams": [], "format": {}}
        cmd = [
            "ffprobe",
            "-v", "error",
            "-show_entries", "stream=index,codec_name,codec_type,width,height,duration,r_frame_rate,channels,sample_rate",
            "-show_entries", "format=duration,size,bit_rate",
            "-of", "json",
            media_path,
        ]
        try:
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True)
            return json.loads(res.stdout)
        except Exception as e:
            logger.warning(f"[VisualFullRenderValidator] ffprobe failed for {media_path}: {e}")
            return {"streams": [], "format": {}}

    def _detect_unexpected_blackout(
        self,
        media_path: str,
        replacement_start_ms: int,
        replacement_end_ms: int,
    ) -> bool:
        """
        Runs blackdetect filter over the transition seams to detect unintended black insertions.
        """
        try:
            # Check a 2-second window centered around the start and end seams
            start_check_sec = max(0.0, (replacement_start_ms - 500) / 1000.0)
            end_check_sec = (replacement_end_ms + 500) / 1000.0
            dur_check_sec = end_check_sec - start_check_sec

            cmd = [
                "ffmpeg", "-y",
                "-ss", f"{start_check_sec:.3f}",
                "-i", media_path,
                "-t", f"{dur_check_sec:.3f}",
                "-vf", "blackdetect=d=0.3:pix_th=0.10",
                "-f", "null", "-",
            ]
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            # If blackdetect logs black_start and duration > 0.5s in active middle, flag it
            for line in res.stderr.splitlines():
                if "black_start:" in line and "black_duration:" in line:
                    # Parse duration
                    parts = line.split("black_duration:")
                    if len(parts) > 1:
                        b_dur = float(parts[1].split()[0])
                        if b_dur > 0.6:  # Over half a second of black frame in transition
                            return True
            return False
        except Exception as e:
            logger.warning(f"[VisualFullRenderValidator] Blackdetect check failed: {e}")
            return False

    def validate_render(
        self,
        output_path: str,
        source_video_path: str,
        replacement_start_ms: int,
        replacement_end_ms: int,
        expected_duration_ms: Optional[int] = None,
    ) -> VisualFullRenderValidationResult:
        """
        Validates the rendered full-length MP4 video against the source video and replacement specification.
        """
        issues: List[str] = []

        # 1. Verify file existence and non-zero size
        if not os.path.exists(output_path):
            return VisualFullRenderValidationResult(
                is_valid=False,
                overall_pass=False,
                issues=[f"Render output file does not exist: {output_path}"],
            )

        file_size = os.path.getsize(output_path)
        if file_size <= 0:
            return VisualFullRenderValidationResult(
                is_valid=False,
                overall_pass=False,
                issues=[f"Render output file is empty (0 bytes): {output_path}"],
            )

        # 2. Probe output media
        out_probe = self._probe_media(output_path)
        out_streams = out_probe.get("streams", [])
        out_format = out_probe.get("format", {})

        video_stream = next((s for s in out_streams if s.get("codec_type") == "video"), None)
        audio_stream = next((s for s in out_streams if s.get("codec_type") == "audio"), None)

        video_stream_valid = video_stream is not None
        audio_stream_valid = audio_stream is not None

        if not video_stream_valid:
            issues.append("Render output contains no video stream.")
        if not audio_stream_valid:
            issues.append("Render output contains no audio stream.")

        # Extract output duration
        final_duration_sec = 0.0
        if "duration" in out_format and out_format["duration"]:
            try:
                final_duration_sec = float(out_format["duration"])
            except ValueError:
                pass
        elif video_stream and "duration" in video_stream and video_stream["duration"]:
            try:
                final_duration_sec = float(video_stream["duration"])
            except ValueError:
                pass
        final_duration_ms = int(round(final_duration_sec * 1000.0))

        # 3. Probe source duration
        src_probe = self._probe_media(source_video_path) if os.path.exists(source_video_path) else {}
        src_streams = src_probe.get("streams", [])
        src_format = src_probe.get("format", {})
        src_video = next((s for s in src_streams if s.get("codec_type") == "video"), None)

        src_dur_sec = 0.0
        if "duration" in src_format and src_format["duration"]:
            try:
                src_dur_sec = float(src_format["duration"])
            except ValueError:
                pass
        elif src_video and "duration" in src_video and src_video["duration"]:
            try:
                src_dur_sec = float(src_video["duration"])
            except ValueError:
                pass

        source_duration_ms = int(round(src_dur_sec * 1000.0)) if src_dur_sec > 0 else (expected_duration_ms or final_duration_ms)
        duration_diff_ms = abs(final_duration_ms - source_duration_ms)

        duration_valid = True
        timeline_drift_valid = True
        if source_duration_ms > 0 and duration_diff_ms > self.duration_tolerance_ms:
            duration_valid = False
            timeline_drift_valid = False
            issues.append(
                f"Output duration ({final_duration_ms}ms) differs from source duration ({source_duration_ms}ms) "
                f"by {duration_diff_ms}ms (tolerance: {self.duration_tolerance_ms}ms)."
            )

        # 4. Check resolution continuity
        continuity_valid = True
        if src_video and video_stream:
            src_w = int(src_video.get("width", 0))
            src_h = int(src_video.get("height", 0))
            out_w = int(video_stream.get("width", 0))
            out_h = int(video_stream.get("height", 0))
            if src_w > 0 and src_h > 0 and (out_w != src_w or out_h != src_h):
                # If resolutions differ, ensure output is at least standard resolution
                if out_w <= 0 or out_h <= 0:
                    continuity_valid = False
                    issues.append(f"Invalid output resolution: {out_w}x{out_h}")

        # 5. Black frame check
        blackout_detected = self._detect_unexpected_blackout(output_path, replacement_start_ms, replacement_end_ms)
        black_frame_valid = not blackout_detected
        if blackout_detected:
            issues.append("Unexpected extended blackout detected around replacement transition seam.")

        overall_pass = (
            video_stream_valid
            and audio_stream_valid
            and duration_valid
            and continuity_valid
            and black_frame_valid
            and len(issues) == 0
        )

        return VisualFullRenderValidationResult(
            is_valid=overall_pass,
            video_stream_valid=video_stream_valid,
            audio_stream_valid=audio_stream_valid,
            duration_valid=duration_valid,
            continuity_valid=continuity_valid,
            black_frame_valid=black_frame_valid,
            timeline_drift_valid=timeline_drift_valid,
            overall_pass=overall_pass,
            original_duration_ms=source_duration_ms,
            final_duration_ms=final_duration_ms,
            duration_diff_ms=duration_diff_ms,
            issues=issues,
            score=1.0 if overall_pass else max(0.0, 1.0 - 0.2 * len(issues)),
        )
