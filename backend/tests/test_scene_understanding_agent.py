import pytest
from unittest.mock import AsyncMock, MagicMock
from contextlib import asynccontextmanager

from app.agents.scene_understanding_agent import SceneUnderstandingAgent
from app.repositories.memory.video_repository import InMemoryVideoRepository
from app.repositories.memory.transcript_repository import InMemoryTranscriptRepository
from app.repositories.memory.scene_repository import InMemorySceneRepository
from app.models.video import VideoRecord
from app.models.enums import VideoStatus, VideoSource
from app.models.transcript import Transcript, TranscriptSegment, TranscriptionMethod, TranscriptionStatus
from app.models.scene import Scene, Character, CandidateSceneBoundary
from app.services.media_download_service import MediaDownloadService
from app.services.scene_detection_service import SceneDetectionService
from app.services.frame_extraction_service import FrameExtractionService
from app.services.transcript_alignment_service import TranscriptAlignmentService
from app.services.scene_merge_service import SceneMergeService
from app.services.gemini_service import GeminiSceneAnalysisService
from app.core.exceptions import VideoNotFoundError, TranscriptionRequiredError, SceneAnalysisError


@pytest.fixture
def agent_setup():
    v_repo = InMemoryVideoRepository()
    t_repo = InMemoryTranscriptRepository()
    s_repo = InMemorySceneRepository()

    media_svc = MagicMock(spec=MediaDownloadService)
    detection_svc = MagicMock(spec=SceneDetectionService)
    frame_svc = MagicMock(spec=FrameExtractionService)
    alignment_svc = TranscriptAlignmentService()
    merge_svc = SceneMergeService()
    gemini_svc = MagicMock(spec=GeminiSceneAnalysisService)

    agent = SceneUnderstandingAgent(
        video_repository=v_repo,
        transcript_repository=t_repo,
        scene_repository=s_repo,
        media_service=media_svc,
        detection_service=detection_svc,
        frame_service=frame_svc,
        alignment_service=alignment_svc,
        merge_service=merge_svc,
        gemini_service=gemini_svc,
    )

    return v_repo, t_repo, s_repo, media_svc, detection_svc, frame_svc, gemini_svc, agent


@pytest.mark.asyncio
async def test_agent_missing_video(agent_setup):
    *_, agent = agent_setup
    with pytest.raises(VideoNotFoundError):
        await agent.run("vid_nonexistent")


@pytest.mark.asyncio
async def test_agent_missing_transcript(agent_setup):
    v_repo, _, _, _, _, _, _, agent = agent_setup

    record = VideoRecord(
        video_id="vid_no_transcript",
        external_id="dQw4w9WgXcQ",
        source=VideoSource.YOUTUBE,
        source_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        title="Sample Video",
        duration_ms=60000,
        thumbnail_url="https://example.com/thumb.jpg",
        status=VideoStatus.IMPORTED,
    )
    await v_repo.save(record)

    with pytest.raises(TranscriptionRequiredError):
        await agent.run("vid_no_transcript")


