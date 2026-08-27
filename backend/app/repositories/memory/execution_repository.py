from typing import Dict, List, Optional, Tuple
from app.models.execution import AdaptationExecution
from app.repositories.interfaces.execution_repository import IAdaptationExecutionRepository


class InMemoryAdaptationExecutionRepository(IAdaptationExecutionRepository):
    """In-memory mock repository for adaptation executions used in tests."""

    def __init__(self) -> None:
        # Map: video_id -> {execution_id: AdaptationExecution}
        self._executions: Dict[str, Dict[str, AdaptationExecution]] = {}

    async def save_execution(self, video_id: str, execution: AdaptationExecution) -> AdaptationExecution:
        if video_id not in self._executions:
            self._executions[video_id] = {}
        self._executions[video_id][execution.execution_id] = execution
        return execution

    async def get_execution(self, video_id: str, execution_id: str) -> Optional[AdaptationExecution]:
        return self._executions.get(video_id, {}).get(execution_id)

    async def get_executions_for_plan(self, video_id: str, plan_id: str) -> List[AdaptationExecution]:
        exec_map = self._executions.get(video_id, {})
        matching = [e for e in exec_map.values() if e.plan_id == plan_id]
        matching.sort(key=lambda x: (x.created_at.timestamp() if x.created_at else 0, x.attempt_count), reverse=True)
        return matching

    async def get_latest_execution_for_plan(self, video_id: str, plan_id: str) -> Optional[AdaptationExecution]:
        execs = await self.get_executions_for_plan(video_id, plan_id)
        return execs[0] if execs else None

    async def find_execution_by_id(self, execution_id: str) -> Optional[Tuple[str, AdaptationExecution]]:
        for v_id, exec_map in self._executions.items():
            if execution_id in exec_map:
                return v_id, exec_map[execution_id]
        return None

    async def find_latest_execution_by_plan_id(self, plan_id: str) -> Optional[Tuple[str, AdaptationExecution]]:
        matching: List[Tuple[str, AdaptationExecution]] = []
        for v_id, exec_map in self._executions.items():
            for e in exec_map.values():
                if e.plan_id == plan_id:
                    matching.append((v_id, e))
        if not matching:
            return None
        matching.sort(key=lambda x: (x[1].created_at.timestamp() if x[1].created_at else 0, x[1].attempt_count), reverse=True)
        return matching[0]
