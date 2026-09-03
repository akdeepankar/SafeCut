import os
import json
import asyncio
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field

from app.config.settings import settings
from app.models.scene import Scene, Character
from app.core.exceptions import SceneAnalysisError
from app.config.logging import get_logger

logger = get_logger(__name__)

SCENE_SYSTEM_PROMPT = """You are the SafeCut Scene Understanding Specialist.

Your responsibility is to analyze multimodal video intervals (visual frames + timestamped spoken dialogue) and output a structured cinematic scene description.

Analyze what is visually happening and what is being said.

Determine:
1. summary: Concise 1-2 sentence description of the scene.
2. characters: List of characters visible or present. Use stable identifiers like 'unknown_male_1', 'unknown_female_1', 'unknown_person_1' when names are unknown. Never invent fictitious character names.
3. location: Setting or environment (e.g. 'indoor office', 'outdoor street', 'stage').
4. actions: List of visible physical actions occurring.
5. emotional_tone: Emotional atmosphere (e.g. 'motivational', 'tense', 'joyful', 'neutral', 'melancholic').
6. narrative_purpose: The narrative role or intent of this scene in the video.
7. visual_description: Detailed description of the visual framing, subject appearance, and camera shot.
8. important_objects: Key items or props visible in the shot.
9. continues_previous_scene: Boolean (true if this shot directly continues the same continuous scene/action/dialogue as the previous scene, false otherwise).
10. confidence: Float between 0.0 and 1.0 indicating analysis confidence.

Do NOT perform content moderation or safety filtering. Focus entirely on cinematic and narrative understanding."""


class SceneAnalysisPayload(BaseModel):
    """Pydantic schema for structured Gemini response."""
    summary: str = Field(..., description="Concise summary of the scene.")
    characters: List[Character] = Field(default_factory=list)
    location: str = Field(..., description="Setting or environmental location.")
    actions: List[str] = Field(default_factory=list)
    emotional_tone: str = Field(default="neutral")
    narrative_purpose: str = Field(default="")
    visual_description: str = Field(..., description="Visual framing and shot description.")
    important_objects: List[str] = Field(default_factory=list)
    continues_previous_scene: bool = Field(default=False)
    confidence: float = Field(default=0.95, ge=0.0, le=1.0)


