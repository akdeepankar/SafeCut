from datetime import datetime, timezone
from enum import Enum
from typing import List, Optional, Dict, Any, Union
from pydantic import BaseModel, Field, ConfigDict
from app.models.enums import ContentCategory, SensitiveCategory, ContentSeverity, PolicyAction


class VideoInputType(str, Enum):
    """Supported input source reference types."""
    YOUTUBE = "youtube"
    GCS = "gcs"
    UPLOAD = "upload"
    LOCAL = "local"


class VideoInputReference(BaseModel):
    """Reference abstraction to a video source for agentic processing."""
    input_type: VideoInputType
    uri: str
    duration_ms: Optional[int] = None
    mime_type: Optional[str] = "video/mp4"
    gcs_uri: Optional[str] = None


class SensitiveMoment(BaseModel):
    """
    Primary typed model for structured sensitive moment detections
    produced by Gemini Agentic Video Understanding.
    """
    detection_id: str = Field(..., description="Unique detection identifier.")
    video_id: Optional[str] = Field(None, description="Internal SafeCut video ID.")
    analysis_id: Optional[str] = Field(None, description="Video analysis run ID.")
    scene_id: Optional[str] = Field(None, description="Associated scene identifier if applicable.")
    
    category: Union[SensitiveCategory, ContentCategory, str] = Field(..., description="Top-level sensitive category.")
    subtype: Optional[str] = Field(None, description="Granular descriptor or subtype.")
    
    start_ms: int = Field(..., ge=0, description="Exact start timestamp in milliseconds.")
    end_ms: int = Field(..., ge=0, description="Exact end timestamp in milliseconds.")
    
    confidence: float = Field(default=0.95, ge=0.0, le=1.0, description="Detection confidence score.")
    severity: str = Field(default="medium", description="Objective severity rating (low, medium, high).")
    policy_action: PolicyAction = Field(default=PolicyAction.ADAPT, description="Mandated policy action.")
    
    description: str = Field(..., description="Objective description of what occurs in the video.")
    characters: List[str] = Field(default_factory=list, description="Characters or individuals involved in the moment.")
    dialogue: Optional[str] = Field(None, description="Relevant spoken dialogue or phrase.")
    
    context_before: str = Field(default="", description="Narrative context immediately preceding the moment.")
    context_after: str = Field(default="", description="Narrative context immediately following the moment.")
    
    narrative_function: str = Field(default="", description="Dramatic, character, or plot purpose of this moment.")
    emotional_intent: str = Field(default="", description="Intended emotional stakes or tone.")
    
    why_sensitive: str = Field(default="", description="Explanation of why this violates the audience profile.")
    adaptation_constraints: List[str] = Field(default_factory=list, description="Invariants that must be preserved during adaptation.")
    suggested_strategy: Optional[str] = Field(None, description="Recommended adaptation strategy.")
    
    requires_action: bool = Field(default=True, description="True if policy_action != ALLOW.")
    reason: Optional[str] = Field(None, description="Reason for policy action.")
    audience_profile_id: str = Field(default="FAMILY", description="Audience profile evaluated.")
    agent: str = Field(default="SafeCutVideoUnderstandingAgent", description="Agent producing this detection.")
    # Market policy reference fields
    policy_id: Optional[str] = Field(None, description="MarketPolicy ID this detection references.")
    policy_rule_id: Optional[str] = Field(None, description="MarketPolicyRule ID that this detection violates.")
    policy_reason: Optional[str] = Field(None, description="Explanation of which policy rule applies.")
    policy_source_ids: List[str] = Field(default_factory=list, description="Source IDs from the policy that support this detection.")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    model_config = ConfigDict(
        populate_by_name=True,
        arbitrary_types_allowed=True,
    )