@pytest.mark.asyncio
async def test_agent_successful_scene_understanding_merging(agent_setup):
    v_repo, t_repo, s_repo, media_svc, detection_svc, frame_svc, gemini_svc, agent = agent_setup

    video_id = "vid_success_scenes"

    # 1. Video record
    record = VideoRecord(
        video_id=video_id,
        external_id="dQw4w9WgXcQ",
        source=VideoSource.YOUTUBE,
        source_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        title="Motivational Speech",
        duration_ms=30000,
        thumbnail_url="https://example.com/thumb.jpg",
        status=VideoStatus.TRANSCRIBED,
    )
    await v_repo.save(record)

    # 2. Transcript
    transcript = Transcript(
        video_id=video_id,
        status=TranscriptionStatus.TRANSCRIBED,
        language="en",
        method=TranscriptionMethod.CAPTIONS,
        segments=[
            TranscriptSegment(
                segment_id="seg_001",
                start_ms=0,
                end_ms=8000,
                text="Never give up on your dreams.",
            ),
            TranscriptSegment(
                segment_id="seg_002",
                start_ms=8500,
                end_ms=18000,
                text="Because anything is achievable.",
            ),
            TranscriptSegment(
                segment_id="seg_003",
                start_ms=20000,
                end_ms=28000,
                text="Keep running towards the finish line.",
            ),
        ],
    )
    await t_repo.save(transcript)

    # 3. Media access context manager
    @asynccontextmanager
    async def mock_access_video(url, vid):
        yield "/tmp/mock_video.mp4"

    media_svc.access_video_media = mock_access_video

    # 4. Candidate boundaries (3 candidate shots)
    detection_svc.detect_scenes_async = AsyncMock(
        return_value=[
            CandidateSceneBoundary(start_ms=0, end_ms=8200),
            CandidateSceneBoundary(start_ms=8200, end_ms=19000),
            CandidateSceneBoundary(start_ms=19000, end_ms=30000),
        ]
    )

    # 5. Frame extraction
    frame_svc.extract_representative_frames = MagicMock(return_value=["/tmp/frame_1.jpg", "/tmp/frame_2.jpg"])

    # 6. Gemini responses
    # Shot 1: Indoor stage close-up
    gemini_scene_1 = Scene(
        scene_id="cand_001",
        video_id=video_id,
        start_ms=0,
        end_ms=8200,
        summary="Speaker introduces the topic directly to camera.",
        characters=[Character(name="unknown_male_1", description="Male speaker")],
        location="indoor stage",
        actions=["speaking"],
        dialogue_segment_ids=["seg_001"],
        transcript="Never give up on your dreams.",
        emotional_tone="motivational",
        narrative_purpose="Hook the viewer",
        visual_description="Medium shot on stage",
        important_objects=[],
        continues_previous_scene=False,
    )

    # Shot 2: Indoor stage wide (continues scene 1)
    gemini_scene_2 = Scene(
        scene_id="cand_002",
        video_id=video_id,
        start_ms=8200,
        end_ms=19000,
        summary="Speaker concludes with closing advice.",
        characters=[Character(name="unknown_male_1", description="Male speaker")],
        location="indoor stage",
        actions=["gesturing", "speaking"],
        dialogue_segment_ids=["seg_002"],
        transcript="Because anything is achievable.",
        emotional_tone="inspirational",
        narrative_purpose="Call to action",
        visual_description="Wide angle showing audience",
        important_objects=["podium"],
        continues_previous_scene=True,
    )

    # Shot 3: Outdoor track (distinct new scene)
    gemini_scene_3 = Scene(
        scene_id="cand_003",
        video_id=video_id,
        start_ms=19000,
        end_ms=30000,
        summary="An athlete trains on a rainy running track.",
        characters=[Character(name="unknown_female_1", description="Female runner")],
        location="outdoor track",
        actions=["sprinting"],
        dialogue_segment_ids=["seg_003"],
        transcript="Keep running towards the finish line.",
        emotional_tone="determined",
        narrative_purpose="Demonstrate grit",
        visual_description="Tracking camera shot of athlete",
        important_objects=["running shoes"],
        continues_previous_scene=False,
    )

    gemini_svc.analyze_scene = AsyncMock(side_effect=[gemini_scene_1, gemini_scene_2, gemini_scene_3])

    # Run agent
    scenes = await agent.run(video_id)

    # 3 candidate shots merged into 2 logical scenes
    assert len(scenes) == 2

    # Scene 1 covers 0ms to 19000ms
    assert scenes[0].scene_id == "scene_001"
    assert scenes[0].start_ms == 0
    assert scenes[0].end_ms == 19000
    assert scenes[0].location == "indoor stage"
    assert "Never give up on your dreams." in scenes[0].transcript
    assert "Because anything is achievable." in scenes[0].transcript

    # Scene 2 covers 19000ms to 30000ms
    assert scenes[1].scene_id == "scene_002"
    assert scenes[1].start_ms == 19000
    assert scenes[1].end_ms == 30000
    assert scenes[1].location == "outdoor track"

    # Verify stored in repository
    stored = await s_repo.get_by_video_id(video_id)
    assert len(stored) == 2
