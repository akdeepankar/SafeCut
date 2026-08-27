from abc import ABC, abstractmethod
from typing import List
from app.models.scene import SceneAnalysis, VisualDetection
from app.models.transcript import TranscriptSegment


class IContentDetectionService(ABC):
    """Abstract interface for detecting sensitive and inappropriate content."""

    @abstractmethod
    async def evaluate_visual_safety(
        self,
        scene: SceneAnalysis
    ) -> List[VisualDetection]:
        """Evaluates safety flags (violence, nudity, etc.) on visual scene data."""
        pass

    @abstractmethod
    async def evaluate_transcript_safety(
        self,
        segment: TranscriptSegment
    ) -> List[VisualDetection]:
        """Evaluates profanity and sensitive speech from transcript segments."""
        pass
