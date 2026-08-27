import asyncio
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any
from google.cloud import firestore

from app.models.video import VideoRecord, VideoMetadata
from app.models.enums import VideoStatus, VideoSource
from app.repositories.interfaces.video_repository import IVideoRepository
from app.db.firestore import get_firestore_client
from app.config.logging import get_logger

logger = get_logger(__name__)


def _doc_to_video_record(doc_data: Dict[str, Any]) -> VideoRecord:
    """Converts Firestore document dictionary into a typed VideoRecord."""
    # Ensure created_at / updated_at are valid datetimes
    created_at = doc_data.get("created_at")
    if isinstance(created_at, str):
        try:
            created_at = datetime.fromisoformat(created_at)
        except Exception:
            created_at = datetime.now(timezone.utc)
    elif not isinstance(created_at, datetime):
        created_at = datetime.now(timezone.utc)

    updated_at = doc_data.get("updated_at")
    if isinstance(updated_at, str):
        try:
            updated_at = datetime.fromisoformat(updated_at)
        except Exception:
            updated_at = datetime.now(timezone.utc)
    elif not isinstance(updated_at, datetime):
        updated_at = datetime.now(timezone.utc)

    # Reconstruct metadata if present
    raw_meta = doc_data.get("metadata")
    meta_obj = None
    if isinstance(raw_meta, dict):
        try:
            meta_obj = VideoMetadata(**raw_meta)
        except Exception:
            meta_obj = None

    source_val = doc_data.get("source", "youtube")
    try:
        source_enum = VideoSource(source_val)
    except Exception:
        source_enum = VideoSource.YOUTUBE

    status_val = doc_data.get("status", "imported")
    try:
        status_enum = VideoStatus(status_val)
    except Exception:
        status_enum = VideoStatus.IMPORTED

    cached_at = doc_data.get("source_media_cached_at")
    if isinstance(cached_at, str):
        try:
            cached_at = datetime.fromisoformat(cached_at)
        except Exception:
            cached_at = None
    elif not isinstance(cached_at, datetime):
        cached_at = None

    ext_id = doc_data.get("external_id") or doc_data.get("youtube_video_id") or ""

    return VideoRecord(
        video_id=doc_data.get("video_id", ""),
        external_id=ext_id,
        youtube_video_id=doc_data.get("youtube_video_id") or ext_id,
        source=source_enum,
        source_url=doc_data.get("source_url", ""),
        title=doc_data.get("title", ""),
        duration_ms=doc_data.get("duration_ms", 0),
        thumbnail_url=doc_data.get("thumbnail_url", ""),
        status=status_enum,
        language=doc_data.get("language"),
        transcription_method=doc_data.get("transcription_method"),
        source_media_cached=doc_data.get("source_media_cached", False),
        source_media_path=doc_data.get("source_media_path"),
        source_media_cached_at=cached_at,
        storage_provider=doc_data.get("storage_provider", "local"),
        bucket=doc_data.get("bucket"),
        object_path=doc_data.get("object_path"),
        content_type=doc_data.get("content_type"),
        size_bytes=doc_data.get("size_bytes"),
        error_message=doc_data.get("error_message"),
        created_at=created_at,
        updated_at=updated_at,
        metadata=meta_obj,
    )


