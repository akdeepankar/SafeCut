import os
import json
import time
import uuid
import random
import asyncio
from datetime import datetime, timezone
from typing import List, Optional, Dict, Any, Tuple, Union
from pydantic import BaseModel, Field

from app.config.settings import settings
from app.models.enums import (
    PolicyAction,
    SensitiveCategory,
    ContentCategory,
    ContentSeverity,
)
from app.models.detection import (
    SensitiveMoment,
    VideoUnderstandingAnalysis,
    VideoInputReference,
    VideoInputType,
)
from app.models.audience_profile import AudienceProfile
from app.config.logging import get_logger

logger = get_logger(__name__)

SAFECUT_VIDEO_UNDERSTANDING_SYSTEM_PROMPT = """You are SafeCut's Lead Video Understanding AI Agent powered by Gemini Agentic Video Understanding.
Your mission is to perform an end-to-end multi-modal analysis of the entire video to detect and locate all sensitive moments that violate the target audience policy while preserving the narrative intent.

For every detected sensitive moment:
- pinpoint the exact millisecond temporal boundary (start_ms, end_ms) with high precision
- assign the primary category and granular subtype (e.g. category=INTIMACY, subtype=romantic_kiss)
- capture relevant spoken dialogue or verbal exchanges
- determine why it violates the audience profile
- understand the narrative and emotional purpose of the moment
- summarize context immediately before and after
- identify constraints an adaptation must preserve
- suggest an adaptation strategy (e.g., ACTION_REPLACEMENT, GENERATIVE_VIDEO_REPLACEMENT, CUTAWAY, IMPLIED_ACTION, DIALOGUE_REPLACEMENT, AUDIO_MUTE, AUDIO_BLEEP, TRIM)

Key Detection Guidelines:
- Categorize romantic kissing, passionate mouth-to-mouth kisses, physical embraces with romantic tension, making out, and sensual scenes under INTIMACY.
- Differentiate purely platonic/familial gestures (e.g. parent comforting a child, handshake, brief platonic hug) from romantic/sensual intimacy.
- Avoid marking entire scenes when only a short moment is sensitive; pinpoint the exact interval.
- Prefer the smallest temporally accurate interval that can be modified without unnecessarily changing surrounding content.
- Differentiate non-graphic action scuffles from graphic gore or lethal brutality.

Allowed Categories:
- INTIMACY
- SEXUAL_CONTENT
- VIOLENCE
- GORE
- PROFANITY
- DRUGS
- ALCOHOL
- CULTURAL_SENSITIVITY
- RELIGIOUS_SENSITIVITY
- OTHER

Return structured JSON results only matching the provided schema.
If the video contains no sensitive moments violating the audience profile, return an empty detections list []."""


class SensitiveMomentPayload(BaseModel):
    """Raw structured detection payload from Gemini."""
    category: str = Field(..., description="Top-level category: INTIMACY, SEXUAL_CONTENT, VIOLENCE, GORE, PROFANITY, DRUGS, ALCOHOL, CULTURAL_SENSITIVITY, RELIGIOUS_SENSITIVITY, OTHER.")
    subtype: Optional[str] = Field(None, description="Granular descriptor (e.g. mild_profanity, intense_kiss, blood, weapon_threat).")
    start_ms: int = Field(..., description="Start timestamp of the exact sensitive moment in milliseconds.")
    end_ms: int = Field(..., description="End timestamp of the exact sensitive moment in milliseconds.")
    confidence: float = Field(default=0.95, ge=0.0, le=1.0, description="Detection confidence score between 0.0 and 1.0.")
    severity: str = Field(default="medium", description="Severity level: low, medium, or high.")
    description: str = Field(..., description="Clear, objective description of what occurs in this exact interval.")
    characters: List[str] = Field(default_factory=list, description="Characters or people present in this moment.")
    dialogue: Optional[str] = Field(None, description="Relevant spoken dialogue or phrase occurring in this interval.")
    context_before: str = Field(default="", description="Summary of narrative context immediately before this moment.")
    context_after: str = Field(default="", description="Summary of narrative context immediately after this moment.")
    narrative_function: str = Field(default="", description="Dramatic or storytelling purpose of this moment.")
    emotional_intent: str = Field(default="", description="Emotional stakes or tone.")
    why_sensitive: str = Field(default="", description="Explanation of why this violates the audience profile.")
    adaptation_constraints: List[str] = Field(default_factory=list, description="Plot, character, or continuity constraints that must be preserved.")
    suggested_strategy: Optional[str] = Field(None, description="Suggested adaptation strategy.")


