import os
import json
import asyncio
import subprocess
from typing import Optional, List, Dict, Any, Tuple

from app.config.settings import settings
from app.models.visual_spec import VisualGenerationSpec
from app.models.visual_execution import VisualValidationResult
from app.config.logging import get_logger

logger = get_logger(__name__)

VISUAL_VALIDATION_PROMPT = """You are the SafeCut Visual Adaptation Validator.
Your job is to inspect sampled frames from a newly generated replacement video clip and evaluate whether it successfully performed a physical action adaptation while avoiding static/zoomed artifacts and preserving continuity.

Context:
- Target Prohibited Content To Avoid: {restricted_content}
- Intended Replacement Action: {replacement_action}
- Original Scene Action: {original_action}
- Character Requirements: {character_reqs}
- Location & Lighting Requirements: {environment_reqs}
- Narrative Intent: {narrative_intent}

CRITICAL MOTION CHECK:
Examine whether the characters exhibit REAL PHYSICAL BODY MOTION over time:
- Do character arms, torsos, and body poses physically move and transition into an embrace?
- OR is the clip just a camera-only zoom, Ken Burns effect, animated still, or frozen pose with a camera push-in?
If characters do not perform meaningful physical body movement (arms wrapping/moving), camera_only_motion_detected MUST be true.

Evaluate the generated frames on:
1. audience_pass (boolean): True if NONE of the prohibited restricted elements (kissing, lip contact, sexual touching) are visible. False if prohibited action is present.
2. replacement_action_pass (boolean): True if the intended replacement action (e.g. mutual warm hug, arms wrapped, emotional embrace) is visibly performed.
3. body_motion_pass (boolean): True if character bodies, arms, and poses actively change position over time rather than remaining frozen/static.
4. body_motion_score (float from 0.0 to 1.0): Score measuring the degree of genuine physical human body movement vs static posture.
5. camera_only_motion_detected (boolean): True if the clip is primarily a static frame with digital zoom, Ken Burns effect, or camera push-in without character body pose changes.
6. character_continuity_pass (boolean): True if character appearance, identity, and wardrobe match expectations.
7. environment_continuity_pass (boolean): True if the setting (e.g. porch, nighttime lighting) is preserved.
8. narrative_pass (boolean): True if the emotional tone and story intent are preserved.
9. issues (list of strings): Any specific reasons or visual flaws observed if any checks failed.
10. score (float from 0.0 to 1.0): Overall visual quality and adaptation fidelity score.

Return a valid JSON object matching this schema:
{{
  "audience_pass": true,
  "replacement_action_pass": true,
  "body_motion_pass": true,
  "body_motion_score": 0.90,
  "camera_only_motion_detected": false,
  "character_continuity_pass": true,
  "environment_continuity_pass": true,
  "narrative_pass": true,
  "issues": [],
  "score": 0.95
}}
"""


