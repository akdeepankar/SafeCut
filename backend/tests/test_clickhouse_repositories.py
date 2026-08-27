import pytest
from datetime import datetime, timezone
from unittest.mock import MagicMock

from app.models.transcript import (
    Transcript,
    TranscriptSegment,
    TranscriptionMethod,
    TranscriptionStatus,
)
from app.models.scene import Scene, Character
from app.repositories.clickhouse.transcript_index_repository import (
    ClickHouseTranscriptIndexRepository,
)
from app.repositories.clickhouse.scene_index_repository import (
    ClickHouseSceneIndexRepository,
)


class MockClickHouseClient:
    def __init__(self):
        self.transcript_rows = []
        self.scene_rows = []

    def command(self, cmd: str, parameters: dict = None):
        params = parameters or {}
        video_id = params.get("video_id")
        if "safecut_transcript_segments" in cmd and video_id:
            self.transcript_rows = [r for r in self.transcript_rows if r[0] != video_id]
        elif "safecut_scenes" in cmd and video_id:
            self.scene_rows = [r for r in self.scene_rows if r[0] != video_id]

    def insert(self, table: str, rows: list, column_names: list = None):
        if table == "safecut_transcript_segments":
            self.transcript_rows.extend(rows)
        elif table == "safecut_scenes":
            self.scene_rows.extend(rows)

    def query(self, query_str: str, parameters: dict = None):
        params = parameters or {}
        mock_res = MagicMock()

        if "count()" in query_str:
            video_id = params.get("video_id")
            if "safecut_transcript_segments" in query_str:
                cnt = len([r for r in self.transcript_rows if r[0] == video_id])
            else:
                cnt = len([r for r in self.scene_rows if r[0] == video_id])
            mock_res.result_set = [[cnt]]
            mock_res.result_rows = [[cnt]]
            return mock_res

        if "safecut_transcript_segments" in query_str:
            video_id = params.get("video_id")
            matched = [
                (r[1], r[2], r[3], r[4], r[7])
                for r in self.transcript_rows
                if r[0] == video_id
            ]
            matched.sort(key=lambda x: x[1])
            mock_res.result_rows = matched
            mock_res.result_set = matched
            return mock_res

        if "safecut_scenes" in query_str:
            video_id = params.get("video_id")
            rows = [r for r in self.scene_rows if r[0] == video_id]

            # Filtering based on query params
            if "scene_id = %(scene_id)s" in query_str:
                sc_id = params.get("scene_id")
                rows = [r for r in rows if r[1] == sc_id]
            elif "start_ms < %(current_start_ms)s" in query_str:
                curr_start = params.get("current_start_ms")
                cnt = params.get("count", 3)
                rows = [r for r in rows if r[2] < curr_start]
                rows.sort(key=lambda x: x[2], reverse=True)
                rows = rows[:cnt]
            elif "start_ms > %(current_start_ms)s" in query_str:
                curr_start = params.get("current_start_ms")
                cnt = params.get("count", 3)
                rows = [r for r in rows if r[2] > curr_start]
                rows.sort(key=lambda x: x[2])
                rows = rows[:cnt]
            elif "has(character_names" in query_str or "arrayExists" in query_str:
                char_name = params.get("char_name", "").lower()
                limit = params.get("limit", 20)
                rows = [
                    r for r in rows
                    if any(char_name in str(name).lower() for name in r[8])
                ][:limit]
            elif "start_ms <= %(end_ms)s" in query_str:
                start_ms = params.get("start_ms")
                end_ms = params.get("end_ms")
                rows = [r for r in rows if r[2] <= end_ms and r[3] >= start_ms]
                rows.sort(key=lambda x: x[2])
            elif "ilike(transcript" in query_str:
                q = params.get("q", "").lower()
                limit = params.get("limit", 20)
                rows = [
                    r for r in rows
                    if q in str(r[4]).lower() or q in str(r[5]).lower() or q in str(r[11]).lower() or q in str(r[12]).lower()
                ][:limit]
            else:
                rows.sort(key=lambda x: x[2])

            mock_res.result_rows = rows
            mock_res.result_set = rows
            return mock_res

        return mock_res


@pytest.fixture
def clickhouse_repos():
    client = MockClickHouseClient()
    t_repo = ClickHouseTranscriptIndexRepository(client=client)
    s_repo = ClickHouseSceneIndexRepository(client=client)
    return client, t_repo, s_repo


