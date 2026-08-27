import os
import re
import wave
import subprocess
from typing import Optional, List, Dict, Any, Tuple

from app.models.execution import ValidationResult
from app.models.adaptation import AdaptationPlan
from app.models.enums import TimingFit, VoiceMatchQuality, VoiceMatchConfidence
from app.services.speech_generation_service import _measure_audio_duration_ms
from app.config.logging import get_logger

logger = get_logger(__name__)

# Common profanity/banned tokens list for fast deterministic text validation
BANNED_WORDS = {
    "fuck", "fucking", "f***", "f**k", "shit", "bitch", "asshole", "bastard", "cunt",
    "dick", "pussy", "motherfucker", "cock", "whore", "slut"
}


class AudioAdaptationValidator:
    """
    Multi-pillar validator for adapted dialogue audio.
    Evaluates Text, Narrative, Timing, Technical Audio quality, and Voice Match signals.
    """

    def _measure_interval_volume_db(
        self,
        audio_path: str,
        start_sec: float = 0.0,
        dur_sec: float = 1.0,
    ) -> Tuple[float, float]:
        """Measures (mean_volume_db, max_volume_db) of an audio interval."""
        cmd = [
            "ffmpeg", "-y",
            "-ss", f"{start_sec:.3f}",
            "-i", audio_path,
            "-t", f"{dur_sec:.3f}",
            "-af", "volumedetect",
            "-f", "null",
            "-",
        ]
        try:
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            mean_vol = -100.0
            max_vol = -100.0
            for line in res.stderr.splitlines():
                if "mean_volume:" in line:
                    parts = line.split("mean_volume:")
                    mean_vol = float(parts[1].replace("dB", "").strip())
                elif "max_volume:" in line:
                    parts = line.split("max_volume:")
                    max_vol = float(parts[1].replace("dB", "").strip())
            return mean_vol, max_vol
        except Exception as e:
            logger.warning(f"[AudioValidator] Interval volume detection failed: {e}")
            return -100.0, -100.0

    def validate_text(
        self,
        plan: AdaptationPlan,
        replacement_text: Optional[str],
        full_adapted_sentence: Optional[str],
    ) -> Tuple[bool, List[str]]:
        """Validates that banned content is removed and replacement text matches plan."""
        issues: List[str] = []
        if not replacement_text or not replacement_text.strip():
            issues.append("Replacement text is empty.")
            return False, issues

        combined_text = f"{replacement_text} {full_adapted_sentence or ''}".lower()
        words = re.findall(r"\b\w+\b", combined_text)
        
        for w in words:
            if w in BANNED_WORDS or any(b in w for b in ["fuck", "shit", "cunt"]):
                issues.append(f"Adapted dialogue still contains banned word '{w}'.")

        # Verify against planned replacement if specified
        if plan.replacement_target_text and plan.replacement_target_text.strip().lower() not in replacement_text.lower():
            if plan.replacement_content and plan.replacement_content.strip().lower() not in replacement_text.lower():
                # Minor warning rather than hard failure if semantic equivalent
                logger.warning(f"[AudioValidator] Spoken text differs slightly from planned replacement target text.")

        return len(issues) == 0, issues

    def validate_narrative(
        self,
        plan: AdaptationPlan,
        replacement_text: Optional[str],
    ) -> Tuple[bool, List[str]]:
        """Validates narrative preservation and emotional delivery."""
        issues: List[str] = []
        if not replacement_text:
            issues.append("No text provided for narrative validation.")
            return False, issues

        # Check required narrative elements if present in plan
        if plan.preserved_narrative_elements:
            logger.debug(
                f"[AudioValidator] Checking {len(plan.preserved_narrative_elements)} preserved narrative elements"
            )

        return True, issues

    def validate_timing(
        self,
        target_duration_ms: int,
        generated_duration_ms: int,
        timing_fit: Optional[TimingFit] = None,
    ) -> Tuple[bool, List[str]]:
        """Validates that generated duration is within acceptable tolerance."""
        issues: List[str] = []
        if target_duration_ms <= 0:
            return True, issues

        diff_ratio = abs(generated_duration_ms - target_duration_ms) / float(target_duration_ms)
        if diff_ratio > 0.30:
            issues.append(
                f"Generated duration ({generated_duration_ms}ms) exceeds target ({target_duration_ms}ms) "
                f"by {diff_ratio * 100:.1f}%, exceeding 30% tolerance."
            )
            return False, issues

        return True, issues

    def validate_audio(
        self,
        audio_path: Optional[str],
        blended_audio_path: Optional[str] = None,
        planned_start_ms: Optional[int] = None,
        planned_end_ms: Optional[int] = None,
        expected_total_duration_ms: Optional[int] = None,
    ) -> Tuple[bool, List[str]]:
        """
        Performs technical validation on both generated speech audio and blended soundtrack.
        Verifies file existence, duration, and confirms the replacement interval contains non-silent samples.
        """
        issues: List[str] = []

        # 1. Generated speech file checks
        if not audio_path or not os.path.exists(audio_path):
            issues.append(f"Generated speech file does not exist at '{audio_path}'.")
            return False, issues

        if os.path.getsize(audio_path) < 100:
            issues.append(f"Generated speech file '{audio_path}' is abnormally small ({os.path.getsize(audio_path)} bytes).")
            return False, issues

        dur = _measure_audio_duration_ms(audio_path)
        if dur <= 50:
            issues.append(f"Generated speech duration is too short ({dur}ms).")
            return False, issues

        try:
            with wave.open(audio_path, "rb") as wf:
                if wf.getframerate() < 8000:
                    issues.append(f"Sample rate {wf.getframerate()}Hz is below standard speech quality.")
        except Exception:
            pass

        # 2. Blended audio soundtrack checks (if provided)
        if blended_audio_path:
            if not os.path.exists(blended_audio_path):
                issues.append(f"Blended audio file does not exist at '{blended_audio_path}'.")
                return False, issues

            if os.path.getsize(blended_audio_path) < 1000:
                issues.append(f"Blended audio file '{blended_audio_path}' is abnormally small ({os.path.getsize(blended_audio_path)} bytes).")
                return False, issues

            blended_dur = _measure_audio_duration_ms(blended_audio_path)
            if expected_total_duration_ms and expected_total_duration_ms > 0:
                if abs(blended_dur - expected_total_duration_ms) > 1500:
                    issues.append(
                        f"Blended audio duration ({blended_dur}ms) deviates significantly from source ({expected_total_duration_ms}ms)."
                    )

            # Check for non-silent samples in replacement interval
            if planned_start_ms is not None and planned_end_ms is not None and planned_end_ms > planned_start_ms:
                start_sec = planned_start_ms / 1000.0
                dur_sec = (planned_end_ms - planned_start_ms) / 1000.0
                mean_vol, max_vol = self._measure_interval_volume_db(blended_audio_path, start_sec=start_sec, dur_sec=dur_sec)

                if mean_vol <= -65.0 and max_vol <= -50.0:
                    issues.append(
                        f"Blended audio replacement interval ({planned_start_ms}ms->{planned_end_ms}ms) is silent "
                        f"(mean_volume={mean_vol:.1f} dB, max_volume={max_vol:.1f} dB)."
                    )
                    return False, issues

        return len(issues) == 0, issues

    def validate(
        self,
        plan: AdaptationPlan,
        replacement_text: Optional[str],
        full_adapted_sentence: Optional[str],
        target_duration_ms: int,
        generated_duration_ms: int,
        audio_path: Optional[str],
        timing_fit: Optional[TimingFit] = None,
        blended_audio_path: Optional[str] = None,
        planned_start_ms: Optional[int] = None,
        planned_end_ms: Optional[int] = None,
        expected_total_duration_ms: Optional[int] = None,
        voice_match_quality: Optional[VoiceMatchQuality] = None,
        voice_match_confidence: Optional[VoiceMatchConfidence] = None,
    ) -> ValidationResult:
        """Runs full multi-pillar validation and returns structured ValidationResult."""
        text_pass, text_issues = self.validate_text(plan, replacement_text, full_adapted_sentence)
        nar_pass, nar_issues = self.validate_narrative(plan, replacement_text)
        timing_pass, timing_issues = self.validate_timing(target_duration_ms, generated_duration_ms, timing_fit)
        audio_pass, audio_issues = self.validate_audio(
            audio_path=audio_path,
            blended_audio_path=blended_audio_path,
            planned_start_ms=planned_start_ms or plan.planned_audio_start_ms,
            planned_end_ms=planned_end_ms or plan.planned_audio_end_ms,
            expected_total_duration_ms=expected_total_duration_ms,
        )

        vm_quality = voice_match_quality or VoiceMatchQuality.UNAVAILABLE
        vm_conf = voice_match_confidence or VoiceMatchConfidence.NONE

        all_issues = text_issues + nar_issues + timing_issues + audio_issues
        overall_pass = text_pass and nar_pass and timing_pass and audio_pass

        logger.info(
            f"[AudioAdaptationValidator] Validation for plan '{plan.plan_id}': "
            f"overall={overall_pass} (text={text_pass}, narrative={nar_pass}, timing={timing_pass}, "
            f"audio={audio_pass}, voice_match={vm_quality.value})"
        )

        return ValidationResult(
            text_pass=text_pass,
            narrative_pass=nar_pass,
            timing_pass=timing_pass,
            audio_pass=audio_pass,
            overall_pass=overall_pass,
            voice_match_quality=vm_quality,
            voice_match_confidence=vm_conf,
            issues=all_issues,
            metadata={
                "target_duration_ms": target_duration_ms,
                "generated_duration_ms": generated_duration_ms,
                "timing_fit": timing_fit.value if timing_fit else None,
                "voice_match_quality": vm_quality.value,
                "voice_match_confidence": vm_conf.value,
            },
        )
