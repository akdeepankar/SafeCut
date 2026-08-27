from abc import ABC, abstractmethod
from typing import List, Optional, Tuple
from app.models.visual_execution import VisualAdaptationExecution


class IVisualAdaptationExecutionRepository(ABC):
    """Interface for persisting and retrieving Visual Adaptation Executions."""

    @abstractmethod
    async def save_execution(self, video_id: str, execution: VisualAdaptationExecution) -> VisualAdaptationExecution:
        """Saves or updates a visual adaptation execution."""
        pass

    @abstractmethod
    async def get_execution(self, video_id: str, execution_id: str) -> Optional[VisualAdaptationExecution]:
        """Gets a visual adaptation execution by video_id and execution_id."""
        pass

    @abstractmethod
    async def get_execution_by_plan_id(self, video_id: str, plan_id: str) -> Optional[VisualAdaptationExecution]:
        """Gets the most recent visual adaptation execution for a plan_id."""
        pass

    @abstractmethod
    async def list_executions_for_video(self, video_id: str) -> List[VisualAdaptationExecution]:
        """Lists all visual executions for a video ordered by created_at desc."""
        pass

    @abstractmethod
    async def find_execution_by_id(self, execution_id: str) -> Optional[Tuple[str, VisualAdaptationExecution]]:
        """Finds a visual execution across all videos by execution_id."""
        pass

    @abstractmethod
    async def find_execution_by_plan_id(self, plan_id: str) -> Optional[Tuple[str, VisualAdaptationExecution]]:
        """Finds the most recent execution for a plan across all videos."""
        pass
