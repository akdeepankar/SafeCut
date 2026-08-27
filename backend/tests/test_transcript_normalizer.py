import pytest
from app.services.transcript_normalizer import (
    TranscriptNormalizer,
    clean_text,
    timestamp_str_to_ms,
    seconds_to_ms,
)
from app.models.transcript import TranscriptionMethod, TranscriptionStatus
from app.core.exceptions import TranscriptionError


def test_clean_text():
    assert clean_text("<c.colorE5E5E5>Hello &amp; welcome</c>") == "Hello & welcome"
    assert clean_text("  <b>Bold</b>   Text  \n  ") == "Bold Text"
    assert clean_text("") == ""
    assert clean_text(None) == ""


def test_timestamp_conversions():
    # seconds_to_ms
    assert seconds_to_ms(1.5) == 1500
    assert seconds_to_ms(0.0) == 0
    assert seconds_to_ms(120.456) == 120456

    # timestamp_str_to_ms
    assert timestamp_str_to_ms("00:01:23.456") == 83456
    assert timestamp_str_to_ms("01:23.456") == 83456
    assert timestamp_str_to_ms("01:23,456") == 83456
    assert timestamp_str_to_ms("12.5") == 12500
    assert timestamp_str_to_ms("invalid") == 0


def test_normalize_segments_valid():
    normalizer = TranscriptNormalizer()
    raw_segments = [
        {
            "start": 0.0,
            "end": 4.2,
            "text": "Where are you going?",
            "words": [
                {"word": "Where", "start": 0.0, "end": 0.4},
                {"word": "are", "start": 0.41, "end": 0.6},
                {"word": "you", "start": 0.61, "end": 0.8},
                {"word": "going?", "start": 0.81, "end": 1.2},
            ],
        },
        {
            "start_ms": 4500,
            "end_ms": 7000,
            "text": "I am heading home.",
            "words": [],
        },
    ]

    transcript = normalizer.normalize_segments(
        raw_segments=raw_segments,
        video_id="vid_test_123",
        language="en",
        method=TranscriptionMethod.CAPTIONS,
    )

    assert transcript.video_id == "vid_test_123"
    assert transcript.status == TranscriptionStatus.TRANSCRIBED
    assert transcript.language == "en"
    assert transcript.method == TranscriptionMethod.CAPTIONS
    assert len(transcript.segments) == 2

    # Segment 1 assertions
    seg1 = transcript.segments[0]
    assert seg1.segment_id == "seg_001"
    assert seg1.start_ms == 0
    assert seg1.end_ms == 4200
    assert seg1.text == "Where are you going?"
    assert len(seg1.words) == 4
    assert seg1.words[0].text == "Where"
    assert seg1.words[0].start_ms == 0
    assert seg1.words[0].end_ms == 400

    # Segment 2 assertions
    seg2 = transcript.segments[1]
    assert seg2.segment_id == "seg_002"
    assert seg2.start_ms == 4500
    assert seg2.end_ms == 7000
    assert seg2.text == "I am heading home."


def test_normalize_segments_empty_rejection():
    normalizer = TranscriptNormalizer()

    # Empty segment list
    with pytest.raises(TranscriptionError):
        normalizer.normalize_segments(
            raw_segments=[],
            video_id="vid_test_123",
            language="en",
            method=TranscriptionMethod.CAPTIONS,
        )

    # Whitespace only segment list
    with pytest.raises(TranscriptionError):
        normalizer.normalize_segments(
            raw_segments=[{"text": "   ", "start": 0.0, "end": 1.0}],
            video_id="vid_test_123",
            language="en",
            method=TranscriptionMethod.CAPTIONS,
        )


def test_normalize_segments_missing_video_id():
    normalizer = TranscriptNormalizer()
    with pytest.raises(TranscriptionError):
        normalizer.normalize_segments(
            raw_segments=[{"text": "Valid text", "start": 0.0, "end": 1.0}],
            video_id="",
            language="en",
            method=TranscriptionMethod.CAPTIONS,
        )
