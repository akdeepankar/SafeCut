import asyncio
from typing import List, Optional
from google.cloud.firestore_v1.client import Client as FirestoreClient
from google.cloud.firestore_v1.base_query import FieldFilter

from app.models.project import SafeCutProject
from app.repositories.interfaces.project_repository import IProjectRepository
from app.db.firestore import get_firestore_client
from app.config.logging import get_logger

logger = get_logger(__name__)

class FirestoreProjectRepository(IProjectRepository):
    """
    Firestore persistent repository for SafeCut Projects.
    Collection: projects/{project_id}
    """

    def __init__(self, client: Optional[FirestoreClient] = None) -> None:
        self._client = client

    @property
    def client(self) -> FirestoreClient:
        if self._client is None:
            self._client = get_firestore_client()
        return self._client

    def _projects_col(self):
        return self.client.collection("projects")

    def _save_project_sync(self, project: SafeCutProject) -> SafeCutProject:
        logger.info(f"[ProjectRepository] SAVE {project.project_id} (owner: {project.owner_uid}, status: {project.status})")
        doc_ref = self._projects_col().document(project.project_id)
        data = project.model_dump(mode="json")
        doc_ref.set(data, merge=True)
        return project

    async def save_project(self, project: SafeCutProject) -> SafeCutProject:
        return await asyncio.to_thread(self._save_project_sync, project)

    def _get_project_sync(self, project_id: str) -> Optional[SafeCutProject]:
        logger.info(f"[ProjectRepository] GET {project_id}")
        doc_ref = self._projects_col().document(project_id)
        doc = doc_ref.get()
        if not doc.exists:
            return None
        return SafeCutProject.model_validate(doc.to_dict())

    async def get_project(self, project_id: str) -> Optional[SafeCutProject]:
        return await asyncio.to_thread(self._get_project_sync, project_id)

    def _list_projects_sync(self, owner_uid: str, limit: int = 50) -> List[SafeCutProject]:
        logger.info(f"[ProjectRepository] LIST owner={owner_uid}")
        query = self._projects_col().where(filter=FieldFilter("owner_uid", "==", owner_uid))
        docs = query.get()
        projects = [SafeCutProject.model_validate(doc.to_dict()) for doc in docs]
        # Sort chronologically DESC by updated_at
        projects.sort(key=lambda p: p.updated_at, reverse=True)
        return projects[:limit]

    async def list_projects_by_owner(self, owner_uid: str, limit: int = 50) -> List[SafeCutProject]:
        return await asyncio.to_thread(self._list_projects_sync, owner_uid, limit)

    def _delete_project_sync(self, project_id: str) -> bool:
        logger.info(f"[ProjectRepository] DELETE {project_id}")
        doc_ref = self._projects_col().document(project_id)
        doc_ref.delete()
        return True

    async def delete_project(self, project_id: str) -> bool:
        return await asyncio.to_thread(self._delete_project_sync, project_id)
