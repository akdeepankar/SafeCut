from fastapi import APIRouter
from app.api.v1.videos import router as videos_router
from app.api.v1.health import router as health_router
from app.api.v1.audience_profiles import router as audience_profiles_router
from app.api.v1.executions import router as executions_router
from app.api.v1.visual_specs import router as visual_specs_router
from app.api.v1.renders import router as renders_router
from app.api.v1.visual_executions import router as visual_executions_router
from app.api.v1.visual_renders import router as visual_renders_router
from app.api.v1.jobs import router as jobs_router
from app.api.v1.projects import router as projects_router
from app.api.v1.policies import router as policies_router

api_v1_router = APIRouter()
api_v1_router.include_router(health_router)
api_v1_router.include_router(videos_router)
api_v1_router.include_router(audience_profiles_router)
api_v1_router.include_router(executions_router)
api_v1_router.include_router(visual_specs_router)
api_v1_router.include_router(visual_executions_router)
api_v1_router.include_router(visual_renders_router)
api_v1_router.include_router(renders_router)
api_v1_router.include_router(jobs_router)
api_v1_router.include_router(projects_router)
api_v1_router.include_router(policies_router)


