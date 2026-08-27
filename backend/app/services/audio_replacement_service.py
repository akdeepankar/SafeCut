import os
import asyncio
import subprocess
from typing import Optional, Tuple

from app.core.exceptions import AudioReplacementError
from app.config.logging import get_logger

logger = get_logger(__name__)


class AudioReplacementService:
    """
    Blends adapted replacement dialogue into source audio streams using deterministic
    trim + concat sequencing. Guarantees that replacement speech occupies the target interval
    with micro-fades at boundaries to eliminate clicks/pops without muting speech content.
    """

    def _measure_audio_volume_db(
        self,
        audio_path: str,
        start_sec: Optional[float] = None,
        dur_sec: Optional[float] = None,
    ) -> Tuple[float, float]:
        """Returns (mean_volume_db, max_volume_db) using FFmpeg volumedetect filter."""
        cmd = ["ffmpeg", "-y"]
        if start_sec is not None and start_sec > 0:
            cmd.extend(["-ss", f"{start_sec:.3f}"])
        cmd.extend(["-i", audio_path])
        if dur_sec is not None and dur_sec > 0:
            cmd.extend(["-t", f"{dur_sec:.3f}"])
        cmd.extend(["-af", "volumedetect", "-f", "null", "-"])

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
        except Exception as e:
            logger.warning(f"[AudioReplacementService] Volume detection failed for {audio_path}: {e}")
            return -100.0, -100.0

    def _blend_audio_sync(
        self,
        source_audio_path: str,
        replacement_audio_path: str,
        planned_start_ms: int,
        planned_end_ms: int,
        output_blended_path: str,
        crossfade_ms: int = 15,
        video_id: Optional[str] = None,
        execution_id: Optional[str] = None,
    ) -> str:
        """
        Deterministic BEFORE + REPLACEMENT + AFTER trim and concat audio blending.
        Normalizes sample rates to 44.1kHz stereo, pads/fits speech to target duration,
        and verifies the replacement interval is non-silent before completing.
        """
        start_sec = max(0.0, planned_start_ms / 1000.0)
        end_sec = max(0.0, planned_end_ms / 1000.0)
        target_dur_sec = max(0.05, (planned_end_ms - planned_start_ms) / 1000.0)
        fade_sec = min(0.03, max(0.005, crossfade_ms / 1000.0))

        # Boundary fade timestamps (fade out starts at target_dur_sec - fade_sec)
        rep_fade_out_start = max(0.0, target_dur_sec - fade_sec)

        os.makedirs(os.path.dirname(output_blended_path), exist_ok=True)

        if start_sec <= 0.001:
            filter_complex = (
                f"[1:a]atrim=start=0:end={target_dur_sec:.3f},apad=whole_dur={target_dur_sec:.3f},asetpts=PTS-STARTPTS,"
                f"afade=t=in:st=0:d={fade_sec:.3f},afade=t=out:st={rep_fade_out_start:.3f}:d={fade_sec:.3f},"
                f"aformat=sample_fmts=s16:sample_rates=44100:channel_layouts=stereo[a_rep];"
                f"[0:a]atrim=start={end_sec:.3f},asetpts=PTS-STARTPTS,"
                f"aformat=sample_fmts=s16:sample_rates=44100:channel_layouts=stereo[a_after];"
                f"[a_rep][a_after]concat=n=2:v=0:a=1[outa]"
            )
        else:
            filter_complex = (
                f"[0:a]atrim=start=0:end={start_sec:.3f},asetpts=PTS-STARTPTS,"
                f"aformat=sample_fmts=s16:sample_rates=44100:channel_layouts=stereo[a_before];"
                f"[1:a]atrim=start=0:end={target_dur_sec:.3f},apad=whole_dur={target_dur_sec:.3f},asetpts=PTS-STARTPTS,"
                f"afade=t=in:st=0:d={fade_sec:.3f},afade=t=out:st={rep_fade_out_start:.3f}:d={fade_sec:.3f},"
                f"aformat=sample_fmts=s16:sample_rates=44100:channel_layouts=stereo[a_rep];"
                f"[0:a]atrim=start={end_sec:.3f},asetpts=PTS-STARTPTS,"
                f"aformat=sample_fmts=s16:sample_rates=44100:channel_layouts=stereo[a_after];"
                f"[a_before][a_rep][a_after]concat=n=3:v=0:a=1[outa]"
            )

        cmd = [
            "ffmpeg", "-y",
            "-i", source_audio_path,
            "-i", replacement_audio_path,
            "-filter_complex", filter_complex,
            "-map", "[outa]",
            "-acodec", "pcm_s16le",
            "-ar", "44100",
            "-ac", "2",
            output_blended_path,
        ]

        logger.info(
            f"[AudioReplacementService] Generating blended audio:\n"
            f"  - Command: {' '.join(cmd)}\n"
            f"  - Interval: {planned_start_ms}ms -> {planned_end_ms}ms (target_dur={target_dur_sec:.3f}s)\n"
            f"  - Output: {output_blended_path}"
        )

        try:
            subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True)
        except subprocess.CalledProcessError as e:
            logger.error(f"[AudioReplacementService] Primary trim+concat failed: {e.stderr}")
            # Fallback without fades
            fb_filter = (
                f"[0:a]atrim=start=0:end={start_sec:.3f},asetpts=PTS-STARTPTS,aformat=sample_fmts=s16:sample_rates=44100:channel_layouts=stereo[a_before];"
                f"[1:a]atrim=start=0:end={target_dur_sec:.3f},apad=whole_dur={target_dur_sec:.3f},asetpts=PTS-STARTPTS,aformat=sample_fmts=s16:sample_rates=44100:channel_layouts=stereo[a_rep];"
                f"[0:a]atrim=start={end_sec:.3f},asetpts=PTS-STARTPTS,aformat=sample_fmts=s16:sample_rates=44100:channel_layouts=stereo[a_after];"
                f"[a_before][a_rep][a_after]concat=n=3:v=0:a=1[outa]"
            ) if start_sec > 0.001 else (
                f"[1:a]atrim=start=0:end={target_dur_sec:.3f},apad=whole_dur={target_dur_sec:.3f},asetpts=PTS-STARTPTS,aformat=sample_fmts=s16:sample_rates=44100:channel_layouts=stereo[a_rep];"
                f"[0:a]atrim=start={end_sec:.3f},asetpts=PTS-STARTPTS,aformat=sample_fmts=s16:sample_rates=44100:channel_layouts=stereo[a_after];"
                f"[a_rep][a_after]concat=n=2:v=0:a=1[outa]"
            )
            fb_cmd = [
                "ffmpeg", "-y",
                "-i", source_audio_path,
                "-i", replacement_audio_path,
                "-filter_complex", fb_filter,
                "-map", "[outa]",
                "-acodec", "pcm_s16le",
                "-ar", "44100",
                "-ac", "2",
                output_blended_path,
            ]
            subprocess.run(fb_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True)

        # Step 5 & 6: Extract debug check artifact and validate replacement interval is audible
        debug_dir = os.path.join(os.getcwd(), "data", "media", video_id or "default", "debug")
        os.makedirs(debug_dir, exist_ok=True)
        debug_check_path = os.path.join(debug_dir, f"replacement_check_{execution_id or 'latest'}.wav")

        extract_cmd = [
            "ffmpeg", "-y",
            "-ss", f"{start_sec:.3f}",
            "-i", output_blended_path,
            "-t", f"{target_dur_sec:.3f}",
            "-acodec", "pcm_s16le",
            "-ar", "44100",
            "-ac", "2",
            debug_check_path,
        ]
        subprocess.run(extract_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True)

        mean_vol, max_vol = self._measure_audio_volume_db(debug_check_path)
        logger.info(
            f"[AudioReplacementService] Replacement interval check artifact ({debug_check_path}): "
            f"mean_vol={mean_vol:.1f} dB, max_vol={max_vol:.1f} dB"
        )

        if mean_vol <= -65.0 and max_vol <= -50.0:
            raise AudioReplacementError(
                f"Audio replacement validation failed: replacement interval in blended audio is silent "
                f"(mean_volume={mean_vol:.1f} dB, max_volume={max_vol:.1f} dB).",
                details={
                    "mean_volume_db": mean_vol,
                    "max_volume_db": max_vol,
                    "debug_path": debug_check_path,
                    "planned_start_ms": planned_start_ms,
                    "planned_end_ms": planned_end_ms,
                },
            )

        return output_blended_path

    async def blend_audio(
        self,
        source_audio_path: str,
        replacement_audio_path: str,
        planned_start_ms: int,
        planned_end_ms: int,
        output_blended_path: str,
        crossfade_ms: int = 15,
        video_id: Optional[str] = None,
        execution_id: Optional[str] = None,
    ) -> str:
        """Async wrapper for non-destructive audio interval blending."""
        return await asyncio.to_thread(
            self._blend_audio_sync,
            source_audio_path,
            replacement_audio_path,
            planned_start_ms,
            planned_end_ms,
            output_blended_path,
            crossfade_ms,
            video_id,
            execution_id,
        )

