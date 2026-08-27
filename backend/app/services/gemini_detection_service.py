import os
import json
import asyncio
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field

from app.config.settings import settings
from app.core.exceptions import ContentDetectionError
from app.config.logging import get_logger

logger = get_logger(__name__)

DETECTION_SYSTEM_PROMPT = """You are SafeCut's Content Detection Agent.

Your responsibility is to identify specific portions of an already-understood video that may require action for a selected Audience Profile.

Analyze scenes neutrally, conservatively, and contextually.

Do not modify content.
Do not fabricate events.
Do not flag harmless content simply because it could theoretically belong to a sensitive category.
Differentiate ordinary affection from intimate behavior (e.g. do not classify ordinary hugs, handshakes, or family affection as inappropriate intimacy).
Differentiate general violence (e.g. non-graphic punches, scuffles, action fights) from graphic violence (e.g. gore, severe injuries, explicit graphic wounds).
Treat bad language as a dedicated category ('language') and distinguish:
  - profanity (mild, strong, repeated swear words)
  - abusive_language (aggressive insulting/verbally abusive dialogue)
  - sexual_language (explicit or sexual dialogue)
  - slur_or_hate_language (identity-targeted derogatory terms)
  - explicit_dialogue (inappropriate dialogue for audience without swear words)

For language detections, provide the exact 'target_phrase_or_text' so SafeCut can lock onto exact word-level millisecond timestamps.
For visual detections, provide the estimated start_ms and end_ms boundaries within the scene.

For cultural/religious sensitivity ('cultural_sensitivity'), only identify potential review needs. Never autonomously conclude that a culture, religion, nationality, community, symbol, or practice should be removed.

Allowed Categories:
- intimacy
- sexual_content
- graphic_violence
- general_violence
- language
- substance_use
- disturbing_imagery
- cultural_sensitivity

Allowed Severities:
- low
- medium
- high

If the scene is completely clean and has no sensitive content, return an empty detections list [].
Return structured JSON output only."""


class DetectedEventPayload(BaseModel):
    """Schema for individual sensitive events detected by Gemini."""
    category: str = Field(..., description="Top-level category.")
    subtype: Optional[str] = Field(None, description="Subtype (especially for language: profanity, abusive_language, sexual_language, slur_or_hate_language, explicit_dialogue).")
    target_phrase_or_text: Optional[str] = Field(None, description="Exact problematic spoken word(s) if language.")
    start_ms: Optional[int] = Field(None, description="Estimated start timestamp in ms.")
    end_ms: Optional[int] = Field(None, description="Estimated end timestamp in ms.")
    severity: str = Field(default="medium", description="Severity: low, medium, or high.")
    description: str = Field(..., description="Clear, objective description of the detected content.")
    confidence: float = Field(default=0.95, ge=0.0, le=1.0)


class SceneDetectionPayload(BaseModel):
    """Pydantic schema for structured Gemini scene detection response."""
    detections: List[DetectedEventPayload] = Field(default_factory=list)


class GeminiContentDetectionService:
    """
    Multimodal and contextual content detection service powered by Google Cloud Vertex AI and Gemini.
    Authenticates exclusively via Application Default Credentials (ADC).
    """

    def __init__(
        self,
        project_id: Optional[str] = None,
        location: Optional[str] = None,
        model_name: Optional[str] = None,
    ) -> None:
        self.project_id = project_id or settings.vertex_project
        self.location = location or settings.vertex_location
        self.model_name = model_name or settings.GEMINI_MODEL
        self._client = None

    def _get_vertex_client(self):
        """Initializes google-genai Vertex AI Client using ADC."""
        if self._client is None:
            try:
                from google import genai

                self._client = genai.Client(
                    vertexai=True,
                    project=self.project_id,
                    location=self.location,
                )
                logger.info(
                    f"Initialized Vertex AI Content Detection Client "
                    f"(project={self.project_id}, location={self.location}, model={self.model_name})"
                )
            except Exception as e:
                logger.error(f"Failed to initialize Vertex AI client for content detection: {e}")
                raise ContentDetectionError(
                    message=f"Vertex AI client initialization failed: {str(e)}",
                    details={"project": self.project_id, "location": self.location},
                ) from e
        return self._client

    def _detect_scene_sync(
        self,
        video_id: str,
        scene_id: str,
        start_ms: int,
        end_ms: int,
        summary: str,
        visual_description: str,
        transcript_text: str,
        actions: List[str],
        audience_profile_name: str,
        audience_profile_description: str,
        context_notes: Optional[str] = None,
    ) -> List[DetectedEventPayload]:
        """Calls Gemini via Vertex AI SDK for structured scene content detection."""
        from google.genai import types

        client = self._get_vertex_client()

        start_sec = start_ms / 1000.0
        end_sec = end_ms / 1000.0

        prompt = (
            f"Video ID: {video_id}\n"
            f"Scene ID: {scene_id}\n"
            f"Scene Window: {start_sec:.2f}s - {end_sec:.2f}s ({start_ms}ms - {end_ms}ms)\n"
            f"Audience Profile Target: {audience_profile_name} ({audience_profile_description})\n\n"
            f"Scene Summary: {summary}\n"
            f"Visual Framing / Actions: {visual_description}\n"
            f"Physical Actions: {', '.join(actions) if actions else 'None'}\n"
            f'Spoken Dialogue / Transcript: "{transcript_text if transcript_text else "[No dialogue in this scene]"}"\n\n'
        )

        if context_notes:
            prompt += f"Surrounding Movie Narrative Context:\n{context_notes}\n\n"

        prompt += (
            "Analyze whether this scene contains any sensitive content under the target Audience Profile. "
            "If clean, return an empty detections list."
        )

        try:
            response = client.models.generate_content(
                model=self.model_name,
                contents=[prompt],
                config=types.GenerateContentConfig(
                    system_instruction=DETECTION_SYSTEM_PROMPT,
                    response_mime_type="application/json",
                    response_schema=SceneDetectionPayload,
                    temperature=0.1,
                ),
            )

            response_text = response.text.strip()
            parsed_data = json.loads(response_text)
            payload = SceneDetectionPayload.model_validate(parsed_data)
            return payload.detections

        except Exception as e:
            logger.error(f"Gemini content detection failed for scene {scene_id}: {e}")
            raise ContentDetectionError(
                message=f"Gemini content detection failed for scene {scene_id}: {str(e)}",
                details={"video_id": video_id, "scene_id": scene_id, "error": str(e)},
            ) from e

    async def detect_scene(
        self,
        video_id: str,
        scene_id: str,
        start_ms: int,
        end_ms: int,
        summary: str,
        visual_description: str,
        transcript_text: str,
        actions: List[str],
        audience_profile_name: str,
        audience_profile_description: str,
        context_notes: Optional[str] = None,
    ) -> List[DetectedEventPayload]:
        """Asynchronous execution of Gemini scene content detection."""
        return await asyncio.to_thread(
            self._detect_scene_sync,
            video_id,
            scene_id,
            start_ms,
            end_ms,
            summary,
            visual_description,
            transcript_text,
            actions,
            audience_profile_name,
            audience_profile_description,
            context_notes,
        )
