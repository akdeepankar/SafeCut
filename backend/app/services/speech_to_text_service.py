import os
import asyncio
from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field

from app.config.settings import settings
from app.services.transcript_normalizer import seconds_to_ms
from app.core.exceptions import TranscriptionError
from app.config.logging import get_logger

logger = get_logger(__name__)


class STTResult(BaseModel):
    """Raw transcription output from a Speech-to-Text provider."""
    language: str = "en"
    raw_segments: List[Dict[str, Any]] = Field(default_factory=list)
    confidence: Optional[float] = None


class ISpeechToTextService(ABC):
    """Abstract interface for Speech-to-Text providers."""

    @abstractmethod
    async def transcribe_audio(
        self,
        audio_path: str,
        language_code: Optional[str] = None
    ) -> STTResult:
        """Transcribes a local audio file and returns timestamped word/sentence segments."""
        pass


class GoogleCloudSpeechToTextService(ISpeechToTextService):
    """
    Google Cloud Speech-to-Text API implementation (v1/v2).
    Extracts word-level timestamps, automatic punctuation, and detected language.
    """

    def __init__(
        self,
        language_code: Optional[str] = None,
        sample_rate: Optional[int] = None,
        model: Optional[str] = None,
    ) -> None:
        self.language_code = language_code or settings.STT_LANGUAGE_CODE
        self.sample_rate = sample_rate or settings.STT_SAMPLE_RATE_HERTZ
        self.model = model or settings.STT_MODEL
        self._client = None

    def _get_client(self):
        """Initializes Google Cloud Speech client lazily."""
        if self._client is None:
            try:
                from google.cloud import speech_v1 as speech
                self._client = speech.SpeechClient()
            except Exception as e:
                logger.error(f"Failed to initialize Google Cloud SpeechClient: {e}")
                raise TranscriptionError(
                    f"Google Cloud SpeechClient initialization failed: {e}. "
                    "Ensure GOOGLE_APPLICATION_CREDENTIALS or GCP auth is configured."
                ) from e
        return self._client

    def _transcribe_sync(self, audio_path: str, lang_code: str) -> STTResult:
        """Synchronous transcription execution via Google Cloud Speech SDK."""
        from google.cloud import speech_v1 as speech

        client = self._get_client()

        file_size_mb = os.path.getsize(audio_path) / (1024 * 1024)
        logger.info(f"Submitting audio file {audio_path} ({file_size_mb:.2f} MB) to Google Cloud Speech-to-Text")

        with open(audio_path, "rb") as f:
            content = f.read()

        audio = speech.RecognitionAudio(content=content)
        config = speech.RecognitionConfig(
            encoding=speech.RecognitionConfig.AudioEncoding.LINEAR16,
            sample_rate_hertz=self.sample_rate,
            language_code=lang_code,
            enable_word_time_offsets=settings.STT_ENABLE_WORD_TIMESTAMPS,
            enable_automatic_punctuation=settings.STT_ENABLE_AUTOMATIC_PUNCTUATION,
            model=self.model,
        )

        try:
            # For short audio clips (< 1 min / ~10MB), recognize is fast & synchronous
            if file_size_mb < 10:
                response = client.recognize(config=config, audio=audio)
            else:
                operation = client.long_running_recognize(config=config, audio=audio)
                logger.info(f"Waiting for Google Cloud STT Long-Running operation...")
                response = operation.result(timeout=600)

            return self._parse_google_speech_response(response, lang_code)

        except Exception as e:
            logger.error(f"Google Cloud Speech-to-Text API request failed: {e}")
            raise TranscriptionError(f"Google Cloud Speech-to-Text failed: {str(e)}") from e

    def _parse_google_speech_response(self, response: Any, lang_code: str) -> STTResult:
        """Parses Google Cloud Speech protobuf response into raw segments."""
        raw_segments: List[Dict[str, Any]] = []
        overall_confidence_sum = 0.0
        confidence_count = 0

        for result in response.results:
            if not result.alternatives:
                continue

            alt = result.alternatives[0]
            transcript_text = alt.transcript.strip()
            if not transcript_text:
                continue

            if alt.confidence:
                overall_confidence_sum += alt.confidence
                confidence_count += 1

            words: List[Dict[str, Any]] = []
            start_ms: Optional[int] = None
            end_ms: Optional[int] = None

            for word_info in alt.words:
                w_start_sec = word_info.start_time.total_seconds()
                w_end_sec = word_info.end_time.total_seconds()
                w_start_ms = seconds_to_ms(w_start_sec)
                w_end_ms = seconds_to_ms(w_end_sec)

                if start_ms is None or w_start_ms < start_ms:
                    start_ms = w_start_ms
                if end_ms is None or w_end_ms > end_ms:
                    end_ms = w_end_ms

                words.append({
                    "text": word_info.word,
                    "start_ms": w_start_ms,
                    "end_ms": max(w_end_ms, w_start_ms + 100),
                    "confidence": word_info.confidence if hasattr(word_info, "confidence") else None,
                })

            if start_ms is None:
                start_ms = 0
            if end_ms is None or end_ms <= start_ms:
                end_ms = start_ms + max(len(transcript_text.split()) * 400, 1000)

            raw_segments.append({
                "start_ms": start_ms,
                "end_ms": end_ms,
                "text": transcript_text,
                "words": words,
                "confidence": alt.confidence if hasattr(alt, "confidence") else None,
            })

        avg_confidence = (
            overall_confidence_sum / confidence_count
            if confidence_count > 0
            else None
        )

        detected_lang = lang_code[:2] if lang_code else "en"

        return STTResult(
            language=detected_lang,
            raw_segments=raw_segments,
            confidence=avg_confidence,
        )

    async def transcribe_audio(
        self,
        audio_path: str,
        language_code: Optional[str] = None
    ) -> STTResult:
        """Executes Google Cloud Speech transcription asynchronously."""
        lang = language_code or self.language_code
        return await asyncio.to_thread(self._transcribe_sync, audio_path, lang)
