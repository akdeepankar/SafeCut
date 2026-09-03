from enum import Enum


class VideoStatus(str, Enum):
    """Lifecycle status of video processing in SafeCut."""
    IMPORTED = "imported"
    DOWNLOADING = "downloading"
    TRANSCRIBING = "transcribing"
    TRANSCRIBED = "transcribed"
    ANALYZING = "analyzing"
    SCENES_ANALYZED = "scenes_analyzed"
    CONTENT_ANALYZED = "content_analyzed"
    NARRATIVE_ANALYZED = "narrative_analyzed"
    ADAPTATIONS_PLANNED = "adaptations_planned"
    ADAPTING = "adapting"
    RENDERING = "rendering"
    COMPLETED = "completed"
    FAILED = "failed"


class AdaptationStrategy(str, Enum):
    """Supported presentation adaptation strategies for sensitive content."""
    DIALOGUE_REPLACEMENT = "DIALOGUE_REPLACEMENT"
    VISUAL_REPLACEMENT = "VISUAL_REPLACEMENT"
    IMPLIED_ACTION = "IMPLIED_ACTION"
    TRIM = "TRIM"
    AUDIO_MUTE = "AUDIO_MUTE"
    AUDIO_BLEEP = "AUDIO_BLEEP"
    CUTAWAY = "CUTAWAY"
    HUMAN_REVIEW = "HUMAN_REVIEW"


class TimingFit(str, Enum):
    """Estimated spoken duration fit for replacement dialogue against original interval."""
    GOOD = "GOOD"
    ACCEPTABLE = "ACCEPTABLE"
    POOR = "POOR"


class VoiceMatchQuality(str, Enum):
    """Quality signal for speaker reference voice matching."""
    GOOD = "GOOD"
    ACCEPTABLE = "ACCEPTABLE"
    POOR = "POOR"
    UNAVAILABLE = "UNAVAILABLE"


class VoiceMatchConfidence(str, Enum):
    """Confidence level of speaker identity resolution."""
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    NONE = "NONE"


class AdaptationRisk(str, Enum):
    """Risk rating of the adaptation altering the narrative intent or continuity."""
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class VisualExecutionMode(str, Enum):
    """Execution mode recommendation for visual adaptation specifications."""
    GENERATION_REQUIRED = "GENERATION_REQUIRED"
    EDIT_ONLY = "EDIT_ONLY"
    HUMAN_REVIEW = "HUMAN_REVIEW"


class VisualSpecStatus(str, Enum):
    """Lifecycle status for a visual generation / editing specification."""
    READY_FOR_GENERATION = "READY_FOR_GENERATION"
    INCOMPLETE = "INCOMPLETE"
    INVALID = "INVALID"
    FAILED = "FAILED"


class DialogueRewriteScope(str, Enum):
    """Scope of dialogue rewriting for language adaptations."""
    TOKEN = "TOKEN"
    PHRASE = "PHRASE"
    SENTENCE = "SENTENCE"


class AdaptationPlanStatus(str, Enum):
    """Status lifecycle for an adaptation plan."""
    ACTIVE = "ACTIVE"
    SUPERSEDED = "SUPERSEDED"
    EXECUTED = "EXECUTED"
    FAILED = "FAILED"


class ExecutionStatus(str, Enum):
    """Lifecycle status for an adaptation execution."""
    PENDING = "PENDING"
    GENERATING = "GENERATING"
    TIMING = "TIMING"
    BLENDING = "BLENDING"
    VALIDATING = "VALIDATING"
    COMPLETED = "COMPLETED"
    HUMAN_REVIEW = "HUMAN_REVIEW"
    FAILED = "FAILED"


class VideoSource(str, Enum):
    """Source platform of the video."""
    YOUTUBE = "youtube"
    DIRECT_UPLOAD = "direct_upload"
    VIMEO = "vimeo"


class ContentCategory(str, Enum):
    """Top-level content moderation and sensitivity categories."""
    INTIMACY = "intimacy"
    SEXUAL_CONTENT = "sexual_content"
    GRAPHIC_VIOLENCE = "graphic_violence"
    GENERAL_VIOLENCE = "general_violence"
    LANGUAGE = "language"
    SUBSTANCE_USE = "substance_use"
    DISTURBING_IMAGERY = "disturbing_imagery"
    CULTURAL_SENSITIVITY = "cultural_sensitivity"


