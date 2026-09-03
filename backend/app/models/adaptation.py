import uuid
from datetime import datetime, timezone
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field, ConfigDict, field_validator
from app.models.enums import (
    ContentCategory,
    SensitiveCategory,
    AdaptationStrategy,
    TimingFit,
    AdaptationRisk,
    DialogueRewriteScope,
    AdaptationPlanStatus,
)


class AdaptationPlan(BaseModel):
    """
    Plan describing HOW sensitive content will be adapted to meet audience safety policy
    while strictly preserving narrative requirements identified by NarrativeUnderstandingAgent.
    """
    plan_id: str = Field(
        default_factory=lambda: f"plan_{uuid.uuid4().hex[:12]}",
        description="Unique identifier for this adaptation plan.",
    )
    video_id: str = Field(..., description="SafeCut internal video identifier.")
    scene_id: str = Field(..., description="Scene containing the sensitive event.")
    detection_id: str = Field(..., description="ContentDetection ID that triggered this adaptation.")
    audience_profile_id: str = Field(
        default="FAMILY",
        description="Target audience profile identifier (e.g. FAMILY, KIDS, AIRLINE).",
    )
    status: AdaptationPlanStatus = Field(
        default=AdaptationPlanStatus.ACTIVE,
        description="Lifecycle status of the plan (ACTIVE, SUPERSEDED, EXECUTED, FAILED).",
    )
    version: int = Field(
        default=1,
        ge=1,
        description="Version sequence number for this detection adaptation.",
    )
    supersedes_plan_id: Optional[str] = Field(
        None,
        description="Plan ID of the previous version superseded by this plan.",
    )
    superseded_by_plan_id: Optional[str] = Field(
        None,
        description="Plan ID of the newer version that supersedes this plan.",
    )
    narrative_analysis_id: Optional[str] = Field(
        None, description="NarrativeAnalysis ID providing the narrative invariance requirements."
    )

    category: ContentCategory = Field(
        ..., description="Detected content category (e.g. language, intimacy, graphic_violence)."
    )

    @field_validator("category", mode="before")
    @classmethod
    def _validate_category(cls, v: Any) -> ContentCategory:
        if isinstance(v, ContentCategory):
            return v
        val = (v.value if hasattr(v, "value") else str(v)).strip().upper()
        mapping = {
            "INTIMACY": ContentCategory.INTIMACY,
            "SEXUAL_CONTENT": ContentCategory.SEXUAL_CONTENT,
            "GRAPHIC_VIOLENCE": ContentCategory.GRAPHIC_VIOLENCE,
            "GORE": ContentCategory.GRAPHIC_VIOLENCE,
            "VIOLENCE": ContentCategory.GENERAL_VIOLENCE,
            "GENERAL_VIOLENCE": ContentCategory.GENERAL_VIOLENCE,
            "LANGUAGE": ContentCategory.LANGUAGE,
            "PROFANITY": ContentCategory.LANGUAGE,
            "SUBSTANCE_USE": ContentCategory.SUBSTANCE_USE,
            "DRUGS": ContentCategory.SUBSTANCE_USE,
            "ALCOHOL": ContentCategory.SUBSTANCE_USE,
            "DISTURBING_IMAGERY": ContentCategory.DISTURBING_IMAGERY,
            "CULTURAL_SENSITIVITY": ContentCategory.CULTURAL_SENSITIVITY,
            "RELIGIOUS_SENSITIVITY": ContentCategory.CULTURAL_SENSITIVITY,
            "OTHER": ContentCategory.DISTURBING_IMAGERY,
        }
        if val in mapping:
            return mapping[val]
        try:
            return ContentCategory(val.lower())
        except ValueError:
            return ContentCategory.DISTURBING_IMAGERY
    subtype: Optional[str] = Field(
        None, description="Detected subtype (e.g. profanity, romantic_kiss, stabbing)."
    )
    strategy: AdaptationStrategy = Field(
        ..., description="Chosen adaptation strategy (e.g. DIALOGUE_REPLACEMENT, VISUAL_REPLACEMENT, IMPLIED_ACTION, HUMAN_REVIEW)."
    )

    # Core detection timestamps
    original_start_ms: int = Field(..., ge=0, description="Start timestamp of sensitive event in milliseconds.")
    original_end_ms: int = Field(..., ge=0, description="End timestamp of sensitive event in milliseconds.")
    original_duration_ms: int = Field(..., ge=0, description="Duration of sensitive event in milliseconds.")
    detection_start_ms: Optional[int] = Field(
        None, ge=0, description="Exact start of sensitive detection."
    )
    detection_end_ms: Optional[int] = Field(
        None, ge=0, description="Exact end of sensitive detection."
    )
    refined_start_ms: Optional[int] = Field(
        None, ge=0, description="Refined start timestamp after visual interval refinement."
    )
    refined_end_ms: Optional[int] = Field(
        None, ge=0, description="Refined end timestamp after visual interval refinement."
    )
    refined_duration_ms: Optional[int] = Field(
        None, ge=0, description="Refined duration in ms after visual interval refinement."
    )

    # Legacy content / description
    original_content: str = Field(..., description="Verbatim dialogue or description of sensitive original content.")
    replacement_content: Optional[str] = Field(
        None, description="Replacement dialogue string or direct text substitution."
    )
    replacement_description: Optional[str] = Field(
        None, description="Detailed visual or staging description of the replacement action."
    )

    # Rich dialogue adaptation fields (for DIALOGUE_REPLACEMENT)
    dialogue_rewrite_scope: Optional[DialogueRewriteScope] = Field(
        None, description="Scope of dialogue adaptation (TOKEN, PHRASE, SENTENCE)."
    )
    sentence_context_before: Optional[str] = Field(
        None, description="Transcript words preceding the target within the sentence/phrase."
    )
    original_target_text: Optional[str] = Field(
        None, description="The original sensitive word(s) or phrase being replaced."
    )
    sentence_context_after: Optional[str] = Field(
        None, description="Transcript words succeeding the target within the sentence/phrase."
    )
    full_original_sentence: Optional[str] = Field(
        None, description="Full original sentence or phrase containing the sensitive content."
    )
    replacement_target_text: Optional[str] = Field(
        None, description="The replacement word(s) or substituted phrase segment."
    )
    full_adapted_sentence: Optional[str] = Field(
        None, description="Complete reconstructed adapted sentence validated in context."
    )

    # Execution audio timing (distinguishes detection interval from rewritten audio window)
    planned_audio_start_ms: Optional[int] = Field(
        None, ge=0, description="Expanded start timestamp for audio replacement/generation."
    )
    planned_audio_end_ms: Optional[int] = Field(
        None, ge=0, description="Expanded end timestamp for audio replacement/generation."
    )
    original_spoken_text: Optional[str] = Field(
        None, description="The exact spoken text in the planned audio window."
    )
    adapted_spoken_text: Optional[str] = Field(
        None, description="The new spoken text to be synthesized or overlaid."
    )
    original_spoken_duration_ms: Optional[int] = Field(
        None, description="Duration in ms of the original spoken audio window."
    )
    estimated_adapted_duration_ms: Optional[int] = Field(
        None, description="Estimated duration in ms to speak the adapted text."
    )

    # Narrative & Emotional Preservation
    narrative_goal: Optional[str] = Field(
        None, description="The key narrative message or story outcome that must remain true."
    )
    emotional_goal: Optional[str] = Field(
        None, description="The intended emotional experience or stakes of the adapted moment."
    )
    preserved_narrative_elements: List[str] = Field(
        default_factory=list,
        description="Explicit narrative and emotional requirements preserved by this adaptation.",
    )
    emotional_preservation: Optional[str] = Field(
        None, description="Level or description of emotional preservation (e.g. high, medium)."
    )
    reason: Optional[str] = Field(
        None, description="Rationale for the chosen adaptation scope and replacement wording."
    )

    # Timing assessment for spoken audio/dialogue
    estimated_replacement_duration_ms: Optional[int] = Field(
        None, description="Estimated duration in milliseconds to speak the replacement text."
    )
    timing_fit: Optional[TimingFit] = Field(
        None, description="Assessment of how well replacement dialogue fits the original timing window (GOOD, ACCEPTABLE, POOR)."
    )

    # Continuity & Generation specifications
    safe_start_frame_timestamp: Optional[int] = Field(
        None, description="Safe timestamp (ms) before sensitive action to condition video generation on."
    )
    safe_end_context_timestamp: Optional[int] = Field(
        None, description="Safe timestamp (ms) after sensitive action for context continuity."
    )
    generation_required: bool = Field(
        default=False, description="Whether Veo generative video synthesis is required."
    )
    generation_prompt_seed: Optional[str] = Field(
        None, description="Conditioning prompt seed for generative video models (Veo)."
    )
    character_requirements: List[str] = Field(
        default_factory=list, description="Character appearance, wardrobe, and identity constraints."
    )
    camera_requirements: List[str] = Field(
        default_factory=list, description="Camera angle, movement, focal length, and shot framing constraints."
    )
    environment_requirements: List[str] = Field(
        default_factory=list, description="Lighting, set, location, and atmosphere constraints."
    )
    visual_continuity_requirements: List[str] = Field(
        default_factory=list,
        description="Visual constraints (characters, clothing, location, lighting, camera angle) to preserve.",
    )
    audio_requirements: List[str] = Field(
        default_factory=list,
        description="Audio constraints (speaker emotion, vocal pitch/intensity, background ambience).",
    )
    generation_requirements: List[str] = Field(
        default_factory=list,
        description="Prompt directives for future AI video/audio generation models.",
    )

    adaptation_risk: AdaptationRisk = Field(
        default=AdaptationRisk.LOW,
        description="Narrative risk assessment (LOW, MEDIUM, HIGH).",
    )
    confidence: float = Field(
        default=1.0, ge=0.0, le=1.0, description="Confidence score in the adaptation plan quality."
    )
    requires_human_review: bool = Field(
        default=False,
        description="Flag indicating if editorial human signoff is required before execution.",
    )

    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp when plan was created.",
    )
    model_metadata: Dict[str, Any] = Field(
        default_factory=dict,
        description="Metadata concerning the Gemini model / prompt execution.",
    )

    model_config = ConfigDict(
        populate_by_name=True,
        json_schema_extra={
            "example": {
                "plan_id": "plan_83ff03168363",
                "video_id": "vid_83ff03168363",
                "scene_id": "scene_001",
                "detection_id": "det_001",
                "narrative_analysis_id": "nar_001",
                "category": "language",
                "subtype": "profanity",
                "strategy": "DIALOGUE_REPLACEMENT",
                "original_start_ms": 5420,
                "original_end_ms": 6210,
                "original_duration_ms": 790,
                "original_content": "shut the [profanity] up",
                "replacement_content": "just shut up",
                "replacement_description": None,
                "preserved_narrative_elements": [
                    "SpongeBob remains angry.",
                    "SpongeBob aggressively demands Patrick stop talking.",
                    "The hostility between the characters remains.",
                ],
                "estimated_replacement_duration_ms": 720,
                "timing_fit": "GOOD",
                "visual_continuity_requirements": [],
                "audio_requirements": [
                    "Preserve SpongeBob's angry tone.",
                    "Match the intensity of the original delivery.",
                ],
                "generation_requirements": [],
                "adaptation_risk": "LOW",
                "confidence": 0.96,
                "requires_human_review": False,
            }
        },
    )


