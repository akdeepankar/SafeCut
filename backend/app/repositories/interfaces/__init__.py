from app.repositories.interfaces.video_repository import IVideoRepository
from app.repositories.interfaces.clickhouse_repository import IClickHouseRepository
from app.repositories.interfaces.transcript_repository import ITranscriptRepository
from app.repositories.interfaces.scene_repository import ISceneRepository
from app.repositories.interfaces.clickhouse_transcript_repository import IClickHouseTranscriptIndexRepository
from app.repositories.interfaces.clickhouse_scene_repository import IClickHouseSceneIndexRepository
from app.repositories.interfaces.audience_profile_repository import IAudienceProfileRepository
from app.repositories.interfaces.content_detection_repository import IContentDetectionRepository
from app.repositories.interfaces.clickhouse_detection_repository import IClickHouseContentDetectionIndexRepository

from app.repositories.interfaces.visual_spec_repository import IVisualGenerationSpecRepository

__all__ = [
    "IVideoRepository",
    "IClickHouseRepository",
    "ITranscriptRepository",
    "ISceneRepository",
    "IClickHouseTranscriptIndexRepository",
    "IClickHouseSceneIndexRepository",
    "IAudienceProfileRepository",
    "IContentDetectionRepository",
    "IClickHouseContentDetectionIndexRepository",
    "IVisualGenerationSpecRepository",
]
