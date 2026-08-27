from abc import ABC, abstractmethod
from typing import Optional, List, Tuple
from app.models.execution import AdaptationExecution


class IAdaptationExecutionRepository(ABC):
    """Interface for persisting and retrieving adaptation plan executions."""

    @abstractmethod
    async def save_execution(self, video_id: str, execution: AdaptationExecution) -> AdaptationExecution:
        """Persists or updates an AdaptationExecution record."""
        pass

    @abstractmethod
    async def get_execution(self, video_id: str, execution_id: str) -> Optional[AdaptationExecution]:
        """Retrieves an AdaptationExecution by video_id and execution_id."""
        pass

    @abstractmethod
    async def get_latest_execution_for_plan(self, video_id: str, plan_id: str) -> Optional[AdaptationExecution]:
        """Retrieves the latest execution for a given plan."""
        pass

    @abstractmethod
    async def get_executions_for_plan(self, video_id: str, plan_id: str) -> List[AdaptationExecution]:
        """Retrieves all executions for a given plan in descending chronological order."""
        pass

    @abstractmethod
    async def find_execution_by_id(self, execution_id: str) -> Optional[Tuple[str, AdaptationExecution]]:
        """Finds an execution across all videos by execution_id. Returns (video_id, execution) or None."""
        pass

    @abstractmethod
    async def find_latest_execution_by_plan_id(self, plan_id: str) -> Optional[Tuple[str, AdaptationExecution]]:
        """Finds the latest execution for a plan_id across all videos. Returns (video_id, execution) or None."""
        pass