class SensitiveCategory(str, Enum):
    """Agentic Video Understanding primary sensitivity categories."""
    INTIMACY = "INTIMACY"
    SEXUAL_CONTENT = "SEXUAL_CONTENT"
    VIOLENCE = "VIOLENCE"
    GORE = "GORE"
    PROFANITY = "PROFANITY"
    DRUGS = "DRUGS"
    ALCOHOL = "ALCOHOL"
    CULTURAL_SENSITIVITY = "CULTURAL_SENSITIVITY"
    RELIGIOUS_SENSITIVITY = "RELIGIOUS_SENSITIVITY"
    OTHER = "OTHER"


class LanguageSubtype(str, Enum):
    """Subtypes under the 'language' content category."""
    PROFANITY = "profanity"
    ABUSIVE_LANGUAGE = "abusive_language"
    SEXUAL_LANGUAGE = "sexual_language"
    SLUR_OR_HATE_LANGUAGE = "slur_or_hate_language"
    EXPLICIT_DIALOGUE = "explicit_dialogue"


class ContentSeverity(str, Enum):
    """Objective severity rating of the detected content."""
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class PolicyAction(str, Enum):
    """Policy action mandated by an audience profile."""
    ALLOW = "ALLOW"
    FLAG = "FLAG"
    ADAPT = "ADAPT"
    HUMAN_REVIEW = "HUMAN_REVIEW"


class AdaptationFreedom(str, Enum):
    """Degrees of narrative freedom available when adapting a scene or detection."""
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class AudienceProfileType(str, Enum):
    """Standard built-in audience profile identifiers."""
    FAMILY = "FAMILY"
    KIDS = "KIDS"
    TEEN = "TEEN"
    AIRLINE = "AIRLINE"
    SCHOOL = "SCHOOL"
    CUSTOM = "CUSTOM"


class SafetyCategory(str, Enum):
    """Legacy/compatibility content safety categories."""
    VIOLENCE = "violence"
    PROFANITY = "profanity"
    SEXUAL_CONTENT = "sexual_content"
    DISTURBING_IMAGERY = "disturbing_imagery"
    SUBSTANCE_USE = "substance_use"
    HATE_SPEECH = "hate_speech"


class AdaptationAction(str, Enum):
    """Action to take on a flagged segment during adaptation."""
    MUTE = "mute"
    BLEEP = "bleep"
    BLUR = "blur"
    PIXELATE = "pixelate"
    CUT_SEGMENT = "cut_segment"
    BLACKOUT = "blackout"
    SUBSTITUTE_AUDIO = "substitute_audio"


class TargetRating(str, Enum):
    """Target audience rating for adaptation policy."""
    ALL_AGES = "all_ages"
    FAMILY = "family"
    TEEN = "teen"
    MATURE = "mature"
    CUSTOM = "custom"


class AdaptationRenderStatus(str, Enum):
    """Lifecycle status of a full-length adapted render."""
    PENDING = "PENDING"
    RENDERING = "RENDERING"
    VALIDATING = "VALIDATING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class ActionPointState(str, Enum):
    """Observation classification state for visual interval refinement."""
    BEFORE_ACTION = "BEFORE_ACTION"
    APPROACH = "APPROACH"
    ACTION_ACTIVE = "ACTION_ACTIVE"
    ACTION_ENDING = "ACTION_ENDING"
    AFTER_ACTION = "AFTER_ACTION"
    UNCERTAIN = "UNCERTAIN"


class IntervalRefinementConfidence(str, Enum):
    """Confidence level of refined visual action interval."""
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class VisualExecutionStatus(str, Enum):
    """Lifecycle status of visual adaptation execution."""
    PENDING = "PENDING"
    PREPARING = "PREPARING"
    GENERATING = "GENERATING"
    WAITING_FOR_PROVIDER = "WAITING_FOR_PROVIDER"
    VALIDATING = "VALIDATING"
    COMPLETED = "COMPLETED"
    HUMAN_REVIEW = "HUMAN_REVIEW"
    FAILED = "FAILED"


