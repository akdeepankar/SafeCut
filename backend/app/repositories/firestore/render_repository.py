import asyncio
from typing import List, Optional, Tuple
from google.cloud.firestore_v1.client import Client as FirestoreClient
from google.cloud.firestore_v1.base_query import FieldFilter

from app.models.render import AdaptationRender
from app.repositories.interfaces.render_repository import IAdaptationRenderRepository
from app.db.firestore import get_firestore_client
from app.config.logging import get_logger

logger = get_logger(__name__)


class FirestoreAdaptationRenderRepository(IAdaptationRenderRepository):
    """
    Firestore persistent repository for full-length Adaptation Renders.
    Collection path: videos/{video_id}/adaptation_renders/{render_id}
    """

    def __init__(self, client: Optional[FirestoreClient] = None) -> None:
        self._client = client

    @property
    def client(self) -> FirestoreClient:
        if self._client is None:
            self._client = get_firestore_client()
        return self._client

    def _get_collection(self, video_id: str):
        return self.client.collection("videos").document(video_id).collection("adaptation_renders")

    def _save_sync(self, video_id: str, render: AdaptationRender) -> AdaptationRender:
        doc_ref = self._get_collection(video_id).document(render.render_id)
        data = render.model_dump(mode="json")
        doc_ref.set(data)
        logger.info(
            f"[FirestoreRenderRepo] Persisted render '{render.render_id}' for execution '{render.execution_id}' (status={render.status.value})"
        )
        return render

    async def save_render(self, video_id: str, render: AdaptationRender) -> AdaptationRender:
        return await asyncio.to_thread(self._save_sync, video_id, render)

    def _get_sync(self, video_id: str, render_id: str) -> Optional[AdaptationRender]:
        doc_ref = self._get_collection(video_id).document(render_id)
        snapshot = doc_ref.get()
        if snapshot.exists:
            return AdaptationRender.model_validate(snapshot.to_dict())
        return None

    async def get_render(self, video_id: str, render_id: str) -> Optional[AdaptationRender]:
        return await asyncio.to_thread(self._get_sync, video_id, render_id)

    def _get_by_execution_sync(self, video_id: str, execution_id: str) -> List[AdaptationRender]:
        query = self._get_collection(video_id).where(filter=FieldFilter("execution_id", "==", execution_id))
        docs = list(query.stream())
        renders = [AdaptationRender.model_validate(d.to_dict()) for d in docs]
        renders.sort(key=lambda x: (x.created_at.timestamp() if x.created_at else 0), reverse=True)
        return renders

    async def get_renders_for_execution(self, video_id: str, execution_id: str) -> List[AdaptationRender]:
        return await asyncio.to_thread(self._get_by_execution_sync, video_id, execution_id)

    async def get_latest_render_for_execution(self, video_id: str, execution_id: str) -> Optional[AdaptationRender]:
        renders = await self.get_renders_for_execution(video_id, execution_id)
        return renders[0] if renders else None

    def _get_for_video_sync(self, video_id: str) -> List[AdaptationRender]:
        query = self._get_collection(video_id)
        docs = list(query.stream())
        renders = [AdaptationRender.model_validate(d.to_dict()) for d in docs]
        renders.sort(key=lambda x: (x.created_at.timestamp() if x.created_at else 0), reverse=True)
        return renders

    async def get_renders_for_video(self, video_id: str) -> List[AdaptationRender]:
        return await asyncio.to_thread(self._get_for_video_sync, video_id)

    def _find_by_id_sync(self, render_id: str) -> Optional[Tuple[str, AdaptationRender]]:
        group_query = self.client.collection_group("adaptation_renders").where(
            filter=FieldFilter("render_id", "==", render_id)
        ).limit(1)
        docs = list(group_query.stream())
        if docs:
            doc = docs[0]
            video_id = doc.reference.parent.parent.id
            return video_id, AdaptationRender.model_validate(doc.to_dict())
        return None

    async def find_render_by_id(self, render_id: str) -> Optional[Tuple[str, AdaptationRender]]:
        return await asyncio.to_thread(self._find_by_id_sync, render_id)

    def _find_latest_by_execution_id_sync(self, execution_id: str) -> Optional[Tuple[str, AdaptationRender]]:
        group_query = self.client.collection_group("adaptation_renders").where(
            filter=FieldFilter("execution_id", "==", execution_id)
        )
        docs = list(group_query.stream())
        if not docs:
            return None
        results: List[Tuple[str, AdaptationRender]] = []
        for doc in docs:
            video_id = doc.reference.parent.parent.id
            results.append((video_id, AdaptationRender.model_validate(doc.to_dict())))
        results.sort(key=lambda x: (x[1].created_at.timestamp() if x[1].created_at else 0), reverse=True)
        return results[0]

    async def find_latest_render_by_execution_id(self, execution_id: str) -> Optional[Tuple[str, AdaptationRender]]:
        return await asyncio.to_thread(self._find_latest_by_execution_id_sync, execution_id)
