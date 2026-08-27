import pytest
from unittest.mock import patch, AsyncMock
from httpx import AsyncClient
from fastapi import FastAPI

from app.main import app
from app.db.firebase_auth import get_current_user, CurrentUser
from app.models.project import SafeCutProject
from app.repositories.interfaces.project_repository import IProjectRepository
from app.api.deps import get_project_repository

@pytest.fixture
def mock_user_google():
    return CurrentUser(
        uid="user_google_123",
        email="google_user@test.com",
        name="Google Test User",
        picture="https://photo.url",
        is_anonymous=False,
    )

@pytest.fixture
def mock_user_guest():
    return CurrentUser(
        uid="user_guest_anonymous",
        email=None,
        name=None,
        picture=None,
        is_anonymous=True,
    )

@pytest.mark.asyncio
async def test_auth_route_unsigned_in_fails(async_client: AsyncClient):
    # Without authorization header, requests should fail with 401
    res = await async_client.get("/api/projects")
    assert res.status_code == 401
    assert "Missing or invalid Authorization header" in res.json()["detail"]

@pytest.mark.asyncio
async def test_create_and_query_projects_for_google_user(async_client: AsyncClient, mock_user_google):
    # Override FastAPI auth dependency
    app.dependency_overrides[get_current_user] = lambda: mock_user_google

    try:
        # Create a new project
        res = await async_client.post(
            "/api/projects",
            json={
                "source_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                "audience_profile_id": "FAMILY",
                "precision": "BALANCED",
            },
        )
        assert res.status_code == 201
        data = res.json()
        assert data["project_id"].startswith("proj_")
        assert data["owner_uid"] == "user_google_123"
        assert data["is_guest_project"] is False
        assert data["title"] in ["dQw4w9WgXcQ", "Video Project", "YouTube Video"]

        project_id = data["project_id"]

        # List all user's projects
        list_res = await async_client.get("/api/projects")
        assert list_res.status_code == 200
        proj_list = list_res.json()
        assert len(proj_list) >= 1
        assert any(p["project_id"] == project_id for p in proj_list)

        # Get project metadata
        get_res = await async_client.get(f"/api/projects/{project_id}")
        assert get_res.status_code == 200
        assert get_res.json()["project_id"] == project_id

        # Patch project title
        patch_res = await async_client.patch(
            f"/api/projects/{project_id}",
            json={"title": "My Premium SafeCut Movie"},
        )
        assert patch_res.status_code == 200
        assert patch_res.json()["title"] == "My Premium SafeCut Movie"

    finally:
        app.dependency_overrides.clear()

@pytest.mark.asyncio
async def test_project_ownership_isolation(async_client: AsyncClient, mock_user_google, mock_user_guest):
    # User A (Google) creates a project
    app.dependency_overrides[get_current_user] = lambda: mock_user_google
    project_id = None
    try:
        res = await async_client.post(
            "/api/projects",
            json={
                "source_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                "audience_profile_id": "KIDS",
                "precision": "FAST",
            },
        )
        assert res.status_code == 201
        project_id = res.json()["project_id"]
    finally:
        app.dependency_overrides.clear()

    # User B (Guest) attempts to access User A's project
    app.dependency_overrides[get_current_user] = lambda: mock_user_guest
    try:
        get_res = await async_client.get(f"/api/projects/{project_id}")
        assert get_res.status_code == 403
        assert "Access denied" in get_res.json()["detail"]
    finally:
        app.dependency_overrides.clear()

@pytest.mark.asyncio
async def test_guest_session_upgrade(async_client: AsyncClient, mock_user_guest, mock_user_google):
    # 1. Guest creates a project
    app.dependency_overrides[get_current_user] = lambda: mock_user_guest
    project_id = None
    try:
        res = await async_client.post(
            "/api/projects",
            json={
                "source_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                "audience_profile_id": "FAMILY",
            },
        )
        assert res.status_code == 201
        project_id = res.json()["project_id"]
        assert res.json()["is_guest_project"] is True
    finally:
        app.dependency_overrides.clear()

    # 2. Guest decides to save -> links account -> Google session established
    app.dependency_overrides[get_current_user] = lambda: mock_user_google
    try:
        # Link / upgrade endpoint
        upgrade_res = await async_client.post(
            "/api/projects/upgrade-guest",
            json={"guest_uid": "user_guest_anonymous"},
        )
        assert upgrade_res.status_code == 200
        assert upgrade_res.json()["status"] == "upgraded"
        assert upgrade_res.json()["transferred_projects_count"] >= 1

        # Project ownership check as Google User
        get_res = await async_client.get(f"/api/projects/{project_id}")
        assert get_res.status_code == 200
        updated_proj = get_res.json()
        assert updated_proj["owner_uid"] == "user_google_123"
        assert updated_proj["is_guest_project"] is False
    finally:
        app.dependency_overrides.clear()
