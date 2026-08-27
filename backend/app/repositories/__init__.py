from app.repositories.interfaces.video_repository import IVideoRepository
from app.repositories.interfaces.clickhouse_repository import IClickHouseRepository
from app.repositories.interfaces.transcript_repository import ITranscriptRepository
from app.repositories.interfaces.scene_repository import ISceneRepository
from app.repositories.interfaces.clickhouse_transcript_repository import (
    IClickHouseTranscriptIndexRepository,
)
from app.repositories.interfaces.clickhouse_scene_repository import (
    IClickHouseSceneIndexRepository,
)
from app.repositories.interfaces.audience_profile_repository import (
    IAudienceProfileRepository,
)
from app.repositories.interfaces.content_detection_repository import (
    IContentDetectionRepository,
)
from app.repositories.interfaces.clickhouse_detection_repository import (
    IClickHouseContentDetectionIndexRepository,
)
from app.repositories.memory.video_repository import InMemoryVideoRepository
from app.repositories.memory.transcript_repository import InMemoryTranscriptRepository
from app.repositories.memory.scene_repository import InMemorySceneRepository
from app.repositories.memory.audience_profile_repository import (
    InMemoryAudienceProfileRepository,
)
from app.repositories.memory.content_detection_repository import (
    InMemoryContentDetectionRepository,
)
from app.repositories.firestore.video_repository import FirestoreVideoRepository
from app.repositories.firestore.transcript_repository import FirestoreTranscriptRepository
from app.repositories.firestore.scene_repository import FirestoreSceneRepository
from app.repositories.firestore.audience_profile_repository import (
    FirestoreAudienceProfileRepository,
)
from app.repositories.firestore.content_detection_repository import (
    FirestoreContentDetectionRepository,
)
from app.repositories.clickhouse.transcript_index_repository import (
    ClickHouseTranscriptIndexRepository,
)
from app.repositories.clickhouse.scene_index_repository import (
    ClickHouseSceneIndexRepository,
)
from app.repositories.clickhouse.detection_index_repository import (
    ClickHouseContentDetectionIndexRepository,
)

from app.repositories.interfaces.visual_spec_repository import IVisualGenerationSpecRepository
from app.repositories.firestore.visual_spec_repository import FirestoreVisualGenerationSpecRepository
from app.repositories.memory.visual_spec_repository import InMemoryVisualGenerationSpecRepository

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
    "InMemoryVideoRepository",
    "InMemoryTranscriptRepository",
    "InMemorySceneRepository",
    "InMemoryAudienceProfileRepository",
    "InMemoryContentDetectionRepository",
    "InMemoryVisualGenerationSpecRepository",
    "FirestoreVideoRepository",
    "FirestoreTranscriptRepository",
    "FirestoreSceneRepository",
    "FirestoreAudienceProfileRepository",
    "FirestoreContentDetectionRepository",
    "FirestoreVisualGenerationSpecRepository",
    "ClickHouseTranscriptIndexRepository",
    "ClickHouseSceneIndexRepository",
    "ClickHouseContentDetectionIndexRepository",
]
