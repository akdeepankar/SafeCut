from typing import List, Optional, Tuple, Dict
from app.models.visual_execution import VisualAdaptationExecution
from app.repositories.interfaces.visual_execution_repository import IVisualAdaptationExecutionRepository


class InMemoryVisualAdaptationExecutionRepository(IVisualAdaptationExecutionRepository):
    """In-memory implementation of IVisualAdaptationExecutionRepository for testing."""

    def __init__(self) -> None:
        # Map: video_id -> {execution_id: VisualAdaptationExecution}
        self._executions: Dict[str, Dict[str, VisualAdaptationExecution]] = {}

    async def save_execution(self, video_id: str, execution: VisualAdaptationExecution) -> VisualAdaptationExecution:
        if video_id not in self._executions:
            self._executions[video_id] = {}
        self._executions[video_id][execution.execution_id] = execution.model_copy(deep=True)
        return execution

    async def get_execution(self, video_id: str, execution_id: str) -> Optional[VisualAdaptationExecution]:
        execs = self._executions.get(video_id, {})
        e = execs.get(execution_id)
        return e.model_copy(deep=True) if e else None

    async def get_execution_by_plan_id(self, video_id: str, plan_id: str) -> Optional[VisualAdaptationExecution]:
        execs = list(self._executions.get(video_id, {}).values())
        matching = [e for e in execs if e.plan_id == plan_id]
        if matching:
            matching.sort(key=lambda e: e.created_at.timestamp() if e.created_at else 0, reverse=True)
            return matching[0].model_copy(deep=True)
        return None

    async def list_executions_for_video(self, video_id: str) -> List[VisualAdaptationExecution]:
        execs = list(self._executions.get(video_id, {}).values())
        execs.sort(key=lambda e: e.created_at.timestamp() if e.created_at else 0, reverse=True)
        return [e.model_copy(deep=True) for e in execs]

    async def find_execution_by_id(self, execution_id: str) -> Optional[Tuple[str, VisualAdaptationExecution]]:
        for video_id, execs in self._executions.items():
            if execution_id in execs:
                return video_id, execs[execution_id].model_copy(deep=True)
        return None

    async def find_execution_by_plan_id(self, plan_id: str) -> Optional[Tuple[str, VisualAdaptationExecution]]:
        candidates = []
        for video_id, execs in self._executions.items():
            for e in execs.values():
                if e.plan_id == plan_id:
                    candidates.append((video_id, e.model_copy(deep=True)))
        if candidates:
            candidates.sort(key=lambda t: t[1].created_at.timestamp() if t[1].created_at else 0, reverse=True)
            return candidates[0]
        return None