@pytest.mark.asyncio
async def test_transcript_indexing_and_retrieval(clickhouse_repos):
    _, t_repo, _ = clickhouse_repos
    video_id = "vid_t_test"

    transcript = Transcript(
        video_id=video_id,
        status=TranscriptionStatus.TRANSCRIBED,
        language="en",
        method=TranscriptionMethod.CAPTIONS,
        segments=[
            TranscriptSegment(segment_id="seg_001", start_ms=0, end_ms=3000, text="Hello world"),
            TranscriptSegment(segment_id="seg_002", start_ms=3000, end_ms=6000, text="Welcome to SafeCut"),
        ],
    )

    # Insert
    count = await t_repo.insert_transcript(transcript)
    assert count == 2

    # Count
    total = await t_repo.count_by_video_id(video_id)
    assert total == 2

    # Get
    segments = await t_repo.get_segments_by_video_id(video_id)
    assert len(segments) == 2
    assert segments[0].text == "Hello world"
    assert segments[1].text == "Welcome to SafeCut"

    # Delete
    await t_repo.delete_by_video_id(video_id)
    assert await t_repo.count_by_video_id(video_id) == 0


@pytest.mark.asyncio
async def test_scene_indexing_context_and_search(clickhouse_repos):
    _, _, s_repo = clickhouse_repos
    video_id = "vid_s_test"

    scenes = [
        Scene(
            scene_id="scene_001",
            video_id=video_id,
            start_ms=0,
            end_ms=10000,
            summary="Maya enters the room looking nervous.",
            characters=[Character(name="Maya", description="Young woman")],
            location="office",
            actions=["entering", "looking around"],
            transcript="Is anyone here?",
            emotional_tone="tense",
            narrative_purpose="Introduce Maya and create suspense.",
            visual_description="Dimly lit office.",
            important_objects=["desk", "briefcase"],
            continues_previous_scene=False,
        ),
        Scene(
            scene_id="scene_002",
            video_id=video_id,
            start_ms=10000,
            end_ms=25000,
            summary="Alex reveals himself from the shadows.",
            characters=[
                Character(name="Maya", description="Young woman"),
                Character(name="Alex", description="Detective"),
            ],
            location="office",
            actions=["stepping forward", "talking"],
            transcript="I have been waiting for you.",
            emotional_tone="serious",
            narrative_purpose="Confrontation between Maya and Alex.",
            visual_description="Medium shot on Alex.",
            important_objects=["flashlight"],
            continues_previous_scene=True,
        ),
        Scene(
            scene_id="scene_003",
            video_id=video_id,
            start_ms=25000,
            end_ms=40000,
            summary="Maya hands over the confidential documents.",
            characters=[
                Character(name="Maya", description="Young woman"),
                Character(name="Alex", description="Detective"),
            ],
            location="office",
            actions=["handing folder"],
            transcript="This has all the proof you need.",
            emotional_tone="relieved",
            narrative_purpose="Resolution of the handoff.",
            visual_description="Close up on folder handoff.",
            important_objects=["folder", "documents"],
            continues_previous_scene=True,
        ),
    ]

    # 1. Insert scenes
    count = await s_repo.insert_scenes(video_id, scenes)
    assert count == 3
    assert await s_repo.count_by_video_id(video_id) == 3

    # 2. Get single scene
    sc2 = await s_repo.get_scene(video_id, "scene_002")
    assert sc2 is not None
    assert sc2.scene_id == "scene_002"
    assert len(sc2.characters) == 2

    # 3. Previous scenes before scene_003
    prev_scenes = await s_repo.get_previous_scenes(video_id, current_start_ms=25000, count=2)
    assert len(prev_scenes) == 2
    assert prev_scenes[0].scene_id == "scene_001"
    assert prev_scenes[1].scene_id == "scene_002"

    # 4. Next scenes after scene_001
    next_scenes = await s_repo.get_next_scenes(video_id, current_start_ms=0, count=2)
    assert len(next_scenes) == 2
    assert next_scenes[0].scene_id == "scene_002"
    assert next_scenes[1].scene_id == "scene_003"

    # 5. Character query
    alex_scenes = await s_repo.get_character_scenes(video_id, "Alex", limit=10)
    assert len(alex_scenes) == 2
    assert alex_scenes[0].scene_id == "scene_002"
    assert alex_scenes[1].scene_id == "scene_003"

    # 6. Range query
    range_scenes = await s_repo.get_scenes_in_range(video_id, start_ms=5000, end_ms=20000)
    assert len(range_scenes) == 2  # scene_001 and scene_002 overlap

    # 7. Text search
    search_results = await s_repo.search_scenes(video_id, query="confidential", limit=10)
    assert len(search_results) == 1
    assert search_results[0].scene_id == "scene_003"
