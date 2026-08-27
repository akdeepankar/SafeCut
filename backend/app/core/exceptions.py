from typing import Optional, List, Dict, Any

class SafeCutException(Exception):
    """Base exception for all SafeCut application errors."""
    def __init__(self, message: str, status_code: int = 500, details: dict = None):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.details = details or {}


class InvalidURLError(SafeCutException):
    """Raised when an invalid or unsupported video URL is supplied."""
    def __init__(self, message: str = "Invalid or unsupported video URL provided.", details: dict = None):
        super().__init__(message=message, status_code=400, details=details)


class VideoExtractionError(SafeCutException):
    """Raised when video metadata extraction from source fails."""
    def __init__(self, message: str = "Failed to extract video information from source.", details: dict = None):
        super().__init__(message=message, status_code=422, details=details)


class VideoNotFoundError(SafeCutException):
    """Raised when a video record is not found in the repository."""
    def __init__(self, video_id: str):
        super().__init__(
            message=f"Video with ID '{video_id}' not found.",
            status_code=404,
            details={"video_id": video_id},
        )


class JobNotFoundError(SafeCutException):
    """Raised when a job is not found in the repository."""
    def __init__(self, job_id: str):
        super().__init__(
            message=f"Job with ID '{job_id}' not found.",
            status_code=404,
            details={"job_id": job_id},
        )


class TranscriptNotFoundError(SafeCutException):
    """Raised when a transcript is requested for a video that has not been transcribed."""
    def __init__(self, video_id: str):
        super().__init__(
            message=f"Transcript for video ID '{video_id}' not found.",
            status_code=404,
            details={"video_id": video_id},
        )


class TranscriptionRequiredError(SafeCutException):
    """Raised when scene analysis is attempted on a video before transcription is complete."""
    def __init__(self, video_id: str):
        super().__init__(
            message=f"Video '{video_id}' must be transcribed before scene analysis can be performed.",
            status_code=400,
            details={"video_id": video_id},
        )


class CaptionUnavailableError(SafeCutException):
    """Raised when caption tracks are absent, empty, return 404/410, or have unsupported format."""
    def __init__(self, message: str = "Caption track is unavailable for this video.", details: dict = None):
        super().__init__(
            message=message,
            status_code=404,
            details=details or {},
        )


class CaptionTransientNetworkError(SafeCutException):
    """Raised when caption track fetch encounters transient upstream network failures after retries."""
    def __init__(self, message: str = "Transient network error while fetching caption track.", details: dict = None):
        super().__init__(
            message=message,
            status_code=503,
            details=details or {},
        )


class TranscriptionError(SafeCutException):
    """Raised when transcription cannot be completed or yields empty output."""
    def __init__(self, message: str, details: dict = None):
        super().__init__(
            message=message,
            status_code=422,
            details=details or {},
        )


class AudioTranscriptionError(TranscriptionError):
    """Raised when audio extraction or speech-to-text fallback transcription fails."""
    def __init__(self, message: str = "Audio transcription failed.", details: dict = None):
        super().__init__(
            message=message,
            details=details or {},
        )


class AudioExtractionError(SafeCutException):
    """Raised when audio download or audio conversion fails."""
    def __init__(self, message: str, details: dict = None):
        super().__init__(
            message=message,
            status_code=500,
            details=details or {},
        )


class AudioReplacementError(SafeCutException):
    """Raised when replacement audio blending or replacement interval validation fails."""
    def __init__(self, message: str, details: dict = None):
        super().__init__(
            message=message,
            status_code=500,
            details=details or {},
        )


class SceneAnalysisError(SafeCutException):
    """Raised when scene analysis fails or yields no scenes."""
    def __init__(self, message: str, details: dict = None):
        super().__init__(
            message=message,
            status_code=422,
            details=details or {},
        )


class ScenesNotFoundError(SafeCutException):
    """Raised when scenes are requested for a video that has not been analyzed."""
    def __init__(self, video_id: str):
        super().__init__(
            message=f"No structured scenes found for video ID '{video_id}'.",
            status_code=404,
            details={"video_id": video_id},
        )


class SceneNotFoundError(SafeCutException):
    """Raised when a specific scene is not found in the repository or memory layer."""
    def __init__(self, video_id: str, scene_id: str):
        super().__init__(
            message=f"Scene '{scene_id}' not found for video ID '{video_id}'.",
            status_code=404,
            details={"video_id": video_id, "scene_id": scene_id},
        )


