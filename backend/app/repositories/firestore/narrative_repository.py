import asyncio
from typing import List, Optional
from google.cloud.firestore_v1.client import Client as FirestoreClient
from google.cloud.firestore_v1.base_query import FieldFilter

from app.models.narrative import NarrativeAnalysis
from app.repositories.interfaces.narrative_repository import INarrativeAnalysisRepository
from app.db.firestore import get_firestore_client
from app.config.logging import get_logger

logger = get_logger(__name__)


class FirestoreNarrativeAnalysisRepository(INarrativeAnalysisRepository):
    """
    Firestore persistent repository for Narrative Analyses.
    Collection path: videos/{video_id}/narrative_analyses/{analysis_id}
    """

    def __init__(self, client: Optional[FirestoreClient] = None) -> None:
        self._client = client

    @property
    def client(self) -> FirestoreClient:
        if self._client is None:
            self._client = get_firestore_client()
        return self._client

    def _save_sync(
        self, video_id: str, analyses: List[NarrativeAnalysis]
    ) -> List[NarrativeAnalysis]:
        if not analyses:
            return []
        video_ref = self.client.collection("videos").document(video_id)
        collection_ref = video_ref.collection("narrative_analyses")

        batch = self.client.batch()
        for item in analyses:
            doc_ref = collection_ref.document(item.analysis_id)
            batch.set(doc_ref, item.model_dump(mode="json"))
        batch.commit()

        logger.info(
            f"[Firestore] Persisted {len(analyses)} narrative analyses for video '{video_id}'"
        )
        return analyses

    async def save_analyses(
        self, video_id: str, analyses: List[NarrativeAnalysis]
    ) -> List[NarrativeAnalysis]:
        return await asyncio.to_thread(self._save_sync, video_id, analyses)

    def _get_analyses_sync(
        self,
        video_id: str,
        scene_id: Optional[str] = None,
        detection_id: Optional[str] = None,
    ) -> List[NarrativeAnalysis]:
        video_ref = self.client.collection("videos").document(video_id)
        collection_ref = video_ref.collection("narrative_analyses")
        query = collection_ref

        if scene_id:
            query = query.where(filter=FieldFilter("scene_id", "==", scene_id))
        if detection_id:
            query = query.where(filter=FieldFilter("detection_id", "==", detection_id))

        docs = query.stream()
        results: List[NarrativeAnalysis] = []
        for d in docs:
            try:
                results.append(NarrativeAnalysis(**d.to_dict()))
            except Exception as e:
                logger.warning(f"[Firestore] Failed to deserialize narrative analysis {d.id}: {e}")
        return results

    async def get_analyses(
        self,
        video_id: str,
        scene_id: Optional[str] = None,
        detection_id: Optional[str] = None,
    ) -> List[NarrativeAnalysis]:
        return await asyncio.to_thread(
            self._get_analyses_sync, video_id, scene_id, detection_id
        )

    def _get_analysis_sync(
        self, video_id: str, analysis_id: str
    ) -> Optional[NarrativeAnalysis]:
        doc_ref = (
            self.client.collection("videos")
            .document(video_id)
            .collection("narrative_analyses")
            .document(analysis_id)
        )
        doc = doc_ref.get()
        if not doc.exists:
            return None
        return NarrativeAnalysis(**doc.to_dict())

    async def get_analysis(
        self, video_id: str, analysis_id: str
    ) -> Optional[NarrativeAnalysis]:
        return await asyncio.to_thread(self._get_analysis_sync, video_id, analysis_id)

    def _delete_analyses_sync(self, video_id: str) -> int:
        video_ref = self.client.collection("videos").document(video_id)
        collection_ref = video_ref.collection("narrative_analyses")
        docs = list(collection_ref.stream())
        if not docs:
            return 0
        batch = self.client.batch()
        for doc in docs:
            batch.delete(doc.reference)
        batch.commit()
        logger.info(f"[Firestore] Deleted {len(docs)} narrative analyses for video '{video_id}'")
        return len(docs)

    async def delete_analyses(self, video_id: str) -> int:
        return await asyncio.to_thread(self._delete_analyses_sync, video_id)
