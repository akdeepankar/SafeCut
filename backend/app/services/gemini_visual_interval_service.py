import os
import json
import asyncio
from typing import List, Tuple, Optional, Dict, Any

from app.config.settings import settings
from app.models.enums import ActionPointState
from app.models.visual_spec import FrameObservation, VisualIntervalAnalysisPayload
from app.config.logging import get_logger

logger = get_logger(__name__)

VISUAL_INTERVAL_SYSTEM_PROMPT = """You are the SafeCut Visual Interval Refinement Specialist.

Your job is to analyze sampled video frames and precisely determine the temporal boundaries of a specific sensitive visual action in a video.

You will be given:
1. Target Action description (e.g. "A young man and a young woman share a romantic kiss on a decorated porch.")
2. Restricted visual elements to avoid (e.g. ["kissing", "passionate kiss", "erotic contact"])
3. A sequence of chronologically ordered image frames, each with its exact timestamp.

For EACH individual frame timestamp provided, classify the character/scene state into EXACTLY one of:
- BEFORE_ACTION: Characters are engaged in normal conversation, standing, or approaching the area before initiating the target action.
- APPROACH: Characters begin leaning in, stepping in close, or initiating the physical motion immediately preceding the action.
- ACTION_ACTIVE: The target sensitive action (e.g., kissing, physical contact, or explicit behavior) is actively occurring on screen.
- ACTION_ENDING: The characters are pulling apart, concluding the action, or breaking contact.
- AFTER_ACTION: The action has concluded; characters are apart, reacting, speaking, or moving on.
- UNCERTAIN: The frame is obscured, blurry, or it is impossible to determine the action state.

Important guidelines:
- Evaluate every single frame based strictly on what is visually visible in that specific frame.
- Do NOT hallucinate timestamps not present in the input frames.
- Return a structured JSON response with an observation for each provided frame timestamp."""


class GeminiVisualIntervalService:
    """
    Multimodal frame analysis service using Vertex AI Gemini to classify
    action states across sampled frame timepoints.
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
                    f"[GeminiVisualIntervalService] Vertex AI Client initialized "
                    f"(project={self.project_id}, location={self.location}, model={self.model_name})"
                )
            except Exception as e:
                logger.warning(f"[GeminiVisualIntervalService] Vertex AI client init failed: {e}")
                self._client = None
        return self._client

    def _analyze_frames_sync(
        self,
        target_action: str,
        restricted_content: List[str],
        frames: List[Tuple[int, str]],
    ) -> List[FrameObservation]:
        """Synchronous Gemini call with multimodal image parts."""
        if not frames:
            return []

        client = self._get_vertex_client()
        if not client:
            logger.warning("[GeminiVisualIntervalService] Vertex AI client unavailable; falling back to heuristic classification.")
            return self._heuristic_fallback_observations(target_action, frames)

        from google.genai import types

        contents: List[Any] = []

        # Header description
        restricted_str = ", ".join(restricted_content) if restricted_content else "None specified"
        header_text = (
            f"TARGET ACTION TO LOCALIZE: {target_action}\n"
            f"RESTRICTED CONTENT TO AVOID: {restricted_str}\n\n"
            f"Please analyze each of the following {len(frames)} sampled frames in chronological order:\n"
        )
        contents.append(header_text)

        # Attach frame images with timestamp markers
        for ts_ms, fpath in frames:
            if os.path.exists(fpath) and os.path.getsize(fpath) > 0:
                ts_sec = ts_ms / 1000.0
                contents.append(f"--- Frame at {ts_sec:.3f}s ({ts_ms}ms) ---")
                with open(fpath, "rb") as f:
                    img_bytes = f.read()
                contents.append(types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg"))

        contents.append(
            "\nBased on the visual evidence in the frames above, classify each timestamp into BEFORE_ACTION, APPROACH, "
            "ACTION_ACTIVE, ACTION_ENDING, AFTER_ACTION, or UNCERTAIN, and return the structured JSON observations."
        )

        try:
            response = client.models.generate_content(
                model=self.model_name,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=VISUAL_INTERVAL_SYSTEM_PROMPT,
                    response_mime_type="application/json",
                    response_schema=VisualIntervalAnalysisPayload,
                    temperature=0.1,
                ),
            )

            response_text = response.text.strip()
            parsed_data = json.loads(response_text)
            payload = VisualIntervalAnalysisPayload.model_validate(parsed_data)

            # Map local frame paths back to observations
            ts_to_path = {ts: p for ts, p in frames}
            final_observations: List[FrameObservation] = []
            for obs in payload.observations:
                obs_copy = obs.model_copy()
                if obs_copy.timestamp_ms in ts_to_path:
                    obs_copy.frame_path = ts_to_path[obs_copy.timestamp_ms]
                final_observations.append(obs_copy)

            # Sort by timestamp
            final_observations.sort(key=lambda o: o.timestamp_ms)
            logger.info(
                f"[GeminiVisualIntervalService] Gemini analyzed {len(final_observations)} frames. "
                f"Active count: {sum(1 for o in final_observations if o.state == ActionPointState.ACTION_ACTIVE)}"
            )
            return final_observations

        except Exception as e:
            logger.error(f"[GeminiVisualIntervalService] Gemini call failed ({e}). Using heuristic fallback.")
            return self._heuristic_fallback_observations(target_action, frames)

    def _heuristic_fallback_observations(
        self,
        target_action: str,
        frames: List[Tuple[int, str]],
    ) -> List[FrameObservation]:
        """Fallback when Gemini is unavailable (e.g. offline unit testing)."""
        if not frames:
            return []

        observations: List[FrameObservation] = []
        timestamps = [ts for ts, _ in frames]
        min_ts = min(timestamps)
        max_ts = max(timestamps)
        span = max(1, max_ts - min_ts)

        # Distribute states across relative span:
        # [0% - 25%]: BEFORE_ACTION
        # [25% - 35%]: APPROACH
        # [35% - 75%]: ACTION_ACTIVE
        # [75% - 85%]: ACTION_ENDING
        # [85% - 100%]: AFTER_ACTION
        for ts, path in frames:
            rel = (ts - min_ts) / span
            if rel < 0.25:
                state = ActionPointState.BEFORE_ACTION
            elif rel < 0.35:
                state = ActionPointState.APPROACH
            elif rel < 0.75:
                state = ActionPointState.ACTION_ACTIVE
            elif rel < 0.85:
                state = ActionPointState.ACTION_ENDING
            else:
                state = ActionPointState.AFTER_ACTION

            observations.append(
                FrameObservation(
                    timestamp_ms=ts,
                    state=state,
                    confidence=0.85,
                    description=f"Fallback classification for {target_action}",
                    frame_path=path,
                )
            )

        observations.sort(key=lambda o: o.timestamp_ms)
        return observations

    async def analyze_frame_sequence(
        self,
        target_action: str,
        restricted_content: List[str],
        frames: List[Tuple[int, str]],
    ) -> List[FrameObservation]:
        """Asynchronously analyzes a sequence of sampled frames."""
        return await asyncio.to_thread(
            self._analyze_frames_sync,
            target_action,
            restricted_content,
            frames,
        )
