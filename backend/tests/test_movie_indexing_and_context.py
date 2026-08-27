import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from httpx import AsyncClient

from app.models.video import VideoRecord
from app.models.enums import VideoStatus, VideoSource
from app.models.transcript import (
    Transcript,
    TranscriptSegment,
    TranscriptWord,
    TranscriptionMethod,
    TranscriptionStatus,
)
from app.models.scene import Scene, Character
from app.services.movie_context_service import MovieContextService
from app.agents.tools.movie_context_tools import MovieContextTools
from app.core.exceptions import VideoNotFoundError, SceneNotFoundError


@pytest.fixture
async def seeded_video_with_scenes(override_repositories):
    v_repo, t_repo, s_repo, ch_t_repo, ch_s_repo = override_repositories
    video_id = "vid_matrix_demo"

    # 1. Seed Video
    video = VideoRecord(
        video_id=video_id,
        external_id="dQw4w9WgXcQ",
        source=VideoSource.YOUTUBE,
        source_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        title="The Matrix Explained",
        duration_ms=60000,
        thumbnail_url="https://example.com/thumb.jpg",
        status=VideoStatus.SCENES_ANALYZED,
    )
    await v_repo.save(video)

    # 2. Seed Transcript
    transcript = Transcript(
        video_id=video_id,
        status=TranscriptionStatus.TRANSCRIBED,
        language="en",
        method=TranscriptionMethod.CAPTIONS,
        segments=[
            TranscriptSegment(
                segment_id="seg_001",
                start_ms=0,
                end_ms=10000,
                text="What is the Matrix? Control.",
                words=[TranscriptWord(text="What", start_ms=0, end_ms=500)],
            ),
            TranscriptSegment(
                segment_id="seg_002",
                start_ms=10000,
                end_ms=25000,
                text="Neo chooses the red pill.",
                words=[TranscriptWord(text="Neo", start_ms=10000, end_ms=10500)],
            ),
            TranscriptSegment(
                segment_id="seg_003",
                start_ms=25000,
                end_ms=45000,
                text="Morpheus teaches Neo how to fight in the construct.",
                words=[TranscriptWord(text="Morpheus", start_ms=25000, end_ms=25500)],
            ),
        ],
    )
    await t_repo.save(transcript)

    # 3. Seed Scenes in Firestore
    scenes = [
        Scene(
            scene_id="scene_001",
            video_id=video_id,
            start_ms=0,
            end_ms=10000,
            summary="Morpheus explains the illusion of reality.",
            characters=[
                Character(name="Morpheus", description="Leader with sunglasses"),
                Character(name="Neo", description="Confused hacker"),
            ],
            location="abandoned room",
            actions=["speaking quietly", "holding box"],
            dialogue_segment_ids=["seg_001"],
            transcript="What is the Matrix? Control.",
            emotional_tone="mysterious",
            narrative_purpose="Introduce the fundamental premise.",
            visual_description="Dark green tinted room with two leather chairs.",
            important_objects=["armchair", "leather box"],
            continues_previous_scene=False,
        ),
        Scene(
            scene_id="scene_002",
            video_id=video_id,
            start_ms=10000,
            end_ms=25000,
            summary="Neo makes his choice between the pills.",
            characters=[
                Character(name="Morpheus", description="Leader with sunglasses"),
                Character(name="Neo", description="Confused hacker"),
            ],
            location="abandoned room",
            actions=["reaching out hand", "swallowing pill"],
            dialogue_segment_ids=["seg_002"],
            transcript="Neo chooses the red pill.",
            emotional_tone="tense",
            narrative_purpose="Pivotal character turning point.",
            visual_description="Reflection of pills in Morpheus's sunglasses.",
            important_objects=["red pill", "blue pill", "glass of water"],
            continues_previous_scene=True,
        ),
        Scene(
            scene_id="scene_003",
            video_id=video_id,
            start_ms=25000,
            end_ms=45000,
            summary="Dojo martial arts sparring session.",
            characters=[
                Character(name="Morpheus", description="Leader with sunglasses"),
                Character(name="Neo", description="Awakened warrior"),
            ],
            location="dojo construct",
            actions=["sparring", "blocking punches", "jumping"],
            dialogue_segment_ids=["seg_003"],
            transcript="Morpheus teaches Neo how to fight in the construct.",
            emotional_tone="dynamic",
            narrative_purpose="Training sequence showcasing martial arts rules.",
            visual_description="Bright wooden Japanese dojo with paper screens.",
            important_objects=["wooden floor", "tatami mats"],
            continues_previous_scene=False,
        ),
    ]
    await s_repo.save_scenes(video_id, scenes)

    return video_id


@pytest.mark.asyncio
async def test_indexing_flow_and_repeat_caching(async_client: AsyncClient, seeded_video_with_scenes):
    video_id = seeded_video_with_scenes

    # 1. First index into ClickHouse
    res1 = await async_client.post(f"/api/videos/{video_id}/index")
    assert res1.status_code == 200
    data1 = res1.json()
    assert data1["video_id"] == video_id
    assert data1["status"] == "indexed"
    assert data1["transcript_segments_indexed"] == 3
    assert data1["scenes_indexed"] == 3

    # 2. Repeat index without force (returns existing cached counts)
    res2 = await async_client.post(f"/api/videos/{video_id}/index")
    assert res2.status_code == 200
    data2 = res2.json()
    assert data2["transcript_segments_indexed"] == 3
    assert data2["scenes_indexed"] == 3

    # 3. Reindex with force=true (re-projects from Firestore)
    res3 = await async_client.post(f"/api/videos/{video_id}/index?force=true")
    assert res3.status_code == 200
    data3 = res3.json()
    assert data3["transcript_segments_indexed"] == 3
    assert data3["scenes_indexed"] == 3