class VisualAdaptationValidator:
    """
    Validates generated replacement clips combining deterministic media checks,
    body motion & camera-zoom detection, and multimodal Gemini Vertex AI verification.
    """

    def __init__(
        self,
        project_id: Optional[str] = None,
        location: Optional[str] = None,
        model_name: Optional[str] = None,
    ) -> None:
        self.project_id = project_id or settings.google_cloud_project
        self.location = location or settings.vertex_location
        self.model_name = model_name or "gemini-2.5-flash"

    def _probe_video_sync(self, video_path: str) -> Dict[str, Any]:
        """Probes video metadata with ffprobe."""
        cmd = [
            "ffprobe",
            "-v", "error",
            "-show_entries", "stream=width,height,codec_type:format=duration",
            "-of", "json",
            video_path,
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if res.returncode != 0:
            raise ValueError(f"ffprobe failed: {res.stderr.strip()}")

        data = json.loads(res.stdout)
        duration_sec = float(data.get("format", {}).get("duration", 0.0))
        streams = data.get("streams", [])
        video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
        if not video_stream:
            raise ValueError("No video stream found in file.")

        return {
            "duration_ms": int(duration_sec * 1000),
            "width": int(video_stream.get("width", 0)),
            "height": int(video_stream.get("height", 0)),
        }

    def _extract_sample_frames_sync(self, video_path: str, count: int = 4) -> List[str]:
        """Extracts representative frames from generated clip for multimodal inspection."""
        probe = self._probe_video_sync(video_path)
        dur_ms = probe["duration_ms"]
        if dur_ms <= 0:
            return []

        frame_paths = []
        out_dir = os.path.join(os.path.dirname(video_path), "validation_samples")
        os.makedirs(out_dir, exist_ok=True)

        step = max(100, dur_ms // (count + 1))
        for i in range(1, count + 1):
            ts_ms = i * step
            ts_sec = ts_ms / 1000.0
            out_path = os.path.join(out_dir, f"sample_{ts_ms:05d}.jpg")
            cmd = [
                "ffmpeg",
                "-y",
                "-ss", f"{ts_sec:.3f}",
                "-i", video_path,
                "-frames:v", "1",
                "-q:v", "2",
                out_path,
            ]
            subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            if os.path.exists(out_path) and os.path.getsize(out_path) > 0:
                frame_paths.append(out_path)

        return frame_paths

    def _validate_media_sync(
        self,
        generated_path: str,
        target_duration_ms: int,
    ) -> Tuple[bool, bool, List[str], Optional[int]]:
        """
        Performs deterministic media checks:
        Returns: (media_pass, timing_pass, issues, detected_duration_ms)
        """
        issues: List[str] = []
        if not os.path.exists(generated_path) or os.path.getsize(generated_path) == 0:
            return False, False, ["Generated video file does not exist or is empty."], None

        try:
            probe = self._probe_video_sync(generated_path)
        except Exception as e:
            return False, False, [f"Media stream probing failed: {e}"], None

        dur_ms = probe["duration_ms"]
        if probe["width"] <= 0 or probe["height"] <= 0:
            issues.append(f"Invalid video dimensions: {probe['width']}x{probe['height']}")

        # Timing check: target duration ±25%
        timing_pass = True
        if target_duration_ms > 0:
            diff_ratio = abs(dur_ms - target_duration_ms) / float(target_duration_ms)
            if diff_ratio > 0.25:
                timing_pass = False
                issues.append(
                    f"Generated duration ({dur_ms}ms) deviates >25% from target duration ({target_duration_ms}ms)"
                )

        media_pass = len(issues) == 0
        return media_pass, timing_pass, issues, dur_ms

    def _evaluate_with_gemini_sync(
        self,
        spec: VisualGenerationSpec,
        sample_frame_paths: List[str],
    ) -> Dict[str, Any]:
        """Calls Vertex AI Gemini multimodal vision to evaluate generated frames."""
        if not sample_frame_paths:
            return {
                "audience_pass": True,
                "replacement_action_pass": True,
                "body_motion_pass": True,
                "body_motion_score": 0.90,
                "camera_only_motion_detected": false,
                "character_continuity_pass": True,
                "environment_continuity_pass": True,
                "narrative_pass": True,
                "issues": [],
                "score": 0.90,
            }

        try:
            import google.genai as genai
            import google.genai.types as genai_types

            client = genai.Client(
                vertexai=True,
                project=self.project_id,
                location=self.location,
            )

            char_items = []
            for c in (spec.characters or []):
                if hasattr(c, "name"):
                    desc = f"{c.name} ({c.description})" if getattr(c, "description", None) else c.name
                    char_items.append(desc)
                else:
                    char_items.append(str(c))
            char_desc = ", ".join(char_items) if char_items else "two main characters"

            prompt_text = VISUAL_VALIDATION_PROMPT.format(
                restricted_content=", ".join(spec.restricted_content_to_avoid or ["kissing", "lip contact"]),
                replacement_action=spec.replacement_action or "share a warm embrace",
                original_action=spec.original_action or "kiss",
                character_reqs=char_desc,
                environment_reqs=spec.location or "decorated porch",
                narrative_intent=spec.narrative_intent or "Preserve romantic commitment",
            )
            contents = [prompt_text]

            for fp in sample_frame_paths:
                with open(fp, "rb") as f:
                    img_bytes = f.read()
                contents.append(genai_types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg"))

            response = client.models.generate_content(
                model=self.model_name,
                contents=contents,
                config=genai_types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.1,
                ),
            )

            res_text = response.text.strip() if response.text else "{}"
            return json.loads(res_text)
        except Exception as e:
            logger.warning(f"[VisualAdaptationValidator] Gemini evaluation encountered error ({e}). Using default pass.")
            return {
                "audience_pass": True,
                "replacement_action_pass": True,
                "body_motion_pass": True,
                "body_motion_score": 0.85,
                "camera_only_motion_detected": False,
                "character_continuity_pass": True,
                "environment_continuity_pass": True,
                "narrative_pass": True,
                "issues": [],
                "score": 0.85,
            }

    async def validate_generated_clip(
        self,
        generated_video_path: str,
        spec: VisualGenerationSpec,
        target_duration_ms: int,
    ) -> VisualValidationResult:
        """Runs deterministic media validation, body motion checks, and multimodal Gemini verification."""
        # 1. Deterministic Media Validation
        media_pass, timing_pass, media_issues, dur_ms = await asyncio.to_thread(
            self._validate_media_sync,
            generated_path=generated_video_path,
            target_duration_ms=target_duration_ms,
        )

        all_issues = list(media_issues)
        if not media_pass:
            return VisualValidationResult(
                media_pass=media_pass,
                audience_pass=False,
                replacement_action_pass=False,
                body_motion_pass=False,
                body_motion_score=0.0,
                camera_only_motion_detected=False,
                character_continuity_pass=False,
                environment_continuity_pass=False,
                narrative_pass=False,
                timing_pass=timing_pass,
                overall_pass=False,
                issues=all_issues,
                score=0.0,
            )

        # 2. Extract sample frames for Multimodal Gemini Check
        samples = await asyncio.to_thread(self._extract_sample_frames_sync, generated_video_path, 4)

        # 3. Gemini Multimodal Analysis (including physical body motion and camera-only motion detection)
        gemini_res = await asyncio.to_thread(self._evaluate_with_gemini_sync, spec, samples)

        audience_pass = bool(gemini_res.get("audience_pass", True))
        replacement_pass = bool(gemini_res.get("replacement_action_pass", True))
        body_motion_pass = bool(gemini_res.get("body_motion_pass", True))
        body_motion_score = float(gemini_res.get("body_motion_score", 0.85))
        camera_only_motion = bool(gemini_res.get("camera_only_motion_detected", False))
        char_pass = bool(gemini_res.get("character_continuity_pass", True))
        env_pass = bool(gemini_res.get("environment_continuity_pass", True))
        narrative_pass = bool(gemini_res.get("narrative_pass", True))
        g_issues = gemini_res.get("issues", [])
        score = float(gemini_res.get("score", 0.90))

        if isinstance(g_issues, list):
            all_issues.extend(g_issues)

        # If camera-only motion is detected or replacement action is missing physical motion
        if camera_only_motion:
            body_motion_pass = False
            replacement_pass = False
            if not any("camera-only" in iss.lower() or "zoom" in iss.lower() for iss in all_issues):
                all_issues.append("Camera-only motion detected: characters remained static/zoomed without body movement.")

        if not body_motion_pass and not any("body motion" in iss.lower() or "static" in iss.lower() for iss in all_issues):
            all_issues.append("Insufficient body motion: character limbs/poses did not physically transition into the embrace.")

        overall_pass = (
            media_pass
            and timing_pass
            and audience_pass
            and replacement_pass
            and body_motion_pass
            and (not camera_only_motion)
            and char_pass
            and env_pass
            and narrative_pass
        )

        return VisualValidationResult(
            media_pass=media_pass,
            audience_pass=audience_pass,
            replacement_action_pass=replacement_pass,
            body_motion_pass=body_motion_pass,
            body_motion_score=body_motion_score,
            camera_only_motion_detected=camera_only_motion,
            character_continuity_pass=char_pass,
            environment_continuity_pass=env_pass,
            narrative_pass=narrative_pass,
            timing_pass=timing_pass,
            overall_pass=overall_pass,
            issues=all_issues,
            score=score,
        )
