from abc import ABC, abstractmethod
from typing import List, Optional
from app.models.project import SafeCutProject

class IProjectRepository(ABC):
    """Interface for SafeCut Project storage."""

    @abstractmethod
    async def save_project(self, project: SafeCutProject) -> SafeCutProject:
        """Persists or updates a project record."""
        pass

    @abstractmethod
    async def get_project(self, project_id: str) -> Optional[SafeCutProject]:
        """Retrieves a project by its unique identifier."""
        pass

    @abstractmethod
    async def list_projects_by_owner(self, owner_uid: str, limit: int = 50) -> List[SafeCutProject]:
        """Lists projects owned by a specific user ordered by updated_at DESC."""
        pass

    @abstractmethod
    async def delete_project(self, project_id: str) -> bool:
        """Deletes a project."""
        pass