@pytest.mark.asyncio
async def test_get_scene_context_api(async_client: AsyncClient, seeded_video_with_scenes):
    video_id = seeded_video_with_scenes

    # Index first
    await async_client.post(f"/api/videos/{video_id}/index")

    # Get context for scene_002 with context_size=1
    res = await async_client.get(f"/api/videos/{video_id}/context/scenes/scene_002?context_size=1")
    assert res.status_code == 200
    data = res.json()
    assert data["video_id"] == video_id
    assert data["current_scene"]["scene_id"] == "scene_002"
    assert len(data["previous_scenes"]) == 1
    assert data["previous_scenes"][0]["scene_id"] == "scene_001"
    assert len(data["next_scenes"]) == 1
    assert data["next_scenes"][0]["scene_id"] == "scene_003"


@pytest.mark.asyncio
async def test_search_movie_scenes_api(async_client: AsyncClient, seeded_video_with_scenes):
    video_id = seeded_video_with_scenes
    await async_client.post(f"/api/videos/{video_id}/index")

    # Search for 'dojo'
    res = await async_client.get(f"/api/videos/{video_id}/context/search?q=dojo")
    assert res.status_code == 200
    data = res.json()
    assert data["query"] == "dojo"
    assert data["count"] == 1
    assert data["scenes"][0]["scene_id"] == "scene_003"


@pytest.mark.asyncio
async def test_get_character_scenes_api(async_client: AsyncClient, seeded_video_with_scenes):
    video_id = seeded_video_with_scenes
    await async_client.post(f"/api/videos/{video_id}/index")

    # Query scenes with 'Neo'
    res = await async_client.get(f"/api/videos/{video_id}/characters/Neo/scenes")
    assert res.status_code == 200
    data = res.json()
    assert data["character_name"] == "Neo"
    assert data["count"] == 3


@pytest.mark.asyncio
async def test_get_scenes_in_range_api(async_client: AsyncClient, seeded_video_with_scenes):
    video_id = seeded_video_with_scenes
    await async_client.post(f"/api/videos/{video_id}/index")

    # Query range [0, 15000]ms (should match scene_001 [0, 10000] and scene_002 [10000, 25000])
    res = await async_client.get(f"/api/videos/{video_id}/context/range?start_ms=0&end_ms=15000")
    assert res.status_code == 200
    data = res.json()
    assert data["count"] == 2
    assert data["scenes"][0]["scene_id"] == "scene_001"
    assert data["scenes"][1]["scene_id"] == "scene_002"


@pytest.mark.asyncio
async def test_indexing_failure_preserves_firestore(override_repositories, seeded_video_with_scenes):
    v_repo, t_repo, s_repo, ch_t_repo, ch_s_repo = override_repositories
    video_id = seeded_video_with_scenes

    from app.services.movie_indexing_service import MovieIndexingService, IndexingError

    service = MovieIndexingService(
        video_repository=v_repo,
        transcript_repository=t_repo,
        scene_repository=s_repo,
        ch_transcript_repository=ch_t_repo,
        ch_scene_repository=ch_s_repo,
    )

    # Simulate ClickHouse network outage during insertion
    with patch.object(ch_t_repo, "insert_transcript", side_effect=Exception("ClickHouse 503 unavailable")):
        with pytest.raises(IndexingError) as exc:
            await service.index_video(video_id=video_id, force=True)
        assert "Firestore source of truth is preserved" in exc.value.message

    # Verify Firestore data is completely intact!
    firestore_video = await v_repo.get_by_id(video_id)
    assert firestore_video is not None
    assert firestore_video.status == VideoStatus.SCENES_ANALYZED

    firestore_scenes = await s_repo.get_by_video_id(video_id)
    assert len(firestore_scenes) == 3


@pytest.mark.asyncio
async def test_adk_movie_context_tools(override_repositories, seeded_video_with_scenes):
    v_repo, t_repo, s_repo, ch_t_repo, ch_s_repo = override_repositories
    video_id = seeded_video_with_scenes

    # Populate ClickHouse
    from app.services.movie_indexing_service import MovieIndexingService
    indexing_service = MovieIndexingService(
        video_repository=v_repo,
        transcript_repository=t_repo,
        scene_repository=s_repo,
        ch_transcript_repository=ch_t_repo,
        ch_scene_repository=ch_s_repo,
    )
    await indexing_service.index_video(video_id)

    context_service = MovieContextService(scene_index_repository=ch_s_repo)
    tools = MovieContextTools(movie_context_service=context_service)

    # 1. Test get_scene_context tool
    ctx = await tools.get_scene_context(video_id, "scene_002", context_size=1)
    assert ctx["current_scene"].scene_id == "scene_002"
    assert len(ctx["previous_scenes"]) == 1
    assert len(ctx["next_scenes"]) == 1

    # 2. Test search_movie_scenes tool
    search_res = await tools.search_movie_scenes(video_id, "Matrix")
    assert len(search_res) >= 1
    assert search_res[0]["scene_id"] == "scene_001"

    # 3. Test get_character_history tool
    history = await tools.get_character_history(video_id, "Morpheus")
    assert len(history) == 3

    # 4. Test get_previous_scenes tool
    prev = await tools.get_previous_scenes(video_id, "scene_003", count=2)
    assert len(prev) == 2

    # 5. Test get_next_scenes tool
    nxt = await tools.get_next_scenes(video_id, "scene_001", count=2)
    assert len(nxt) == 2