class GeminiSceneAnalysisService:
    """
    Multimodal scene understanding service powered by Google Cloud Vertex AI and Gemini.
    Authenticates exclusively via Application Default Credentials (ADC) on Vertex AI.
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

                # Enforce Vertex AI usage with project and location
                self._client = genai.Client(
                    vertexai=True,
                    project=self.project_id,
                    location=self.location,
                )
                logger.info(
                    f"Initialized Google Cloud Vertex AI GenAI Client "
                    f"(project={self.project_id}, location={self.location}, model={self.model_name})"
                )
            except Exception as e:
                logger.error(f"Failed to initialize Vertex AI client: {e}")
                raise SceneAnalysisError(
                    message=(
                        f"Google Cloud Vertex AI client initialization failed: {str(e)}. "
                        "Ensure Google Cloud ADC is authenticated via 'gcloud auth application-default login' "
                        "or Cloud Run service account, and GOOGLE_CLOUD_PROJECT / GOOGLE_CLOUD_LOCATION are set."
                    ),
                    details={"project": self.project_id, "location": self.location},
                ) from e
        return self._client

    def _analyze_scene_sync(
        self,
        video_id: str,
        scene_id: str,
        start_ms: int,
        end_ms: int,
        frame_paths: List[str],
        transcript_text: str,
        dialogue_segment_ids: List[str],
        previous_scene_summary: Optional[str] = None,
    ) -> Scene:
        """Synchronous Gemini multimodal analysis call via Vertex AI SDK."""
        from google.genai import types

        client = self._get_vertex_client()

        # Build prompt and multimodal contents
        contents: List[Any] = []

        # 1. Attach representative image frames
        for fpath in frame_paths:
            if os.path.exists(fpath):
                with open(fpath, "rb") as f:
                    img_bytes = f.read()
                contents.append(types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg"))

        # 2. Build contextual text prompt
        start_sec = start_ms / 1000.0
        end_sec = end_ms / 1000.0
        prompt = (
            f"Video ID: {video_id}\n"
            f"Scene ID: {scene_id}\n"
            f"Time Interval: {start_sec:.2f}s to {end_sec:.2f}s ({start_ms}ms to {end_ms}ms)\n"
            f"Spoken Dialogue / Transcript in this window:\n"
            f'"{transcript_text if transcript_text else "[No speech detected in this interval]"}"\n\n'
        )

        if previous_scene_summary:
            prompt += f"Previous Scene Summary: {previous_scene_summary}\n\n"

        prompt += (
            "Analyze the representative visual frames and spoken dialogue for this time window. "
            "Return the structured scene JSON adhering to the provided schema."
        )

        contents.append(prompt)

        import time
        import random
        max_attempts = 3
        attempt = 0
        last_error = None

        logger.info(f"[SceneUnderstanding] Analyzing {scene_id} ({start_ms}-{end_ms}ms)")

        while attempt < max_attempts:
            attempt += 1
            try:
                response = client.models.generate_content(
                    model=self.model_name,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        system_instruction=SCENE_SYSTEM_PROMPT,
                        response_mime_type="application/json",
                        response_schema=SceneAnalysisPayload,
                        temperature=0.2,
                    ),
                )

                response_text = response.text.strip()
                parsed_data = json.loads(response_text)
                payload = SceneAnalysisPayload.model_validate(parsed_data)

                logger.info(f"[SceneUnderstanding] Completed {scene_id}")

                return Scene(
                    scene_id=scene_id,
                    video_id=video_id,
                    start_ms=start_ms,
                    end_ms=end_ms,
                    summary=payload.summary,
                    characters=payload.characters,
                    location=payload.location,
                    actions=payload.actions,
                    dialogue_segment_ids=dialogue_segment_ids,
                    transcript=transcript_text,
                    emotional_tone=payload.emotional_tone,
                    narrative_purpose=payload.narrative_purpose,
                    visual_description=payload.visual_description,
                    important_objects=payload.important_objects,
                    continues_previous_scene=payload.continues_previous_scene,
                    confidence=payload.confidence,
                )

            except Exception as e:
                last_error = e
                err_str = str(e).lower()
                
                # Check status codes
                status_code = None
                if hasattr(e, "code"):
                    status_code = getattr(e, "code")
                elif hasattr(e, "status_code"):
                    status_code = getattr(e, "status_code")

                # Detect if the error is transient
                is_transient = False
                if status_code in (429, 500, 502, 503, 504):
                    is_transient = True
                else:
                    transient_indicators = [
                        "remote protocol error",
                        "connection reset",
                        "connect error",
                        "timeout",
                        "server disconnected",
                        "rate limit",
                        "quota",
                        "exhausted",
                        "internal server error",
                        "bad gateway",
                        "service unavailable",
                        "gateway timeout"
                    ]
                    is_transient = any(indicator in err_str for indicator in transient_indicators)

                if is_transient and attempt < max_attempts:
                    # Exponential backoff: attempt 1 -> 1-2s, attempt 2 -> 2-4s + jitter
                    sleep_dur = (2 ** (attempt - 1)) + random.uniform(0.1, 1.0)
                    logger.warning(
                        f"[Gemini] Attempt {attempt}/{max_attempts} failed: {e}. "
                        f"Retrying scene {scene_id} in {sleep_dur:.2f}s..."
                    )
                    time.sleep(sleep_dur)
                else:
                    # Permanent error or exhausted attempts
                    logger.error(
                        f"[Gemini] Attempt {attempt}/{max_attempts} failed permanently or exhausted: {e}"
                    )
                    break

        # If we exited the loop without returning, raise SceneAnalysisError
        raise SceneAnalysisError(
            message=f"Gemini scene analysis failed for scene {scene_id}: {str(last_error)}",
            details={"video_id": video_id, "scene_id": scene_id, "error": str(last_error)},
        ) from last_error

    async def analyze_scene(
        self,
        video_id: str,
        scene_id: str,
        start_ms: int,
        end_ms: int,
        frame_paths: List[str],
        transcript_text: str,
        dialogue_segment_ids: List[str],
        previous_scene_summary: Optional[str] = None,
    ) -> Scene:
        """Asynchronous execution of Gemini scene analysis."""
        return await asyncio.to_thread(
            self._analyze_scene_sync,
            video_id,
            scene_id,
            start_ms,
            end_ms,
            frame_paths,
            transcript_text,
            dialogue_segment_ids,
            previous_scene_summary,
        )
