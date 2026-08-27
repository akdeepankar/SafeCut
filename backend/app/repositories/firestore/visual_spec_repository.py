import asyncio
from typing import List, Optional, Tuple
from google.cloud.firestore_v1.client import Client as FirestoreClient
from google.cloud.firestore_v1.base_query import FieldFilter

from app.models.visual_spec import VisualGenerationSpec
from app.repositories.interfaces.visual_spec_repository import IVisualGenerationSpecRepository
from app.db.firestore import get_firestore_client
from app.config.logging import get_logger

logger = get_logger(__name__)


class FirestoreVisualGenerationSpecRepository(IVVisualGenerationSpecRepository if False else IVisualGenerationSpecRepository):
    """
    Firestore repository for Visual Generation Specifications.
    Path: videos/{video_id}/visual_generation_specs/{spec_id}
    """

    def __init__(self, client: Optional[FirestoreClient] = None) -> None:
        self._client = client

    @property
    def client(self) -> FirestoreClient:
        if self._client is None:
            self._client = get_firestore_client()
        return self._client

    def _get_collection(self, video_id: str):
        return self.client.collection("videos").document(video_id).collection("visual_generation_specs")

    def _save_sync(self, video_id: str, spec: VisualGenerationSpec) -> VisualGenerationSpec:
        doc_ref = self._get_collection(video_id).document(spec.spec_id)
        data = spec.model_dump(mode="json")
        doc_ref.set(data)
        logger.info(
            f"[FirestoreVisualSpecRepo] Saved spec '{spec.spec_id}' for plan '{spec.plan_id}' (status={spec.status.value})"
        )
        return spec

    async def save_spec(self, video_id: str, spec: VisualGenerationSpec) -> VisualGenerationSpec:
        return await asyncio.to_thread(self._save_sync, video_id, spec)

    def _get_sync(self, video_id: str, spec_id: str) -> Optional[VisualGenerationSpec]:
        doc_ref = self._get_collection(video_id).document(spec_id)
        snap = doc_ref.get()
        if snap.exists:
            return VisualGenerationSpec.model_validate(snap.to_dict())
        return None

    async def get_spec(self, video_id: str, spec_id: str) -> Optional[VisualGenerationSpec]:
        return await asyncio.to_thread(self._get_sync, video_id, spec_id)

    def _get_by_plan_sync(self, video_id: str, plan_id: str) -> Optional[VisualGenerationSpec]:
        query = self._get_collection(video_id).where(filter=FieldFilter("plan_id", "==", plan_id)).limit(1)
        docs = list(query.stream())
        if docs:
            return VisualGenerationSpec.model_validate(docs[0].to_dict())
        return None

    async def get_spec_by_plan_id(self, video_id: str, plan_id: str) -> Optional[VisualGenerationSpec]:
        return await asyncio.to_thread(self._get_by_plan_sync, video_id, plan_id)

    def _list_sync(self, video_id: str) -> List[VisualGenerationSpec]:
        docs = list(self._get_collection(video_id).stream())
        specs = [VisualGenerationSpec.model_validate(d.to_dict()) for d in docs]
        specs.sort(key=lambda s: s.created_at.timestamp() if s.created_at else 0, reverse=True)
        return specs

    async def list_specs_for_video(self, video_id: str) -> List[VisualGenerationSpec]:
        return await asyncio.to_thread(self._list_sync, video_id)

    def _find_by_id_sync(self, spec_id: str) -> Optional[Tuple[str, VisualGenerationSpec]]:
        try:
            group_query = self.client.collection_group("visual_generation_specs").where(
                filter=FieldFilter("spec_id", "==", spec_id)
            ).limit(1)
            docs = list(group_query.stream())
            if docs:
                doc = docs[0]
                video_id = doc.reference.parent.parent.id
                return video_id, VisualGenerationSpec.model_validate(doc.to_dict())
        except Exception as e:
            logger.warning(f"[FirestoreVisualGenerationSpecRepository] collection_group query failed ({e}). Falling back to subcollection scan.")
            for v_doc in self.client.collection("videos").stream():
                spec_doc = v_doc.reference.collection("visual_generation_specs").document(spec_id).get()
                if spec_doc.exists:
                    return v_doc.id, VisualGenerationSpec.model_validate(spec_doc.to_dict())
                matching = list(v_doc.reference.collection("visual_generation_specs").where(filter=FieldFilter("spec_id", "==", spec_id)).limit(1).stream())
                if matching:
                    return v_doc.id, VisualGenerationSpec.model_validate(matching[0].to_dict())
        return None

    async def find_spec_by_id(self, spec_id: str) -> Optional[Tuple[str, VisualGenerationSpec]]:
        return await asyncio.to_thread(self._find_by_id_sync, spec_id)

    def _find_by_plan_id_sync(self, plan_id: str) -> Optional[Tuple[str, VisualGenerationSpec]]:
        try:
            group_query = self.client.collection_group("visual_generation_specs").where(
                filter=FieldFilter("plan_id", "==", plan_id)
            ).limit(1)
            docs = list(group_query.stream())
            if docs:
                doc = docs[0]
                video_id = doc.reference.parent.parent.id
                return video_id, VisualGenerationSpec.model_validate(doc.to_dict())
        except Exception as e:
            logger.warning(f"[FirestoreVisualGenerationSpecRepository] collection_group query failed ({e}). Falling back to subcollection scan.")
            for v_doc in self.client.collection("videos").stream():
                matching = list(v_doc.reference.collection("visual_generation_specs").where(filter=FieldFilter("plan_id", "==", plan_id)).limit(1).stream())
                if matching:
                    return v_doc.id, VisualGenerationSpec.model_validate(matching[0].to_dict())
        return None

    async def find_spec_by_plan_id(self, plan_id: str) -> Optional[Tuple[str, VisualGenerationSpec]]:
        return await asyncio.to_thread(self._find_by_plan_id_sync, plan_id)
