import asyncio
import json
import uuid
from datetime import datetime, timezone
from typing import AsyncGenerator, Dict, List, Optional, Set, Any
from pydantic import BaseModel

from app.models.enums import PipelineStage, JobEventType
from app.models.job import SafeCutJobEvent
from app.repositories.interfaces.job_repository import IJobEventRepository
from app.config.logging import get_logger

logger = get_logger(__name__)


class JobEventService:
    """
    Event broker for SafeCut Job orchestrator.
    - Durable persistence in Firestore first
    - Monotonically increasing sequence numbers
    - Real-time in-process pub/sub broadcasting to SSE listeners
    - Replay capabilities for disconnected clients using Last-Event-ID / sequence
    """

    def __init__(self, event_repo: IJobEventRepository) -> None:
        self.event_repo = event_repo
        # job_id -> set of asyncio.Queue instances for live subscribers
        self._subscribers: Dict[str, Set[asyncio.Queue]] = {}
        self._lock = asyncio.Lock()

    async def emit(
        self,
        job_id: str,
        event_type: JobEventType,
        stage: Optional[PipelineStage] = None,
        video_id: Optional[str] = None,
        payload: Optional[Dict[str, Any]] = None,
        custom_timestamp: Optional[datetime] = None,
    ) -> SafeCutJobEvent:
        """
        Assigns sequence, durably persists event, and broadcasts to active subscribers.
        """
        async with self._lock:
            sequence = await self.event_repo.get_next_sequence(job_id)
            event_id = f"evt_{uuid.uuid4().hex[:12]}"
            event = SafeCutJobEvent(
                event_id=event_id,
                job_id=job_id,
                video_id=video_id,
                type=event_type,
                stage=stage,
                timestamp=custom_timestamp or datetime.now(timezone.utc),
                sequence=sequence,
                payload=payload or {},
            )
            # 1. Durable persistence first
            await self.event_repo.save_event(event)

        # 2. In-memory distribution to active listeners
        queues = self._subscribers.get(job_id, set())
        for q in list(queues):
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                logger.warning(f"[JobEventService] Queue full for subscriber on job {job_id}")
            except Exception as e:
                logger.error(f"[JobEventService] Error delivering to subscriber on job {job_id}: {e}")

        logger.debug(f"[JobEventService] Emitted {event.type.value} (seq={event.sequence}) for job {job_id}")
        return event

    async def subscribe(self, job_id: str) -> asyncio.Queue:
        """Registers a new in-process subscriber queue for live events."""
        q: asyncio.Queue = asyncio.Queue(maxsize=1000)
        if job_id not in self._subscribers:
            self._subscribers[job_id] = set()
        self._subscribers[job_id].add(q)
        return q

    async def unsubscribe(self, job_id: str, q: asyncio.Queue) -> None:
        """Unregisters an in-process subscriber queue."""
        if job_id in self._subscribers:
            self._subscribers[job_id].discard(q)
            if not self._subscribers[job_id]:
                del self._subscribers[job_id]

    async def get_history(
        self,
        job_id: str,
        after_sequence: Optional[int] = None,
        limit: Optional[int] = None,
    ) -> List[SafeCutJobEvent]:
        """Retrieves durable event history for a job."""
        return await self.event_repo.get_events(job_id, after_sequence=after_sequence, limit=limit)

    def format_sse_chunk(self, event: SafeCutJobEvent) -> str:
        """
        Formats a SafeCutJobEvent as standard SSE format:
        id: <sequence>
        event: <type>
        data: <json>
        \n\n
        """
        event_name = event.type.value if hasattr(event.type, "value") else str(event.type)
        data_json = json.dumps(event.model_dump(mode="json"))
        return f"id: {event.sequence}\nevent: {event_name}\ndata: {data_json}\n\n"

    async def event_generator(
        self,
        job_id: str,
        last_event_id: Optional[str] = None,
    ) -> AsyncGenerator[str, None]:
        """
        Generator yielding SSE data:
        1. Subscribes first so newly arriving events are not lost during replay.
        2. Replays historical events (after sequence or all if none provided).
        3. Streams live events in real-time as they are emitted.
        4. Sends periodic HEARTBEAT events and keep-alive comments.
        """
        last_seq: Optional[int] = None
        if last_event_id:
            try:
                last_seq = int(last_event_id)
            except ValueError:
                # If last_event_id was an event_id instead of integer sequence
                evt = await self.event_repo.get_event_by_id(job_id, last_event_id)
                if evt:
                    last_seq = evt.sequence

        # Register live subscriber first to prevent race conditions
        q = await self.subscribe(job_id)
        try:
            # 1. Replay missed events from durable storage
            history = await self.get_history(job_id, after_sequence=last_seq)
            max_replayed_seq = last_seq or 0
            for event in history:
                yield self.format_sse_chunk(event)
                if event.sequence > max_replayed_seq:
                    max_replayed_seq = event.sequence

            # 2. Listen for live events with heartbeat keepalive
            while True:
                try:
                    event = await asyncio.wait_for(q.get(), timeout=15.0)
                    if event.sequence > max_replayed_seq:
                        yield self.format_sse_chunk(event)
                        max_replayed_seq = event.sequence
                except asyncio.TimeoutError:
                    hb_data = json.dumps({
                        "job_id": job_id,
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    })
                    yield f"event: HEARTBEAT\ndata: {hb_data}\n\n: keep-alive\n\n"
        finally:
            await self.unsubscribe(job_id, q)