class VideoUnderstandingPayload(BaseModel):
    """Container schema for structured Gemini agentic response."""
    detections: List[SensitiveMomentPayload] = Field(default_factory=list)


class RefinedIntervalPayload(BaseModel):
    """Structured response for targeted second-pass temporal refinement."""
    refined_start_ms: int = Field(..., description="Exact refined start timestamp in milliseconds.")
    refined_end_ms: int = Field(..., description="Exact refined end timestamp in milliseconds.")
    confidence: float = Field(default=0.95, ge=0.0, le=1.0)
    action_description: str = Field(..., description="Clarified description of the exact localized action.")
    explanation: str = Field(default="", description="Reasoning behind the refined temporal boundaries.")


class AgenticVideoUnderstandingService:
    """
    Primary SafeCut Video Understanding Service powered by Gemini 3.7 Flash Agentic Video Understanding.
    
    Responsibilities:
    1. Ingests video via URI (GCS, YouTube, local/upload).
    2. Runs Gemini 3.7 Flash with agentic processing to dynamically search temporal regions.
    3. Emits validated, strongly typed SensitiveMoment detections with precise millisecond boundaries.
    4. Provides long video window coordination and optional second-pass targeted refinement.
    """

    def __init__(
        self,
        project_id: Optional[str] = None,
        location: Optional[str] = None,
        model_name: Optional[str] = None,
        processing_mode: str = "agentic",
    ) -> None:
        self.project_id = project_id or settings.vertex_project
        self.location = location or settings.vertex_location
        self.model_name = model_name or settings.SAFECUT_VIDEO_MODEL
        self.processing_mode = processing_mode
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
                    f"[AgenticVideoUnderstandingService] Initialized Google GenAI Vertex Client "
                    f"(project={self.project_id}, location={self.location}, model={self.model_name}, mode={self.processing_mode})"
                )
            except Exception as e:
                logger.error(f"[AgenticVideoUnderstandingService] Failed to initialize Vertex AI client: {e}")
                raise RuntimeError(
                    f"Google Cloud Vertex AI client initialization failed: {str(e)}. "
                    "Ensure Google Cloud ADC is authenticated via 'gcloud auth application-default login'."
                ) from e
        return self._client

    def _build_policy_rules(self, profile: AudienceProfile) -> str:
        """Constructs reusable, clear policy guidelines for a target audience profile."""
        profile_name = profile.name.upper()
        rules_lines = []

        if profile_name == "FAMILY":
            rules_lines = [
                "- Flag and adapt romantic kissing, passionate mouth-to-mouth kisses, making out, and sensual intimacy.",
                "- Avoid explicit sexual content, nudity, and deep physical erotic intimacy.",
                "- Reduce graphic violence, gore, explicit wounds, and gratuitous brutality.",
                "- Flag and adapt strong or abusive profanity and slurs.",
                "- Allow only purely platonic/familial gestures (friendly hugs, holding hands, parent/child cheek peck).",
                "- Preserve overall story stakes, character arcs, and dramatic intent.",
            ]
        elif profile_name == "AIRLINE":
            rules_lines = [
                "- Avoid intense aircraft distress, graphic plane crashes, and airborne terrorism.",
                "- Avoid explicit nudity, graphic sexual intimacy, and extreme gore.",
                "- Flag repeated strong profanity.",
                "- Preserve character interactions and comedic/dramatic tone.",
            ]
        elif profile_name == "KIDS":
            rules_lines = [
                "- Strictly flag and adapt any romantic kissing, sensual physical intimacy, and sexual content.",
                "- Strictly avoid intense frightening imagery or disturbing horror.",
                "- Strictly remove all profanity, abusive language, and slurs.",
                "- Restrict violence to slapstick or mild cartoon conflict.",
                "- Eliminate depictions of smoking, alcohol consumption, and substance use.",
            ]
        elif profile_name == "TEEN":
            rules_lines = [
                "- Allow moderate dramatic conflict, action, and mild profanity.",
                "- Restrict explicit graphic violence, gore, and explicit sexual scenes.",
            ]
        elif profile_name == "SCHOOL" or profile_name == "EDUCATIONAL":
            rules_lines = [
                "- Remove all profanity, hate speech, and substance use.",
                "- Remove graphic violence and sexual intimacy.",
                "- Maintain factual and narrative clarity.",
            ]
        else:
            rules_lines = [
                f"- Apply customized rules for audience profile: {profile.name}.",
                f"- Description: {profile.description or 'Custom profile rules.'}",
            ]

        # Append specific category rules if profile has category_rules mapping
        if hasattr(profile, "category_rules") and profile.category_rules:
            rules_lines.append("\nSpecific Action Rules:")
            for cat, action in profile.category_rules.items():
                act_str = action.value if hasattr(action, "value") else str(action)
                rules_lines.append(f"  * {cat}: {act_str}")

        return "\n".join(rules_lines)

    def _normalize_category(self, raw_cat: str) -> SensitiveCategory:
        """Maps any string representation to a canonical SensitiveCategory enum."""
        clean = (raw_cat or "").strip().upper().replace(" ", "_")
        for sc in SensitiveCategory:
            if sc.value == clean or sc.name == clean:
                return sc
        # Fuzzy match
        if "INTIMA" in clean or "KISS" in clean:
            return SensitiveCategory.INTIMACY
        if "SEX" in clean:
            return SensitiveCategory.SEXUAL_CONTENT
        if "GORE" in clean or "GRAPHIC" in clean:
            return SensitiveCategory.GORE
        if "VIOLEN" in clean or "FIGHT" in clean:
            return SensitiveCategory.VIOLENCE
        if "PROFAN" in clean or "SWEAR" in clean or "LANG" in clean or "SLUR" in clean:
            return SensitiveCategory.PROFANITY
        if "DRUG" in clean or "SMOK" in clean:
            return SensitiveCategory.DRUGS
        if "ALCOHOL" in clean or "DRINK" in clean:
            return SensitiveCategory.ALCOHOL
        if "CULTUR" in clean:
            return SensitiveCategory.CULTURAL_SENSITIVITY
        if "RELIG" in clean:
            return SensitiveCategory.RELIGIOUS_SENSITIVITY
        return SensitiveCategory.OTHER

    def _validate_and_sanitize_detections(
        self,
        raw_detections: List[SensitiveMomentPayload],
        video_id: str,
        analysis_id: str,
        profile: AudienceProfile,
        video_duration_ms: Optional[int] = None,
    ) -> List[SensitiveMoment]:
        """
        Validates, deduplicates, and sorts detections.
        Enforces:
          - start_ms >= 0
          - end_ms > start_ms
          - 0.0 <= confidence <= 1.0
          - Sorting by start_ms
          - Merging obviously duplicate overlapping intervals of the same category
        """
        valid_moments: List[SensitiveMoment] = []

        for raw in raw_detections:
            s_ms = max(0, int(raw.start_ms))
            # Extend detected end timestamp by +1 second (+1000ms) for last frame context (e.g. 8-9s -> 8-10s)
            raw_end = int(raw.end_ms)
            extended_end = raw_end + 1000
            e_ms = max(s_ms + 200, extended_end)
            
            if video_duration_ms and video_duration_ms > 0:
                e_ms = min(video_duration_ms, e_ms)
                s_ms = min(s_ms, max(0, e_ms - 200))

            if s_ms >= e_ms:
                continue

            conf = max(0.0, min(1.0, float(raw.confidence)))
            cat_enum = self._normalize_category(raw.category)

            # Resolve policy action from Audience Profile
            content_cat_fallback = ContentCategory.LANGUAGE
            try:
                content_cat_fallback = ContentCategory(cat_enum.value.lower())
            except Exception:
                pass
            
            policy_action = PolicyAction.ADAPT
            if hasattr(profile, "resolve_action"):
                try:
                    policy_action = profile.resolve_action(
                        category=content_cat_fallback,
                        subtype=raw.subtype,
                        severity=ContentSeverity.HIGH if "high" in raw.severity.lower() else ContentSeverity.MEDIUM,
                    )
                except Exception:
                    policy_action = PolicyAction.ADAPT

            if cat_enum in (SensitiveCategory.CULTURAL_SENSITIVITY, SensitiveCategory.RELIGIOUS_SENSITIVITY):
                policy_action = PolicyAction.HUMAN_REVIEW

            det_id = f"det_{uuid.uuid4().hex[:12]}"
            moment = SensitiveMoment(
                detection_id=det_id,
                video_id=video_id,
                analysis_id=analysis_id,
                category=cat_enum,
                subtype=raw.subtype,
                start_ms=s_ms,
                end_ms=e_ms,
                confidence=conf,
                severity=raw.severity.lower() if raw.severity else "medium",
                policy_action=policy_action,
                description=raw.description or "Detected sensitive moment",
                characters=raw.characters or [],
                dialogue=raw.dialogue,
                context_before=raw.context_before or "",
                context_after=raw.context_after or "",
                narrative_function=raw.narrative_function or "",
                emotional_intent=raw.emotional_intent or "",
                why_sensitive=raw.why_sensitive or "",
                adaptation_constraints=raw.adaptation_constraints or [],
                suggested_strategy=raw.suggested_strategy,
                requires_action=(policy_action != PolicyAction.ALLOW),
                reason=f"The {profile.name} profile requires {policy_action.value} for {cat_enum.value}.",
                audience_profile_id=profile.profile_id,
                created_at=datetime.now(timezone.utc),
            )
            valid_moments.append(moment)

        # Sort chronologically by start_ms
        valid_moments.sort(key=lambda m: (m.start_ms, m.end_ms))

        # Merge overlapping duplicates of the same category
        merged: List[SensitiveMoment] = []
        for m in valid_moments:
            if not merged:
                merged.append(m)
                continue

            last = merged[-1]
            # Check if overlapping or adjacent within 300ms of same category
            if (
                m.category == last.category
                and m.start_ms <= (last.end_ms + 300)
            ):
                # Merge into single interval
                merged_end = max(last.end_ms, m.end_ms)
                last.end_ms = merged_end
                last.confidence = max(last.confidence, m.confidence)
                if m.description and m.description not in last.description:
                    last.description = f"{last.description}; {m.description}"
                if m.dialogue and not last.dialogue:
                    last.dialogue = m.dialogue
                for char in m.characters:
                    if char not in last.characters:
                        last.characters.append(char)
                for con in m.adaptation_constraints:
                    if con not in last.adaptation_constraints:
                        last.adaptation_constraints.append(con)
            else:
                merged.append(m)

        return merged

    def _execute_gemini_call(
        self,
        video_input: VideoInputReference,
        prompt: str,
        system_instruction: str,
    ) -> VideoUnderstandingPayload:
        """
        Executes Gemini agentic video understanding call with structured JSON output and exponential backoff retry.
        """
        from google.genai import types

        client = self._get_vertex_client()
        contents: List[Any] = []

        raw_uri = video_input.uri.strip() if video_input.uri else ""
        gcs_uri = None

        if raw_uri.startswith("gs://"):
            gcs_uri = raw_uri
        elif "storage.googleapis.com/" in raw_uri:
            from urllib.parse import urlparse
            parsed = urlparse(raw_uri)
            path_parts = parsed.path.lstrip("/").split("/")
            if len(path_parts) >= 2:
                bucket_name = path_parts[0]
                obj_key = "/".join(path_parts[1:])
                gcs_uri = f"gs://{bucket_name}/{obj_key}"

        if gcs_uri:
            logger.info(f"[AgenticVideoUnderstandingService] Using native GCS URI: {gcs_uri}")
            contents.append(types.Part.from_uri(file_uri=gcs_uri, mime_type=video_input.mime_type or "video/mp4"))
        elif (video_input.input_type == VideoInputType.LOCAL or os.path.exists(raw_uri)) and os.path.exists(raw_uri):
            file_size = os.path.getsize(raw_uri)
            logger.info(f"[AgenticVideoUnderstandingService] Reading local video bytes from: {raw_uri} ({file_size} bytes)")
            with open(raw_uri, "rb") as vf:
                video_bytes = vf.read()
            contents.append(types.Part.from_bytes(data=video_bytes, mime_type=video_input.mime_type or "video/mp4"))
        else:
            logger.info(f"[AgenticVideoUnderstandingService] Passing file URI: {raw_uri}")
            contents.append(types.Part.from_uri(file_uri=raw_uri, mime_type=video_input.mime_type or "video/mp4"))

        contents.append(prompt)

        max_attempts = 3
        attempt = 0
        last_error = None

        while attempt < max_attempts:
            attempt += 1
            try:
                logger.info(
                    f"[AgenticVideoUnderstandingService] Invoking Gemini Agentic Video Understanding "
                    f"(model={self.model_name}, attempt={attempt}/{max_attempts}, mode={self.processing_mode})"
                )

                response = client.models.generate_content(
                    model=self.model_name,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        system_instruction=system_instruction,
                        response_mime_type="application/json",
                        response_schema=VideoUnderstandingPayload,
                        temperature=0.1,
                    ),
                )

                response_text = response.text.strip() if response and response.text else "{}"
                logger.info(f"[AgenticVideoUnderstandingService] Raw Gemini Output Response:\n{response_text}")
                parsed = json.loads(response_text)
                payload = VideoUnderstandingPayload.model_validate(parsed)
                logger.info(
                    f"[AgenticVideoUnderstandingService] Gemini returned {len(payload.detections)} raw sensitive detections:\n"
                    f"{json.dumps(parsed, indent=2)}"
                )
                return payload

            except Exception as e:
                last_error = e
                err_str = str(e).lower()
                
                # Check status codes
                status_code = getattr(e, "code", getattr(e, "status_code", None))
                is_transient = status_code in (429, 500, 502, 503, 504) or any(
                    ind in err_str
                    for ind in [
                        "remote protocol error",
                        "connection reset",
                        "connect error",
                        "timeout",
                        "readtimeout",
                        "rate limit",
                        "quota",
                        "resource exhausted",
                        "internal server error",
                        "bad gateway",
                        "service unavailable",
                        "gateway timeout",
                    ]
                )

                if is_transient and attempt < max_attempts:
                    sleep_dur = (2 ** (attempt - 1)) * 1.5 + random.uniform(0.1, 0.8)
                    logger.warning(
                        f"[AgenticVideoUnderstandingService] Transient error on attempt {attempt}: {e}. "
                        f"Retrying in {sleep_dur:.2f}s..."
                    )
                    time.sleep(sleep_dur)
                else:
                    logger.error(
                        f"[AgenticVideoUnderstandingService] Permanent or exhausted failure on attempt {attempt}: {e}"
                    )
                    break

        raise RuntimeError(
            f"Gemini Agentic Video Understanding failed after {max_attempts} attempts: {str(last_error)}"
        ) from last_error

    async def analyze_video(
        self,
        video_id: str,
        video_input: VideoInputReference,
        profile: AudienceProfile,
        video_duration_ms: Optional[int] = None,
        market_policy: Optional[Any] = None,
    ) -> VideoUnderstandingAnalysis:
        """
        Executes holistic agentic video understanding for a video and target audience profile.
        """
        start_time = time.perf_counter()
        analysis_id = f"vua_{uuid.uuid4().hex[:12]}"
        now = datetime.now(timezone.utc)

        logger.info(
            f"[AgenticVideoUnderstandingService] Starting agentic analysis for video '{video_id}', "
            f"profile='{profile.name}', uri='{video_input.uri}'"
        )

        rules_text = self._build_policy_rules(profile)

        # Inject market policy rules if provided
        market_policy_context = ""
        if market_policy and hasattr(market_policy, "rules") and market_policy.rules:
            market_policy_context = (
                f"\n\nMarket Policy Context ({market_policy.country} / {market_policy.release_type} / {market_policy.audience}):\n"
                f"{market_policy.summary}\n"
                "Market-specific rules:\n"
            )
            for rule in market_policy.rules:
                market_policy_context += (
                    f"  [{rule.rule_id}] {rule.category.value}: {rule.guidance} "
                    f"(action={rule.recommended_action.value}, severity={rule.severity})\n"
                )
            market_policy_context += (
                "\nWhen a detection violates a market rule above, note the rule_id in your output so "
                "it can be cross-referenced with the policy.\n"
            )

        user_prompt = (
            f"Video ID: {video_id}\n"
            f"Video Duration: {f'{video_duration_ms}ms ({video_duration_ms/1000.0:.1f}s)' if video_duration_ms else 'Full video'}\n"
            f"Audience Profile Target: {profile.name} ({profile.description or ''})\n\n"
            f"Audience Adaptation Policy:\n{rules_text}\n"
            f"{market_policy_context}\n"
            "Analyze the entire video holistically with agentic reasoning. "
            "Locate all specific moments that violate this profile, explain why, capture narrative purpose, "
            "and output precise millisecond temporal boundaries."
        )

        raw_payload = await asyncio.to_thread(
            self._execute_gemini_call,
            video_input,
            user_prompt,
            SAFECUT_VIDEO_UNDERSTANDING_SYSTEM_PROMPT,
        )

        sanitized_moments = self._validate_and_sanitize_detections(
            raw_detections=raw_payload.detections,
            video_id=video_id,
            analysis_id=analysis_id,
            profile=profile,
            video_duration_ms=video_duration_ms,
        )

        if sanitized_moments:
            logger.info(f"[AgenticVideoUnderstandingService] Sanitized {len(sanitized_moments)} sensitive moments:")
            for idx, m in enumerate(sanitized_moments, start=1):
                logger.info(
                    f"  #{idx} [{m.start_ms}ms - {m.end_ms}ms ({m.start_ms/1000.0:.2f}s - {m.end_ms/1000.0:.2f}s)] "
                    f"Category: {m.category.value} | Subtype: {m.subtype or 'N/A'} | Severity: {m.severity} | Action: {m.requires_action}\n"
                    f"     Description: {m.description}\n"
                    f"     Why Sensitive: {m.why_sensitive}\n"
                    f"     Strategy: {m.suggested_strategy or 'N/A'}"
                )
        else:
            logger.info("[AgenticVideoUnderstandingService] No sensitive moments detected violating the audience policy.")

        elapsed_ms = int((time.perf_counter() - start_time) * 1000)
        action_count = sum(1 for m in sanitized_moments if m.requires_action)

        analysis = VideoUnderstandingAnalysis(
            analysis_id=analysis_id,
            video_id=video_id,
            audience_profile_id=profile.profile_id,
            model=self.model_name,
            processing_mode=self.processing_mode,
            prompt_version="v1",
            status="completed",
            started_at=now,
            completed_at=datetime.now(timezone.utc),
            duration_ms=elapsed_ms,
            video_duration_ms=video_duration_ms,
            detections=sanitized_moments,
            detections_count=len(sanitized_moments),
            scenes_requiring_action=action_count,
            model_metadata={
                "model": self.model_name,
                "location": self.location,
                "project": self.project_id,
                "processing": self.processing_mode,
            },
        )

        logger.info(
            f"[AgenticVideoUnderstandingService] Analysis completed for video '{video_id}' in {elapsed_ms}ms: "
            f"found {len(sanitized_moments)} moments ({action_count} requiring adaptation)."
        )
        return analysis

    async def refine_detection(
        self,
        video_id: str,
        detection_id: str,
        video_input: VideoInputReference,
        current_start_ms: int,
        current_end_ms: int,
        action_description: str,
        margin_ms: int = 4000,
    ) -> Tuple[int, int, float, str]:
        """
        Targeted second-pass temporal refinement hook.
        Asks Gemini Agentic Video Understanding specifically about the targeted temporal region
        to lock onto exact millisecond boundaries without full fixed-FPS sampling.
        """
        logger.info(
            f"[AgenticVideoUnderstandingService] Running second-pass refinement for detection '{detection_id}' "
            f"({current_start_ms}-{current_end_ms}ms)"
        )

        window_start = max(0, current_start_ms - margin_ms)
        window_end = current_end_ms + margin_ms

        refinement_system_prompt = (
            "You are SafeCut's Precision Video Localization Specialist.\n"
            "Given a temporal window around a detected sensitive action, inspect the video and identify "
            "the EXACT millisecond timestamps where the action actively begins and ends.\n"
            "Prefer the tightest interval capturing the sensitive action without cutting safe preamble or aftermath.\n"
            "Return JSON adhering to the RefinedIntervalPayload schema."
        )

        prompt = (
            f"Video ID: {video_id}\n"
            f"Detection ID: {detection_id}\n"
            f"Suspected Window: {window_start}ms to {window_end}ms ({window_start/1000.0:.2f}s - {window_end/1000.0:.2f}s)\n"
            f"Current Action Description: {action_description}\n"
            f"Current Interval: {current_start_ms}ms to {current_end_ms}ms\n\n"
            "Inspect this temporal window and pinpoint the exact start_ms and end_ms of the sensitive action."
        )

        from google.genai import types
        client = self._get_vertex_client()
        contents: List[Any] = []

        if video_input.input_type == VideoInputType.GCS or video_input.uri.startswith("gs://"):
            contents.append(types.Part.from_uri(file_uri=video_input.uri, mime_type=video_input.mime_type or "video/mp4"))
        else:
            contents.append(types.Part.from_uri(file_uri=video_input.uri, mime_type=video_input.mime_type or "video/mp4"))
        contents.append(prompt)

        try:
            response = await asyncio.to_thread(
                client.models.generate_content,
                model=self.model_name,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=refinement_system_prompt,
                    response_mime_type="application/json",
                    response_schema=RefinedIntervalPayload,
                    temperature=0.1,
                ),
            )
            response_text = response.text.strip() if response and response.text else "{}"
            parsed = json.loads(response_text)
            payload = RefinedIntervalPayload.model_validate(parsed)

            ref_start = max(window_start, int(payload.refined_start_ms))
            ref_end = min(window_end, max(ref_start + 200, int(payload.refined_end_ms)))

            logger.info(
                f"[AgenticVideoUnderstandingService] Refined detection '{detection_id}': "
                f"{current_start_ms}-{current_end_ms}ms -> {ref_start}-{ref_end}ms (confidence={payload.confidence})"
            )
            return ref_start, ref_end, payload.confidence, payload.action_description

        except Exception as e:
            logger.warning(
                f"[AgenticVideoUnderstandingService] Second-pass refinement failed for '{detection_id}': {e}. "
                "Retaining existing boundaries."
            )
            return current_start_ms, current_end_ms, 0.90, action_description


