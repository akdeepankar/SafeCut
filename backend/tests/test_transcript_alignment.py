import pytest
from app.models.transcript import Transcript, TranscriptSegment, TranscriptionMethod, TranscriptionStatus
from app.services.transcript_alignment_service import (
    TranscriptAlignmentService,
    _deduplicate_phrases,
)


def test_deduplicate_phrases():
    phrases = [
        "that dream that you have",
        "that dream that you have in your mind",
        "that it is possible",
    ]
    deduped = _deduplicate_phrases(phrases)
    assert len(deduped) == 2
    assert "that dream that you have in your mind" in deduped[0]
    assert "that it is possible" in deduped[1]


def test_align_transcript_to_scene():
    service = TranscriptAlignmentService()

    transcript = Transcript(
        video_id="vid_test_alignment",
        status=TranscriptionStatus.TRANSCRIBED,
        language="en",
        method=TranscriptionMethod.CAPTIONS,
        segments=[
            TranscriptSegment(
                segment_id="seg_001",
                start_ms=0,
                end_ms=4000,
                text="I don't know what that dream is",
            ),
            TranscriptSegment(
                segment_id="seg_002",
                start_ms=4100,
                end_ms=8000,
                text="that you have in your mind.",
            ),
            TranscriptSegment(
                segment_id="seg_003",
                start_ms=8500,
                end_ms=12000,
                text="No matter how disappointing it might have been.",
            ),
        ],
    )

    # Interval 1: 0ms to 8200ms -> matches seg_001 and seg_002
    res1 = service.align_transcript_to_scene(transcript, scene_start_ms=0, scene_end_ms=8200)
    assert res1.dialogue_segment_ids == ["seg_001", "seg_002"]
    assert "I don't know what that dream is that you have in your mind." in res1.text

    # Interval 2: 8200ms to 15000ms -> matches seg_003
    res2 = service.align_transcript_to_scene(transcript, scene_start_ms=8200, scene_end_ms=15000)
    assert res2.dialogue_segment_ids == ["seg_003"]
    assert res2.text == "No matter how disappointing it might have been."

    # Interval 3: 20000ms to 25000ms -> no overlap
    res3 = service.align_transcript_to_scene(transcript, scene_start_ms=20000, scene_end_ms=25000)
    assert res3.dialogue_segment_ids == []
    assert res3.text == ""
