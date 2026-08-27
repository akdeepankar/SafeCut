import pytest
from app.models.transcript import (
    Transcript,
    TranscriptSegment,
    TranscriptWord,
    TranscriptionMethod,
    TranscriptionStatus,
)
from app.services.dialogue_context_service import DialogueContextService, DialogueContext


def test_dialogue_context_extraction_with_word_timestamps():
    words = [
        TranscriptWord(text="Shut", start_ms=1000, end_ms=1300),
        TranscriptWord(text="the", start_ms=1300, end_ms=1450),
        TranscriptWord(text="fuck", start_ms=1450, end_ms=1800),
        TranscriptWord(text="up", start_ms=1800, end_ms=2100),
        TranscriptWord(text="Patrick!", start_ms=2100, end_ms=2600),
    ]
    segment = TranscriptSegment(
        segment_id="seg_001",
        start_ms=1000,
        end_ms=2600,
        text="Shut the fuck up Patrick!",
        speaker="SpongeBob",
        words=words,
    )
    transcript = Transcript(
        video_id="vid_test_01",
        language="en",
        status=TranscriptionStatus.TRANSCRIBED,
        method=TranscriptionMethod.CAPTIONS,
        segments=[segment],
    )

    # Detect the profanity word "fuck"
    ctx = DialogueContextService.extract_dialogue_context(
        transcript=transcript,
        detection_start_ms=1450,
        detection_end_ms=1800,
        detection_description="fuck",
    )

    assert ctx.before_text == "Shut the"
    assert ctx.target_text == "fuck"
    assert ctx.after_text == "up Patrick!"
    assert ctx.full_original_sentence == "Shut the fuck up Patrick!"
    assert ctx.speaker == "SpongeBob"
    assert ctx.target_start_ms == 1450
    assert ctx.target_end_ms == 1800

    # Test phrase boundaries
    p_start, p_end = ctx.get_phrase_boundaries(num_words_before=1, num_words_after=1)
    assert p_start == 1300  # "the"
    assert p_end == 2100    # "up"

    # Test sentence boundaries
    s_start, s_end = ctx.get_sentence_boundaries()
    assert s_start == 1000
    assert s_end == 2600


def test_dialogue_context_extraction_without_words():
    segment = TranscriptSegment(
        segment_id="seg_002",
        start_ms=5000,
        end_ms=7500,
        text="What the hell are you doing?",
        speaker="Squidward",
        words=[],
    )
    transcript = Transcript(
        video_id="vid_test_02",
        language="en",
        status=TranscriptionStatus.TRANSCRIBED,
        method=TranscriptionMethod.CAPTIONS,
        segments=[segment],
    )

    ctx = DialogueContextService.extract_dialogue_context(
        transcript=transcript,
        detection_start_ms=5500,
        detection_end_ms=6000,
        detection_description="hell",
    )

    assert ctx.target_text == "hell"
    assert "What the" in ctx.before_text
    assert "are you doing?" in ctx.after_text
    assert ctx.full_original_sentence == "What the hell are you doing?"
    assert ctx.segment_start_ms == 5000
    assert ctx.segment_end_ms == 7500


def test_dialogue_context_fallback_no_transcript():
    ctx = DialogueContextService.extract_dialogue_context(
        transcript=None,
        detection_start_ms=3000,
        detection_end_ms=4000,
        detection_description="Go away!",
        scene_transcript="Go away right now!",
    )

    assert ctx.full_original_sentence == "Go away right now!"
    assert ctx.target_start_ms == 3000
    assert ctx.target_end_ms == 4000
