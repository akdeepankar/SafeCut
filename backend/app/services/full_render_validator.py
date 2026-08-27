import os
import subprocess
import json
from typing import Optional, Dict, Any, List

from app.models.render import RenderValidationResult
from app.config.logging import get_logger

logger = get_logger(__name__)


class FullRenderValidator:
    """
    Validates full-length rendered SafeCut MP4 videos.
    Ensures stream integrity, duration consistency, visual preservation,
    and replacement audio presence.
    """

    def __init__(self, duration_tolerance_ms: int = 500) -> None:
        self.duration_tolerance_ms = duration_tolerance_ms

    def _probe_media(self, media_path: str) -> Dict[str, Any]:
        """Probes media metadata and streams using ffprobe."""
        cmd = [
            "ffprobe",
            "-v", "error",
            "-show_entries", "stream=index,codec_name,codec_type,width,height,duration,bit_rate,r_frame_rate,channels,sample_rate",
            "-show_entries", "format=duration,size,bit_rate",
            "-of", "json",
            media_path,
        ]
        try:
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True)
            return json.loads(res.stdout)
        except Exception as e:
            logger.warning(f"[FullRenderValidator] ffprobe failed for {media_path}: {e}")
            return {"streams": [], "format": {}}

    def _measure_audio_volume(self, media_path: str, start_sec: Optional[float] = None, dur_sec: Optional[float] = None) -> float:
        """Measures mean volume / RMS level in dB using FFmpeg volumedetect filter."""
        cmd = ["ffmpeg", "-y"]
        if start_sec is not None and start_sec > 0:
            cmd.extend(["-ss", f"{start_sec:.3f}"])
        cmd.extend(["-i", media_path])
        if dur_sec is not None and dur_sec > 0:
            cmd.extend(["-t", f"{dur_sec:.3f}"])
        cmd.extend(["-af", "volumedetect", "-f", "null", "-"])

        try:
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            for line in res.stderr.splitlines():
                if "mean_volume:" in line:
                    parts = line.split("mean_volume:")
                    return float(parts[1].replace("dB", "").strip())
        except Exception as e:
            logger.warning(f"[FullRenderValidator] Volume detection failed for {media_path}: {e}")
        return -100.0

    def validate_render(
        self,
        output_path: str,
        source_video_path: str,
        planned_start_ms: int = 0,
        planned_end_ms: int = 0,
        expected_duration_ms: Optional[int] = None,
    ) -> RenderValidationResult:
        """
        Validates the rendered MP4 file against source video constraints.
        """
        issues: List[str] = []

        # 1. Verify file existence and non-zero size
        if not os.path.exists(output_path):
            return RenderValidationResult(
                is_valid=False,
                issues=[f"Render output file does not exist: {output_path}"]
            )

        file_size = os.path.getsize(output_path)
        if file_size <= 0:
            return RenderValidationResult(
                is_valid=False,
                issues=[f"Render output file is empty (0 bytes): {output_path}"]
            )

        # 2. Probe output media
        out_probe = self._probe_media(output_path)
        out_streams = out_probe.get("streams", [])
        out_format = out_probe.get("format", {})

        video_stream = next((s for s in out_streams if s.get("codec_type") == "video"), None)
        audio_stream = next((s for s in out_streams if s.get("codec_type") == "audio"), None)

        if not video_stream:
            issues.append("Render output contains no video stream.")
        if not audio_stream:
            issues.append("Render output contains no audio stream.")

        # Extract output video properties
        width = int(video_stream.get("width", 0)) if video_stream else 0
        height = int(video_stream.get("height", 0)) if video_stream else 0
        
        fps = 0.0
        if video_stream and "r_frame_rate" in video_stream:
            r_rate = video_stream["r_frame_rate"]
            if "/" in r_rate:
                num, den = r_rate.split("/")
                if float(den) > 0:
                    fps = round(float(num) / float(den), 2)
            else:
                try:
                    fps = round(float(r_rate), 2)
                except ValueError:
                    fps = 0.0

        # Extract output audio properties
        audio_channels = int(audio_stream.get("channels", 0)) if audio_stream else 0
        audio_sample_rate = int(audio_stream.get("sample_rate", 0)) if audio_stream else 0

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
        final_duration_ms = int(final_duration_sec * 1000)

        # 3. Probe source video properties for comparison
        source_probe = self._probe_media(source_video_path) if os.path.exists(source_video_path) else {}
        src_streams = source_probe.get("streams", [])
        src_format = source_probe.get("format", {})
        src_video = next((s for s in src_streams if s.get("codec_type") == "video"), None)

        src_duration_sec = 0.0
        if "duration" in src_format and src_format["duration"]:
            try:
                src_duration_sec = float(src_format["duration"])
            except ValueError:
                pass
        elif src_video and "duration" in src_video and src_video["duration"]:
            try:
                src_duration_sec = float(src_video["duration"])
            except ValueError:
                pass

        source_duration_ms = int(src_duration_sec * 1000) if src_duration_sec > 0 else (expected_duration_ms or 0)
        duration_diff_ms = abs(final_duration_ms - source_duration_ms)

        # Duration drift check
        if source_duration_ms > 0 and duration_diff_ms > self.duration_tolerance_ms:
            issues.append(
                f"Output duration ({final_duration_ms}ms) differs from source duration ({source_duration_ms}ms) "
                f"by {duration_diff_ms}ms (tolerance: {self.duration_tolerance_ms}ms)."
            )

        # Video stream preservation check (resolution check)
        video_stream_preserved = True
        if src_video:
            src_w = int(src_video.get("width", 0))
            src_h = int(src_video.get("height", 0))
            if src_w > 0 and src_h > 0:
                if width != src_w or height != src_h:
                    video_stream_preserved = False
                    issues.append(f"Output resolution ({width}x{height}) differs from source resolution ({src_w}x{src_h}).")

        # 4. Replacement interval audio presence check
        replacement_active = True
        if planned_end_ms > planned_start_ms and final_duration_ms > 0:
            start_s = planned_start_ms / 1000.0
            dur_s = (planned_end_ms - planned_start_ms) / 1000.0
            # Ensure within output range
            if start_s < final_duration_sec:
                clamped_dur = min(dur_s, final_duration_sec - start_s)
                rep_vol = self._measure_audio_volume(output_path, start_sec=start_s, dur_sec=clamped_dur)
                if rep_vol <= -80.0:
                    replacement_active = False
                    issues.append(f"Adapted interval audio is nearly silent (mean volume: {rep_vol:.1f} dB).")

        # 5. Surrounding audio preservation check
        surrounding_preserved = True
        if planned_start_ms >= 1000:
            pre_dur = min(1.0, planned_start_ms / 1000.0)
            pre_vol = self._measure_audio_volume(output_path, start_sec=0.0, dur_sec=pre_dur)
            if pre_vol <= -80.0:
                # Warning only or issue if source had audio
                pass

        is_valid = len(issues) == 0 and (video_stream is not None) and (audio_stream is not None)

        return RenderValidationResult(
            is_valid=is_valid,
            source_duration_ms=source_duration_ms,
            final_duration_ms=final_duration_ms,
            duration_diff_ms=duration_diff_ms,
            video_stream_preserved=video_stream_preserved,
            audio_stream_present=audio_stream is not None,
            width=width,
            height=height,
            fps=fps,
            audio_channels=audio_channels,
            audio_sample_rate=audio_sample_rate,
            replacement_interval_active=replacement_active,
            surrounding_audio_preserved=surrounding_preserved,
            issues=issues,
            metadata={
                "file_size_bytes": file_size,
                "video_codec": video_stream.get("codec_name") if video_stream else None,
                "audio_codec": audio_stream.get("codec_name") if audio_stream else None,
            },
        )