class AudienceProfileNotFoundError(SafeCutException):
    """Raised when an audience profile is not found."""
    def __init__(self, profile_id: str):
        super().__init__(
            message=f"Audience profile '{profile_id}' not found.",
            status_code=404,
            details={"profile_id": profile_id},
        )


class AudienceProfileConflictError(SafeCutException):
    """Raised when creating a profile with an ID that conflicts with a built-in profile."""
    def __init__(self, message: str, details: dict = None):
        super().__init__(
            message=message,
            status_code=409,
            details=details or {},
        )


class ContentDetectionError(SafeCutException):
    """Raised when ContentDetectionAgent encounters an unrecoverable analysis failure."""
    def __init__(self, message: str, details: dict = None):
        super().__init__(
            message=message,
            status_code=422,
            details=details or {},
        )


class DetectionsNotFoundError(SafeCutException):
    """Raised when detections are requested for a video that has not undergone content detection."""
    def __init__(self, video_id: str):
        super().__init__(
            message=f"No content detections found for video ID '{video_id}'.",
            status_code=404,
            details={"video_id": video_id},
        )


class NarrativeAnalysisError(SafeCutException):
    """Raised when NarrativeUnderstandingAgent encounters an unrecoverable failure."""
    def __init__(self, message: str, details: dict = None):
        super().__init__(
            message=message,
            status_code=422,
            details=details or {},
        )


class NarrativeAnalysesNotFoundError(SafeCutException):
    """Raised when narrative analyses are requested for a video that has not been analyzed."""
    def __init__(self, video_id: str):
        super().__init__(
            message=f"No narrative analyses found for video ID '{video_id}'.",
            status_code=404,
            details={"video_id": video_id},
        )


class AdaptationPlanningError(SafeCutException):
    """Raised when AdaptationPlannerAgent encounters an unrecoverable planning failure."""
    def __init__(self, message: str, details: dict = None):
        super().__init__(
            message=message,
            status_code=422,
            details=details or {},
        )


class AdaptationPlansNotFoundError(SafeCutException):
    """Raised when adaptation plans are requested for a video that has not been planned."""
    def __init__(self, video_id: str):
        super().__init__(
            message=f"No adaptation plans found for video ID '{video_id}'.",
            status_code=404,
            details={"video_id": video_id},
        )


class AdaptationPlanSupersededError(SafeCutException):
    """Raised when an attempt is made to execute or modify a superseded adaptation plan."""
    def __init__(self, plan_id: str, superseded_by_plan_id: Optional[str] = None):
        msg = (
            f"This adaptation plan has been superseded by {superseded_by_plan_id}."
            if superseded_by_plan_id
            else f"Adaptation plan '{plan_id}' has been superseded."
        )
        super().__init__(
            message=msg,
            status_code=409,
            details={
                "error": "AdaptationPlanSuperseded",
                "plan_id": plan_id,
                "superseded_by_plan_id": superseded_by_plan_id,
            },
        )


class VideoProcessingError(SafeCutException):
    """Raised when an error occurs during downstream video processing."""
    def __init__(self, message: str, details: dict = None):
        super().__init__(message=message, status_code=500, details=details)


class AdaptationPlanNotFoundError(SafeCutException):
    """Raised when an adaptation plan is not found."""
    def __init__(self, plan_id: str):
        super().__init__(
            message=f"Adaptation plan with ID '{plan_id}' not found.",
            status_code=404,
            details={"plan_id": plan_id},
        )


class UnsupportedAdaptationStrategyError(SafeCutException):
    """Raised when an adaptation strategy is not yet supported for automated execution."""
    def __init__(self, strategy: str, details: dict = None):
        d = {"error": "NOT_SUPPORTED_YET", "strategy": strategy}
        if details:
            d.update(details)
        super().__init__(
            message=f"Adaptation strategy '{strategy}' is not supported yet for media execution.",
            status_code=400,
            details=d,
        )


class AdaptationExecutionNotFoundError(SafeCutException):
    """Raised when an adaptation execution is not found."""
    def __init__(self, execution_id: str):
        super().__init__(
            message=f"Adaptation execution with ID '{execution_id}' not found.",
            status_code=404,
            details={"execution_id": execution_id},
        )


class AdaptationExecutionFailedError(SafeCutException):
    """Raised when execution of an adaptation plan encounters a critical failure."""
    def __init__(self, message: str, details: dict = None):
        super().__init__(
            message=message,
            status_code=500,
            details=details or {},
        )
