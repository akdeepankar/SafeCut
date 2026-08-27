from abc import ABC, abstractmethod
from typing import List
from app.models.adaptation import EditDecision


class IVideoProcessor(ABC):
    """Abstract interface for FFmpeg media processing pipeline."""

    @abstractmethod
    async def download_video(self, source_url: str, output_path: str) -> str:
        """Downloads source video to local disk or scratch storage."""
        pass

    @abstractmethod
    async def extract_audio(self, video_path: str, audio_output_path: str) -> str:
        """Extracts audio track for transcription."""
        pass

    @abstractmethod
    async def extract_keyframes(self, video_path: str, output_dir: str, fps: float = 1.0) -> List[str]:
        """Extracts visual keyframes for multimodal visual analysis."""
        pass

    @abstractmethod
    async def apply_edits(
        self,
        input_video_path: str,
        decisions: List[EditDecision],
        output_video_path: str
    ) -> str:
        """Applies blur, mute, cut, and audio substitution filters via FFmpeg."""
        pass