class PlanAdaptationsRequest(BaseModel):
    """Request payload for triggering the AdaptationPlannerAgent."""
    audience_profile_id: str = Field(
        default="FAMILY",
        description="Audience profile ID defining target moderation thresholds (e.g. FAMILY, KIDS, AIRLINE).",
    )


class PlanAdaptationsResponse(BaseModel):
    """Response payload returned after adaptation planning completes."""
    video_id: str = Field(..., description="SafeCut internal video identifier.")
    status: str = Field(default="adaptations_planned", description="Processing status.")
    detections_processed: int = Field(..., ge=0, description="Total sensitive detections evaluated.")
    plans_created: int = Field(..., ge=0, description="Total AdaptationPlans successfully created.")


class AdaptationPlansListResponse(BaseModel):
    """Response payload for listing adaptation plans."""
    video_id: str = Field(..., description="SafeCut internal video identifier.")
    plan_count: int = Field(..., ge=0, description="Total adaptation plans returned.")
    plans: List[AdaptationPlan] = Field(default_factory=list, description="List of adaptation plans.")


class AdaptationPlanSummaryResponse(BaseModel):
    """Aggregated metrics across adaptation plans."""
    video_id: str = Field(..., description="Internal SafeCut video identifier.")
    total: int = Field(default=0, description="Total number of adaptation plans.")
    by_strategy: Dict[str, int] = Field(
        default_factory=dict, description="Count of plans grouped by strategy."
    )
    by_risk: Dict[str, int] = Field(
        default_factory=dict, description="Count of plans grouped by adaptation risk."
    )


class EditDecision(BaseModel):
    """Legacy model for fine-grained edit decisions."""
    decision_id: str = Field(default_factory=lambda: f"ed_{uuid.uuid4().hex[:8]}")
    timestamp_start_ms: int
    timestamp_end_ms: int
    category: Optional[str] = None
    action: Optional[str] = None
    reason: Optional[str] = None
    confidence: float = 1.0


class AdaptationRule(BaseModel):
    """Legacy model for audience adaptation rules."""
    category: str
    action: str
    threshold: float = 0.5
