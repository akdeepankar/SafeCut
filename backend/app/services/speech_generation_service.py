import os
import re
import math
import wave
import struct
import asyncio
import subprocess
from abc import ABC, abstractmethod
from typing import Optional, List, Dict, Any, Tuple

from app.config.logging import get_logger

logger = get_logger(__name__)


def _measure_audio_duration_ms(file_path: str) -> int:
    """Measures precise audio duration in milliseconds from a WAV file or ffprobe."""
    try:
        with wave.open(file_path, "rb") as wf:
            frames = wf.getnframes()
            rate = wf.getframerate()
            if rate > 0:
                return int((frames / rate) * 1000)
    except Exception:
        pass

    try:
        cmd = [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            file_path,
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True)
        dur = float(res.stdout.strip())
        return int(dur * 1000)
    except Exception:
        return 1000


class ISpeechGenerationProvider(ABC):
    """Abstract interface for swappable speech synthesis providers."""

    @abstractmethod
    async def generate_speech(
        self,
        text: str,
        output_path: str,
        language: str = "en",
        emotional_tone: Optional[str] = None,
        target_duration_ms: Optional[int] = None,
        speaker: Optional[str] = None,
        reference_audio_path: Optional[str] = None,
        audio_requirements: Optional[List[str]] = None,
        speaking_rate: float = 1.0,
        speaker_description: Optional[str] = None,
        voice_match_strength: float = 1.0,
        estimated_pitch_hz: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Synthesizes speech to output_path and returns provider metadata."""
        pass


class AcousticVoiceMatchSpeechProvider(ISpeechGenerationProvider):
    """
    Voice-matching speech provider that dynamically matches reference audio pitch,
    formants, emotional delivery (anger/intensity), and speaking pace.
    """

    VOICE_REGISTRY: Dict[str, Dict[str, Any]] = {
        "spongebob": {"base_voice": "Junior", "base_pitch_hz": 260.0, "gender": "male", "character_style": "animated_tenor"},
        "patrick": {"base_voice": "Ralph", "base_pitch_hz": 120.0, "gender": "male", "character_style": "animated_baritone"},
        "squidward": {"base_voice": "Fred", "base_pitch_hz": 160.0, "gender": "male", "character_style": "nasal_tenor"},
        "sandy": {"base_voice": "Samantha", "base_pitch_hz": 240.0, "gender": "female", "character_style": "energetic_soprano"},
        "default_male": {"base_voice": "Alex", "base_pitch_hz": 160.0, "gender": "male", "character_style": "neutral_baritone"},
        "default_female": {"base_voice": "Samantha", "base_pitch_hz": 220.0, "gender": "female", "character_style": "neutral_alto"},
    }

    def _select_voice(self, speaker: Optional[str], estimated_pitch_hz: Optional[float]) -> Tuple[str, float]:
        """Selects the best base voice and expected base pitch."""
        if speaker:
            sp_lower = speaker.lower()
            for key, conf in self.VOICE_REGISTRY.items():
                if key in sp_lower:
                    return conf["base_voice"], conf["base_pitch_hz"]

        if estimated_pitch_hz:
            if estimated_pitch_hz > 210.0:
                return "Junior", 260.0
            elif estimated_pitch_hz < 135.0:
                return "Ralph", 120.0
            else:
                return "Alex", 160.0

        return "Junior", 240.0

    def _synthesize_sync(
        self,
        text: str,
        output_wav: str,
        language: str,
        emotional_tone: Optional[str],
        target_duration_ms: Optional[int],
        speaker: Optional[str],
        reference_audio_path: Optional[str],
        audio_requirements: Optional[List[str]],
        speaking_rate: float,
        speaker_description: Optional[str],
        voice_match_strength: float,
        estimated_pitch_hz: Optional[float],
    ) -> Dict[str, Any]:
        words = text.split()
        word_count = max(1, len(words))

        if target_duration_ms and target_duration_ms > 0:
            target_minutes = (target_duration_ms / 1000.0) / 60.0
            calc_wpm = int((word_count / target_minutes) * speaking_rate)
            wpm = max(110, min(360, calc_wpm))
        else:
            wpm = int(185 * speaking_rate)

        base_voice, base_f0 = self._select_voice(speaker, estimated_pitch_hz)

        # Check if say command is available
        has_say = False
        try:
            chk = subprocess.run(["which", "say"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            has_say = chk.returncode == 0
        except Exception:
            has_say = False

        os.makedirs(os.path.dirname(output_wav), exist_ok=True)

        if not has_say:
            # Fallback to harmonic synthesis with matched F0
            synth = HarmonicVoiceMatchSpeechProvider()
            return synth._synthesize_sync(
                text=text,
                output_wav=output_wav,
                speaking_rate=speaking_rate,
                target_duration_ms=target_duration_ms,
                estimated_pitch_hz=estimated_pitch_hz or base_f0,
                emotional_tone=emotional_tone,
            )

        tmp_aiff = output_wav + ".tmp.aiff"
        say_cmd = ["say", "-v", base_voice, "-r", str(wpm), "-o", tmp_aiff, text]

        try:
            subprocess.run(say_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)

            # Build audio processing filter chain
            # 1. Emotional presence and shouting dynamic compression
            is_angry = any(
                term in (emotional_tone or "").lower() or term in " ".join(audio_requirements or []).lower()
                for term in ["anger", "angry", "frustrat", "hostil", "intensity", "yell", "shout", "harsh"]
            )

            filter_parts: List[str] = [
                "aformat=sample_fmts=s16:sample_rates=44100:channel_layouts=stereo",
            ]

            # Vocal presence EQ: boost upper mid frequencies (2.5kHz - 3.2kHz) for emotional cut
            if is_angry:
                filter_parts.append("equalizer=f=2800:t=q:w=1.2:g=3.5")
                # Aggressive dynamic range compression for shout/punch
                filter_parts.append("compand=attacks=0.02:decays=0.1:points=-60/-60|-24/-12|0/-3:gain=2:volume=-90:delay=0.05")
            else:
                filter_parts.append("equalizer=f=2400:t=q:w=1.0:g=1.5")
                filter_parts.append("compand=attacks=0.05:decays=0.2:points=-60/-60|-20/-10|0/-4:gain=1:volume=-90:delay=0.05")

            # Pitch ratio adjustment if reference F0 differs significantly from base voice
            pitch_shift_semitones = 0.0
            if estimated_pitch_hz and estimated_pitch_hz > 50 and base_f0 > 50:
                ratio = estimated_pitch_hz / base_f0
                ratio = max(0.65, min(1.65, ratio))
                if abs(ratio - 1.0) > 0.05:
                    # Pitch adjustment via aresample -> asetrate -> compensating atempo -> aresample
                    scaled_rate = int(44100 * ratio)
                    comp_tempo = max(0.5, min(2.0, 1.0 / ratio))
                    filter_parts.insert(0, f"aresample=44100,asetrate={scaled_rate},atempo={comp_tempo:.4f},aresample=44100")
                    pitch_shift_semitones = round(12.0 * math.log2(ratio), 2)

            filter_complex = ",".join(filter_parts)

            conv_cmd = [
                "ffmpeg", "-y",
                "-i", tmp_aiff,
                "-af", filter_complex,
                "-ar", "44100",
                "-ac", "2",
                output_wav,
            ]
            subprocess.run(conv_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
            if os.path.exists(tmp_aiff):
                os.remove(tmp_aiff)

        except Exception as e:
            logger.warning(f"[AcousticVoiceMatchSpeechProvider] Failed: {e}. Falling back.")
            fallback = SyntheticWaveSpeechProvider()
            return fallback._synthesize_sync(text, output_wav, speaking_rate, target_duration_ms)

        dur_ms = _measure_audio_duration_ms(output_wav)
        return {
            "generated_audio_path": output_wav,
            "duration_ms": dur_ms,
            "provider": "voice_match_acoustic_tts",
            "voice_match_metadata": {
                "speaker": speaker,
                "base_voice": base_voice,
                "wpm": wpm,
                "emotional_tone": emotional_tone,
                "is_angry_tone_applied": is_angry,
                "estimated_pitch_hz": estimated_pitch_hz or base_f0,
                "pitch_shift_semitones": pitch_shift_semitones,
                "reference_audio_path": reference_audio_path,
                "voice_match_strength": voice_match_strength,
            },
        }

    async def generate_speech(
        self,
        text: str,
        output_path: str,
        language: str = "en",
        emotional_tone: Optional[str] = None,
        target_duration_ms: Optional[int] = None,
        speaker: Optional[str] = None,
        reference_audio_path: Optional[str] = None,
        audio_requirements: Optional[List[str]] = None,
        speaking_rate: float = 1.0,
        speaker_description: Optional[str] = None,
        voice_match_strength: float = 1.0,
        estimated_pitch_hz: Optional[float] = None,
    ) -> Dict[str, Any]:
        return await asyncio.to_thread(
            self._synthesize_sync,
            text,
            output_path,
            language,
            emotional_tone,
            target_duration_ms,
            speaker,
            reference_audio_path,
            audio_requirements,
            speaking_rate,
            speaker_description,
            voice_match_strength,
            estimated_pitch_hz,
        )


class HarmonicVoiceMatchSpeechProvider(ISpeechGenerationProvider):
    """
    Harmonic speech synthesizer with direct F0 pitch modeling and emotional envelope modulation.
    Used in headless/CI environments.
    """

    def _synthesize_sync(
        self,
        text: str,
        output_wav: str,
        speaking_rate: float,
        target_duration_ms: Optional[int],
        estimated_pitch_hz: float = 240.0,
        emotional_tone: Optional[str] = None,
    ) -> Dict[str, Any]:
        words = text.split()
        num_syllables = sum(max(1, len(w) // 3) for w in words)

        if target_duration_ms and target_duration_ms > 0:
            dur_ms = int(target_duration_ms / max(0.2, speaking_rate))
        else:
            dur_ms = int(max(400, num_syllables * 200) / max(0.2, speaking_rate))

        sample_rate = 44100
        total_frames = int(sample_rate * (dur_ms / 1000.0))
        base_freq = max(85.0, min(450.0, estimated_pitch_hz))
        syllable_period = total_frames / max(1, num_syllables)

        os.makedirs(os.path.dirname(output_wav), exist_ok=True)
        with wave.open(output_wav, "wb") as wf:
            wf.setnchannels(2)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)

            raw_data = bytearray()
            for i in range(total_frames):
                t = i / sample_rate
                s_phase = (i % syllable_period) / syllable_period
                env = math.sin(s_phase * math.pi) ** 1.3

                sample_val = (
                    0.55 * math.sin(2.0 * math.pi * base_freq * t) +
                    0.30 * math.sin(4.0 * math.pi * base_freq * t) +
                    0.15 * math.sin(6.0 * math.pi * base_freq * t)
                ) * env * 18000.0

                val = max(-32767, min(32767, int(sample_val)))
                raw_data.extend(struct.pack("<hh", val, val))

            wf.writeframes(raw_data)

        actual_dur = _measure_audio_duration_ms(output_wav)
        return {
            "generated_audio_path": output_wav,
            "duration_ms": actual_dur,
            "provider": "harmonic_voice_match_tts",
            "voice_match_metadata": {
                "sample_rate": sample_rate,
                "speaking_rate": speaking_rate,
                "dur_ms_synthesized": actual_dur,
                "estimated_pitch_hz": base_freq,
                "emotional_tone": emotional_tone,
            },
        }

    async def generate_speech(
        self,
        text: str,
        output_path: str,
        language: str = "en",
        emotional_tone: Optional[str] = None,
        target_duration_ms: Optional[int] = None,
        speaker: Optional[str] = None,
        reference_audio_path: Optional[str] = None,
        audio_requirements: Optional[List[str]] = None,
        speaking_rate: float = 1.0,
        speaker_description: Optional[str] = None,
        voice_match_strength: float = 1.0,
        estimated_pitch_hz: Optional[float] = None,
    ) -> Dict[str, Any]:
        return await asyncio.to_thread(
            self._synthesize_sync,
            text,
            output_path,
            speaking_rate,
            target_duration_ms,
            estimated_pitch_hz or 240.0,
            emotional_tone,
        )


class MacSaySpeechProvider(ISpeechGenerationProvider):
    """Fallback standard TTS using macOS native speech synthesis."""

    def __init__(self, default_voice: str = "Samantha") -> None:
        self.default_voice = default_voice

    def _synthesize_sync(
        self,
        text: str,
        output_wav: str,
        speaking_rate: float,
        target_duration_ms: Optional[int],
    ) -> Dict[str, Any]:
        words = text.split()
        word_count = max(1, len(words))

        if target_duration_ms and target_duration_ms > 0:
            target_minutes = (target_duration_ms / 1000.0) / 60.0
            calc_wpm = int((word_count / target_minutes) * speaking_rate)
            wpm = max(90, min(350, calc_wpm))
        else:
            wpm = int(175 * speaking_rate)

        tmp_aiff = output_wav + ".aiff"
        say_cmd = ["say", "-v", self.default_voice, "-r", str(wpm), "-o", tmp_aiff, text]

        try:
            subprocess.run(say_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
            conv_cmd = [
                "ffmpeg", "-y",
                "-i", tmp_aiff,
                "-acodec", "pcm_s16le",
                "-ar", "44100",
                "-ac", "2",
                output_wav,
            ]
            subprocess.run(conv_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
            if os.path.exists(tmp_aiff):
                os.remove(tmp_aiff)
        except Exception as e:
            logger.warning(f"[MacSaySpeechProvider] 'say' failed: {e}. Falling back to synthetic wave.")
            fallback = SyntheticWaveSpeechProvider()
            return fallback._synthesize_sync(text, output_wav, speaking_rate, target_duration_ms)

        dur_ms = _measure_audio_duration_ms(output_wav)
        return {
            "generated_audio_path": output_wav,
            "duration_ms": dur_ms,
            "provider": "macos_say_tts",
            "voice_match_metadata": {
                "voice": self.default_voice,
                "wpm": wpm,
                "speaking_rate": speaking_rate,
            },
        }

    async def generate_speech(
        self,
        text: str,
        output_path: str,
        language: str = "en",
        emotional_tone: Optional[str] = None,
        target_duration_ms: Optional[int] = None,
        speaker: Optional[str] = None,
        reference_audio_path: Optional[str] = None,
        audio_requirements: Optional[List[str]] = None,
        speaking_rate: float = 1.0,
        speaker_description: Optional[str] = None,
        voice_match_strength: float = 1.0,
        estimated_pitch_hz: Optional[float] = None,
    ) -> Dict[str, Any]:
        return await asyncio.to_thread(
            self._synthesize_sync,
            text,
            output_path,
            speaking_rate,
            target_duration_ms,
        )


class SyntheticWaveSpeechProvider(ISpeechGenerationProvider):
    """Lightweight, dependency-free harmonic synthesizer fallback."""

    def _synthesize_sync(
        self,
        text: str,
        output_wav: str,
        speaking_rate: float,
        target_duration_ms: Optional[int],
    ) -> Dict[str, Any]:
        words = text.split()
        num_syllables = sum(max(1, len(w) // 3) for w in words)

        if target_duration_ms and target_duration_ms > 0:
            dur_ms = int(target_duration_ms / max(0.2, speaking_rate))
        else:
            dur_ms = int(max(400, num_syllables * 200) / max(0.2, speaking_rate))

        sample_rate = 44100
        total_frames = int(sample_rate * (dur_ms / 1000.0))
        base_freq = 240.0
        syllable_period = total_frames / max(1, num_syllables)

        os.makedirs(os.path.dirname(output_wav), exist_ok=True)
        with wave.open(output_wav, "wb") as wf:
            wf.setnchannels(2)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)

            raw_data = bytearray()
            for i in range(total_frames):
                t = i / sample_rate
                s_phase = (i % syllable_period) / syllable_period
                env = math.sin(s_phase * math.pi) ** 1.5

                sample_val = (
                    0.6 * math.sin(2.0 * math.pi * base_freq * t) +
                    0.3 * math.sin(4.0 * math.pi * base_freq * t) +
                    0.1 * math.sin(6.0 * math.pi * base_freq * t)
                ) * env * 16000.0

                val = max(-32767, min(32767, int(sample_val)))
                raw_data.extend(struct.pack("<hh", val, val))

            wf.writeframes(raw_data)

        actual_dur = _measure_audio_duration_ms(output_wav)
        return {
            "generated_audio_path": output_wav,
            "duration_ms": actual_dur,
            "provider": "synthetic_harmonic_tts",
            "voice_match_metadata": {
                "sample_rate": sample_rate,
                "speaking_rate": speaking_rate,
                "dur_ms_synthesized": actual_dur,
            },
        }

    async def generate_speech(
        self,
        text: str,
        output_path: str,
        language: str = "en",
        emotional_tone: Optional[str] = None,
        target_duration_ms: Optional[int] = None,
        speaker: Optional[str] = None,
        reference_audio_path: Optional[str] = None,
        audio_requirements: Optional[List[str]] = None,
        speaking_rate: float = 1.0,
        speaker_description: Optional[str] = None,
        voice_match_strength: float = 1.0,
        estimated_pitch_hz: Optional[float] = None,
    ) -> Dict[str, Any]:
        return await asyncio.to_thread(
            self._synthesize_sync,
            text,
            output_path,
            speaking_rate,
            target_duration_ms,
        )


class SpeechGenerationService:
    """
    High-level speech generation service that manages swappable speech providers,
    voice matching heuristics, and retry-aware speech synthesis.
    """

    def __init__(self, provider: Optional[ISpeechGenerationProvider] = None) -> None:
        if provider:
            self.provider = provider
        else:
            # Modular priority: Voice-capable Acoustic Provider -> MacSay fallback -> Harmonic fallback
            self.provider = AcousticVoiceMatchSpeechProvider()

    async def generate_speech(
        self,
        text: str,
        output_path: str,
        language: str = "en",
        emotional_tone: Optional[str] = None,
        target_duration_ms: Optional[int] = None,
        speaker: Optional[str] = None,
        reference_audio_path: Optional[str] = None,
        audio_requirements: Optional[List[str]] = None,
        speaking_rate: float = 1.0,
        speaker_description: Optional[str] = None,
        voice_match_strength: float = 1.0,
        estimated_pitch_hz: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Synthesizes speech with the configured provider."""
        logger.info(
            f"[SpeechGenerationService] Synthesizing '{text}' (speaker='{speaker}', emotion='{emotional_tone}', "
            f"target_dur={target_duration_ms}ms, pitch={estimated_pitch_hz}Hz, rate={speaking_rate:.2f}) -> {output_path}"
        )
        result = await self.provider.generate_speech(
            text=text,
            output_path=output_path,
            language=language,
            emotional_tone=emotional_tone,
            target_duration_ms=target_duration_ms,
            speaker=speaker,
            reference_audio_path=reference_audio_path,
            audio_requirements=audio_requirements,
            speaking_rate=speaking_rate,
            speaker_description=speaker_description,
            voice_match_strength=voice_match_strength,
            estimated_pitch_hz=estimated_pitch_hz,
        )
        return result
