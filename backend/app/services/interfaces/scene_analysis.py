from abc import ABC, abstractmethod
from typing import List
from app.models.scene import SceneBoundary, SceneAnalysis


class ISceneAnalysisService(ABC):
    """Abstract interface for video temporal segmentation and multimodal scene understanding."""

    @abstractmethod
    async def detect_scenes(self, video_path: str) -> List[SceneBoundary]:
        """Detects shot/scene cut boundaries across a video file."""
        pass

    @abstractmethod
    async def analyze_scene(
        self,
        video_id: str,
        scene: SceneBoundary,
        video_path: str
    ) -> SceneAnalysis:
        """Analyzes visual context, detects entities, and extracts embeddings via Gemini."""
        pass
