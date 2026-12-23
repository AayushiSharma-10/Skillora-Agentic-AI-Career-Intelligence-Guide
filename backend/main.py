from contextlib import asynccontextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from ai.config import AISettings
from ai.providers import create_provider
from ai.services.ai_service import AIService
from agent.agent_config import AgentSettings
from agent.career_tools import create_career_tool_registry
from agent.routes import router as agent_router
from api.ai_routes import router as ai_router
from api.job_intelligence_routes import router as job_intelligence_router
from api.learning_intelligence_routes import (
    learning_router,
    skill_gap_router,
)
from api.student_memory_routes import router as student_memory_router
from api.orchestration_routes import router as orchestration_router
from api.career_intelligence_routes import (
    career_router,
    goal_router,
)
from api.routes import router as api_router
from api.resume_intelligence_routes import router as resume_intelligence_router
from config import CORS_ORIGINS
from database import SessionLocal
from job_importer import ensure_jobs_imported
from ml_train import ensure_trained_models
from seed import seed_default_admin


@asynccontextmanager
async def lifespan(app: FastAPI):
    alembic_config = Config(str(Path(__file__).resolve().parent / "alembic.ini"))
    command.upgrade(alembic_config, "head")

    with SessionLocal() as db:
        seed_default_admin(db)
        ensure_trained_models()
        ensure_jobs_imported(db)

    settings = AISettings.from_env()
    ai_service = AIService(create_provider(settings), settings)
    agent_settings = AgentSettings.from_env()
    app.state.ai_settings = settings
    app.state.ai_service = ai_service
    app.state.agent_settings = agent_settings
    app.state.agent_registry = create_career_tool_registry()
    try:
        yield
    finally:
        await ai_service.close()


app = FastAPI(title="Skillora API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(api_router)
app.include_router(ai_router)
app.include_router(job_intelligence_router)
app.include_router(resume_intelligence_router)
app.include_router(skill_gap_router)
app.include_router(learning_router)
app.include_router(student_memory_router)
app.include_router(orchestration_router)
app.include_router(career_router)
app.include_router(goal_router)
app.include_router(agent_router)
