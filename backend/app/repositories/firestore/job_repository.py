import asyncio
from typing import List, Optional
from google.cloud.firestore_v1.client import Client as FirestoreClient
from google.cloud.firestore_v1.base_query import FieldFilter

from app.models.enums import PipelineStage
from app.models.job import (
    SafeCutJob,
    JobStageState,
    SafeCutJobEvent,
    ManualDetection,
    ReviewItem,
)
from app.repositories.interfaces.job_repository import (
    IJobRepository,
    IJobEventRepository,
)
from app.db.firestore import get_firestore_client
from app.config.logging import get_logger

logger = get_logger(__name__)


class FirestoreJobRepository(IJobRepository):
    """
    Firestore persistent repository for SafeCut Job orchestrator.
    Hierarchy:
    - jobs/{job_id}
    - jobs/{job_id}/stages/{stage_name}
    - jobs/{job_id}/manual_detections/{detection_id}
    - jobs/{job_id}/review_items/{review_id}
    """

    def __init__(self, client: Optional[FirestoreClient] = None) -> None:
        self._client = client

    @property
    def client(self) -> FirestoreClient:
        if self._client is None:
            self._client = get_firestore_client()
        return self._client

    def _jobs_col(self):
        return self.client.collection("jobs")

    def _save_job_sync(self, job: SafeCutJob) -> SafeCutJob:
        logger.info(f"[JobRepository] SAVE {job.job_id} (backend: FirestoreJobRepository, status: {job.status.value})")
        doc_ref = self._jobs_col().document(job.job_id)
        data = job.model_dump(mode="json")
        doc_ref.set(data, merge=True)
        # Also persist subcollection stages if present
        for stage in job.stages:
            doc_ref.collection("stages").document(stage.stage.value).set(stage.model_dump(mode="json"), merge=True)
        return job

    async def save_job(self, job: SafeCutJob) -> SafeCutJob:
        return await asyncio.to_thread(self._save_job_sync, job)

    def _get_job_sync(self, job_id: str) -> Optional[SafeCutJob]:
        logger.info(f"[JobRepository] GET {job_id} (backend: FirestoreJobRepository)")
        doc_ref = self._jobs_col().document(job_id)
        snap = doc_ref.get()
        if not snap.exists:
            logger.warning(f"[JobRepository] Job {job_id} NOT FOUND in FirestoreJobRepository")
            return None
        data = snap.to_dict()
        # Fetch subcollection stages to ensure complete sync
        try:
            stages_docs = doc_ref.collection("stages").stream()
            stages = [JobStageState.model_validate(d.to_dict()) for d in stages_docs]
            if stages:
                data["stages"] = [s.model_dump(mode="json") for s in stages]
        except Exception as e:
            logger.warning(f"[JobRepository] Error streaming subcollection stages for {job_id}: {e}")
        return SafeCutJob.model_validate(data)

    async def get_job(self, job_id: str) -> Optional[SafeCutJob]:
        return await asyncio.to_thread(self._get_job_sync, job_id)

    def _list_jobs_sync(self, limit: int) -> List[SafeCutJob]:
        docs = self._jobs_col().order_by("created_at", direction="DESCENDING").limit(limit).stream()
        return [SafeCutJob.model_validate(d.to_dict()) for d in docs]

    async def list_jobs(self, limit: int = 50) -> List[SafeCutJob]:
        return await asyncio.to_thread(self._list_jobs_sync, limit)

    def _save_stage_state_sync(self, job_id: str, stage_state: JobStageState) -> JobStageState:
        stage_ref = self._jobs_col().document(job_id).collection("stages").document(stage_state.stage.value)
        stage_ref.set(stage_state.model_dump(mode="json"), merge=True)
        return stage_state

    async def save_stage_state(self, job_id: str, stage_state: JobStageState) -> JobStageState:
        return await asyncio.to_thread(self._save_stage_state_sync, job_id, stage_state)

    def _get_stage_state_sync(self, job_id: str, stage: PipelineStage) -> Optional[JobStageState]:
        stage_ref = self._jobs_col().document(job_id).collection("stages").document(stage.value)
        snap = stage_ref.get()
        if snap.exists:
            return JobStageState.model_validate(snap.to_dict())
        return None

    async def get_stage_state(self, job_id: str, stage: PipelineStage) -> Optional[JobStageState]:
        return await asyncio.to_thread(self._get_stage_state_sync, job_id, stage)

    def _list_stage_states_sync(self, job_id: str) -> List[JobStageState]:
        docs = self._jobs_col().document(job_id).collection("stages").stream()
        return [JobStageState.model_validate(d.to_dict()) for d in docs]

    async def list_stage_states(self, job_id: str) -> List[JobStageState]:
        return await asyncio.to_thread(self._list_stage_states_sync, job_id)

    def _save_manual_detection_sync(self, detection: ManualDetection) -> ManualDetection:
        doc_ref = self._jobs_col().document(detection.job_id).collection("manual_detections").document(detection.detection_id)
        doc_ref.set(detection.model_dump(mode="json"), merge=True)
        return detection

    async def save_manual_detection(self, detection: ManualDetection) -> ManualDetection:
        return await asyncio.to_thread(self._save_manual_detection_sync, detection)

    def _get_manual_detection_sync(self, job_id: str, detection_id: str) -> Optional[ManualDetection]:
        doc_ref = self._jobs_col().document(job_id).collection("manual_detections").document(detection_id)
        snap = doc_ref.get()
        if snap.exists:
            return ManualDetection.model_validate(snap.to_dict())
        return None

    async def get_manual_detection(self, job_id: str, detection_id: str) -> Optional[ManualDetection]:
        return await asyncio.to_thread(self._get_manual_detection_sync, job_id, detection_id)

    def _list_manual_detections_sync(self, job_id: str) -> List[ManualDetection]:
        docs = self._jobs_col().document(job_id).collection("manual_detections").stream()
        dets = [ManualDetection.model_validate(d.to_dict()) for d in docs]
        dets.sort(key=lambda d: d.start_ms)
        return dets

    async def list_manual_detections(self, job_id: str) -> List[ManualDetection]:
        return await asyncio.to_thread(self._list_manual_detections_sync, job_id)

    def _delete_manual_detection_sync(self, job_id: str, detection_id: str) -> bool:
        doc_ref = self._jobs_col().document(job_id).collection("manual_detections").document(detection_id)
        snap = doc_ref.get()
        if snap.exists:
            doc_ref.delete()
            return True
        return False

    async def delete_manual_detection(self, job_id: str, detection_id: str) -> bool:
        return await asyncio.to_thread(self._delete_manual_detection_sync, job_id, detection_id)

    def _save_review_item_sync(self, item: ReviewItem) -> ReviewItem:
        doc_ref = self._jobs_col().document(item.job_id).collection("review_items").document(item.review_id)
        doc_ref.set(item.model_dump(mode="json"), merge=True)
        return item

    async def save_review_item(self, item: ReviewItem) -> ReviewItem:
        return await asyncio.to_thread(self._save_review_item_sync, item)

    def _get_review_item_sync(self, job_id: str, review_id: str) -> Optional[ReviewItem]:
        doc_ref = self._jobs_col().document(job_id).collection("review_items").document(review_id)
        snap = doc_ref.get()
        if snap.exists:
            return ReviewItem.model_validate(snap.to_dict())
        return None

    async def get_review_item(self, job_id: str, review_id: str) -> Optional[ReviewItem]:
        return await asyncio.to_thread(self._get_review_item_sync, job_id, review_id)

    def _list_review_items_sync(self, job_id: str) -> List[ReviewItem]:
        docs = self._jobs_col().document(job_id).collection("review_items").stream()
        items = [ReviewItem.model_validate(d.to_dict()) for d in docs]
        items.sort(key=lambda i: i.created_at.timestamp() if i.created_at else 0)
        return items

    async def list_review_items(self, job_id: str) -> List[ReviewItem]:
        return await asyncio.to_thread(self._list_review_items_sync, job_id)