class VisualRenderStatus(str, Enum):
    """Lifecycle status of a full-length visual adaptation render."""
    PENDING = "PENDING"
    RENDERING = "RENDERING"
    VALIDATING = "VALIDATING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    HUMAN_REVIEW = "HUMAN_REVIEW"


class HumanReviewAction(str, Enum):
    """Actions available for human review of an adaptation execution."""
    APPROVE = "APPROVE"
    REJECT = "REJECT"


class HumanReviewStatus(str, Enum):
    """Decision state of human review for an adaptation execution."""
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class JobStatus(str, Enum):
    """Lifecycle status of a SafeCut orchestrated pipeline job."""
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    WAITING_FOR_REVIEW = "WAITING_FOR_REVIEW"
    RENDERING = "RENDERING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    ADAPTATION_UPDATING = "ADAPTATION_UPDATING"
    RENDERING_UPDATE = "RENDERING_UPDATE"


class PipelineStage(str, Enum):
    """Explicit pipeline execution stages in SafeCutJobOrchestrator."""
    IMPORT = "IMPORT"
    SOURCE_MEDIA = "SOURCE_MEDIA"
    POLICY_RESEARCH = "POLICY_RESEARCH"
    VIDEO_UNDERSTANDING = "VIDEO_UNDERSTANDING"
    TRANSCRIPTION = "TRANSCRIPTION"  # Legacy compatibility
    SCENE_ANALYSIS = "SCENE_ANALYSIS"  # Legacy compatibility
    INDEXING = "INDEXING"  # Legacy compatibility
    CONTENT_DETECTION = "CONTENT_DETECTION"  # Legacy compatibility
    NARRATIVE_ANALYSIS = "NARRATIVE_ANALYSIS"  # Legacy compatibility
    ADAPTATION_PLANNING = "ADAPTATION_PLANNING"
    REVIEW = "REVIEW"
    ADAPTATION_EXECUTION = "ADAPTATION_EXECUTION"
    VALIDATION = "VALIDATION"
    FINAL_RENDER = "FINAL_RENDER"


class StageStatus(str, Enum):
    """Status of an individual pipeline stage."""
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"
    WAITING_FOR_REVIEW = "WAITING_FOR_REVIEW"


