import asyncio
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any
from google.cloud import firestore

from app.models.transcript import (
    Transcript,
    TranscriptSegment,
    TranscriptWord,
    TranscriptionMethod,
    TranscriptionStatus,
)
from app.repositories.interfaces.transcript_repository import ITranscriptRepository
from app.db.firestore import get_firestore_client
from app.config.logging import get_logger

logger = get_logger(__name__)

# Firestore allows max 500 writes per batch
MAX_BATCH_SIZE = 450


class FirestoreTranscriptRepository(ITranscriptRepository):
    """
    Persistent repository for normalized SafeCut transcripts backed by Google Cloud Firestore.
    Stores segments under subcollection: 'videos/{video_id}/transcript_segments/{segment_id}'.
    """

    def __init__(self, client: Optional[firestore.Client] = None) -> None:
        self._client = client

    @property
    def client(self) -> firestore.Client:
        if self._client is None:
            self._client = get_firestore_client()
        return self._client

    def _get_video_ref(self, video_id: str):
        return self.client.collection("videos").document(video_id)

    def _get_segments_subcollection(self, video_id: str):
        return self._get_video_ref(video_id).collection("transcript_segments")

    def _save_sync(self, transcript: Transcript) -> Transcript:
        video_ref = self._get_video_ref(transcript.video_id)
        segments_col = self._get_segments_subcollection(transcript.video_id)

        # 1. Fetch existing segment document references to safely replace
        existing_docs = list(segments_col.list_documents())

        # 2. Prepare new segment writes
        now = datetime.now(timezone.utc)
        sorted_segments = sorted(transcript.segments, key=lambda s: s.start_ms)

        # Build list of operations
        # To ensure failure safety, we delete obsolete documents in batch alongside new writes
        # Split into batches of MAX_BATCH_SIZE
        all_ops = []
        for doc_ref in existing_docs:
            all_ops.append(("delete", doc_ref, None))

        for seg in sorted_segments:
            seg_ref = segments_col.document(seg.segment_id)
            seg_data = {
                "segment_id": seg.segment_id,
                "start_ms": seg.start_ms,
                "end_ms": seg.end_ms,
                "text": seg.text,
                "words": [w.model_dump() for w in seg.words],
                "speaker": seg.speaker,
                "created_at": now,
            }
            all_ops.append(("set", seg_ref, seg_data))

        # Commit batches
        for i in range(0, max(len(all_ops), 1), MAX_BATCH_SIZE):
            chunk = all_ops[i : i + MAX_BATCH_SIZE]
            if not chunk:
                break
            batch = self.client.batch()
            for op_type, ref, data in chunk:
                if op_type == "delete":
                    batch.delete(ref)
                elif op_type == "set":
                    batch.set(ref, data)
            batch.commit()

        # 3. Update parent video document metadata only after successful batch commit
        video_ref.set(
            {
                "status": "transcribed",
                "language": transcript.language,
                "transcription_method": transcript.method.value,
                "updated_at": now,
            },
            merge=True,
        )

        logger.debug(
            f"[FirestoreTranscriptRepository] Persisted transcript for {transcript.video_id} "
            f"({len(sorted_segments)} segments, method: {transcript.method.value})"
        )
        transcript.segments = sorted_segments
        return transcript

    async def save(self, transcript: Transcript) -> Transcript:
        """Stores or updates a normalized transcript in Firestore."""
        return await asyncio.to_thread(self._save_sync, transcript)

    def _get_by_video_id_sync(self, video_id: str) -> Optional[Transcript]:
        video_ref = self._get_video_ref(video_id)
        video_doc = video_ref.get()
        if not video_doc.exists:
            return None

        video_data = video_doc.to_dict() or {}
        segments_col = self._get_segments_subcollection(video_id)

        # Retrieve all segment documents
        segment_docs = list(segments_col.stream())
        if not segment_docs:
            # If no segments exist yet
            return None

        segments: List[TranscriptSegment] = []
        for doc in segment_docs:
            data = doc.to_dict() or {}
            words = [
                TranscriptWord(**w) for w in data.get("words", []) if isinstance(w, dict)
            ]
            segment = TranscriptSegment(
                segment_id=data.get("segment_id", doc.id),
                start_ms=data.get("start_ms", 0),
                end_ms=data.get("end_ms", 0),
                text=data.get("text", ""),
                words=words,
                speaker=data.get("speaker"),
            )
            segments.append(segment)

        # Explicitly sort segments by start_ms
        segments.sort(key=lambda s: s.start_ms)

        # Derive method and language from parent video doc or default
        method_str = video_data.get("transcription_method", "captions")
        try:
            method_enum = TranscriptionMethod(method_str)
        except Exception:
            method_enum = TranscriptionMethod.CAPTIONS

        status_str = video_data.get("status", "transcribed")
        try:
            status_enum = TranscriptionStatus(status_str)
        except Exception:
            status_enum = TranscriptionStatus.TRANSCRIBED

        language_str = video_data.get("language", "en")

        return Transcript(
            video_id=video_id,
            status=status_enum,
            language=language_str,
            method=method_enum,
            segments=segments,
        )

    async def get_by_video_id(self, video_id: str) -> Optional[Transcript]:
        """Retrieves normalized transcript with segments ordered by start_ms."""
        return await asyncio.to_thread(self._get_by_video_id_sync, video_id)

    def _exists_sync(self, video_id: str) -> bool:
        segments_col = self._get_segments_subcollection(video_id)
        docs = list(segments_col.limit(1).stream())
        return len(docs) > 0

    async def exists_by_video_id(self, video_id: str) -> bool:
        """Checks if a transcript subcollection exists for a given video."""
        return await asyncio.to_thread(self._exists_sync, video_id)

    def _delete_sync(self, video_id: str) -> bool:
        segments_col = self._get_segments_subcollection(video_id)
        docs = list(segments_col.list_documents())
        if not docs:
            return False

        for i in range(0, len(docs), MAX_BATCH_SIZE):
            chunk = docs[i : i + MAX_BATCH_SIZE]
            batch = self.client.batch()
            for doc_ref in chunk:
                batch.delete(doc_ref)
            batch.commit()
        return True

    async def delete_by_video_id(self, video_id: str) -> bool:
        """Removes all transcript segments for a given video."""
        return await asyncio.to_thread(self._delete_sync, video_id)

    async def list_all(self, limit: int = 50, offset: int = 0) -> List[Transcript]:
        """Lists stored transcripts."""
        # For listing, inspect video documents that have status 'transcribed' or 'scenes_analyzed'
        def _list_sync():
            videos_col = self.client.collection("videos")
            query = (
                videos_col.where(
                    filter=firestore.FieldFilter(
                        "status", "in", ["transcribed", "scenes_analyzed", "completed"]
                    )
                )
                .limit(limit)
                .offset(offset)
            )
            results = []
            for doc in query.stream():
                t = self._get_by_video_id_sync(doc.id)
                if t:
                    results.append(t)
            return results

        return await asyncio.to_thread(_list_sync)
