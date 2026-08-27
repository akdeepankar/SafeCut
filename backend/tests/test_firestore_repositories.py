import pytest
from datetime import datetime, timezone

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
from app.repositories.firestore.video_repository import FirestoreVideoRepository
from app.repositories.firestore.transcript_repository import FirestoreTranscriptRepository
from app.repositories.firestore.scene_repository import FirestoreSceneRepository


class MockFirestoreDoc:
    def __init__(self, doc_id: str, data: dict, exists: bool = True):
        self.id = doc_id
        self._data = data
        self.exists = exists

    def to_dict(self):
        return self._data.copy()

    def get(self):
        return self


class MockFirestoreCollection:
    def __init__(self):
        self._docs = {}
        self._subcols = {}

    def document(self, doc_id: str):
        col = self

        class MockDocRef:
            def __init__(self, id_):
                self.id = id_

            def get(self):
                if self.id in col._docs:
                    return MockFirestoreDoc(self.id, col._docs[self.id], exists=True)
                return MockFirestoreDoc(self.id, {}, exists=False)

            def set(self, data, merge=False):
                if merge and self.id in col._docs:
                    col._docs[self.id].update(data)
                else:
                    col._docs[self.id] = data.copy()

            def update(self, updates):
                if self.id in col._docs:
                    col._docs[self.id].update(updates)

            def delete(self):
                if self.id in col._docs:
                    del col._docs[self.id]

            def collection(self, name: str):
                key = (self.id, name)
                if key not in col._subcols:
                    col._subcols[key] = MockFirestoreCollection()
                return col._subcols[key]

        return MockDocRef(doc_id)

    def stream(self):
        for doc_id, data in list(self._docs.items()):
            yield MockFirestoreDoc(doc_id, data, exists=True)

    def list_documents(self):
        return [self.document(doc_id) for doc_id in list(self._docs.keys())]

    def where(self, filter=None):
        return self

    def order_by(self, field, direction=None):
        return self

    def limit(self, count):
        class MockQuery:
            def __init__(self, parent_col, limit_count):
                self.parent = parent_col
                self.limit_count = limit_count

            def stream(self):
                count = 0
                for doc in self.parent.stream():
                    if count >= self.limit_count:
                        break
                    yield doc
                    count += 1

            def offset(self, off):
                return self

        return MockQuery(self, count)

    def offset(self, count):
        return self


class MockBatch:
    def __init__(self):
        self._ops = []

    def set(self, ref, data):
        self._ops.append(("set", ref, data))

    def delete(self, ref):
        self._ops.append(("delete", ref, None))

    def commit(self):
        for op, ref, data in self._ops:
            if op == "set":
                ref.set(data)
            elif op == "delete":
                ref.delete()
        self._ops.clear()


class MockFirestoreClient:
    def __init__(self):
        self._collections = {}

    def collection(self, name: str):
        if name not in self._collections:
            self._collections[name] = MockFirestoreCollection()
        return self._collections[name]

    def batch(self):
        return MockBatch()


@pytest.fixture
def mock_firestore():
    client = MockFirestoreClient()
    video_repo = FirestoreVideoRepository(client=client)
    transcript_repo = FirestoreTranscriptRepository(client=client)
    scene_repo = FirestoreSceneRepository(client=client)
    return client, video_repo, transcript_repo, scene_repo


@pytest.mark.asyncio
async def test_firestore_video_crud_and_status(mock_firestore):
    client, v_repo, _, _ = mock_firestore

    record = VideoRecord(
        video_id="vid_test_123",
        external_id="dQw4w9WgXcQ",
        source=VideoSource.YOUTUBE,
        source_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        title="Rick Astley Video",
        duration_ms=213000,
        thumbnail_url="https://i.ytimg.com/vi/dQw4w9WgXcQ/maxresdefault.jpg",
        status=VideoStatus.IMPORTED,
    )

    # 1. Save video
    saved = await v_repo.save(record)
    assert saved.video_id == "vid_test_123"

    # 2. Check exists
    assert await v_repo.exists("vid_test_123") is True
    assert await v_repo.exists("vid_nonexistent") is False

    # 3. Retrieve video
    fetched = await v_repo.get_by_id("vid_test_123")
    assert fetched is not None
    assert fetched.video_id == "vid_test_123"
    assert fetched.title == "Rick Astley Video"
    assert fetched.status == VideoStatus.IMPORTED

    # 4. Update status
    updated = await v_repo.update_status(
        "vid_test_123",
        status=VideoStatus.TRANSCRIBED,
        language="en",
        transcription_method="captions",
    )
    assert updated is not None
    assert updated.status == VideoStatus.TRANSCRIBED
    assert updated.language == "en"
    assert updated.transcription_method == "captions"

    # 5. Non-existent get
    assert await v_repo.get_by_id("vid_missing") is None