class VideoAnalysisCoordinator:
    """
    Coordinates long video analysis across large semantic time windows with context overlap.
    Deduplicates and remaps timestamps globally.
    """

    def __init__(
        self,
        service: AgenticVideoUnderstandingService,
        max_single_shot_duration_ms: int = 2400000,  # 40 minutes default
        window_overlap_ms: int = 120000,  # 2 minutes overlap
    ) -> None:
        self.service = service
        self.max_single_shot_duration_ms = max_single_shot_duration_ms
        self.window_overlap_ms = window_overlap_ms

    async def analyze(
        self,
        video_id: str,
        video_input: VideoInputReference,
        profile: AudienceProfile,
        video_duration_ms: Optional[int] = None,
        market_policy: Optional[Any] = None,
    ) -> VideoUnderstandingAnalysis:
        """
        Coordinates video understanding directly if within limits, or across overlapping windows for long media.
        """
        duration_ms = video_duration_ms or getattr(video_input, "duration_ms", None) or 0

        # If video is within single-shot limit, execute directly
        if duration_ms <= self.max_single_shot_duration_ms or duration_ms == 0:
            return await self.service.analyze_video(
                video_id=video_id,
                video_input=video_input,
                profile=profile,
                video_duration_ms=video_duration_ms,
                market_policy=market_policy,
            )

        # Long video window coordinator
        logger.info(
            f"[VideoAnalysisCoordinator] Video '{video_id}' duration is {duration_ms}ms "
            f"(exceeds {self.max_single_shot_duration_ms}ms). Splitting into overlapping windows."
        )

        step_ms = self.max_single_shot_duration_ms - self.window_overlap_ms
        windows: List[Tuple[int, int]] = []
        cur_start = 0
        while cur_start < duration_ms:
            cur_end = min(duration_ms, cur_start + self.max_single_shot_duration_ms)
            windows.append((cur_start, cur_end))
            if cur_end >= duration_ms:
                break
            cur_start += step_ms

        logger.info(f"[VideoAnalysisCoordinator] Generated {len(windows)} windows for video '{video_id}'")

        all_detections: List[SensitiveMoment] = []
        start_time = time.perf_counter()
        analysis_id = f"vua_{uuid.uuid4().hex[:12]}"
        now = datetime.now(timezone.utc)

        for idx, (win_start, win_end) in enumerate(windows):
            logger.info(
                f"[VideoAnalysisCoordinator] Processing window {idx + 1}/{len(windows)}: "
                f"{win_start}ms to {win_end}ms"
            )
            win_analysis = await self.service.analyze_video(
                video_id=video_id,
                video_input=video_input,
                profile=profile,
                video_duration_ms=win_end - win_start,
                market_policy=market_policy,
            )
            for det in win_analysis.detections:
                all_detections.append(det)

        # Global deduplication and sorting
        sanitized = self.service._validate_and_sanitize_detections(
            raw_detections=[
                SensitiveMomentPayload(
                    category=d.category.value if hasattr(d.category, "value") else str(d.category),
                    subtype=d.subtype,
                    start_ms=d.start_ms,
                    end_ms=d.end_ms,
                    confidence=d.confidence,
                    severity=d.severity,
                    description=d.description,
                    characters=d.characters,
                    dialogue=d.dialogue,
                    context_before=d.context_before,
                    context_after=d.context_after,
                    narrative_function=d.narrative_function,
                    emotional_intent=d.emotional_intent,
                    why_sensitive=d.why_sensitive,
                    adaptation_constraints=d.adaptation_constraints,
                    suggested_strategy=d.suggested_strategy,
                )
                for d in all_detections
            ],
            video_id=video_id,
            analysis_id=analysis_id,
            profile=profile,
            video_duration_ms=duration_ms,
        )

        elapsed_ms = int((time.perf_counter() - start_time) * 1000)
        action_count = sum(1 for m in sanitized if m.requires_action)

        return VideoUnderstandingAnalysis(
            analysis_id=analysis_id,
            video_id=video_id,
            audience_profile_id=profile.profile_id,
            model=self.service.model_name,
            processing_mode=self.service.processing_mode,
            prompt_version="v1",
            status="completed",
            started_at=now,
            completed_at=datetime.now(timezone.utc),
            duration_ms=elapsed_ms,
            video_duration_ms=duration_ms,
            detections=sanitized,
            detections_count=len(sanitized),
            scenes_requiring_action=action_count,
        )
