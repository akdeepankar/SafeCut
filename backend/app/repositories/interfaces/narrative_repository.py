from abc import ABC, abstractmethod
from typing import List, Optional
from app.models.narrative import NarrativeAnalysis


class INarrativeAnalysisRepository(ABC):
    """Abstract interface for Firestore operational persistence of Narrative Analyses."""

    @abstractmethod
    async def save_analyses(
        self,
        video_id: str,
        analyses: List[NarrativeAnalysis],
    ) -> List[NarrativeAnalysis]:
        """Saves narrative analyses into Firestore."""
        pass

    @abstractmethod
    async def get_analyses(
        self,
        video_id: str,
        scene_id: Optional[str] = None,
        detection_id: Optional[str] = None,
    ) -> List[NarrativeAnalysis]:
        """Retrieves narrative analyses for a video with optional scene/detection filtering."""
        pass

    @abstractmethod
    async def get_analysis(
        self, video_id: str, analysis_id: str
    ) -> Optional[NarrativeAnalysis]:
        """Retrieves a single narrative analysis by ID."""
        pass

    @abstractmethod
    async def delete_analyses(self, video_id: str) -> int:
        """Deletes all narrative analyses for a video."""
        pass
