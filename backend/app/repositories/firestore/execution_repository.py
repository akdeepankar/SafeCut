import asyncio
from typing import List, Optional, Tuple
from google.cloud.firestore_v1.client import Client as FirestoreClient
from google.cloud.firestore_v1.base_query import FieldFilter

from app.models.execution import AdaptationExecution
from app.repositories.interfaces.execution_repository import IAdaptationExecutionRepository
from app.db.firestore import get_firestore_client
from app.config.logging import get_logger

logger = get_logger(__name__)


class FirestoreAdaptationExecutionRepository(IAdaptationExecutionRepository):
    """
    Firestore persistent repository for Adaptation Executions.
    Collection path: videos/{video_id}/adaptation_executions/{execution_id}
    """

    def __init__(self, client: Optional[FirestoreClient] = None) -> None:
        self._client = client

    @property
    def client(self) -> FirestoreClient:
        if self._client is None:
            self._client = get_firestore_client()
        return self._client

    def _get_collection(self, video_id: str):
        return self.client.collection("videos").document(video_id).collection("adaptation_executions")

    def _save_sync(self, video_id: str, execution: AdaptationExecution) -> AdaptationExecution:
        doc_ref = self._get_collection(video_id).document(execution.execution_id)
        data = execution.model_dump(mode="json")
        doc_ref.set(data)
        logger.info(
            f"[FirestoreExecutionRepo] Persisted execution '{execution.execution_id}' for plan '{execution.plan_id}' (status={execution.status.value})"
        )
        return execution

    async def save_execution(self, video_id: str, execution: AdaptationExecution) -> AdaptationExecution:
        return await asyncio.to_thread(self._save_sync, video_id, execution)

    def _get_sync(self, video_id: str, execution_id: str) -> Optional[AdaptationExecution]:
        doc_ref = self._get_collection(video_id).document(execution_id)
        snapshot = doc_ref.get()
        if snapshot.exists:
            return AdaptationExecution.model_validate(snapshot.to_dict())
        return None

    async def get_execution(self, video_id: str, execution_id: str) -> Optional[AdaptationExecution]:
        return await asyncio.to_thread(self._get_sync, video_id, execution_id)

    def _get_by_plan_sync(self, video_id: str, plan_id: str) -> List[AdaptationExecution]:
        query = self._get_collection(video_id).where(filter=FieldFilter("plan_id", "==", plan_id))
        docs = list(query.stream())
        executions = [AdaptationExecution.model_validate(d.to_dict()) for d in docs]
        executions.sort(key=lambda x: (x.created_at.timestamp() if x.created_at else 0, x.attempt_count), reverse=True)
        return executions

    async def get_executions_for_plan(self, video_id: str, plan_id: str) -> List[AdaptationExecution]:
        return await asyncio.to_thread(self._get_by_plan_sync, video_id, plan_id)

    async def get_latest_execution_for_plan(self, video_id: str, plan_id: str) -> Optional[AdaptationExecution]:
        execs = await self.get_executions_for_plan(video_id, plan_id)
        return execs[0] if execs else None

    def _find_by_id_sync(self, execution_id: str) -> Optional[Tuple[str, AdaptationExecution]]:
        group_query = self.client.collection_group("adaptation_executions").where(
            filter=FieldFilter("execution_id", "==", execution_id)
        ).limit(1)
        docs = list(group_query.stream())
        if docs:
            doc = docs[0]
            video_id = doc.reference.parent.parent.id
            return video_id, AdaptationExecution.model_validate(doc.to_dict())
        return None

    async def find_execution_by_id(self, execution_id: str) -> Optional[Tuple[str, AdaptationExecution]]:
        return await asyncio.to_thread(self._find_by_id_sync, execution_id)

    def _find_latest_by_plan_id_sync(self, plan_id: str) -> Optional[Tuple[str, AdaptationExecution]]:
        group_query = self.client.collection_group("adaptation_executions").where(
            filter=FieldFilter("plan_id", "==", plan_id)
        )
        docs = list(group_query.stream())
        if not docs:
            return None
        items = []
        for doc in docs:
            v_id = doc.reference.parent.parent.id
            items.append((v_id, AdaptationExecution.model_validate(doc.to_dict())))
        items.sort(key=lambda x: (x[1].created_at.timestamp() if x[1].created_at else 0, x[1].attempt_count), reverse=True)
        return items[0]

    async def find_latest_execution_by_plan_id(self, plan_id: str) -> Optional[Tuple[str, AdaptationExecution]]:
        return await asyncio.to_thread(self._find_latest_by_plan_id_sync, plan_id)
