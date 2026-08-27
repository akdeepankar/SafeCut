from datetime import datetime, timezone
from typing import Optional, Dict, Any
from pydantic import BaseModel, Field

class SafeCutProject(BaseModel):
    """A user-facing SafeCut editing project workspace."""
    project_id: str
    owner_uid: str
    is_guest_project: bool = False
    video_id: str
    source_url: str
    title: str
    thumbnail_url: Optional[str] = None
    duration_ms: int = 0
    audience_profile_id: str = "FAMILY"
    active_job_id: str
    status: str = "ANALYZING"  # Map from JobStatus: ANALYZING, NEEDS_REVIEW, RENDERING, READY, UPDATING, FAILED
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    last_opened_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    current_render_id: Optional[str] = None
    detections_count: int = 0
    adaptations_count: int = 0
    unresolved_review_count: int = 0
    configuration: Dict[str, Any] = Field(default_factory=dict)
