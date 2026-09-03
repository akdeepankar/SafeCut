import os
import re
import shutil
import asyncio
import subprocess
from contextlib import asynccontextmanager
from typing import AsyncGenerator
import yt_dlp

from app.config.settings import settings
from app.core.exceptions import AudioExtractionError
from app.config.logging import get_logger

logger = get_logger(__name__)

# Patterns that require yt-dlp (YouTube, Vimeo, etc.)
_YTDLP_URL_PATTERNS = re.compile(
    r"(?:https?://)?(?:www\.)?"
    r"(?:youtube\.com|youtu\.be|youtube-nocookie\.com|vimeo\.com)",
    re.IGNORECASE,
)


class AudioService:
    """
    Downloads audio streams from authorized video sources,
    converts audio to 16kHz mono WAV for Speech-to-Text, and ensures temporary file cleanup.
    """

    def __init__(self, temp_dir: str = settings.MEDIA_TEMP_DIR) -> None:
        self.temp_dir = temp_dir
        os.makedirs(self.temp_dir, exist_ok=True)

    def _needs_ytdlp(self, source_url: str) -> bool:
        """Returns True if the URL requires yt-dlp (YouTube/Vimeo), False for local paths or direct HTTPS."""
        if not source_url.startswith("http"):
            return False  # local file path
        return bool(_YTDLP_URL_PATTERNS.search(source_url))

    def _download_audio_ytdlp(self, source_url: str, output_template: str) -> str:
        """Downloads best audio stream via yt-dlp (YouTube and similar platforms)."""
        ydl_opts = {
            "format": "bestaudio/best",
            "outtmpl": output_template,
            "no_warnings": True,
            "quiet": True,
            "noplaylist": True,
            "socket_timeout": 30,
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([source_url])

        # Resolve the downloaded file path
        base_dir = os.path.dirname(output_template)
        base_name = os.path.basename(output_template).split(".")[0]
        for fname in os.listdir(base_dir):
            if fname.startswith(base_name) and not fname.endswith(".wav"):
                return os.path.join(base_dir, fname)

        if os.path.exists(output_template):
            return output_template

        raise AudioExtractionError(f"Downloaded audio file not found for template {output_template}")

    def _extract_audio_ffmpeg_direct(self, source: str, output_path: str) -> str:
        """
        Extracts audio directly from a local file path or a signed HTTPS URL using ffmpeg.
        Used for GCS-staged local files or pre-signed direct download URLs.
        """
        cmd = [
            "ffmpeg", "-y",
            "-i", source,
            "-vn",               # strip video
            "-acodec", "pcm_s16le",
            "-ar", str(settings.STT_SAMPLE_RATE_HERTZ),
            "-ac", "1",
            output_path,
        ]
        try:
            result = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=True,
                timeout=300,
            )
            return output_path
        except subprocess.CalledProcessError as e:
            logger.error(f"ffmpeg direct audio extraction failed: {e.stderr}")
            raise AudioExtractionError(
                message=f"ffmpeg direct audio extraction failed: {e.stderr}",
                details={"source": source},
            ) from e
        except FileNotFoundError as e:
            raise AudioExtractionError("FFmpeg binary is required for audio processing.") from e

    def _convert_to_speech_wav(self, input_path: str, output_wav_path: str) -> str:
        """
        Converts audio file to 16kHz mono 16-bit PCM WAV using FFmpeg
        for optimal Google Cloud Speech-to-Text ingestion.
        """
        cmd = [
            "ffmpeg",
            "-y",                     # Overwrite output if exists
            "-i", input_path,          # Input audio file
            "-ar", str(settings.STT_SAMPLE_RATE_HERTZ),  # 16000 Hz
            "-ac", "1",               # Mono channel
            "-c:a", "pcm_s16le",      # 16-bit linear PCM
            output_wav_path,
        ]

        try:
            result = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=True,
            )
            return output_wav_path
        except subprocess.CalledProcessError as e:
            logger.error(f"FFmpeg audio conversion failed: {e.stderr}")
            raise AudioExtractionError(
                message=f"FFmpeg audio conversion failed: {e.stderr}",
                details={"input_path": input_path, "output_wav_path": output_wav_path},
            ) from e
        except FileNotFoundError as e:
            logger.error("FFmpeg binary not found on system PATH.")
            raise AudioExtractionError("FFmpeg binary is required for audio processing.") from e

    @asynccontextmanager
    async def extract_speech_audio(self, source_url: str, video_id: str) -> AsyncGenerator[str, None]:
        """
        Context manager that downloads source audio, converts it to 16kHz WAV,
        yields the WAV file path, and reliably cleans up temporary files on exit.

        Routes:
        - Local file path or direct HTTPS URL (GCS signed URL) → ffmpeg direct extraction
        - YouTube/Vimeo URL → yt-dlp download then ffmpeg conversion
        """
        video_temp_dir = os.path.join(self.temp_dir, video_id)
        os.makedirs(video_temp_dir, exist_ok=True)

        raw_template = os.path.join(video_temp_dir, "raw_audio.%(ext)s")
        target_wav = os.path.join(video_temp_dir, "speech_16k.wav")

        try:
            logger.info(f"Extracting audio for video {video_id} from source (ytdlp={self._needs_ytdlp(source_url)})")

            if self._needs_ytdlp(source_url):
                # YouTube / platform URLs — use yt-dlp then ffmpeg convert
                downloaded_raw = await asyncio.to_thread(self._download_audio_ytdlp, source_url, raw_template)
                logger.info(f"Converting yt-dlp audio {downloaded_raw} → WAV at {target_wav}")
                converted_wav = await asyncio.to_thread(self._convert_to_speech_wav, downloaded_raw, target_wav)
            else:
                # Local file or direct HTTPS URL (GCS signed URL) — single ffmpeg pass
                logger.info(f"Using ffmpeg direct extraction for source={source_url[:80]}...")
                converted_wav = await asyncio.to_thread(self._extract_audio_ffmpeg_direct, source_url, target_wav)

            yield converted_wav

        except Exception as e:
            logger.error(f"Audio extraction workflow failed for video {video_id}: {e}")
            if isinstance(e, AudioExtractionError):
                raise
            raise AudioExtractionError(
                message=f"Failed to extract audio from video source: {str(e)}",
                details={"video_id": video_id, "error": str(e)},
            ) from e

        finally:
            # Clean up temporary audio files and folder
            if os.path.exists(video_temp_dir):
                logger.debug(f"Cleaning up temporary audio directory {video_temp_dir}")
                shutil.rmtree(video_temp_dir, ignore_errors=True)
