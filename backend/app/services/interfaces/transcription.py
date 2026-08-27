from abc import ABC, abstractmethod
from typing import Optional
from app.models.transcript import TranscriptResult


class ITranscriptionService(ABC):
    """Abstract interface for audio transcription service (e.g. Whisper / Cloud Speech-to-Text / Gemini)."""

    @abstractmethod
    async def transcribe(
        self,
        video_id: str,
        audio_path: str,
        language: Optional[str] = None
    ) -> TranscriptResult:
        """Extracts text and word-level timestamps from an audio file."""
        pass