class ContentDetection(BaseModel):
    """
    Detection model compatible with both legacy and agentic video understanding.
    """
    detection_id: str = Field(..., description="Unique detection identifier (e.g. 'det_a1b2c3d4e5f6').")
    video_id: str = Field(..., description="Internal SafeCut video ID.")
    scene_id: Optional[str] = Field(None, description="Identifier of the scene where detection occurred.")
    
    category: Union[ContentCategory, SensitiveCategory, str] = Field(..., description="Top-level content moderation category.")
    subtype: Optional[str] = Field(None, description="Granular category subtype.")
    
    start_ms: int = Field(..., ge=0, description="Start millisecond timestamp of the precise detection window.")
    end_ms: int = Field(..., ge=0, description="End millisecond timestamp of the precise detection window.")
    
    severity: Union[ContentSeverity, str] = Field(default=ContentSeverity.MEDIUM, description="Objective severity rating.")
    policy_action: PolicyAction = Field(default=PolicyAction.ADAPT, description="Mandated policy action.")
    
    description: str = Field(..., description="Clear, objective description of the detected content.")
    reason: Optional[str] = Field(None, description="Explanation of why this policy action was selected.")
    
    confidence: float = Field(default=0.95, ge=0.0, le=1.0, description="Confidence score of the detection.")
    requires_action: bool = Field(default=True, description="True if policy_action != ALLOW.")
    
    characters: List[str] = Field(default_factory=list, description="Characters involved in the moment.")
    dialogue: Optional[str] = Field(None, description="Relevant spoken dialogue.")
    context_before: Optional[str] = Field(None, description="Context before the detection.")
    context_after: Optional[str] = Field(None, description="Context after the detection.")
    narrative_function: Optional[str] = Field(None, description="Narrative function of the moment.")
    emotional_intent: Optional[str] = Field(None, description="Emotional intent of the moment.")
    why_sensitive: Optional[str] = Field(None, description="Why content is sensitive.")
    adaptation_constraints: List[str] = Field(default_factory=list, description="Invariants to preserve.")
    suggested_strategy: Optional[str] = Field(None, description="Suggested adaptation strategy.")
    
    audience_profile_id: str = Field(default="FAMILY", description="Audience profile used during this detection run.")
    agent: str = Field(default="SafeCutVideoUnderstandingAgent", description="Agent responsible for the detection.")
    # Market policy reference fields
    policy_id: Optional[str] = Field(None, description="MarketPolicy ID this detection references.")
    policy_rule_id: Optional[str] = Field(None, description="MarketPolicyRule ID that this detection violates.")
    policy_reason: Optional[str] = Field(None, description="Explanation of which policy rule applies.")
    policy_source_ids: List[str] = Field(default_factory=list, description="Source IDs from the policy that support this detection.")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    model_config = ConfigDict(
        populate_by_name=True,
        arbitrary_types_allowed=True,
    )


class VideoUnderstandingAnalysis(BaseModel):
    """
    Primary operational and analytical record of a Gemini Agentic Video Understanding run.
    """
    analysis_id: str = Field(..., description="Unique analysis run identifier.")
    video_id: str = Field(..., description="Internal SafeCut video ID.")
    audience_profile_id: str = Field(default="FAMILY", description="Audience profile evaluated.")
    model: str = Field(default="gemini-3.7-flash", description="Gemini model name.")
    processing_mode: str = Field(default="agentic", description="Processing mode (agentic).")
    prompt_version: str = Field(default="v1", description="Prompt template version.")
    status: str = Field(default="completed", description="Analysis status.")
    started_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    completed_at: Optional[datetime] = None
    duration_ms: Optional[int] = None
    video_duration_ms: Optional[int] = None
    detections: List[SensitiveMoment] = Field(default_factory=list)
    detections_count: int = 0
    scenes_requiring_action: int = 0
    fingerprint: Optional[str] = None
    usage_metadata: Optional[Dict[str, Any]] = None
    model_metadata: Optional[Dict[str, Any]] = None
    error_metadata: Optional[str] = None


class SceneContentAnalysis(BaseModel):
    """Aggregate detection and policy outcome for a single cinematic scene (legacy compatibility)."""
    scene_id: str = Field(..., description="Identifier of the analyzed scene.")
    overall_action: PolicyAction = Field(..., description="Highest-priority action mandated across all detections in the scene.")
    detections: List[ContentDetection] = Field(default_factory=list, description="All individual detections inside the scene.")


class ContentAnalysisRun(BaseModel):
    """Execution run metadata for content detection on a video."""
    run_id: str = Field(..., description="Unique run identifier (e.g., 'run_e5f6a1b2c3d4').")
    video_id: str = Field(..., description="Internal SafeCut video ID.")
    audience_profile_id: str = Field(..., description="Audience profile evaluated.")
    started_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    completed_at: Optional[datetime] = None
    status: str = Field(default="completed", description="Run outcome status.")
    scenes_processed: int = Field(default=0, ge=0)
    detections_count: int = Field(default=0, ge=0)
    scenes_requiring_action: int = Field(default=0, ge=0)
    agent_model: str = Field(default="gemini-3.7-flash")


class DetectContentRequest(BaseModel):
    """Request payload for triggering video content understanding."""
    audience_profile_id: str = Field(
        default="FAMILY",
        description="Target audience profile (e.g. 'FAMILY', 'KIDS', 'TEEN', 'AIRLINE', 'SCHOOL', or custom ID)."
    )


class DetectContentResponse(BaseModel):
    """Response returned upon completing video understanding / content detection."""
    video_id: str
    audience_profile_id: str
    status: str = "content_analyzed"
    scene_count: int = 0
    detections_count: int
    scenes_requiring_action: int


class DetectionsListResponse(BaseModel):
    """Response model for querying content detections with filtering."""
    video_id: str
    audience_profile_id: Optional[str] = None
    count: int
    detections: List[ContentDetection]


class DetectionSummaryResponse(BaseModel):
    """Summary statistics of detections across categories, subtypes, and actions."""
    video_id: str
    total: int
    by_category: Dict[str, int] = Field(default_factory=dict)
    by_subtype: Dict[str, int] = Field(default_factory=dict)
    by_action: Dict[str, int] = Field(default_factory=dict)