class FirestoreJobEventRepository(IJobEventRepository):
    """
    Firestore persistent repository for SafeCut Job Events.
    Path: jobs/{job_id}/events/{event_id}
    """

    def __init__(self, client: Optional[FirestoreClient] = None) -> None:
        self._client = client

    @property
    def client(self) -> FirestoreClient:
        if self._client is None:
            self._client = get_firestore_client()
        return self._client

    def _events_col(self, job_id: str):
        return self.client.collection("jobs").document(job_id).collection("events")

    def _save_event_sync(self, event: SafeCutJobEvent) -> SafeCutJobEvent:
        doc_ref = self._events_col(event.job_id).document(event.event_id)
        data = event.model_dump(mode="json")
        doc_ref.set(data)
        return event

    async def save_event(self, event: SafeCutJobEvent) -> SafeCutJobEvent:
        return await asyncio.to_thread(self._save_event_sync, event)

    def _get_next_seq_sync(self, job_id: str) -> int:
        docs = self._events_col(job_id).order_by("sequence", direction="DESCENDING").limit(1).stream()
        last_doc = list(docs)
        if last_doc:
            return int(last_doc[0].to_dict().get("sequence", 0)) + 1
        return 1

    async def get_next_sequence(self, job_id: str) -> int:
        return await asyncio.to_thread(self._get_next_seq_sync, job_id)

    def _get_events_sync(
        self,
        job_id: str,
        after_sequence: Optional[int] = None,
        limit: Optional[int] = None,
    ) -> List[SafeCutJobEvent]:
        query = self._events_col(job_id)
        if after_sequence is not None:
            query = query.where(filter=FieldFilter("sequence", ">", after_sequence))
        query = query.order_by("sequence", direction="ASCENDING")
        if limit is not None and limit > 0:
            query = query.limit(limit)
        docs = query.stream()
        return [SafeCutJobEvent.model_validate(d.to_dict()) for d in docs]

    async def get_events(
        self,
        job_id: str,
        after_sequence: Optional[int] = None,
        limit: Optional[int] = None,
    ) -> List[SafeCutJobEvent]:
        return await asyncio.to_thread(self._get_events_sync, job_id, after_sequence, limit)

    def _get_event_by_id_sync(self, job_id: str, event_id: str) -> Optional[SafeCutJobEvent]:
        doc_ref = self._events_col(job_id).document(event_id)
        snap = doc_ref.get()
        if snap.exists:
            return SafeCutJobEvent.model_validate(snap.to_dict())
        return None

    async def get_event_by_id(self, job_id: str, event_id: str) -> Optional[SafeCutJobEvent]:
        return await asyncio.to_thread(self._get_event_by_id_sync, job_id, event_id)
