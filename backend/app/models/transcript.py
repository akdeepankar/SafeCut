from datetime import datetime, timezone
from enum import Enum
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field, ConfigDict, model_validator


class TranscriptionStatus(str, Enum):
    """Status of video transcription."""
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    TRANSCRIBED = "transcribed"
    FAILED = "failed"


class TranscriptionMethod(str, Enum):
    """Method used to produce the transcript."""
    CAPTIONS = "captions"
    SPEECH_TO_TEXT = "speech_to_text"


class TranscriptWord(BaseModel):
    """Word-level alignment timestamp in milliseconds."""
    text: str = Field(..., description="The individual word token.")
    start_ms: int = Field(..., ge=0, description="Start offset in milliseconds.")
    end_ms: int = Field(..., ge=0, description="End offset in milliseconds.")
    confidence: Optional[float] = Field(None, ge=0.0, le=1.0, description="Confidence score if available.")

    @model_validator(mode="before")
    @classmethod
    def _handle_word_alias(cls, data: Any) -> Any:
        if isinstance(data, dict):
            if "word" in data and "text" not in data:
                data["text"] = data["word"]
        return data

    model_config = ConfigDict(
        populate_by_name=True,
        json_schema_extra={
            "example": {
                "text": "Where",
                "start_ms": 0,
                "end_ms": 400,
                "confidence": 0.98,
            }
        }
    )


class TranscriptSegment(BaseModel):
    """A continuous phrase/sentence segment with millisecond timestamps."""
    segment_id: str = Field(..., description="Unique identifier for the segment (e.g. seg_001).")
    start_ms: int = Field(..., ge=0, description="Segment start timestamp in milliseconds.")
    end_ms: int = Field(..., ge=0, description="Segment end timestamp in milliseconds.")
    text: str = Field(..., description="Full text content of the segment.")
    words: List[TranscriptWord] = Field(default_factory=list, description="Word-level timestamps if available.")
    speaker: Optional[str] = Field(None, description="Speaker identifier if diarization was performed.")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "segment_id": "seg_001",
                "start_ms": 0,
                "end_ms": 4200,
                "text": "Where are you going?",
                "words": [
                    {"text": "Where", "start_ms": 0, "end_ms": 400},
                    {"text": "are", "start_ms": 410, "end_ms": 600},
                    {"text": "you", "start_ms": 610, "end_ms": 800},
                    {"text": "going?", "start_ms": 810, "end_ms": 1200},
                ],
                "speaker": "Speaker 1",
            }
        }
    )


class TranscriptResponse(BaseModel):
    """Response returned when fetching full normalized transcript."""
    video_id: str
    status: str = TranscriptionStatus.TRANSCRIBED.value
    language: str
    method: str
    segments: List[TranscriptSegment]

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "video_id": "vid_8c7b5c34149d",
                "status": "transcribed",
                "language": "en",
                "method": "captions",
                "segments": [
                    {
                        "segment_id": "seg_001",
                        "start_ms": 0,
                        "end_ms": 4200,
                        "text": "Where are you going?",
                        "words": [],
                    }
                ],
            }
        }
    )


class Transcript(BaseModel):
    """Normalized SafeCut transcript entity stored in repository."""
    video_id: str = Field(..., description="SafeCut internal video identifier.")
    status: TranscriptionStatus = Field(
        default=TranscriptionStatus.TRANSCRIBED,
        description="Transcription processing status."
    )
    language: str = Field(..., description="Detected or declared language code (e.g., 'en').")
    method: TranscriptionMethod = Field(
        ...,
        description="Source method used: 'captions' or 'speech_to_text'."
    )
    segments: List[TranscriptSegment] = Field(
        default_factory=list,
        description="Chronologically ordered transcript segments."
    )
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    raw_metadata: Dict[str, Any] = Field(default_factory=dict)

    def to_response(self) -> TranscriptResponse:
        return TranscriptResponse(
            video_id=self.video_id,
            status=self.status.value if hasattr(self.status, "value") else str(self.status),
            language=self.language,
            method=self.method.value if hasattr(self.method, "value") else str(self.method),
            segments=self.segments,
        )

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "video_id": "vid_8c7b5c34149d",
                "status": "transcribed",
                "language": "en",
                "method": "captions",
                "segments": [
                    {
                        "segment_id": "seg_001",
                        "start_ms": 0,
                        "end_ms": 4200,
                        "text": "Where are you going?",
                        "words": [
                            {"text": "Where", "start_ms": 0, "end_ms": 400}
                        ],
                    }
                ],
            }
        }
    )


class TranscribeResponse(BaseModel):
    """Response returned upon completion of transcription action."""
    video_id: str = Field(..., description="SafeCut internal video identifier.")
    status: str = Field(default=TranscriptionStatus.TRANSCRIBED.value, description="Status of transcription.")
    language: str = Field(..., description="Detected language code.")
    method: str = Field(..., description="'captions' or 'speech_to_text'")
    segment_count: int = Field(..., ge=0, description="Total number of transcript segments.")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "video_id": "vid_8c7b5c34149d",
                "status": "transcribed",
                "language": "en",
                "method": "captions",
                "segment_count": 42,
            }
        }
    )


# Backwards compatibility aliases
TranscriptResult = Transcript
WordTimestamp = TranscriptWord