@pytest.mark.asyncio
async def test_firestore_transcript_ordered_retrieval_and_batch(mock_firestore):
    client, v_repo, t_repo, _ = mock_firestore

    video_id = "vid_transcript_test"
    # Seed parent video record
    await v_repo.save(
        VideoRecord(
            video_id=video_id,
            external_id="dQw4w9WgXcQ",
            source=VideoSource.YOUTUBE,
            source_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            title="Transcript Test",
            duration_ms=60000,
            thumbnail_url="https://example.com/thumb.jpg",
            status=VideoStatus.IMPORTED,
        )
    )

    # Transcript with out-of-order segments
    transcript = Transcript(
        video_id=video_id,
        status=TranscriptionStatus.TRANSCRIBED,
        language="en",
        method=TranscriptionMethod.CAPTIONS,
        segments=[
            TranscriptSegment(
                segment_id="seg_002",
                start_ms=5000,
                end_ms=9000,
                text="Second phrase spoken.",
                words=[TranscriptWord(text="Second", start_ms=5000, end_ms=5500)],
            ),
            TranscriptSegment(
                segment_id="seg_001",
                start_ms=0,
                end_ms=4500,
                text="First phrase spoken.",
                words=[TranscriptWord(text="First", start_ms=0, end_ms=500)],
            ),
        ],
    )

    # 1. Save transcript
    saved = await t_repo.save(transcript)
    assert len(saved.segments) == 2

    # 2. Check exists
    assert await t_repo.exists_by_video_id(video_id) is True
    assert await t_repo.exists_by_video_id("vid_no_transcript") is False

    # 3. Retrieve transcript and verify ordered by start_ms
    fetched = await t_repo.get_by_video_id(video_id)
    assert fetched is not None
    assert len(fetched.segments) == 2
    assert fetched.segments[0].segment_id == "seg_001"
    assert fetched.segments[0].start_ms == 0
    assert fetched.segments[1].segment_id == "seg_002"
    assert fetched.segments[1].start_ms == 5000

    # 4. Verify parent video document updated
    v = await v_repo.get_by_id(video_id)
    assert v.status == VideoStatus.TRANSCRIBED
    assert v.language == "en"
    assert v.transcription_method == "captions"


@pytest.mark.asyncio
async def test_firestore_scene_ordered_retrieval_and_status(mock_firestore):
    client, v_repo, _, s_repo = mock_firestore

    video_id = "vid_scenes_test"
    # Seed parent video
    await v_repo.save(
        VideoRecord(
            video_id=video_id,
            external_id="dQw4w9WgXcQ",
            source=VideoSource.YOUTUBE,
            source_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            title="Scenes Test",
            duration_ms=40000,
            thumbnail_url="https://example.com/thumb.jpg",
            status=VideoStatus.TRANSCRIBED,
        )
    )

    # Scenes out of order
    scene2 = Scene(
        scene_id="scene_002",
        video_id=video_id,
        start_ms=15000,
        end_ms=30000,
        summary="Closing scene on stage.",
        characters=[Character(name="unknown_male_1", description="Speaker")],
        location="auditorium",
        actions=["bowing"],
        dialogue_segment_ids=["seg_002"],
        transcript="Thank you all.",
        emotional_tone="grateful",
        narrative_purpose="Conclusion",
        visual_description="Wide angle",
        important_objects=[],
        continues_previous_scene=False,
    )

    scene1 = Scene(
        scene_id="scene_001",
        video_id=video_id,
        start_ms=0,
        end_ms=15000,
        summary="Opening keynote speech.",
        characters=[Character(name="unknown_male_1", description="Speaker")],
        location="auditorium",
        actions=["speaking"],
        dialogue_segment_ids=["seg_001"],
        transcript="Welcome everyone.",
        emotional_tone="inspirational",
        narrative_purpose="Introduction",
        visual_description="Close up on speaker",
        important_objects=["podium"],
        continues_previous_scene=False,
    )

    # 1. Save scenes
    saved = await s_repo.save_scenes(video_id, [scene2, scene1])
    assert len(saved) == 2

    # 2. Check exists
    assert await s_repo.exists_by_video_id(video_id) is True
    assert await s_repo.exists_by_video_id("vid_empty_scenes") is False

    # 3. Retrieve and verify ordered by start_ms
    fetched_scenes = await s_repo.get_by_video_id(video_id)
    assert len(fetched_scenes) == 2
    assert fetched_scenes[0].scene_id == "scene_001"
    assert fetched_scenes[0].start_ms == 0
    assert fetched_scenes[1].scene_id == "scene_002"
    assert fetched_scenes[1].start_ms == 15000

    # 4. Get single scene
    sc1 = await s_repo.get_scene(video_id, "scene_001")
    assert sc1 is not None
    assert sc1.summary == "Opening keynote speech."

    # 5. Verify parent video status marked as scenes_analyzed
    v = await v_repo.get_by_id(video_id)
    assert v.status == VideoStatus.SCENES_ANALYZED
