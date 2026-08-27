import asyncio
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any
from google.cloud import firestore

from app.models.scene import Scene, Character
from app.repositories.interfaces.scene_repository import ISceneRepository
from app.db.firestore import get_firestore_client
from app.config.logging import get_logger

logger = get_logger(__name__)

MAX_BATCH_SIZE = 450


def _doc_to_scene(doc_data: Dict[str, Any], doc_id: str, video_id: str) -> Scene:
    """Converts a Firestore scene document to a typed Scene object."""
    created_at = doc_data.get("created_at")
    if isinstance(created_at, str):
        try:
            created_at = datetime.fromisoformat(created_at)
        except Exception:
            created_at = datetime.now(timezone.utc)
    elif not isinstance(created_at, datetime):
        created_at = datetime.now(timezone.utc)

    characters = [
        Character(**c) if isinstance(c, dict) else Character(name=str(c))
        for c in doc_data.get("characters", [])
    ]

    return Scene(
        scene_id=doc_data.get("scene_id", doc_id),
        video_id=doc_data.get("video_id", video_id),
        start_ms=doc_data.get("start_ms", 0),
        end_ms=doc_data.get("end_ms", 0),
        summary=doc_data.get("summary", ""),
        characters=characters,
        location=doc_data.get("location", "unknown"),
        actions=doc_data.get("actions", []),
        dialogue_segment_ids=doc_data.get("dialogue_segment_ids", []),
        transcript=doc_data.get("transcript", ""),
        emotional_tone=doc_data.get("emotional_tone", "neutral"),
        narrative_purpose=doc_data.get("narrative_purpose", ""),
        visual_description=doc_data.get("visual_description", ""),
        important_objects=doc_data.get("important_objects", []),
        continues_previous_scene=doc_data.get("continues_previous_scene", False),
        confidence=doc_data.get("confidence", 1.0),
        created_at=created_at,
        raw_metadata=doc_data.get("raw_metadata", {}),
    )


class FirestoreSceneRepository(ISceneRepository):
    """
    Persistent repository for structured cinematic scenes backed by Google Cloud Firestore.
    Stores documents under subcollection: 'videos/{video_id}/scenes/{scene_id}'.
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

    def _get_scenes_subcollection(self, video_id: str):
        return self._get_video_ref(video_id).collection("scenes")

    def _save_scenes_sync(self, video_id: str, scenes: List[Scene]) -> List[Scene]:
        video_ref = self._get_video_ref(video_id)
        scenes_col = self._get_scenes_subcollection(video_id)

        # 1. Fetch existing scene document references to safely replace
        existing_docs = list(scenes_col.list_documents())

        # 2. Prepare new scene writes
        now = datetime.now(timezone.utc)
        sorted_scenes = sorted(scenes, key=lambda s: s.start_ms)

        all_ops = []
        for doc_ref in existing_docs:
            all_ops.append(("delete", doc_ref, None))

        for sc in sorted_scenes:
            sc_ref = scenes_col.document(sc.scene_id)
            sc_data = {
                "scene_id": sc.scene_id,
                "video_id": video_id,
                "start_ms": sc.start_ms,
                "end_ms": sc.end_ms,
                "summary": sc.summary,
                "characters": [c.model_dump() for c in sc.characters],
                "location": sc.location,
                "actions": sc.actions,
                "dialogue_segment_ids": sc.dialogue_segment_ids,
                "transcript": sc.transcript,
                "emotional_tone": sc.emotional_tone,
                "narrative_purpose": sc.narrative_purpose,
                "visual_description": sc.visual_description,
                "important_objects": sc.important_objects,
                "continues_previous_scene": sc.continues_previous_scene,
                "confidence": sc.confidence,
                "created_at": now,
                "raw_metadata": sc.raw_metadata,
            }
            all_ops.append(("set", sc_ref, sc_data))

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

        # 3. Only update the video status to 'scenes_analyzed' after successful write
        video_ref.set(
            {
                "status": "scenes_analyzed",
                "updated_at": now,
            },
            merge=True,
        )

        logger.debug(
            f"[FirestoreSceneRepository] Persisted {len(sorted_scenes)} structured scenes for video {video_id}"
        )
        return sorted_scenes

    async def save_scenes(self, video_id: str, scenes: List[Scene]) -> List[Scene]:
        """Stores or replaces structured scenes for a given video in Firestore."""
        return await asyncio.to_thread(self._save_scenes_sync, video_id, scenes)

    def _get_by_video_id_sync(self, video_id: str) -> List[Scene]:
        scenes_col = self._get_scenes_subcollection(video_id)
        docs = list(scenes_col.stream())

        scenes: List[Scene] = []
        for doc in docs:
            data = doc.to_dict() or {}
            scenes.append(_doc_to_scene(data, doc.id, video_id))

        # Order by start_ms
        scenes.sort(key=lambda s: s.start_ms)
        return scenes

    async def get_by_video_id(self, video_id: str) -> List[Scene]:
        """Retrieves structured scenes for a given video ordered by start_ms."""
        return await asyncio.to_thread(self._get_by_video_id_sync, video_id)

    def _get_scene_sync(self, video_id: str, scene_id: str) -> Optional[Scene]:
        scenes_col = self._get_scenes_subcollection(video_id)
        doc = scenes_col.document(scene_id).get()
        if not doc.exists:
            return None
        data = doc.to_dict() or {}
        return _doc_to_scene(data, doc.id, video_id)

    async def get_scene(self, video_id: str, scene_id: str) -> Optional[Scene]:
        """Retrieves a single scene by video_id and scene_id."""
        return await asyncio.to_thread(self._get_scene_sync, video_id, scene_id)

    def _exists_sync(self, video_id: str) -> bool:
        scenes_col = self._get_scenes_subcollection(video_id)
        docs = list(scenes_col.limit(1).stream())
        return len(docs) > 0

    async def exists_by_video_id(self, video_id: str) -> bool:
        """Checks if scenes exist for a given video."""
        return await asyncio.to_thread(self._exists_sync, video_id)

    def _delete_sync(self, video_id: str) -> bool:
        scenes_col = self._get_scenes_subcollection(video_id)
        docs = list(scenes_col.list_documents())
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
        """Deletes all scenes for a given video."""
        return await asyncio.to_thread(self._delete_sync, video_id)
