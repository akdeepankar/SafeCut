import asyncio
from typing import List, Optional, Tuple
from google.cloud.firestore_v1.client import Client as FirestoreClient
from google.cloud.firestore_v1.base_query import FieldFilter

from app.models.visual_execution import VisualAdaptationExecution
from app.repositories.interfaces.visual_execution_repository import IVisualAdaptationExecutionRepository
from app.db.firestore import get_firestore_client
from app.config.logging import get_logger

logger = get_logger(__name__)


class FirestoreVisualAdaptationExecutionRepository(IVisualAdaptationExecutionRepository):
    """
    Firestore repository for Visual Adaptation Executions.
    Path: videos/{video_id}/visual_adaptation_executions/{execution_id}
    """

    def __init__(self, client: Optional[FirestoreClient] = None) -> None:
        self._client = client

    @property
    def client(self) -> FirestoreClient:
        if self._client is None:
            self._client = get_firestore_client()
        return self._client

    def _get_collection(self, video_id: str):
        return self.client.collection("videos").document(video_id).collection("visual_adaptation_executions")

    def _save_sync(self, video_id: str, execution: VisualAdaptationExecution) -> VisualAdaptationExecution:
        doc_ref = self._get_collection(video_id).document(execution.execution_id)
        data = execution.model_dump(mode="json")
        doc_ref.set(data)
        logger.info(
            f"[FirestoreVisualExecRepo] Saved execution '{execution.execution_id}' for plan '{execution.plan_id}' (status={execution.status.value})"
        )
        return execution

    async def save_execution(self, video_id: str, execution: VisualAdaptationExecution) -> VisualAdaptationExecution:
        return await asyncio.to_thread(self._save_sync, video_id, execution)

    def _get_sync(self, video_id: str, execution_id: str) -> Optional[VisualAdaptationExecution]:
        doc_ref = self._get_collection(video_id).document(execution_id)
        snap = doc_ref.get()
        if snap.exists:
            return VisualAdaptationExecution.model_validate(snap.to_dict())
        return None

    async def get_execution(self, video_id: str, execution_id: str) -> Optional[VisualAdaptationExecution]:
        return await asyncio.to_thread(self._get_sync, video_id, execution_id)

    def _get_by_plan_sync(self, video_id: str, plan_id: str) -> Optional[VisualAdaptationExecution]:
        query = self._get_collection(video_id).where(filter=FieldFilter("plan_id", "==", plan_id))
        docs = list(query.stream())
        if docs:
            executions = [VisualAdaptationExecution.model_validate(d.to_dict()) for d in docs]
            executions.sort(key=lambda e: e.created_at.timestamp() if e.created_at else 0, reverse=True)
            return executions[0]
        return None

    async def get_execution_by_plan_id(self, video_id: str, plan_id: str) -> Optional[VisualAdaptationExecution]:
        return await asyncio.to_thread(self._get_by_plan_sync, video_id, plan_id)

    def _list_sync(self, video_id: str) -> List[VisualAdaptationExecution]:
        docs = list(self._get_collection(video_id).stream())
        executions = [VisualAdaptationExecution.model_validate(d.to_dict()) for d in docs]
        executions.sort(key=lambda e: e.created_at.timestamp() if e.created_at else 0, reverse=True)
        return executions

    async def list_executions_for_video(self, video_id: str) -> List[VisualAdaptationExecution]:
        return await asyncio.to_thread(self._list_sync, video_id)

    def _find_by_id_sync(self, execution_id: str) -> Optional[Tuple[str, VisualAdaptationExecution]]:
        try:
            group_query = self.client.collection_group("visual_adaptation_executions").where(
                filter=FieldFilter("execution_id", "==", execution_id)
            ).limit(1)
            docs = list(group_query.stream())
            if docs:
                doc = docs[0]
                video_id = doc.reference.parent.parent.id
                return video_id, VisualAdaptationExecution.model_validate(doc.to_dict())
        except Exception as e:
            logger.warning(f"[FirestoreVisualExecRepo] collection_group query failed ({e}). Falling back to subcollection scan.")
            for v_doc in self.client.collection("videos").stream():
                exec_doc = v_doc.reference.collection("visual_adaptation_executions").document(execution_id).get()
                if exec_doc.exists:
                    return v_doc.id, VisualAdaptationExecution.model_validate(exec_doc.to_dict())
                matching = list(v_doc.reference.collection("visual_adaptation_executions").where(filter=FieldFilter("execution_id", "==", execution_id)).limit(1).stream())
                if matching:
                    return v_doc.id, VisualAdaptationExecution.model_validate(matching[0].to_dict())
        return None

    async def find_execution_by_id(self, execution_id: str) -> Optional[Tuple[str, VisualAdaptationExecution]]:
        return await asyncio.to_thread(self._find_by_id_sync, execution_id)

    def _find_by_plan_id_sync(self, plan_id: str) -> Optional[Tuple[str, VisualAdaptationExecution]]:
        try:
            group_query = self.client.collection_group("visual_adaptation_executions").where(
                filter=FieldFilter("plan_id", "==", plan_id)
            )
            docs = list(group_query.stream())
            if docs:
                executions = []
                for d in docs:
                    v_id = d.reference.parent.parent.id
                    executions.append((v_id, VisualAdaptationExecution.model_validate(d.to_dict())))
                executions.sort(key=lambda t: t[1].created_at.timestamp() if t[1].created_at else 0, reverse=True)
                return executions[0]
        except Exception as e:
            logger.warning(f"[FirestoreVisualExecRepo] collection_group query failed ({e}). Falling back to subcollection scan.")
            candidates = []
            for v_doc in self.client.collection("videos").stream():
                matching = list(v_doc.reference.collection("visual_adaptation_executions").where(filter=FieldFilter("plan_id", "==", plan_id)).stream())
                for m in matching:
                    candidates.append((v_doc.id, VisualAdaptationExecution.model_validate(m.to_dict())))
            if candidates:
                candidates.sort(key=lambda t: t[1].created_at.timestamp() if t[1].created_at else 0, reverse=True)
                return candidates[0]
        return None

    async def find_execution_by_plan_id(self, plan_id: str) -> Optional[Tuple[str, VisualAdaptationExecution]]:
        return await asyncio.to_thread(self._find_by_plan_id_sync, plan_id)
