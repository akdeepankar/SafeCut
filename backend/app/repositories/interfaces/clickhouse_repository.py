from abc import ABC, abstractmethod
from typing import List, Optional, Dict, Any
from app.models.scene import SceneAnalysis
from app.models.transcript import TranscriptResult, TranscriptSegment


class IClickHouseRepository(ABC):
    """
    Abstract interface for ClickHouse operations.
    Designed for high-throughput temporal and vector storage of video scenes,
    embeddings, transcription segments, and safety metrics.
    """

    @abstractmethod
    async def connect(self) -> None:
        """Establishes connection / pool to ClickHouse cluster."""
        pass

    @abstractmethod
    async def disconnect(self) -> None:
        """Closes connection to ClickHouse."""
        pass

    @abstractmethod
    async def insert_scenes(self, video_id: str, scenes: List[SceneAnalysis]) -> None:
        """Stores scene boundaries, multi-modal features, and embeddings."""
        pass

    @abstractmethod
    async def get_scenes_by_video_id(self, video_id: str) -> List[SceneAnalysis]:
        """Fetches all scenes for a given video ID sorted by start timestamp."""
        pass

    @abstractmethod
    async def insert_transcript(self, transcript: TranscriptResult) -> None:
        """Stores tokenized transcript segments and timestamps."""
        pass

    @abstractmethod
    async def get_transcript_by_video_id(self, video_id: str) -> Optional[TranscriptResult]:
        """Retrieves full transcript segments for a given video."""
        pass

    @abstractmethod
    async def search_similar_scenes(
        self,
        embedding: List[float],
        top_k: int = 10,
        filter_category: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Vector similarity search over video scene embeddings in ClickHouse."""
        pass
