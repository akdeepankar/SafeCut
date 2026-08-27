from abc import ABC, abstractmethod
from typing import List, Optional

from app.models.enums import PipelineStage
from app.models.job import (
    SafeCutJob,
    JobStageState,
    SafeCutJobEvent,
    ManualDetection,
    ReviewItem,
)


class IJobRepository(ABC):
    """Interface for SafeCut Job, stage states, manual detections, and review items storage."""

    @abstractmethod
    async def save_job(self, job: SafeCutJob) -> SafeCutJob:
        """Persists or updates a job record."""
        pass

    @abstractmethod
    async def get_job(self, job_id: str) -> Optional[SafeCutJob]:
        """Retrieves a job by its unique identifier."""
        pass

    @abstractmethod
    async def list_jobs(self, limit: int = 50) -> List[SafeCutJob]:
        """Lists recent jobs ordered by creation date."""
        pass

    @abstractmethod
    async def save_stage_state(self, job_id: str, stage_state: JobStageState) -> JobStageState:
        """Persists the state of an individual pipeline stage under jobs/{job_id}/stages/{stage_name}."""
        pass

    @abstractmethod
    async def get_stage_state(self, job_id: str, stage: PipelineStage) -> Optional[JobStageState]:
        """Retrieves a specific stage state for a job."""
        pass

    @abstractmethod
    async def list_stage_states(self, job_id: str) -> List[JobStageState]:
        """Lists all stage states for a job."""
        pass

    @abstractmethod
    async def save_manual_detection(self, detection: ManualDetection) -> ManualDetection:
        """Saves a user-created manual timeline detection."""
        pass

    @abstractmethod
    async def get_manual_detection(self, job_id: str, detection_id: str) -> Optional[ManualDetection]:
        """Retrieves a manual detection by id."""
        pass

    @abstractmethod
    async def list_manual_detections(self, job_id: str) -> List[ManualDetection]:
        """Lists all manual detections associated with a job."""
        pass

    @abstractmethod
    async def delete_manual_detection(self, job_id: str, detection_id: str) -> bool:
        """Deletes a manual detection."""
        pass

    @abstractmethod
    async def save_review_item(self, item: ReviewItem) -> ReviewItem:
        """Saves or updates a review item in the human review queue."""
        pass

    @abstractmethod
    async def get_review_item(self, job_id: str, review_id: str) -> Optional[ReviewItem]:
        """Retrieves a specific review item."""
        pass

    @abstractmethod
    async def list_review_items(self, job_id: str) -> List[ReviewItem]:
        """Lists all review items for a job."""
        pass


class IJobEventRepository(ABC):
    """Interface for durable job event log storage."""

    @abstractmethod
    async def save_event(self, event: SafeCutJobEvent) -> SafeCutJobEvent:
        """Durable event persistence under jobs/{job_id}/events/{event_id}."""
        pass

    @abstractmethod
    async def get_next_sequence(self, job_id: str) -> int:
        """Returns the next monotonically increasing sequence number for a job."""
        pass

    @abstractmethod
    async def get_events(
        self,
        job_id: str,
        after_sequence: Optional[int] = None,
        limit: Optional[int] = None,
    ) -> List[SafeCutJobEvent]:
        """Retrieves ordered events for a job, optionally starting after a given sequence."""
        pass

    @abstractmethod
    async def get_event_by_id(self, job_id: str, event_id: str) -> Optional[SafeCutJobEvent]:
        """Retrieves a specific event by ID."""
        pass