class JobEventType(str, Enum):
    """Event types emitted during job execution."""
    JOB_CREATED = "JOB_CREATED"
    JOB_STARTED = "JOB_STARTED"
    JOB_COMPLETED = "JOB_COMPLETED"
    JOB_FAILED = "JOB_FAILED"
    JOB_CANCELLED = "JOB_CANCELLED"
    JOB_PAUSED = "JOB_PAUSED"
    JOB_RESUMED = "JOB_RESUMED"
    STAGE_STARTED = "STAGE_STARTED"
    STAGE_PROGRESS = "STAGE_PROGRESS"
    STAGE_COMPLETED = "STAGE_COMPLETED"
    STAGE_FAILED = "STAGE_FAILED"
    POLICY_RESEARCH_STARTED = "POLICY_RESEARCH_STARTED"
    POLICY_RESEARCH_COMPLETED = "POLICY_RESEARCH_COMPLETED"
    VIDEO_READY = "VIDEO_READY"
    VIDEO_UNDERSTANDING_STARTED = "VIDEO_UNDERSTANDING_STARTED"
    VIDEO_UNDERSTANDING_COMPLETED = "VIDEO_UNDERSTANDING_COMPLETED"
    VIDEO_UNDERSTANDING_RETRYING = "VIDEO_UNDERSTANDING_RETRYING"
    DETECTION_FOUND = "DETECTION_FOUND"
    DETECTION_CREATED = "DETECTION_CREATED"
    DETECTION_DISCOVERED = "DETECTION_DISCOVERED"
    DETECTION_UPDATED = "DETECTION_UPDATED"
    DETECTION_REFINEMENT_STARTED = "DETECTION_REFINEMENT_STARTED"
    DETECTION_REFINED = "DETECTION_REFINED"
    SCENE_ANALYZED = "SCENE_ANALYZED"
    NARRATIVE_ANALYSIS_CREATED = "NARRATIVE_ANALYSIS_CREATED"
    ADAPTATION_PLANNING_STARTED = "ADAPTATION_PLANNING_STARTED"
    ADAPTATION_PLAN_CREATED = "ADAPTATION_PLAN_CREATED"
    ADAPTATION_PLAN_READY = "ADAPTATION_PLAN_READY"
    PLAN_GENERATED = "PLAN_GENERATED"
    GENERATION_STARTED = "GENERATION_STARTED"
    GENERATION_COMPLETED = "GENERATION_COMPLETED"
    ADAPTATION_EXECUTION_STARTED = "ADAPTATION_EXECUTION_STARTED"
    ADAPTATION_EXECUTION_PROGRESS = "ADAPTATION_EXECUTION_PROGRESS"
    ADAPTATION_EXECUTION_COMPLETED = "ADAPTATION_EXECUTION_COMPLETED"
    ADAPTATION_EXECUTION_FAILED = "ADAPTATION_EXECUTION_FAILED"
    GENERATION_ATTEMPT_STARTED = "GENERATION_ATTEMPT_STARTED"
    GENERATION_ATTEMPT_COMPLETED = "GENERATION_ATTEMPT_COMPLETED"
    VALIDATION_STARTED = "VALIDATION_STARTED"
    VALIDATION_COMPLETED = "VALIDATION_COMPLETED"
    VALIDATION_FAILED = "VALIDATION_FAILED"
    HUMAN_REVIEW_REQUIRED = "HUMAN_REVIEW_REQUIRED"
    HUMAN_REVIEW_RESOLVED = "HUMAN_REVIEW_RESOLVED"
    RENDER_STARTED = "RENDER_STARTED"
    RENDER_PROGRESS = "RENDER_PROGRESS"
    RENDER_COMPLETED = "RENDER_COMPLETED"
    TIMELINE_UPDATED = "TIMELINE_UPDATED"
    MANUAL_DETECTION_CREATED = "MANUAL_DETECTION_CREATED"
    MANUAL_DETECTION_UPDATED = "MANUAL_DETECTION_UPDATED"
    MANUAL_DETECTION_DELETED = "MANUAL_DETECTION_DELETED"
    LOG_MESSAGE = "LOG_MESSAGE"
    ADAPTATION_REGENERATION_STARTED = "ADAPTATION_REGENERATION_STARTED"
    ADAPTATION_REGENERATION_PROGRESS = "ADAPTATION_REGENERATION_PROGRESS"
    ADAPTATION_REGENERATION_COMPLETED = "ADAPTATION_REGENERATION_COMPLETED"
    TRIM_UPDATED = "TRIM_UPDATED"
    TIMELINE_MAPPING_UPDATED = "TIMELINE_MAPPING_UPDATED"
    RERENDER_STARTED = "RERENDER_STARTED"
    RERENDER_PROGRESS = "RERENDER_PROGRESS"
    RERENDER_COMPLETED = "RERENDER_COMPLETED"
    HEARTBEAT = "HEARTBEAT"


class TimelineItemType(str, Enum):
    """Type of timeline annotation."""
    DETECTION = "DETECTION"
    ADAPTATION = "ADAPTATION"
    MANUAL = "MANUAL"
    REVIEW = "REVIEW"
    COMPLETED_ADAPTATION = "COMPLETED_ADAPTATION"


class TimelineItemStatus(str, Enum):
    """Semantic status of timeline item for UI styling."""
    DETECTED = "DETECTED"
    PLANNED = "PLANNED"
    GENERATING = "GENERATING"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class ReviewActionType(str, Enum):
    """Supported review actions on review items."""
    APPROVE = "APPROVE"
    REJECT = "REJECT"
    KEEP_ORIGINAL = "KEEP_ORIGINAL"
    REGENERATE = "REGENERATE"
    EDIT_INSTRUCTION = "EDIT_INSTRUCTION"


class ReviewItemStatus(str, Enum):
    """Lifecycle status of a human review queue item."""
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    RESOLVED = "RESOLVED"