class FirestoreVideoRepository(IVideoRepository):
    """
    Persistent repository for SafeCut video entities backed by Google Cloud Firestore.
    Stores root documents in collection: 'videos/{video_id}'.
    """

    def __init__(self, client: Optional[firestore.Client] = None) -> None:
        self._client = client

    @property
    def client(self) -> firestore.Client:
        if self._client is None:
            self._client = get_firestore_client()
        return self._client

    def _get_collection(self):
        return self.client.collection("videos")

    def _save_sync(self, record: VideoRecord) -> VideoRecord:
        doc_ref = self._get_collection().document(record.video_id)
        now = datetime.now(timezone.utc)
        record.updated_at = now

        payload: Dict[str, Any] = {
            "video_id": record.video_id,
            "youtube_video_id": record.youtube_video_id or record.external_id,
            "external_id": record.external_id,
            "source": record.source.value,
            "source_url": record.source_url,
            "title": record.title,
            "duration_ms": record.duration_ms,
            "thumbnail_url": record.thumbnail_url,
            "status": record.status.value,
            "language": record.language,
            "transcription_method": record.transcription_method,
            "source_media_cached": record.source_media_cached or False,
            "source_media_path": record.source_media_path,
            "source_media_cached_at": record.source_media_cached_at.isoformat() if record.source_media_cached_at else None,
            "storage_provider": record.storage_provider or "local",
            "bucket": record.bucket,
            "object_path": record.object_path,
            "content_type": record.content_type,
            "size_bytes": record.size_bytes,
            "error_message": record.error_message,
            "created_at": record.created_at,
            "updated_at": record.updated_at,
        }

        if record.metadata:
            payload["metadata"] = record.metadata.model_dump()

        doc_ref.set(payload, merge=True)
        logger.debug(f"[FirestoreVideoRepository] Saved video document {record.video_id} (status: {record.status})")
        return record

    async def save(self, record: VideoRecord) -> VideoRecord:
        """Stores or updates a video record in Firestore."""
        return await asyncio.to_thread(self._save_sync, record)

    def _get_by_id_sync(self, video_id: str) -> Optional[VideoRecord]:
        doc_ref = self._get_collection().document(video_id)
        doc = doc_ref.get()
        if not doc.exists:
            return None
        data = doc.to_dict() or {}
        data["video_id"] = video_id
        return _doc_to_video_record(data)

    async def get_by_id(self, video_id: str) -> Optional[VideoRecord]:
        """Retrieves a video record by internal video_id."""
        return await asyncio.to_thread(self._get_by_id_sync, video_id)

    def _get_by_external_id_sync(self, external_id: str) -> Optional[VideoRecord]:
        query = (
            self._get_collection()
            .where(filter=firestore.FieldFilter("external_id", "==", external_id))
            .limit(1)
        )
        docs = list(query.stream())
        if not docs:
            # Check youtube_video_id fallback
            query2 = (
                self._get_collection()
                .where(filter=firestore.FieldFilter("youtube_video_id", "==", external_id))
                .limit(1)
            )
            docs = list(query2.stream())

        if not docs:
            return None
        doc = docs[0]
        data = doc.to_dict() or {}
        data["video_id"] = doc.id
        return _doc_to_video_record(data)

    async def get_by_external_id(self, external_id: str) -> Optional[VideoRecord]:
        """Finds record matching external ID (e.g. YouTube ID)."""
        return await asyncio.to_thread(self._get_by_external_id_sync, external_id)

    def _list_all_sync(self, limit: int = 50, offset: int = 0) -> List[VideoRecord]:
        query = (
            self._get_collection()
            .order_by("created_at", direction=firestore.Query.DESCENDING)
            .offset(offset)
            .limit(limit)
        )
        records: List[VideoRecord] = []
        for doc in query.stream():
            data = doc.to_dict() or {}
            data["video_id"] = doc.id
            records.append(_doc_to_video_record(data))
        return records

    async def list_all(self, limit: int = 50, offset: int = 0) -> List[VideoRecord]:
        """Returns paginated list of video records ordered by creation date."""
        return await asyncio.to_thread(self._list_all_sync, limit, offset)

    def _update_status_sync(
        self,
        video_id: str,
        status: VideoStatus,
        error_message: Optional[str] = None,
        language: Optional[str] = None,
        transcription_method: Optional[str] = None,
    ) -> Optional[VideoRecord]:
        doc_ref = self._get_collection().document(video_id)
        doc = doc_ref.get()
        if not doc.exists:
            return None

        now = datetime.now(timezone.utc)
        updates: Dict[str, Any] = {
            "status": status.value,
            "error_message": error_message,
            "updated_at": now,
        }
        if language is not None:
            updates["language"] = language
        if transcription_method is not None:
            updates["transcription_method"] = transcription_method

        doc_ref.update(updates)
        data = doc.to_dict() or {}
        data.update(updates)
        data["video_id"] = video_id
        return _doc_to_video_record(data)

    async def update_status(
        self,
        video_id: str,
        status: VideoStatus,
        error_message: Optional[str] = None,
        language: Optional[str] = None,
        transcription_method: Optional[str] = None,
    ) -> Optional[VideoRecord]:
        """Updates video status and metadata in Firestore."""
        return await asyncio.to_thread(
            self._update_status_sync,
            video_id,
            status,
            error_message,
            language,
            transcription_method,
        )

    def _exists_sync(self, video_id: str) -> bool:
        doc_ref = self._get_collection().document(video_id)
        return doc_ref.get().exists

    async def exists(self, video_id: str) -> bool:
        """Checks if a video document exists in Firestore."""
        return await asyncio.to_thread(self._exists_sync, video_id)

    def _delete_sync(self, video_id: str) -> bool:
        doc_ref = self._get_collection().document(video_id)
        if not doc_ref.get().exists:
            return False
        doc_ref.delete()
        return True

    async def delete(self, video_id: str) -> bool:
        """Deletes a video document by video_id."""
        return await asyncio.to_thread(self._delete_sync, video_id)
