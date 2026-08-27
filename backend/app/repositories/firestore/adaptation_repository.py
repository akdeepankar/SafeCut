import asyncio
from typing import List, Optional
from google.cloud.firestore_v1.client import Client as FirestoreClient
from google.cloud.firestore_v1.base_query import FieldFilter

from app.models.adaptation import AdaptationPlan
from app.models.enums import AdaptationPlanStatus
from app.repositories.interfaces.adaptation_repository import IAdaptationPlanRepository
from app.db.firestore import get_firestore_client
from app.config.logging import get_logger

logger = get_logger(__name__)


def resolve_legacy_active_plans(plans: List[AdaptationPlan]) -> List[AdaptationPlan]:
    """
    Normalizes a list of plans ensuring that for each (detection_id, audience_profile_id),
    only the newest plan is ACTIVE if multiple were previously marked ACTIVE (legacy data).
    """
    groups: dict = {}
    for p in plans:
        key = (p.detection_id, p.audience_profile_id or "FAMILY")
        groups.setdefault(key, []).append(p)

    normalized: List[AdaptationPlan] = []
    for key, group in groups.items():
        if len(group) == 1:
            normalized.append(group[0])
            continue

        group_sorted = sorted(
            group,
            key=lambda x: (x.version or 1, x.created_at.timestamp() if x.created_at else 0),
            reverse=True,
        )

        newest = group_sorted[0]
        for i, item in enumerate(group_sorted):
            if i == 0:
                normalized.append(item)
            else:
                if item.status == AdaptationPlanStatus.ACTIVE:
                    item_copy = item.model_copy(update={
                        "status": AdaptationPlanStatus.SUPERSEDED,
                        "superseded_by_plan_id": item.superseded_by_plan_id or newest.plan_id
                    })
                    normalized.append(item_copy)
                else:
                    normalized.append(item)

    return normalized


class FirestoreAdaptationPlanRepository(IAdaptationPlanRepository):
    """
    Firestore persistent repository for Adaptation Plans.
    Collection path: videos/{video_id}/adaptation_plans/{plan_id}
    """

    def __init__(self, client: Optional[FirestoreClient] = None) -> None:
        self._client = client

    @property
    def client(self) -> FirestoreClient:
        if self._client is None:
            self._client = get_firestore_client()
        return self._client

    def _save_sync(
        self, video_id: str, plans: List[AdaptationPlan]
    ) -> List[AdaptationPlan]:
        if not plans:
            return []
        video_ref = self.client.collection("videos").document(video_id)
        collection_ref = video_ref.collection("adaptation_plans")

        batch = self.client.batch()
        for item in plans:
            doc_ref = collection_ref.document(item.plan_id)
            batch.set(doc_ref, item.model_dump(mode="json"))
        batch.commit()

        logger.info(
            f"[Firestore] Persisted {len(plans)} adaptation plans for video '{video_id}'"
        )
        return plans

    async def save_plans(
        self, video_id: str, plans: List[AdaptationPlan]
    ) -> List[AdaptationPlan]:
        return await asyncio.to_thread(self._save_sync, video_id, plans)

    def _get_plans_sync(
        self,
        video_id: str,
        strategy: Optional[str] = None,
        category: Optional[str] = None,
        subtype: Optional[str] = None,
        scene_id: Optional[str] = None,
        detection_id: Optional[str] = None,
        audience_profile_id: Optional[str] = None,
        status: Optional[AdaptationPlanStatus] = None,
        include_history: bool = False,
    ) -> List[AdaptationPlan]:
        video_ref = self.client.collection("videos").document(video_id)
        collection_ref = video_ref.collection("adaptation_plans")
        docs = collection_ref.stream()

        raw_results: List[AdaptationPlan] = []
        for d in docs:
            try:
                raw_results.append(AdaptationPlan(**d.to_dict()))
            except Exception as e:
                logger.warning(f"[Firestore] Failed to deserialize adaptation plan {d.id}: {e}")

        # Normalize legacy duplicate actives
        results = resolve_legacy_active_plans(raw_results)

        # Apply filters
        if strategy:
            results = [p for p in results if p.strategy.value == strategy or p.strategy == strategy]
        if category:
            results = [p for p in results if p.category.value == category or p.category == category]
        if subtype:
            results = [p for p in results if p.subtype and p.subtype.lower() == subtype.lower()]
        if scene_id:
            results = [p for p in results if p.scene_id == scene_id]
        if detection_id:
            results = [p for p in results if p.detection_id == detection_id]
        if audience_profile_id:
            results = [p for p in results if p.audience_profile_id == audience_profile_id]

        if status:
            status_val = status.value if hasattr(status, "value") else str(status)
            results = [
                p for p in results
                if (p.status.value if hasattr(p.status, "value") else str(p.status)) == status_val
            ]
        elif not include_history:
            # Default: only ACTIVE plans
            results = [
                p for p in results
                if (p.status.value if hasattr(p.status, "value") else str(p.status)) == AdaptationPlanStatus.ACTIVE.value
            ]

        # Sort chronologically by original_start_ms, then version
        results.sort(key=lambda p: (p.original_start_ms, p.version if p.version else 1))
        return results

    async def get_plans(
        self,
        video_id: str,
        strategy: Optional[str] = None,
        category: Optional[str] = None,
        subtype: Optional[str] = None,
        scene_id: Optional[str] = None,
        detection_id: Optional[str] = None,
        audience_profile_id: Optional[str] = None,
        status: Optional[AdaptationPlanStatus] = None,
        include_history: bool = False,
    ) -> List[AdaptationPlan]:
        return await asyncio.to_thread(
            self._get_plans_sync,
            video_id,
            strategy,
            category,
            subtype,
            scene_id,
            detection_id,
            audience_profile_id,
            status,
            include_history,
        )

    def _get_plan_sync(
        self, video_id: str, plan_id: str
    ) -> Optional[AdaptationPlan]:
        doc_ref = (
            self.client.collection("videos")
            .document(video_id)
            .collection("adaptation_plans")
            .document(plan_id)
        )
        doc = doc_ref.get()
        if not doc.exists:
            return None
        return AdaptationPlan(**doc.to_dict())

    async def get_plan(
        self, video_id: str, plan_id: str
    ) -> Optional[AdaptationPlan]:
        return await asyncio.to_thread(self._get_plan_sync, video_id, plan_id)

    def _find_plan_by_id_sync(self, plan_id: str) -> Optional[tuple[str, AdaptationPlan]]:
        docs = self.client.collection_group("adaptation_plans").where(filter=FieldFilter("plan_id", "==", plan_id)).limit(1).get()
        if docs:
            doc = docs[0]
            plan = AdaptationPlan(**doc.to_dict())
            video_id = doc.reference.parent.parent.id
            return video_id, plan
        return None

    async def find_plan_by_id(self, plan_id: str) -> Optional[tuple[str, AdaptationPlan]]:
        return await asyncio.to_thread(self._find_plan_by_id_sync, plan_id)

    def _delete_plans_sync(self, video_id: str) -> int:
        video_ref = self.client.collection("videos").document(video_id)
        collection_ref = video_ref.collection("adaptation_plans")
        docs = list(collection_ref.stream())
        if not docs:
            return 0
        batch = self.client.batch()
        for doc in docs:
            batch.delete(doc.reference)
        batch.commit()
        logger.info(f"[Firestore] Deleted {len(docs)} adaptation plans for video '{video_id}'")
        return len(docs)

    async def delete_plans(self, video_id: str) -> int:
        return await asyncio.to_thread(self._delete_plans_sync, video_id)
