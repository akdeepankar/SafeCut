import asyncio
from typing import Dict, List, Optional
from collections import defaultdict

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
from app.config.logging import get_logger

logger = get_logger(__name__)


class InMemoryJobRepository(IJobRepository):
    """In-memory implementation of IJobRepository for testing and local execution."""

    def __init__(self) -> None:
        self.jobs: Dict[str, SafeCutJob] = {}
        self.stages: Dict[str, Dict[PipelineStage, JobStageState]] = defaultdict(dict)
        self.manual_detections: Dict[str, Dict[str, ManualDetection]] = defaultdict(dict)
        self.review_items: Dict[str, Dict[str, ReviewItem]] = defaultdict(dict)

    async def save_job(self, job: SafeCutJob) -> SafeCutJob:
        logger.info(f"[JobRepository] SAVE {job.job_id} (backend: InMemoryJobRepository, status: {job.status.value})")
        self.jobs[job.job_id] = job.model_copy(deep=True)
        # Also sync stages if provided on job
        for stage_state in job.stages:
            self.stages[job.job_id][stage_state.stage] = stage_state.model_copy(deep=True)
        return job

    async def get_job(self, job_id: str) -> Optional[SafeCutJob]:
        logger.info(f"[JobRepository] GET {job_id} (backend: InMemoryJobRepository)")
        job = self.jobs.get(job_id)
        if not job:
            logger.warning(f"[JobRepository] Job {job_id} NOT FOUND in InMemoryJobRepository")
            return None
        # Enrich stages from stages dict
        stages_list = list(self.stages.get(job_id, {}).values())
        job_copy = job.model_copy(deep=True)
        if stages_list:
            job_copy.stages = stages_list
        return job_copy

    async def list_jobs(self, limit: int = 50) -> List[SafeCutJob]:
        jobs = list(self.jobs.values())
        jobs.sort(key=lambda j: j.created_at.timestamp() if j.created_at else 0, reverse=True)
        return [j.model_copy(deep=True) for j in jobs[:limit]]

    async def save_stage_state(self, job_id: str, stage_state: JobStageState) -> JobStageState:
        self.stages[job_id][stage_state.stage] = stage_state.model_copy(deep=True)
        if job_id in self.jobs:
            # Update stage in job.stages list
            job = self.jobs[job_id]
            existing_idx = next((i for i, s in enumerate(job.stages) if s.stage == stage_state.stage), None)
            if existing_idx is not None:
                job.stages[existing_idx] = stage_state.model_copy(deep=True)
            else:
                job.stages.append(stage_state.model_copy(deep=True))
        return stage_state

    async def get_stage_state(self, job_id: str, stage: PipelineStage) -> Optional[JobStageState]:
        stage_state = self.stages.get(job_id, {}).get(stage)
        return stage_state.model_copy(deep=True) if stage_state else None

    async def list_stage_states(self, job_id: str) -> List[JobStageState]:
        return [s.model_copy(deep=True) for s in self.stages.get(job_id, {}).values()]

    async def save_manual_detection(self, detection: ManualDetection) -> ManualDetection:
        self.manual_detections[detection.job_id][detection.detection_id] = detection.model_copy(deep=True)
        return detection

    async def get_manual_detection(self, job_id: str, detection_id: str) -> Optional[ManualDetection]:
        det = self.manual_detections.get(job_id, {}).get(detection_id)
        return det.model_copy(deep=True) if det else None

    async def list_manual_detections(self, job_id: str) -> List[ManualDetection]:
        return [d.model_copy(deep=True) for d in self.manual_detections.get(job_id, {}).values()]

    async def delete_manual_detection(self, job_id: str, detection_id: str) -> bool:
        if job_id in self.manual_detections and detection_id in self.manual_detections[job_id]:
            del self.manual_detections[job_id][detection_id]
            return True
        return False

    async def save_review_item(self, item: ReviewItem) -> ReviewItem:
        self.review_items[item.job_id][item.review_id] = item.model_copy(deep=True)
        return item

    async def get_review_item(self, job_id: str, review_id: str) -> Optional[ReviewItem]:
        item = self.review_items.get(job_id, {}).get(review_id)
        return item.model_copy(deep=True) if item else None

    async def list_review_items(self, job_id: str) -> List[ReviewItem]:
        return [item.model_copy(deep=True) for item in self.review_items.get(job_id, {}).values()]


class InMemoryJobEventRepository(IJobEventRepository):
    """In-memory implementation of IJobEventRepository."""

    def __init__(self) -> None:
        self.events: Dict[str, List[SafeCutJobEvent]] = defaultdict(list)
        self.sequence_counters: Dict[str, int] = defaultdict(int)

    async def save_event(self, event: SafeCutJobEvent) -> SafeCutJobEvent:
        self.events[event.job_id].append(event.model_copy(deep=True))
        if event.sequence > self.sequence_counters[event.job_id]:
            self.sequence_counters[event.job_id] = event.sequence
        return event

    async def get_next_sequence(self, job_id: str) -> int:
        self.sequence_counters[job_id] += 1
        return self.sequence_counters[job_id]

    async def get_events(
        self,
        job_id: str,
        after_sequence: Optional[int] = None,
        limit: Optional[int] = None,
    ) -> List[SafeCutJobEvent]:
        events = self.events.get(job_id, [])
        if after_sequence is not None:
            events = [e for e in events if e.sequence > after_sequence]
        events.sort(key=lambda e: e.sequence)
        if limit is not None and limit > 0:
            events = events[:limit]
        return [e.model_copy(deep=True) for e in events]

    async def get_event_by_id(self, job_id: str, event_id: str) -> Optional[SafeCutJobEvent]:
        for e in self.events.get(job_id, []):
            if e.event_id == event_id:
                return e.model_copy(deep=True)
        return None
