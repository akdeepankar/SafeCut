import pytest
from app.models.transcript import TranscriptSegment, TranscriptWord
from app.services.language_timestamp_aligner import LanguageTimestampAligner
from app.services.visual_interval_verification_service import VisualIntervalVerificationService


def test_word_level_exact_matching():
    words = [
        TranscriptWord(word="What", start_ms=1000, end_ms=1200),
        TranscriptWord(word="the", start_ms=1210, end_ms=1300),
        TranscriptWord(word="damn", start_ms=1350, end_ms=1600),
        TranscriptWord(word="hell", start_ms=1620, end_ms=1900),
        TranscriptWord(word="is", start_ms=1920, end_ms=2000),
        TranscriptWord(word="going", start_ms=2020, end_ms=2300),
        TranscriptWord(word="on", start_ms=2320, end_ms=2500),
    ]
    segment = TranscriptSegment(
        segment_id="seg_001",
        start_ms=1000,
        end_ms=2500,
        text="What the damn hell is going on",
        words=words,
    )

    # 1. Single bad word
    s_ms, e_ms, is_word = LanguageTimestampAligner.align_language_detection(
        target_phrase="damn",
        segments=[segment],
        scene_start_ms=0,
        scene_end_ms=5000,
    )
    assert is_word is True
    assert s_ms == 1350
    assert e_ms == 1600

    # 2. Multi-word bad phrase
    s_ms, e_ms, is_word = LanguageTimestampAligner.align_language_detection(
        target_phrase="damn hell",
        segments=[segment],
        scene_start_ms=0,
        scene_end_ms=5000,
    )
    assert is_word is True
    assert s_ms == 1350
    assert e_ms == 1900


def test_segment_level_fallback_when_no_words():
    segment = TranscriptSegment(
        segment_id="seg_002",
        start_ms=12000,
        end_ms=15000,
        text="Get out of here right now",
        words=[],
    )

    s_ms, e_ms, is_word = LanguageTimestampAligner.align_language_detection(
        target_phrase="out of here",
        segments=[segment],
        scene_start_ms=10000,
        scene_end_ms=20000,
    )
    assert is_word is False
    assert s_ms == 12000
    assert e_ms == 15000


def test_visual_interval_refinement():
    # Normal in-bounds
    s, e = VisualIntervalVerificationService.refine_visual_interval(
        candidate_start_ms=2500,
        candidate_end_ms=4500,
        scene_start_ms=1000,
        scene_end_ms=8000,
    )
    assert s == 2500
    assert e == 4500

    # Out of bounds clamping
    s, e = VisualIntervalVerificationService.refine_visual_interval(
        candidate_start_ms=500,
        candidate_end_ms=10000,
        scene_start_ms=1000,
        scene_end_ms=8000,
    )
    assert s == 1000
    assert e == 8000
